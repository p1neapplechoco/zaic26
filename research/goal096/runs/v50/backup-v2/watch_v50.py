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

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
_transport_path = ROOT / 'scripts/diagnostics/watch_generalization_v38.py'
if hashlib.sha256(_transport_path.read_bytes()).hexdigest() != '8c9158d639a5c6d38a0d49c2cdb71de30e3fb6a7b22de43b3a76147403baf596':
    raise ValueError('vetted transport changed')
from scripts.diagnostics import watch_generalization_v38 as transport

require, sha, write = transport.require, transport.sha, transport.write
ALLOWED = {'manifest.json', 'records.run.json', 'attempt-records.jsonl', 'records.jsonl',
           'frozen-artifacts.before.json', 'frozen-artifacts.after.json', 'metrics.json',
           'evaluation.json', 'evaluation-oracle-freeze.json', 'submission.jsonl',
           'preflight.json', 'launch.json', 'runtime-before.json', 'runtime-after.json',
           'verified-runtime-before.json', 'verified-runtime-after.json',
           'runtime-before-recheck.json', 'per-question-evaluation.jsonl'}
INFRA = {'prepare_failed', 'solve_failed', 'llm_error'}
MAX_FILE, MAX_TOTAL, MAX_ARCHIVE = 128*1024**2, 256*1024**2, 64*1024**2
FREEZE = '064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0'
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
MODEL, REVISION = 'gemma-43c9d014b231-43c9d014b231', '43c9d014b231474fa7212dbb48a762566c2b255d'
TRANSPORT_SHA = '8c9158d639a5c6d38a0d49c2cdb71de30e3fb6a7b22de43b3a76147403baf596'
DOWNLOADER_SHA = '5dfbb2a3aadec896a9a2b203cf7d0be9828c6647b7331b1da2833b2fdb09498f'
ALLOWED |= {'source-freeze.json', 'candidate-config.json', 'base-service-receipt.json'}
SCORED = {'metrics.json','evaluation.json','evaluation-oracle-freeze.json','submission.jsonl','frozen-artifacts.after.json','per-question-evaluation.jsonl'}


def complete_prefix(data):
    extent = data.rfind(b'\n') + 1
    return data[:extent], len(data)-extent


