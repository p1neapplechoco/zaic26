"""Checkpoint archives must be safe, authentic, and complete before terminal status."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    path = ROOT / 'scripts/diagnostics' / (name + '.py')
    assert path.exists(), 'checkpoint supervisor is missing'
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def checkpoint(tmp_path, monkeypatch):
    watch, runner = load('watch_generalization_v38'), load('generalization_v38')
    questions = [{'id': f'b{b}_{n}', 'business_id': f'b{b}', 'question': f'Question {n}',
                  'as_of_date': '2026-01-01'} for b in range(10) for n in range(10)]
    pairs = [{'original_id': q['id'], 'business_id': q['business_id'], 'as_of_date': q['as_of_date'],
              'original_question': q['question'], 'paraphrase': 'Restated ' + q['question']}
             for q in questions[:24]]
    study = runner.make_study(questions, [f'b{b}' for b in range(10)], {},
                              {'files': {'runner': watch.RUNNER_SHA}}, paraphrases=pairs)
    study_bytes = (json.dumps(study) + '\n').encode()
    monkeypatch.setattr(watch, 'STUDY_ID', study['study_id'])
    monkeypatch.setattr(watch, 'STUDY_SHA', hashlib.sha256(study_bytes).hexdigest())
    rows = [{**c, 'study_id': study['study_id'], 'status': 'ok', 'prediction': None, 'calls': []}
            for c in study['cases']]
    files = {'study.json': study_bytes,
             'journal.jsonl': ''.join(json.dumps(r) + '\n' for r in rows).encode(),
             'runtime-after.json': json.dumps({'study_id': study['study_id'], 'complete': 748,
                                               'files_stable': True, 'model_stable': True}).encode()}
    receipt = {'snapshot_id': '1' * 32, 'study_id': study['study_id'],
               'completed_cases': 748, 'total_cases': 748}

    def archive(*, change=None, extra=None):
        payload = copy.deepcopy(files)
        if change:
            change(payload)
        manifest = {**receipt, 'files': {n: {'bytes': len(v), 'sha256': hashlib.sha256(v).hexdigest()}
                                        for n, v in payload.items()}}
        payload['manifest.json'] = json.dumps(manifest).encode()
        path = tmp_path / 'checkpoint.tar.xz'
        with tarfile.open(path, 'w:xz') as output:
            for name, value in payload.items():
                member = tarfile.TarInfo(name); member.size = len(value)
                output.addfile(member, io.BytesIO(value))
            if extra:
                output.addfile(extra, io.BytesIO(b'x') if extra.size else None)
        pins = {**receipt, 'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        return path, pins

    return watch, files, archive


@pytest.mark.parametrize('kind', ['traversal', 'symlink', 'duplicate'])
def test_unsafe_tar_members_are_rejected(checkpoint, tmp_path, kind):
    watch, _, archive = checkpoint
    member = tarfile.TarInfo('../escaped' if kind == 'traversal' else 'study.json')
    member.size = 1
    if kind == 'symlink':
        member.type = tarfile.SYMTYPE; member.linkname = '/tmp/escaped'; member.size = 0
    path, receipt = archive(extra=member)
    with pytest.raises(ValueError):
        watch.verify_archive(path, receipt, tmp_path / 'files')
    assert not (tmp_path.parent / 'escaped').exists()


def test_valid_archive_requires_stable_complete_runtime(checkpoint, tmp_path):
    watch, files, archive = checkpoint
    path, receipt = archive()
    assert watch.verify_archive(path, receipt, tmp_path / 'files') == 748
    assert watch.terminal(tmp_path / 'files', 748)
    assert not watch.terminal(tmp_path / 'files', 747)
    after = json.loads(files['runtime-after.json']); after['model_stable'] = False
    (tmp_path / 'files/runtime-after.json').write_text(json.dumps(after))
    assert not watch.terminal(tmp_path / 'files', 748)


@pytest.mark.parametrize('fault', ['archive_hash', 'count', 'duplicate_record', 'partial_record', 'study_hash'])
def test_hashes_and_actual_unique_complete_journal_are_checked(checkpoint, tmp_path, fault):
    watch, files, archive = checkpoint
    def change(payload):
        if fault == 'duplicate_record':
            payload['journal.jsonl'] += payload['journal.jsonl'].splitlines(keepends=True)[0]
        elif fault == 'partial_record':
            payload['journal.jsonl'] = payload['journal.jsonl'].rstrip(b'\n')
        elif fault == 'study_hash':
            payload['study.json'] += b' '
    path, receipt = archive(change=change)
    if fault == 'archive_hash':
        receipt['sha256'] = '0' * 64
    elif fault == 'count':
        receipt['completed_cases'] = 747
    with pytest.raises(ValueError):
        watch.verify_archive(path, receipt, tmp_path / 'files')


def test_three_failures_exit_without_leaking_exception_text(tmp_path, monkeypatch, capsys):
    watch = load('watch_generalization_v38')
    def fail(*_):
        raise RuntimeError('SECRET_TOKEN_AND_HTML')
    monkeypatch.setattr(watch, 'checkpoint', fail)
    monkeypatch.setattr(watch.time, 'sleep', lambda _: None)
    assert watch.main(['--checkpoint-script', '/unused', '--evidence-root', str(tmp_path), '--interval', '0']) == 1
    state = json.loads((tmp_path / 'WATCH_STATE.json').read_text())
    assert state['status'] == 'needs_attention' and state['consecutive_failures'] == 3
    assert 'SECRET' not in capsys.readouterr().out
