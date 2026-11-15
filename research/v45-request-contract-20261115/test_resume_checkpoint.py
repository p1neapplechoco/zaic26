"""Fictional checkpoint fixtures only; no Hugging Face or model access."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

import pytest

HERE = Path(__file__).resolve().parent


def module():
    path = HERE/'resume_checkpoint.py'
    assert path.is_file(), 'resume checkpoint helper is not implemented'
    spec = importlib.util.spec_from_file_location('resume_checkpoint', path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value if isinstance(value, bytes) else (json.dumps(value)+'\n').encode()
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def tree(tmp_path):
    root, baseline = tmp_path/'resume', tmp_path/'baseline'
    code = {}
    for name in ('runtime/native_arm.py', 'runtime/support/protocol.py',
                 'runtime/support/run_study.py', 'coverage-v1/worker.py', 'coverage-v1/launcher.py'):
        code[name] = put(root/name, b'# fictional pinned runtime\n')
    put(root/'CODE.json', code)
    put(root/'coverage-code.json', code)
    put(root/'restore-state.json', {'phase': 'COMPLETE'})
    put(root/'restore-exit.json', {'returncode': 0})
    for source, candidate in ((baseline, False), (root/'source', True)):
        pins = {'src/plan/example.py': put(source/'src/plan/example.py', b'# source\n'),
                'src/plan/examples.jsonl': put(source/'src/plan/examples.jsonl', b'{"question":"fictional"}\n')}
        put(source/'research/v45-goal/source-freeze.json', pins)
        put(source/'research/v45-goal/candidate-config.json', {'samples': 1})
        if candidate:
            put(source/'source-freeze.json', pins)
            put(source/'candidate.json', {'files_sha256': pins})
        else:
            put(source/'docker/predict.py', b'# original owner\n')
            put(source/'docker/release.json', {'revision': 'fictional'})
            put(source/'RELEASE.json', {'source': 'fictional'})
    datasets = {}
    for cohort in ('train100', 'public1000'):
        receipt = tmp_path/cohort/'restore.json'
        receipt_sha = put(receipt, {
            'split_sha256': {'data/business.xlsx': 'a'*64, 'questions.jsonl': 'b'*64},
            'baseline_prepared_sha256': {'db/business.duckdb': 'c'*64},
            'raw_archive': {'revision': 'raw-parent', 'path': 'raw.tar.gz', 'sha256': 'd'*64},
            'prepared_archive': {'revision': 'prepared-parent', 'path': 'prepared.tar.gz', 'sha256': 'e'*64}})
        datasets[cohort] = {'receipt': str(receipt), 'receipt_sha256': receipt_sha,
                            'split': str(tmp_path/cohort/'split'),
                            'prepared': str(tmp_path/cohort/'prepared')}
        put(tmp_path/cohort/'split/data/business.xlsx', b'RAW BUSINESS MUST STAY OUT')
        put(tmp_path/cohort/'prepared/db/business.duckdb', b'PREPARED DB MUST STAY OUT')
        for arm in ('baseline', 'candidate'):
            run = root/'coverage-v1/runs'/f'{cohort}-{arm}'
            put(run/'coverage.jsonl', b'{"id":"one"}\n{"id":"one"}\n{"id":"unfinished"')
            put(run/'study.json', {'status': 'RUNNING'})
            put(run/'admission.json', {'source': arm})
    put(root/'INPUTS.json', {'baseline_source': str(baseline), 'datasets': datasets})
    put(root/'coverage-v1/state.json', {'phase': 'source_coverage', 'model_calls': 0})
    for name in ('worker-launch.json', 'job.json', 'read-only-inputs.json'):
        put(root/'coverage-v1'/name, {'fictional': True})
    for name in ('env/token.json', 'models/model.safetensors', 'coverage-v1/worker.log',
                 'notebook.ipynb', 'secrets.json', 'source/src/unlisted.duckdb'):
        put(root/name, b'EXCLUDED')
    (root/'models/link').symlink_to(tmp_path, target_is_directory=True)
    return root


def test_payload_preserves_pins_receipts_and_complete_journals_without_large_inputs(tree):
    checkpoint = module()
    payload, manifest = checkpoint.payload_at(tree)
    assert manifest['questions_completed'] == {
        'train100-baseline': 1, 'train100-candidate': 1,
        'public1000-baseline': 1, 'public1000-candidate': 1}
    assert manifest['actual_worker_exit_recorded'] is False
    assert payload['coverage-v1/runs/train100-baseline/coverage.jsonl'] == b'{"id":"one"}\n{"id":"one"}\n'
    assert payload['baseline-source/docker/predict.py'] == b'# original owner\n'
    assert payload['source/src/plan/example.py'] == b'# source\n'
    assert set(manifest['raw_sha256']['train100']) == {'data/business.xlsx', 'questions.jsonl'}
    assert manifest['prepared_sha256']['public1000'] == {'db/business.duckdb': 'c'*64}
    assert manifest['parent_raw_archive']['train100']['revision'] == 'raw-parent'
    assert manifest['parent_prepared_checkpoint']['public1000']['revision'] == 'prepared-parent'
    assert 'receipts/train100.json' in payload
    assert 'CODE.json' in payload and 'runtime/native_arm.py' in payload
    assert payload['coverage-code.json'] == payload['CODE.json']
    assert json.loads(payload['restore-state.json']) == {'phase': 'COMPLETE'}
    assert json.loads(payload['restore-exit.json']) == {'returncode': 0}
    assert not any('EXCLUDED' in value.decode() for value in payload.values())
    assert not any('RAW BUSINESS' in value.decode() or 'PREPARED DB' in value.decode() for value in payload.values())
    assert set(manifest['files_sha256']) == set(payload)-{'checkpoint.json'}
    assert all(hashlib.sha256(payload[name]).hexdigest() == pin
               for name, pin in manifest['files_sha256'].items())
    with tarfile.open(fileobj=io.BytesIO(checkpoint.archive_bytes(payload))) as archive:
        members = archive.getmembers()
        assert len(members) == len({m.name for m in members}) == len(payload)
        assert all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members)
        assert {m.name: archive.extractfile(m).read() for m in members} == payload


def test_terminal_exit_is_read_before_any_journal_bytes(tree, monkeypatch):
    checkpoint = module()
    put(tree/'coverage-v1/worker-exit.json', {'pid': 17, 'returncode': 0})
    reads = []
    original = Path.read_bytes
    def read(path):
        reads.append(path.relative_to(tree).as_posix() if path.is_relative_to(tree) else str(path))
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', read)
    payload, manifest = checkpoint.payload_at(tree)
    assert reads[0] == 'coverage-v1/worker-exit.json'
    assert manifest['actual_worker_exit_recorded'] is True
    assert json.loads(payload['coverage-v1/worker-exit.json']) == {'pid': 17, 'returncode': 0}


def test_exit_appearing_during_journal_read_does_not_label_earlier_snapshot_terminal(tree, monkeypatch):
    checkpoint = module()
    original = Path.read_bytes
    def read(path):
        data = original(path)
        if path.name == 'coverage.jsonl':
            put(tree/'coverage-v1/worker-exit.json', {'pid': 18, 'returncode': 0})
        return data
    monkeypatch.setattr(Path, 'read_bytes', read)
    payload, manifest = checkpoint.payload_at(tree)
    assert manifest['actual_worker_exit_recorded'] is False
    assert 'coverage-v1/worker-exit.json' not in payload


@pytest.mark.parametrize('record', [{'pid': 0, 'returncode': 0}, {'pid': 1, 'returncode': True}])
def test_invalid_actual_exit_cannot_become_terminal(tree, record):
    put(tree/'coverage-v1/worker-exit.json', record)
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_pinned_source_or_runtime_drift_aborts_payload(tree):
    put(tree/'runtime/native_arm.py', b'# changed\n')
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_source_symlink_is_rejected_without_following_it(tree, tmp_path):
    selected = tree/'source/src/plan/example.py'
    selected.unlink()
    selected.symlink_to(tmp_path/'large-model')
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_secret_environment_values_are_rejected_without_echoing_the_value(tree, monkeypatch):
    checkpoint = module()
    secret = 'hf_fictional_secret_value_for_checkpoint_test'
    monkeypatch.setenv('HF_TOKEN', secret)
    put(tree/'coverage-v1/state.json', {'phase': secret})
    with pytest.raises(ValueError) as error:
        checkpoint.payload_at(tree)
    assert secret not in str(error.value)


def test_unsafe_archive_names_are_rejected():
    with pytest.raises(ValueError):
        module().archive_bytes({'../escaped': b'bad'})


def test_missing_required_runtime_pin_aborts_payload(tree):
    pins = json.loads((tree/'CODE.json').read_bytes())
    del pins['runtime/native_arm.py']
    put(tree/'CODE.json', pins)
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_receipt_pin_drift_aborts_payload(tree):
    inputs = json.loads((tree/'INPUTS.json').read_bytes())
    put(Path(inputs['datasets']['train100']['receipt']), {'split_sha256': {}})
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_fake_upload_uses_private_repo_and_stops_only_after_actual_exit(tree, monkeypatch):
    import sys
    from types import SimpleNamespace
    checkpoint = module()
    uploads = {}
    class FakeApi:
        def __init__(self, token):
            pass
        def repo_info(self, repo):
            return SimpleNamespace(private=True)
        def upload_file(self, *, repo_id, path_in_repo, path_or_fileobj, commit_message):
            assert repo_id == 'pineapplechoco/zaic26-molab-outputs'
            assert path_in_repo.startswith('experiments/v45-request-contract/2026-11-15/resume-coverage-v1/checkpoints/')
            assert path_in_repo not in uploads
            uploads[path_in_repo] = path_or_fileobj
            return SimpleNamespace(oid='f'*40)
    monkeypatch.setenv('HF_TOKEN', 'hf_fictional_upload_token')
    monkeypatch.setitem(sys.modules, 'huggingface_hub', SimpleNamespace(HfApi=FakeApi))
    sleeps = []
    def tick(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 1:
            put(tree/'coverage-v1/runs/train100-baseline/coverage.jsonl', b'{"id":"one"}\n{"id":"two"}\n')
        elif len(sleeps) == 2:
            put(tree/'coverage-v1/state.json', {'phase': 'checking'})
        elif len(sleeps) == 3:
            put(tree/'coverage-v1/state.json', {'phase': 'COMPLETE'})
            put(tree/'coverage-v1/worker-exit.json', {'pid': 21, 'returncode': 0})
        else:
            pytest.fail('checkpoint loop ignored actual exit')
    monkeypatch.setattr(checkpoint.time, 'sleep', tick)
    checkpoint.main(tree)
    assert sleeps == [20, 20, 20]
    assert len(uploads) == 3  # Starting, phase change, then actual terminal receipt.
    status = json.loads((tree/'coverage-v1/checkpoint-status.json').read_bytes())
    assert status['actual_worker_exit_recorded'] is True
    assert status['questions_completed']['train100-baseline'] == 2
    assert status['revision'] == 'f'*40
    assert status['archive_sha256'] == hashlib.sha256(uploads[status['path_in_repo']]).hexdigest()
    with tarfile.open(fileobj=io.BytesIO(uploads[status['path_in_repo']])) as archive:
        terminal = json.load(archive.extractfile('checkpoint.json'))
        assert terminal['actual_worker_exit_recorded'] is True
    checkpoint.main(tree)
    assert len(uploads) == 4  # Restarted helper cannot overwrite an earlier checkpoint.


def test_public_repo_is_rejected_and_errors_never_echo_tokens(tree, monkeypatch):
    import sys
    from types import SimpleNamespace
    checkpoint = module()
    class PublicApi:
        def __init__(self, token):
            pass
        def repo_info(self, repo):
            return SimpleNamespace(private=False)
        def upload_file(self, **kwargs):
            pytest.fail('attempted an upload to a public repository')
    monkeypatch.setenv('HF_TOKEN', 'hf_fictional_private_gate_token')
    monkeypatch.setitem(sys.modules, 'huggingface_hub', SimpleNamespace(HfApi=PublicApi))
    def stop(seconds):
        raise RuntimeError('end fictional polling')
    monkeypatch.setattr(checkpoint.time, 'sleep', stop)
    with pytest.raises(RuntimeError, match='end fictional polling'):
        checkpoint.main(tree)
    assert json.loads((tree/'coverage-v1/checkpoint-error.json').read_bytes()) == {'error_type': 'ValueError'}
    assert not (tree/'coverage-v1/checkpoint-status.json').exists()


def test_source_manifest_cannot_smuggle_credential_files(tree):
    path = tree/'source/source-freeze.json'
    pins = json.loads(path.read_bytes())
    pins['src/credentials.json'] = put(tree/'source/src/credentials.json', {'password': 'fictional-not-an-env-value'})
    put(path, pins)
    with pytest.raises(ValueError):
        module().payload_at(tree)


def test_bound_candidate_freeze_drift_aborts_payload(tree):
    inputs = json.loads((tree/'INPUTS.json').read_bytes())
    inputs['candidate_freeze_sha256'] = '0'*64
    put(tree/'INPUTS.json', inputs)
    with pytest.raises(ValueError):
        module().payload_at(tree)