def validate_v50_payload(payload, identity, snapshot):
    require(identity.get('source_freeze_sha256') == FREEZE
            and identity.get('control_config_sha256') == CONFIG
            and identity.get('questions_sha256') == QUESTIONS
            and identity.get('base_alias') == MODEL and identity.get('data_version') == '8:37'
            and identity.get('source_root') == '/marimo/zaic26-v50'
            and identity.get('expected_questions') == 1000)
    required = {'launch.json','preflight.json','frozen-artifacts.before.json','source-freeze.json','candidate-config.json'}
    require(required <= payload.keys())
    require(hashlib.sha256(payload['source-freeze.json']).hexdigest() == FREEZE
            and hashlib.sha256(payload['candidate-config.json']).hexdigest() == CONFIG
            and hashlib.sha256(payload['preflight.json']).hexdigest() == identity['preflight_sha256'])
    require(hashlib.sha256(payload['launch.json']).hexdigest() == identity['launch_sha256'])
    launch, pf = json.loads(payload['launch.json']), json.loads(payload['preflight.json'])
    require(all(launch.get(k) == identity.get(k) for k in ('pid','pgid','start_ticks','argv','source_freeze_sha256','preflight_sha256')))
    run = json.loads(payload['records.run.json']); model = run.get('model') or {}; served = model.get('served') or {}
    require(run.get('run_id') == digest({k:v for k,v in run.items() if k != 'run_id'}))
    require(run.get('questions') == identity.get('question_hashes'))
    require(model.get('requested') == served.get('id') == MODEL and served.get('root') == 'google/gemma-4-12B-it'
            and served.get('parent') is None and model.get('revision') == model.get('tokenizer_revision') == REVISION)
    freeze = json.loads(payload['source-freeze.json']); config = json.loads(payload['candidate-config.json'])
    before = json.loads(payload['frozen-artifacts.before.json']); fp = run.get('full_public', {})
    require(pf.get('checked') is True and pf.get('n') == 1000 and pf.get('semantic_version') == 37
            and pf.get('workers') == identity.get('workers') == 32
            and pf.get('config') == run.get('config') == config
            and before == pf.get('frozen_artifacts') == fp.get('frozen_artifacts')
            and before.get('prepared_root') == '/marimo/zaic26-v50/local/v50-goal/public'
            and before.get('source') == {k:v for k,v in freeze.items() if k.startswith('src/')}
            and fp.get('reference_used_only_after_all_terminal') is True and fp.get('infra_retry_passes') == 2)
    fixed = before.get('fixed', {})
    require(fixed.get('/marimo/zaic26-v50/research/v50-goal/source-freeze.json') == FREEZE
            and fixed.get('/marimo/zaic26-v50/research/v50-goal/candidate-config.json') == CONFIG
            and fixed.get('/marimo/zaic26-v48/data/public_test/questions.jsonl') == QUESTIONS)
    require(all(freeze.get('src/'+name) == checksum for name,checksum in run.get('implementation', [])))
    journal = list(rows(payload['attempt-records.jsonl'])); canonical = list(rows(payload['records.jsonl']))
    require(all(r.get('data_version') == '8:37' for r in journal))
    ordering = {q:i for i,q in enumerate(run['questions'])}
    require([r['question_hash'] for r in canonical] == sorted([r['question_hash'] for r in canonical],key=ordering.__getitem__))
    require(snapshot.get('reference_opened') is False and snapshot.get('score_computed') is False)
    require(type(snapshot.get('terminal_complete')) is bool)
    process = snapshot.get('process', {})
    require(process.get('pid') == identity['pid'] and process.get('pgid') == identity['pgid']
            and process.get('start_ticks',process.get('expected_start_ticks')) == identity['start_ticks']
            and process.get('process_exited') == snapshot.get('process_exited'))
    scored = SCORED.intersection(payload)
    if not snapshot['terminal_complete']:
        require(not scored)
        return
    require(snapshot.get('process_exited') is True and snapshot.get('phase') == 'exited'
            and SCORED - {'per-question-evaluation.jsonl'} <= payload.keys()
            and len(canonical) == 1000 and all(not retryable(r) for r in canonical))
    after = json.loads(payload['frozen-artifacts.after.json']); require(after.pop('unchanged',None) is True and after == before)
    metrics = json.loads(payload['metrics.json']); evaluation = json.loads(payload['evaluation.json'])
    require(metrics.get('run_id') == identity['run_id'] and metrics.get('manifest_sha256') == identity['manifest_sha256']
            and metrics.get('n') == metrics.get('expected_questions') == 1000
            and metrics.get('all_terminal_noninfra') is True and metrics.get('frozen_artifacts_unchanged') is True
            and metrics.get('inference_reference_blind') is True and metrics.get('infrastructure_record_ids') == []
            and metrics.get('submission_sha256') == hashlib.sha256(payload['submission.jsonl']).hexdigest()
            and metrics.get('records_sha256') == hashlib.sha256(payload['records.jsonl']).hexdigest()
            and metrics.get('evaluation') == evaluation)
    require(list(rows(payload['submission.jsonl'])) == [({'id':r['id'],**r['prediction']} if r.get('prediction') else {'id':r['id'],'type':'abstain'}) for r in canonical])
    oracle = json.loads(payload['evaluation-oracle-freeze.json'])
    require(oracle.get('unchanged') is True and oracle.get('before') == oracle.get('after'))


