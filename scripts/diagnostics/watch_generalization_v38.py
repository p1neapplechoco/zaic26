#!/usr/bin/env python3
"""Back up the pinned 748-case pilot; authentication stays in inherited environment."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / 'scripts/diagnostics/generalization_v38.py'
RUNNER_SHA = '7fadc02cf758470e27da8ea136e77d0e392ad239bd781a8ba5d15e3144454756'
STUDY_ID = 'edc42e236c5d2b665e59928f3c2ed446d17ddc1e3bd858e3c97cec519bde8a04'
STUDY_SHA = '0a8e315ccba90790d0dca70a910edbe848324d691520ca9817022de292daefe2'
POLICY = ROOT / 'research/v14-resume-20261110/fetch_public_virtual_file.py'
POLICY_SHA = '5cb416c8d7e3cc84e6dd9361bef68e2d3ca2a5029985fae17fca6d8d9c906939'
DOWNLOADER = ROOT / 'research/v38-goal/evaluations/20261111T0355/download_virtual_file.py'
EXECUTOR = '/home/pineapple/.agents/skills/marimo-pair/scripts/execute-code.sh'
ALLOWED = {'manifest.json', 'study.json', 'journal.jsonl', 'progress.json', 'runtime-before.json',
           'runtime-after.json', 'score.json', 'run-launch.json', 'verified-runtime-before.json',
           'verified-runtime-after.json', 'runtime-before-recheck.json'}


def require(value):
    if not value:
        raise ValueError('checkpoint validation failed')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(path, expected_sha):
    require(sha(path) == expected_sha)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())


def verify_archive(path, receipt, destination):
    require(path.stat().st_size == receipt['bytes'] and sha(path) == receipt['sha256'])
    require(receipt['study_id'] == STUDY_ID and receipt['total_cases'] == 748)
    payload, total = {}, 0
    with tarfile.open(path, 'r:xz') as archive:
        for member in archive:
            require(member.name in ALLOWED and member.name not in payload and member.isreg())
            total += member.size
            require(0 <= member.size <= 256 * 1024**2 and total <= 600 * 1024**2)
            payload[member.name] = archive.extractfile(member).read(member.size + 1)
            require(len(payload[member.name]) == member.size)
    require({'manifest.json', 'study.json', 'journal.jsonl'} <= payload.keys())
    manifest = json.loads(payload['manifest.json'])
    require(all(manifest[k] == receipt[k] for k in ('snapshot_id', 'study_id', 'completed_cases', 'total_cases')))
    require(set(manifest['files']) == payload.keys() - {'manifest.json'})
    for name, pin in manifest['files'].items():
        require(pin['bytes'] == len(payload[name]) and pin['sha256'] == hashlib.sha256(payload[name]).hexdigest())
    require(hashlib.sha256(payload['study.json']).hexdigest() == STUDY_SHA)
    require(not payload['journal.jsonl'] or payload['journal.jsonl'].endswith(b'\n'))
    require(not any(p.is_symlink() for p in (destination, *destination.parents)))
    destination.mkdir(mode=0o700)
    for name, data in payload.items():
        with (destination / name).open('xb') as stream:
            stream.write(data)
    runner = load(RUNNER, RUNNER_SHA)
    study = runner.read_study(destination / 'study.json')
    require(study['study_id'] == STUDY_ID and study['identity']['files']['runner'] == RUNNER_SHA)
    require(len(study['cases']) == len({c['case_id'] for c in study['cases']}) == 748)
    require(len(study['questions']) == 100 and len(study['businesses']) == 10
            and Counter(q['business_id'] for q in study['questions']) == Counter({b: 10 for b in study['businesses']}))
    count = len(runner.read_records(destination / 'journal.jsonl', study))
    require(type(receipt['completed_cases']) is int and count == receipt['completed_cases'])
    return count


def terminal(directory, count):
    path = directory / 'runtime-after.json'
    if count != 748 or not path.is_file():
        return False
    after = json.loads(path.read_text())
    return (after.get('study_id') == STUDY_ID and after.get('complete') == 748
            and after.get('files_stable') is True and after.get('model_stable') is True)


def bounded(command, timeout):
    # Discard stderr and never persist raw stdout, commands, environment, or exception text.
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, start_new_session=True) as process:
        try:
            output, _ = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise TimeoutError('checkpoint subprocess deadline') from None
        require(process.returncode == 0)
        return output


def checkpoint(script, root):
    output = bounded(['bash', EXECUTOR, '--url', os.environ['MARIMO_URL'], str(script)], 120)
    frames = [line.removeprefix('GENERALIZATION_CHECKPOINT=') for line in output.splitlines()
              if line.startswith('GENERALIZATION_CHECKPOINT=')]
    require(len(frames) == 1)
    receipt = json.loads(frames[0])
    require(re.fullmatch(r'[0-9a-f]{32}', receipt['snapshot_id']) is not None)
    require(re.fullmatch(r'[0-9a-f]{64}', receipt['sha256']) is not None)
    require(receipt['study_id'] == STUDY_ID and receipt['total_cases'] == 748
            and type(receipt['completed_cases']) is int and 0 <= receipt['completed_cases'] <= 748)
    policy = load(POLICY, POLICY_SHA)
    pins = {k: receipt[k] for k in ('bytes', 'sha256')}
    pins['relative_url'] = policy.download_url(receipt['component'], receipt['bytes'])
    directory = root / 'checkpoints' / receipt['snapshot_id']
    require(not any(p.is_symlink() for p in (directory, *directory.parents)))
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.mkdir(mode=0o700)
    write(directory / 'receipt.json', {k: receipt[k] for k in
          ('snapshot_id', 'study_id', 'completed_cases', 'total_cases', 'bytes', 'sha256', 'archive')})
    write(directory / 'pins.json', pins)
    try:
        archive = directory / 'checkpoint.tar.xz'
        bounded([sys.executable, str(DOWNLOADER), '--pins', str(directory / 'pins.json'),
                 '--destination', str(archive)], 300)
        count = verify_archive(archive, receipt, directory / 'files')
        status = 'terminal_backup_verified' if terminal(directory / 'files', count) else 'checkpoint_verified'
        write(directory / 'verification.json', {'status': status, 'completed_cases': count, 'study_id': STUDY_ID})
        return {'status': status, 'completed_cases': count, 'total_cases': 748,
                'latest_checkpoint': str(directory), 'snapshot_id': receipt['snapshot_id']}
    except Exception as error:
        write(directory / 'failure.json', {'status': 'verification_failed', 'error_type': type(error).__name__})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkpoint-script', required=True, type=Path)
    parser.add_argument('--evidence-root', required=True, type=Path)
    parser.add_argument('--interval', type=float, default=60)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args(argv)
    require(args.interval >= 0 and args.interval < float('inf'))
    require(not any(p.is_symlink() for p in (args.evidence_root, *args.evidence_root.parents)))
    args.evidence_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = {'status': 'starting', 'study_id': STUDY_ID, 'completed_cases': None, 'total_cases': 748,
             'consecutive_failures': 0}
    while True:
        try:
            state.update(checkpoint(args.checkpoint_script, args.evidence_root))
            state['consecutive_failures'] = 0
            state.pop('error_type', None)
        except Exception as error:
            state['consecutive_failures'] += 1
            state['error_type'] = type(error).__name__
            state['status'] = 'needs_attention' if state['consecutive_failures'] >= 3 or args.once else 'retrying'
        state['updated_unix'] = time.time()
        temporary = args.evidence_root / ('.WATCH_STATE-' + uuid.uuid4().hex)
        write(temporary, state)
        temporary.replace(args.evidence_root / 'WATCH_STATE.json')
        print(json.dumps({k: state[k] for k in ('status', 'completed_cases', 'total_cases', 'consecutive_failures')}), flush=True)
        if state['status'] == 'needs_attention':
            return 1
        if args.once or state['status'] == 'terminal_backup_verified':
            return 0
        time.sleep(args.interval)


if __name__ == '__main__':
    raise SystemExit(main())
