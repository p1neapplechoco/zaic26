"""Synthetic pipeline snapshots: content pins, retries and terminal gates."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest


def module():
    path = Path(__file__).resolve().parents[1] / 'scripts/diagnostics/watch_pipeline_evaluation.py'
    spec = importlib.util.spec_from_file_location('pipeline_watch_test', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def snapshot(tmp_path):
    watch = module()
    digest = lambda value: hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                                     separators=(',', ':')).encode()).hexdigest()
    rows = [dict(id='q' + str(n), business_id='fictional', question='Question ' + str(n),
                 as_of_date='2038-04-09', status='agree') for n in range(3)]
    manifest = {'questions': [digest({k: row[k] for k in ('id', 'business_id', 'question', 'as_of_date')})
                              for row in rows]}
    run_id = digest(manifest)
    manifest['run_id'] = run_id
    run_bytes = json.dumps(manifest).encode()
    identity = {'run_id': run_id, 'manifest_sha256': hashlib.sha256(run_bytes).hexdigest(), 'expected_questions': 3}
    for row, question_hash in zip(rows, manifest['questions']):
        row.update(run_id=run_id, question_hash=question_hash)
    jsonl = lambda values: ''.join(json.dumps(row) + '\n' for row in values).encode()
    files = {'records.run.json': run_bytes, 'records.jsonl': jsonl(rows),
             'attempt-records.jsonl': jsonl(rows), 'evaluation.json': b'{}',
             'submission.jsonl': jsonl([{'id': row['id'], 'type': 'abstain', 'answer': None} for row in rows]),
             'frozen-artifacts.before.json': b'{}', 'frozen-artifacts.after.json': b'{"unchanged":true}',
             'metrics.json': json.dumps(dict(run_id=run_id, manifest_sha256=identity['manifest_sha256'],
                 n=3, expected_questions=3, all_terminal_noninfra=True, frozen_artifacts_unchanged=True,
                 infrastructure_record_ids=[], evaluation={})).encode()}

    def archive(*, change=None, extra=None, phase='exited', exited=True):
        payload = copy.deepcopy(files)
        if change:
            change(payload)
        receipt = dict(snapshot_id='1' * 32, study_id=run_id, completed_cases=3, total_cases=3)
        meta = {**receipt, 'phase': phase, 'process_exited': exited,
                'files': {n: {'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest()} for n, b in payload.items()}}
        payload['manifest.json'] = json.dumps(meta).encode()
        path = tmp_path / 'snapshot.tar.xz'
        with tarfile.open(path, 'w:xz') as tar:
            for name, content in payload.items():
                member = tarfile.TarInfo(name); member.size = len(content)
                tar.addfile(member, io.BytesIO(content))
            if extra:
                tar.addfile(extra, io.BytesIO(b'x') if extra.size else None)
        receipt.update(bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        return path, receipt

    return watch, identity, rows, files, archive, jsonl


def test_valid_terminal_and_running_snapshot(snapshot, tmp_path):
    watch, identity, _, _, archive, _ = snapshot
    path, receipt = archive()
    assert watch.verify_archive(path, receipt, tmp_path / 'terminal', identity) == 3
    assert watch.terminal(tmp_path / 'terminal', 3, identity)
    path, receipt = archive(phase='running', exited=False)
    assert watch.verify_archive(path, receipt, tmp_path / 'active', identity) == 3
    assert not watch.terminal(tmp_path / 'active', 3, identity)


@pytest.mark.parametrize('fault', ['archive_hash', 'question_hash', 'run_id', 'partial', 'optional_partial', 'duplicate', 'canonical', 'manifest_pin'])
def test_invalid_identity_or_journal_is_rejected(snapshot, tmp_path, fault):
    watch, identity, rows, _, archive, jsonl = snapshot
    def change(payload):
        changed = copy.deepcopy(rows)
        if fault == 'question_hash': changed[0]['question_hash'] = '0' * 64
        if fault == 'run_id': changed[0]['run_id'] = '0' * 64
        if fault in {'question_hash', 'run_id'}: payload['attempt-records.jsonl'] = jsonl(changed)
        if fault == 'partial': payload['attempt-records.jsonl'] = payload['attempt-records.jsonl'].rstrip(b'\n')
        if fault == 'optional_partial': payload['per-question-evaluation.jsonl'] = b'{"id":"q0"}'
        if fault == 'duplicate': payload['attempt-records.jsonl'] += jsonl(rows[:1])
        if fault == 'canonical': payload['records.jsonl'] = jsonl(rows[:-1])
        if fault == 'manifest_pin': payload['records.run.json'] += b' '
    path, receipt = archive(change=change)
    if fault == 'archive_hash': receipt['sha256'] = '0' * 64
    with pytest.raises(ValueError):
        watch.verify_archive(path, receipt, tmp_path / 'files', identity)


def test_only_bounded_infrastructure_retries_can_repeat_an_id(snapshot, tmp_path):
    watch, identity, rows, _, archive, jsonl = snapshot
    failed = {**rows[0], 'status': 'solve_failed'}
    path, receipt = archive(change=lambda payload: payload.update({'attempt-records.jsonl': jsonl([failed, failed] + rows)}))
    assert watch.verify_archive(path, receipt, tmp_path / 'files', identity) == 3
    path, receipt = archive(change=lambda payload: payload.update({'attempt-records.jsonl': jsonl([failed] * 3 + rows)}))
    with pytest.raises(ValueError): watch.verify_archive(path, receipt, tmp_path / 'too_many', identity)


@pytest.mark.parametrize('failure', [
    {'retryable': True}, {'status': 'llm_error'}, {'samples': [{'status': 'llm_error'}]},
])
def test_runner_retryable_shapes_allow_bounded_recovery_and_prevent_terminal(snapshot, tmp_path, failure):
    watch, identity, rows, _, archive, jsonl = snapshot
    failed = {**rows[0], **failure}
    path, receipt = archive(change=lambda payload: payload.update({'attempt-records.jsonl': jsonl([failed] + rows)}))
    assert watch.verify_archive(path, receipt, tmp_path / 'recovered', identity) == 3
    latest = [failed] + rows[1:]
    path, receipt = archive(change=lambda payload: payload.update({
        'attempt-records.jsonl': jsonl(latest), 'records.jsonl': jsonl(latest)}))
    count = watch.verify_archive(path, receipt, tmp_path / 'failed', identity)
    assert not watch.terminal(tmp_path / 'failed', count, identity)


def test_infrastructure_record_cannot_be_certified_by_success_metrics(snapshot, tmp_path):
    watch, identity, rows, _, archive, jsonl = snapshot
    failed = [{**row, 'status': 'solve_failed'} for row in rows]
    path, receipt = archive(change=lambda payload: payload.update({
        'attempt-records.jsonl': jsonl(failed), 'records.jsonl': jsonl(failed)}))
    assert watch.verify_archive(path, receipt, tmp_path / 'files', identity) == 3
    assert not watch.terminal(tmp_path / 'files', 3, identity)


@pytest.mark.parametrize('after,want', [
    ({'prepared': {'file': 'pinned'}, 'unchanged': True}, True),
    ({'prepared': {'file': 'changed'}, 'unchanged': True}, False),
    ({'prepared': {'file': 'pinned'}, 'unchanged': False}, False),
    ({'prepared': {'file': 'pinned'}}, False),
])
def test_terminal_compares_full_frozen_content_and_requires_after_only_unchanged(snapshot, tmp_path, after, want):
    watch, identity, _, _, archive, _ = snapshot
    def change(payload):
        payload['frozen-artifacts.before.json'] = b'{"prepared":{"file":"pinned"}}'
        payload['frozen-artifacts.after.json'] = json.dumps(after).encode()
    path, receipt = archive(change=change)
    count = watch.verify_archive(path, receipt, tmp_path / 'files', identity)
    assert watch.terminal(tmp_path / 'files', count, identity) is want


@pytest.mark.parametrize('name,kind', [('../escaped', None), ('records.run.json', None), ('metrics.json', tarfile.SYMTYPE)])
def test_unsafe_archive_members_never_extract(snapshot, tmp_path, name, kind):
    watch, identity, _, _, archive, _ = snapshot
    member = tarfile.TarInfo(name); member.size = 1
    if kind: member.type = kind; member.size = 0; member.linkname = '/tmp/escaped'
    path, receipt = archive(extra=member)
    with pytest.raises(ValueError): watch.verify_archive(path, receipt, tmp_path / 'files', identity)
    assert not (tmp_path / 'files').exists()


def test_three_failures_redact_exception_text(snapshot, tmp_path, monkeypatch, capsys):
    watch, identity, *_ = snapshot
    identity_path = tmp_path / 'identity.json'; identity_path.write_text(json.dumps(identity))
    def fail(*_): raise RuntimeError('SECRET_TOKEN')
    monkeypatch.setattr(watch, 'checkpoint', fail)
    monkeypatch.setattr(watch.time, 'sleep', lambda _: None)
    root = tmp_path / 'evidence'
    assert watch.main(['--identity', str(identity_path), '--checkpoint-script', '/unused',
                       '--evidence-root', str(root), '--interval', '0']) == 1
    state = json.loads((root / 'WATCH_STATE.json').read_text())
    assert state['consecutive_failures'] == 3 and state['status'] == 'needs_attention'
    assert 'SECRET' not in capsys.readouterr().out