def parse_frame(output, identity):
    frames = [line.removeprefix('GENERALIZATION_CHECKPOINT=') for line in output.splitlines() if line.startswith('GENERALIZATION_CHECKPOINT=')]
    require(len(frames) == 1)
    receipt = json.loads(frames[0])
    require(re.fullmatch(r'[0-9a-f]{32}', receipt['snapshot_id']) and re.fullmatch(r'[0-9a-f]{64}', receipt['sha256'])
            and receipt['study_id'] == identity['run_id'] and receipt['total_cases'] == identity['expected_questions']
            and type(receipt['completed_cases']) is int and 0 <= receipt['completed_cases'] <= identity['expected_questions']
            and type(receipt['bytes']) is int and 0 < receipt['bytes'] <= MAX_ARCHIVE)
    return receipt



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
    require(type(receipt['bytes']) is int and 0 < receipt['bytes'] <= MAX_ARCHIVE)
    require(path.stat().st_size == receipt['bytes'] and sha(path) == receipt['sha256'])
    require(receipt['study_id'] == identity['run_id'] and receipt['total_cases'] == identity['expected_questions'])
    payload, total = {}, 0
    with tarfile.open(path, 'r:xz') as archive:
        for member in archive:
            require(member.name in ALLOWED and member.name not in payload and member.isreg())
            total += member.size
            require(0 <= member.size <= MAX_FILE and total <= MAX_TOTAL)
            payload[member.name] = archive.extractfile(member).read(member.size + 1)
            require(len(payload[member.name]) == member.size)
    require({'manifest.json', 'records.run.json', 'attempt-records.jsonl', 'records.jsonl'} <= payload.keys())
    manifest = json.loads(payload['manifest.json'])
    require(all(manifest[k] == receipt[k] for k in ('snapshot_id', 'study_id', 'completed_cases', 'total_cases')))
    require(manifest.get('phase') in {'running', 'exited'} and type(manifest.get('process_exited')) is bool)
    require(all(manifest.get(k) == receipt.get(k) for k in ('phase','process_exited','terminal_complete')))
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
    validate_v50_payload(payload, identity, manifest)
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


def checkpoint(script, root, identity, session=None):
    command = ['bash', transport.EXECUTOR, '--url', os.environ['MARIMO_URL']]
    if session: command += ['--session', session]
    output = transport.bounded(command + [str(script)], 120)
    receipt = parse_frame(output, identity)
    require(sha(transport.DOWNLOADER) == DOWNLOADER_SHA)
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
        return {'status': status, 'completed_cases': count, 'latest_checkpoint': str(directory), 'snapshot_id': receipt['snapshot_id'], 'process_exited': receipt['process_exited'], 'terminal_complete': receipt['terminal_complete']}
    except Exception as error:
        write(directory / 'failure.json', {'status': 'verification_failed', 'error_type': type(error).__name__})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('identity', 'checkpoint-script', 'evidence-root'):
        parser.add_argument('--' + flag, required=True, type=Path)
    parser.add_argument('--interval', '--interval-seconds', type=float, default=90)
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--session')
    parser.add_argument('--identity-sha256', required=True)
    parser.add_argument('--checkpoint-sha256', required=True)
    args = parser.parse_args(argv)
    require(sha(Path(transport.__file__)) == TRANSPORT_SHA)
    require(sha(args.identity) == args.identity_sha256 and sha(args.checkpoint_script) == args.checkpoint_sha256)
    identity = check_identity(json.loads(args.identity.read_text()))
    require(0 <= args.interval < float('inf'))
    require(not any(p.is_symlink() for p in (args.evidence_root, *args.evidence_root.parents)))
    args.evidence_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = dict(status='starting', study_id=identity['run_id'], completed_cases=None,
                 total_cases=identity['expected_questions'], consecutive_failures=0)
    while True:
        try:
            state.update(checkpoint(args.checkpoint_script, args.evidence_root, identity, args.session))
            if state.get('process_exited') and not state.get('terminal_complete'):
                state['status'] = 'stopped_incomplete'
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
        if state['status'] in {'needs_attention', 'stopped_incomplete'}: return 1
        if args.once or state['status'] == 'terminal_backup_verified': return 0
        time.sleep(args.interval)


if __name__ == '__main__':
    raise SystemExit(main())
