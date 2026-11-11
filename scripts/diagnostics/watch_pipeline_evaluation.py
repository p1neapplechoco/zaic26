#!/usr/bin/env python3
"""Back up one pinned pipeline run; credentials remain in the environment."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.diagnostics import watch_generalization_v38 as transport

require, sha, write = transport.require, transport.sha, transport.write
ALLOWED = {'manifest.json', 'records.run.json', 'attempt-records.jsonl', 'records.jsonl',
           'frozen-artifacts.before.json', 'frozen-artifacts.after.json', 'metrics.json',
           'evaluation.json', 'evaluation-oracle-freeze.json', 'submission.jsonl',
           'preflight.json', 'launch.json', 'runtime-before.json', 'runtime-after.json',
           'verified-runtime-before.json', 'verified-runtime-after.json',
           'runtime-before-recheck.json', 'per-question-evaluation.jsonl'}
INFRA = {'prepare_failed', 'solve_failed', 'llm_error'}


def retryable(record):
    # Match the pinned full_public runner's infrastructure retry boundary.
    return bool(record.get('retryable') or record.get('status') in INFRA
                or any(sample.get('status') == 'llm_error' for sample in record.get('samples', [])))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), default=str).encode()).hexdigest()


def check_identity(identity):
    require(all(re.fullmatch(r'[0-9a-f]{64}', identity.get(k, '')) for k in ('run_id', 'manifest_sha256')))
    require(type(identity.get('expected_questions')) is int and identity['expected_questions'] > 0)
    return identity


def rows(data):
    require(not data or data.endswith(b'\n'))
    for line in data.splitlines():
        require(bool(line.strip()))
        row = json.loads(line)
        require(isinstance(row, dict))
        yield row


def verify_archive(path, receipt, destination, identity):
    check_identity(identity)
    require(type(receipt['bytes']) is int and 0 < receipt['bytes'] <= 272 * 1024**2)
    require(path.stat().st_size == receipt['bytes'] and sha(path) == receipt['sha256'])
    require(receipt['study_id'] == identity['run_id'] and receipt['total_cases'] == identity['expected_questions'])
    payload, total = {}, 0
    with tarfile.open(path, 'r:xz') as archive:
        for member in archive:
            require(member.name in ALLOWED and member.name not in payload and member.isreg())
            total += member.size
            require(0 <= member.size <= 256 * 1024**2 and total <= 600 * 1024**2)
            payload[member.name] = archive.extractfile(member).read(member.size + 1)
            require(len(payload[member.name]) == member.size)
    require({'manifest.json', 'records.run.json', 'attempt-records.jsonl', 'records.jsonl'} <= payload.keys())
    manifest = json.loads(payload['manifest.json'])
    require(all(manifest[k] == receipt[k] for k in ('snapshot_id', 'study_id', 'completed_cases', 'total_cases')))
    require(manifest.get('phase') in {'running', 'exited'} and type(manifest.get('process_exited')) is bool)
    require(set(manifest['files']) == payload.keys() - {'manifest.json'})
    for name, pin in manifest['files'].items():
        require(pin['bytes'] == len(payload[name]) and pin['sha256'] == hashlib.sha256(payload[name]).hexdigest())
        if name.endswith('.jsonl'):
            require(not payload[name] or payload[name].endswith(b'\n'))
    require(hashlib.sha256(payload['records.run.json']).hexdigest() == identity['manifest_sha256'])
    run = json.loads(payload['records.run.json'])
    questions = run['questions']
    require(run['run_id'] == identity['run_id'] and isinstance(questions, list)
            and len(questions) == len(set(questions)) == identity['expected_questions']
            and all(isinstance(q, str) and re.fullmatch(r'[0-9a-f]{64}', q) for q in questions))
    questions = set(questions)
    latest, attempts = {}, Counter()
    for row in rows(payload['attempt-records.jsonl']):
        qid = row.get('id')
        question_hash = digest({k: row.get(k) for k in ('id', 'business_id', 'question', 'as_of_date')})
        require(isinstance(qid, str) and bool(qid) and row.get('run_id') == identity['run_id']
                and row.get('question_hash') == question_hash and question_hash in questions
                and not {'gold', 'correct', 'score', 'reference', 'expected_answer'} & row.keys())
        attempts[qid] += 1
        require(attempts[qid] <= 3 and (qid not in latest or retryable(latest[qid])))
        latest[qid] = row
    canonical = list(rows(payload['records.jsonl']))
    require(len(canonical) == len({r.get('id') for r in canonical}) == len(latest))
    require(all(latest.get(row.get('id')) == row for row in canonical))
    require(type(receipt['completed_cases']) is int and len(latest) == receipt['completed_cases'])
    if 'submission.jsonl' in payload:
        submitted = list(rows(payload['submission.jsonl']))
        require(len(submitted) == len({row.get('id') for row in submitted}) == len(latest)
                and {row.get('id') for row in submitted} == set(latest))
    require(not any(p.is_symlink() for p in (destination, *destination.parents)))
    destination.mkdir(mode=0o700)
    for name, data in payload.items():
        with (destination / name).open('xb') as stream:
            stream.write(data)
    return len(latest)


def terminal(directory, count, identity):
    required = {'manifest.json', 'metrics.json', 'evaluation.json', 'submission.jsonl',
                'frozen-artifacts.before.json', 'frozen-artifacts.after.json'}
    if count != identity['expected_questions'] or not all((directory / name).is_file() for name in required):
        return False
    manifest = json.loads((directory / 'manifest.json').read_text())
    metrics = json.loads((directory / 'metrics.json').read_text())
    before = json.loads((directory / 'frozen-artifacts.before.json').read_text())
    after = json.loads((directory / 'frozen-artifacts.after.json').read_text())
    unchanged = isinstance(before, dict) and isinstance(after, dict) and 'unchanged' not in before \
        and after.pop('unchanged', None) is True and digest(before) == digest(after)
    return (manifest.get('phase') == 'exited' and manifest.get('process_exited') is True
            and all(isinstance(row.get('status'), str) and not retryable(row)
                    for row in rows((directory / 'records.jsonl').read_bytes()))
            and metrics.get('run_id') == identity['run_id']
            and metrics.get('manifest_sha256') == identity['manifest_sha256']
            and metrics.get('n') == metrics.get('expected_questions') == count
            and metrics.get('all_terminal_noninfra') is True and metrics.get('frozen_artifacts_unchanged') is True
            and metrics.get('infrastructure_record_ids') == [] and 'evaluation' in metrics
            and unchanged)


def checkpoint(script, root, identity):
    output = transport.bounded(['bash', transport.EXECUTOR, '--url', os.environ['MARIMO_URL'], str(script)], 120)
    frames = [line.removeprefix('GENERALIZATION_CHECKPOINT=') for line in output.splitlines()
              if line.startswith('GENERALIZATION_CHECKPOINT=')]
    require(len(frames) == 1)
    receipt = json.loads(frames[0])
    require(re.fullmatch(r'[0-9a-f]{32}', receipt['snapshot_id']) and re.fullmatch(r'[0-9a-f]{64}', receipt['sha256']))
    require(receipt['study_id'] == identity['run_id'] and receipt['total_cases'] == identity['expected_questions']
            and type(receipt['completed_cases']) is int and 0 <= receipt['completed_cases'] <= identity['expected_questions'])
    policy = transport.load(transport.POLICY, transport.POLICY_SHA)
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
        transport.bounded([sys.executable, str(transport.DOWNLOADER), '--pins', str(directory / 'pins.json'),
                           '--destination', str(archive)], 300)
        count = verify_archive(archive, receipt, directory / 'files', identity)
        status = 'terminal_backup_verified' if terminal(directory / 'files', count, identity) else 'checkpoint_verified'
        write(directory / 'verification.json', {'status': status, 'completed_cases': count, 'study_id': identity['run_id']})
        return {'status': status, 'completed_cases': count, 'latest_checkpoint': str(directory), 'snapshot_id': receipt['snapshot_id']}
    except Exception as error:
        write(directory / 'failure.json', {'status': 'verification_failed', 'error_type': type(error).__name__})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('identity', 'checkpoint-script', 'evidence-root'):
        parser.add_argument('--' + flag, required=True, type=Path)
    parser.add_argument('--interval', '--interval-seconds', type=float, default=90)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args(argv)
    identity = check_identity(json.loads(args.identity.read_text()))
    require(0 <= args.interval < float('inf'))
    require(not any(p.is_symlink() for p in (args.evidence_root, *args.evidence_root.parents)))
    args.evidence_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = dict(status='starting', study_id=identity['run_id'], completed_cases=None,
                 total_cases=identity['expected_questions'], consecutive_failures=0)
    while True:
        try:
            state.update(checkpoint(args.checkpoint_script, args.evidence_root, identity))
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
        if state['status'] == 'needs_attention': return 1
        if args.once or state['status'] == 'terminal_backup_verified': return 0
        time.sleep(args.interval)


if __name__ == '__main__':
    raise SystemExit(main())
