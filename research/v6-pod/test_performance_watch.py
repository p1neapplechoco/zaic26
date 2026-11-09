"""Watcher tests use synthetic answers and real local scoring."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


def module():
    path = Path(__file__).with_name('performance_watch.py')
    assert path.exists(), 'automatic completed-submission watcher is missing'
    spec = importlib.util.spec_from_file_location('performance_watch', path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def put(path, value, lines=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in value)
                    if lines else json.dumps(value, ensure_ascii=False))
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path):
    out = tmp_path / 'out'
    refs = [{'id': 'a', 'type': 'string', 'answer': 'Example Á'},
            {'id': 'b', 'type': 'number', 'answer': 2}]
    reference = put(out / 'evaluation-reference/answers.jsonl', refs, True)
    questions = put(tmp_path / 'public/questions.jsonl',
                    [{'id': row['id'], 'business_id': 'shop'} for row in refs], True)
    receipt = put(out / 'evaluation-reference/receipt.json', {
        'reference_sha256': sha(reference), 'questions_sha256': sha(questions), 'questions': 2,
        'reference_provenance': 'owner_confirmed_max_submission'})
    baseline = put(out / 'reference-v5-submission.jsonl',
                   [dict(refs[0], answer='Example A'), refs[1]], True)
    source = put(tmp_path / 'public/data/shop/catalog.json', {'recorded': 'synthetic'})
    return dict(out=out, reference=reference, questions=questions, receipt=receipt,
                aliases=out / 'evaluation-reference/source-aliases.json', baseline=baseline,
                source=source, refs=refs)


def scan(mod, case):
    return mod.scan(case['out'], case['reference'], case['questions'], case['receipt'], case['aliases'])


def native(case, *, status='complete', rows=None):
    path = case['out'] / 'candidate-study/candidate/dev/public/public-id/submission.jsonl'
    put(path, case['refs'] if rows is None else rows, True)
    info = put(path.with_name('info.json'), {'status': status, 'complete_public': True,
               'preview': False, 'limit': None, 'run_id': 'native-public-id'})
    return path, info


def test_only_complete_native_submissions_enter_the_index(case):
    mod = module()
    path, info = native(case, status='running')
    first = scan(mod, case)
    assert len(first['results']) == 1
    assert first['results'][0]['strict']['PA_vs_reference'] == 0
    put(info, {'status': 'complete', 'complete_public': True, 'preview': False,
               'limit': None, 'run_id': 'native-public-id'})
    second = scan(mod, case)
    assert len(second['results']) == 2
    result = next(row for row in second['results'] if row['prediction'] == str(path))
    assert result['strict']['PA_vs_reference'] == 1
    assert result['native_run_id'] == 'native-public-id'
    assert result['promoted'] is False
    put(case['out'] / 'release.json', {'status': 'complete', 'sha256': sha(path)})
    assert next(row for row in scan(mod, case)['results'] if row['prediction'] == str(path))['promoted']


def test_stale_complete_metadata_cannot_publish_a_partial_file(case):
    mod = module()
    native(case, rows=case['refs'][:1])
    assert len(scan(mod, case)['results']) == 1


def test_cache_reuses_the_immutable_report(case, monkeypatch):
    mod = module()
    first = scan(mod, case)['results'][0]
    path = Path(first['report'])
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    monkeypatch.setattr(mod, 'score', lambda *args: pytest.fail('cache hit reran scoring'))
    second = scan(mod, case)['results'][0]
    assert second['report'] == str(path)
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_alias_arrival_creates_a_new_version_without_losing_strict_report(case):
    mod = module()
    first = scan(mod, case)['results'][0]
    put(case['aliases'], {'schema': 1, 'kind': 'source_verified_aliases',
        'prediction_independent': True, 'reference_sha256': sha(case['reference']),
        'questions_sha256': sha(case['questions']),
        'source_files': [['data/shop/catalog.json', sha(case['source'])]],
        'aliases': {'a': ['Example A']}})
    second = scan(mod, case)['results'][0]
    assert second['report'] != first['report']
    assert Path(first['report']).exists()
    assert second['strict']['PA_vs_reference'] == 0
    assert second['source_alias_aware']['PA_vs_reference'] == 1
    assert len(list((case['out'] / 'performance').glob('*.json'))) == 2
    case['source'].write_text('source changed')
    with pytest.raises(ValueError, match='source changed'):
        scan(mod, case)


def test_content_hash_catches_changes_with_same_size_and_mtime(case):
    mod = module()
    first = scan(mod, case)['results'][0]
    path = case['baseline']
    stat = path.stat()
    path.write_text(path.read_text().replace('"answer": 2', '"answer": 3'))
    assert path.stat().st_size == stat.st_size
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    second = scan(mod, case)['results'][0]
    assert second['report'] != first['report']
    assert second['strict']['PA_vs_reference'] == -1


def test_concurrent_mutation_rejects_the_result_before_publish(case, monkeypatch):
    mod = module()
    real = mod.score
    def change(*args):
        result = real(*args)
        case['baseline'].write_text(case['baseline'].read_text() + '\n')
        return result
    monkeypatch.setattr(mod, 'score', change)
    with pytest.raises(ValueError, match='changed during evaluation'):
        scan(mod, case)
    assert not (case['out'] / 'performance-index.json').exists()
    assert not list((case['out'] / 'performance').glob('*.json'))


def test_cli_records_missing_reference_failure(tmp_path):
    path = Path(__file__).with_name('performance_watch.py')
    assert path.exists(), 'automatic completed-submission watcher is missing'
    result = subprocess.run([sys.executable, str(path), '--out', str(tmp_path / 'out'),
                             '--questions', str(tmp_path / 'questions.jsonl'), '--once'],
                            capture_output=True, text=True)
    assert result.returncode == 1
    status = json.loads((tmp_path / 'out/performance-watch-status.json').read_text())
    assert status['status'] == 'failed'
    assert json.loads((tmp_path / 'out/performance-watch.exit.json').read_text())['exit_code'] == 1


def test_scoring_does_not_use_a_persistent_imported_evaluator(case, monkeypatch):
    mod = module()
    def stale(*args):
        raise AssertionError('persistent scoring function was used')
    monkeypatch.setattr(mod, 'evaluate', stale, raising=False)
    monkeypatch.setattr(mod.public_eval, 'evaluate', stale)
    assert scan(mod, case)['results'][0]['strict']['PA_vs_reference'] == 0


def test_private_backup_versions_only_follow_result_identity_changes(case, monkeypatch):
    mod = module()
    assert hasattr(mod, 'backup'), 'private performance backup is missing'
    commits = []
    class Checkpoint:
        def __init__(self, repo, prefix, files):
            self.files = files
            assert repo == 'owner/private' and prefix.endswith('/performance')
        def flush(self, final=False):
            assert final is True
            commits.append({name: path.read_bytes() for name, path in self.files.items()})
            self.last_revision = 'revision-' + str(len(commits))
    monkeypatch.setattr(mod, 'HubCheckpoint', Checkpoint)
    for name in ['source-manifest.json', 'source-alignment.json']:
        put(case['out'] / 'evaluation-reference' / name, {'source': 'synthetic'})
    first = scan(mod, case)
    signature = mod.backup(case['out'], first, 'owner/private', case['reference'], case['receipt'])
    receipt_path = case['out'] / 'performance-backup.json'
    receipt = json.loads(receipt_path.read_text())
    assert receipt['revision'] == 'revision-1'
    assert {'performance-index.json', 'evaluation-reference/answers.jsonl',
            'evaluation-reference/receipt.json', 'evaluation-reference/source-manifest.json',
            'evaluation-reference/source-alignment.json', 'code/public_eval.py',
            'code/performance_watch.py'} <= set(receipt['artifacts'])
    first_report = Path(first['results'][0]['report'])
    assert receipt['artifacts']['performance/' + first_report.name] == sha(first_report)
    mod.backup(case['out'], dict(first, updated_at=0), 'owner/private',
               case['reference'], case['receipt'], previous=signature)
    assert json.loads(receipt_path.read_text())['revision'] == 'revision-1'
    case['baseline'].write_text(case['baseline'].read_text().replace('"answer": 2', '"answer": 3'))
    second = scan(mod, case)
    mod.backup(case['out'], second, 'owner/private', case['reference'], case['receipt'], previous=signature)
    receipt = json.loads(receipt_path.read_text())
    assert receipt['revision'] == 'revision-2'
    assert sum(name.startswith('performance/') for name in receipt['artifacts']) == 2


def test_default_cli_never_starts_a_network_backup(case, monkeypatch):
    mod = module()
    def network(*args, **kwargs):
        raise AssertionError('default watcher attempted a network backup')
    monkeypatch.setattr(mod, 'HubCheckpoint', network, raising=False)
    monkeypatch.setattr(sys, 'argv', ['performance_watch.py', '--out', str(case['out']),
                                    '--questions', str(case['questions']), '--once'])
    assert mod.main() == 0
    assert json.loads((case['out'] / 'performance-watch-status.json').read_text())['status'] == 'complete'
    assert not (case['out'] / 'performance-backup.json').exists()


@pytest.mark.parametrize('error', [ValueError('checkpoint repository must be private'),
                                  RuntimeError('final checkpoint failed after 3 attempts')])
def test_private_backup_failures_are_visible_without_changing_inference(case, monkeypatch, error):
    mod = module()
    assert hasattr(mod, 'backup'), 'private performance backup is missing'
    class Checkpoint:
        def __init__(self, *args):
            pass
        def flush(self, final=False):
            raise error
    monkeypatch.setattr(mod, 'HubCheckpoint', Checkpoint)
    monkeypatch.setattr(sys, 'argv', ['performance_watch.py', '--out', str(case['out']),
                                    '--questions', str(case['questions']), '--once',
                                    '--output-repo', 'owner/private'])
    assert mod.main() == 1
    status = json.loads((case['out'] / 'performance-watch-status.json').read_text())
    assert status['status'] == 'failed' and str(error) in status['error']
    assert json.loads((case['out'] / 'performance-watch.exit.json').read_text())['exit_code'] == 1
    assert (case['out'] / 'performance-index.json').exists()
    assert not (case['out'] / 'performance-backup.json').exists()
