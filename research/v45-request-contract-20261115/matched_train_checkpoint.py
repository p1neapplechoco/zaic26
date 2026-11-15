"""Private partial TRAIN recovery; only actual exit presence marks a terminal snapshot."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import time
import uuid

HERE = Path(__file__).resolve().parent
ORIGINAL_SHA = '6b9e63280ddde59127ca06f5779c78384e516a295a9ac1bd5870c42691df8cc1'
REPO = 'pineapplechoco/zaic26-molab-outputs'
PREFIX = 'experiments/v45-request-contract/2026-11-15/matched-train100-v1/checkpoints'
ARMS = ('baseline', 'candidate')
CODE_PATHS = {'train100-v1/worker.py', 'train100-v1/launcher.py', 'train100-v1/infer_worker.py',
    'train100-v1/INFER_INPUTS.json', 'runtime/native_arm.py', 'runtime/support/protocol.py',
    'runtime/support/run_study.py', 'runtime/matched_arm.py', 'runtime/matched_hints.py',
    'context/MATCHED_HINTS.json', 'context/VERIFIED_PARENT_AUDIT.json', 'matched_compare.py',
    'trace_compare.py', 'matched_train_checkpoint.py', 'resume_checkpoint.py'}
METADATA = ('worker-launch.json', 'state.json', 'arm-exits.json', 'worker-finish.json',
    'job.json', 'read-only-inputs.json', 'preflight.json', 'offline-network.json',
    'gpu-info.json', 'model-launch.json')


def original():
    path = HERE / 'resume_checkpoint.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != ORIGINAL_SHA:
        raise ValueError('original checkpoint helper pin differs')
    spec = importlib.util.spec_from_file_location('_matched_train_original_checkpoint', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def payload_at(root):
    legacy = original(); root = Path(root).absolute(); payload = {}

    def add(path, name, *, pin=None, optional=False, journal=False):
        legacy.safe_name(name)
        if name in payload: raise ValueError('duplicate checkpoint member')
        blob = legacy.regular_bytes(path, optional=optional)
        if blob is None: return None
        if pin is not None and legacy.digest(blob) != pin: raise ValueError('checkpoint input pin differs')
        payload[name] = legacy.complete_lines(blob) if journal else blob
        return payload[name]

    exit_blob = add(root / 'worker-exit.json', 'worker-exit.json', optional=True)
    terminal = exit_blob is not None
    if terminal:
        closed = json.loads(exit_blob)
        if type(closed.get('pid')) is not int or closed['pid'] <= 0 or type(closed.get('returncode')) is not int:
            raise ValueError('invalid actual worker exit')
    counts, rows, calls = {}, {}, {}
    for arm in ARMS:
        for name in ('records.jsonl', 'calls.jsonl', 'submission.jsonl'):
            add(root / 'runs' / arm / name, f'runs/{arm}/{name}', optional=True, journal=True)
        records = [json.loads(line) for line in payload.get(f'runs/{arm}/records.jsonl', b'').splitlines() if line.strip()]
        if any(not isinstance(row.get('id'), str) or not row['id'] for row in records):
            raise ValueError('invalid record identifier')
        counts[arm], rows[arm] = len({row['id'] for row in records}), len(records)
        calls[arm] = len([line for line in payload.get(f'runs/{arm}/calls.jsonl', b'').splitlines() if line.strip()])
        if terminal:
            for name in ('study.json', 'admission.json'):
                add(root / 'runs' / arm / name, f'runs/{arm}/{name}', optional=True)
    code = json.loads(add(root / 'CODE.json', 'CODE.json'))
    if (not isinstance(code, dict) or set(code) != CODE_PATHS or code.get('resume_checkpoint.py') != ORIGINAL_SHA
            or any(not isinstance(pin, str) or re.fullmatch('[0-9a-f]{64}', pin) is None for pin in code.values())):
        raise ValueError('unexpected inference checkpoint code inventory')
    for name, pin in code.items(): add(root.parent / name, name, pin=pin)
    gate = json.loads(payload['train100-v1/INFER_INPUTS.json']); gates = {}
    for name in ('source_audit', 'comparison'):
        entry = gate[name]
        if not isinstance(entry.get('sha256'), str) or re.fullmatch('[0-9a-f]{64}', entry['sha256']) is None:
            raise ValueError('invalid source gate pin')
        gates[name] = json.loads(add(Path(entry['path']), f'receipts/{name}.json', pin=entry['sha256']))
    audit = gates['source_audit']
    add(root.parent / 'CODE.json', 'receipts/source_CODE.json', pin=audit['code_receipt_sha256'])
    add(root.parent / 'INPUTS.json', 'receipts/source_INPUTS.json', pin=audit['files_sha256']['INPUTS.json'])
    for name in METADATA: add(root / name, name, optional=True)
    manifest = {'questions_completed': counts, 'record_rows': rows, 'calls_completed': calls,
        'actual_worker_exit_recorded': terminal,
        'phase': json.loads(payload.get('state.json', b'{}')).get('phase', 'starting'),
        'files_sha256': {name: legacy.digest(blob) for name, blob in sorted(payload.items())}}
    payload['checkpoint.json'] = (json.dumps(manifest, indent=2) + '\n').encode()
    legacy.reject_secrets(payload)
    return payload, manifest


def save(root, name, value):
    path = Path(root) / name; temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n'); temporary.replace(path)


def main(root):
    from huggingface_hub import HfApi
    root = Path(root).absolute(); api = HfApi(token=os.environ['HF_TOKEN']); uploaded = set(); legacy = original()
    while True:
        try:
            if api.repo_info(REPO).private is not True: raise ValueError('checkpoint repository must be private')
            payload, manifest = payload_at(root)
            counts, terminal = manifest['questions_completed'], manifest['actual_worker_exit_recorded']
            key = (*[counts[arm] // 20 for arm in ARMS], terminal, manifest['phase'])
            if key not in uploaded:
                blob = legacy.archive_bytes(payload)
                stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
                path = f"{PREFIX}/{stamp}-{'-'.join(str(counts[arm]) for arm in ARMS)}-{int(terminal)}-{uuid.uuid4().hex[:12]}.tar.gz"
                result = api.upload_file(repo_id=REPO, path_in_repo=path, path_or_fileobj=blob,
                                        commit_message='Preserve matched TRAIN recovery checkpoint')
                status = {'revision': result.oid, 'path_in_repo': path, 'archive_sha256': legacy.digest(blob), **manifest}
                legacy.reject_secrets({'checkpoint-status.json': json.dumps(status).encode()})
                save(root, 'checkpoint-status.json', status); uploaded.add(key)
            if terminal: return
        except Exception as error:
            save(root, 'checkpoint-error.json', {'error_type': type(error).__name__})
        time.sleep(20)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    main(parser.parse_args().root)
