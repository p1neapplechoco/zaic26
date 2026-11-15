"""Private recovery checkpoints outside the isolated, source-only coverage worker."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
import time
import uuid

REPO = 'pineapplechoco/zaic26-molab-outputs'
PREFIX = 'experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints'
RUNS = tuple(cohort+'-'+arm for cohort in ('train100', 'public1000') for arm in ('baseline', 'candidate'))
REQUIRED_CODE_PATHS = {
    'runtime/native_arm.py', 'runtime/support/protocol.py', 'runtime/support/run_study.py',
    'coverage-v1/worker.py', 'coverage-v1/launcher.py',
}
CODE_PATHS = REQUIRED_CODE_PATHS | {'build_candidate.py', 'rolling.py',
    'statistic.py', 'CANDIDATE.json', 'RESUME_PROTOCOL.md', 'resume_compare.py',
    'resume_checkpoint.py', 'compare_coverage.py',
}
METADATA = ('state.json', 'worker-launch.json', 'arm-exits.json', 'worker-finish.json',
            'job.json', 'read-only-inputs.json')
MAX_MEMBER_BYTES = 256 * 1024**2


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name):
    if not isinstance(name, str):
        raise ValueError('unsafe checkpoint member name')
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or
            any(part in {'', '.', '..'} for part in name.split('/')) or '\\' in name):
        raise ValueError('unsafe checkpoint member name')
    return path


def regular_bytes(path, *, optional=False):
    path = Path(path).absolute()
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('checkpoint symlink forbidden')
    try:
        info = path.stat()
    except FileNotFoundError:
        if optional:
            return None
        raise ValueError('checkpoint input missing') from None
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_MEMBER_BYTES:
        raise ValueError('checkpoint input must be a bounded regular file')
    return path.read_bytes()


def reject_secrets(payload):
    values = [value.encode() for name, value in os.environ.items()
              if value and re.search(r'TOKEN|SECRET|PASSWORD|CREDENTIAL|API_KEY|ACCESS_KEY|PRIVATE_KEY', name, re.I)]
    if any(secret in name.encode() or secret in value
           for name, value in payload.items() for secret in values):
        raise ValueError('credential value detected in checkpoint')


def complete_lines(data):
    data = data[:data.rfind(b'\n')+1]
    for line in data.splitlines():
        if line.strip():
            json.loads(line)
    return data


def payload_at(root):
    root = Path(root).absolute()
    payload = {}

    def add(directory, name, *, prefix='', pin=None, optional=False):
        safe_name(name)
        member = prefix+name
        safe_name(member)
        if member in payload:
            raise ValueError('duplicate checkpoint member')
        data = regular_bytes(Path(directory)/name, optional=optional)
        if data is None:
            return None
        if pin is not None and digest(data) != pin:
            raise ValueError('checkpoint input pin differs')
        payload[member] = data
        return data

    # Never combine an exit observed after journal reads with earlier journal bytes.
    exit_data = add(root, 'coverage-v1/worker-exit.json', optional=True)
    terminal = exit_data is not None
    if terminal:
        exit_record = json.loads(exit_data)
        if (type(exit_record.get('pid')) is not int or exit_record['pid'] <= 0 or
                type(exit_record.get('returncode')) is not int):
            raise ValueError('invalid actual worker exit')
    counts = {}
    for run in RUNS:
        name = f'coverage-v1/runs/{run}/coverage.jsonl'
        data = regular_bytes(root/name, optional=True)
        if data is not None:
            payload[name] = complete_lines(data)
        counts[run] = len({json.loads(line)['id'] for line in payload.get(name, b'').splitlines() if line.strip()})
        for name in ('study.json', 'admission.json'):
            add(root, f'coverage-v1/runs/{run}/{name}', optional=True)

    pins = json.loads(add(root, 'CODE.json'))
    if not isinstance(pins, dict) or not REQUIRED_CODE_PATHS <= set(pins) <= CODE_PATHS:
        raise ValueError('unexpected checkpoint code inventory')
    for name, pin in pins.items():
        add(root, name, pin=pin)
    for name in ('INPUTS.json', 'coverage-code.json', 'RESTORE_CODE.json', 'CANDIDATE.json', 'RESUME_PROTOCOL.md',
                 'restore-state.json', 'restore-exit.json', 'restore-job.json'):
        if name not in payload:
            add(root, name, optional=name != 'INPUTS.json')
    for name in METADATA:
        add(root, 'coverage-v1/'+name, optional=True)
    inputs = json.loads(payload['INPUTS.json'])
    raw, prepared, raw_parents, prepared_parents = {}, {}, {}, {}
    if set(inputs['datasets']) != {'train100', 'public1000'}:
        raise ValueError('unexpected checkpoint datasets')
    for cohort, dataset in inputs['datasets'].items():
        receipt_path = Path(dataset['receipt'])
        data = add(receipt_path.parent, receipt_path.name, prefix=f'receipts/{cohort}-',
                   pin=dataset['receipt_sha256'])
        # Stable archive names do not depend on the remote receipt basename.
        payload[f'receipts/{cohort}.json'] = payload.pop(f'receipts/{cohort}-'+receipt_path.name)
        receipt = json.loads(data)
        raw[cohort] = receipt['split_sha256']
        prepared[cohort] = receipt['baseline_prepared_sha256']
        raw_parents[cohort] = receipt.get('raw_archive')
        prepared_parents[cohort] = receipt.get('prepared_archive')

    for directory, prefix, candidate in ((Path(inputs['baseline_source']), 'baseline-source/', False),
                                          (root/'source', 'source/', True)):
        freeze_name = 'research/v45-goal/source-freeze.json'
        original = json.loads(add(directory, freeze_name, prefix=prefix))
        add(directory, 'research/v45-goal/candidate-config.json', prefix=prefix)
        inventory = json.loads(add(directory, 'source-freeze.json', prefix=prefix,
                                   pin=inputs.get('candidate_freeze_sha256'))) if candidate else original
        if not isinstance(inventory, dict):
            raise ValueError('invalid checkpoint source inventory')
        selected = {name: pin for name, pin in inventory.items() if name.startswith('src/')}
        if not selected:
            raise ValueError('empty checkpoint source inventory')
        for name, pin in selected.items():
            if (PurePosixPath(name).suffix not in {'.py', '.md', '.json', '.jsonl'} or
                    re.search(r'(^|[._/-])(tokens?|secrets?|passwords?|credentials?)([._/-]|$)', name, re.I)):
                raise ValueError('unexpected checkpoint source payload')
            add(directory, name, prefix=prefix, pin=pin)
        if candidate:
            add(directory, 'candidate.json', prefix=prefix)
        else:
            for name in ('docker/predict.py', 'docker/release.json', 'RELEASE.json'):
                add(directory, name, prefix=prefix, optional=True)

    manifest = {'questions_completed': counts, 'actual_worker_exit_recorded': terminal,
                'raw_sha256': raw, 'prepared_sha256': prepared,
                'parent_raw_archive': raw_parents, 'parent_prepared_checkpoint': prepared_parents,
                'files_sha256': {name: digest(data) for name, data in sorted(payload.items())}}
    payload['checkpoint.json'] = (json.dumps(manifest, indent=2)+'\n').encode()
    reject_secrets(payload)
    return payload, manifest


def archive_bytes(payload):
    reject_secrets(payload)
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
        for name, data in sorted(payload.items()):
            safe_name(name)
            if len(data) > MAX_MEMBER_BYTES:
                raise ValueError('checkpoint member too large')
            member = tarfile.TarInfo(name)
            member.size = len(data)
            member.mode = 0o600
            archive.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


def save(root, name, value):
    path = root/'coverage-v1'/name
    temporary = path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value, indent=2)+'\n')
    temporary.replace(path)


def main(root):
    from huggingface_hub import HfApi
    root = Path(root).absolute()
    api = HfApi(token=os.environ['HF_TOKEN'])
    uploaded = set()
    while True:
        try:
            if api.repo_info(REPO).private is not True:
                raise ValueError('checkpoint repository must be private')
            payload, manifest = payload_at(root)
            counts, terminal = manifest['questions_completed'], manifest['actual_worker_exit_recorded']
            phase = json.loads(payload.get('coverage-v1/state.json', b'{}')).get('phase', 'starting')
            key = (*[counts[run]//100 for run in RUNS], terminal, phase)
            if key not in uploaded:
                data = archive_bytes(payload)
                stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
                path = f"{PREFIX}/{stamp}-{'-'.join(str(counts[run]) for run in RUNS)}-{int(terminal)}-{uuid.uuid4().hex[:12]}.tar.gz"
                result = api.upload_file(repo_id=REPO, path_in_repo=path, path_or_fileobj=data,
                                         commit_message='Preserve resumed source-only coverage checkpoint')
                status = {'revision': result.oid, 'path_in_repo': path,
                          'archive_sha256': digest(data), **manifest}
                reject_secrets({'checkpoint-status.json': json.dumps(status).encode()})
                save(root, 'checkpoint-status.json', status)
                uploaded.add(key)
            if terminal:
                return
        except Exception as error:
            save(root, 'checkpoint-error.json', {'error_type': type(error).__name__})
        time.sleep(20)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    try:
        main(args.root)
    except Exception as error:
        save(args.root, 'checkpoint-error.json', {'error_type': type(error).__name__})
        raise SystemExit(1) from None
