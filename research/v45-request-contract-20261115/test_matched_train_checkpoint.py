"""Private partial TRAIN backups, using fictional files and no network/model."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

HERE = Path(__file__).resolve().parent


def implementation():
    path = HERE / 'matched_train_checkpoint.py'
    assert path.is_file(), 'TRAIN checkpoint implementation missing'
    spec = importlib.util.spec_from_file_location('fictional_train_checkpoint', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = value if isinstance(value, bytes) else (json.dumps(value) + '\n').encode()
    path.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


@pytest.fixture
def fixture(tmp_path):
    module = implementation(); study = tmp_path / 'study'; root = study / 'train100-v1'
    code = {name: put(study / name, b'# fictional control\n') for name in module.CODE_PATHS}
    code['resume_checkpoint.py'] = put(study / 'resume_checkpoint.py', (HERE / 'resume_checkpoint.py').read_bytes())
    source_code = put(study / 'CODE.json', {'source.py': 'a' * 64})
    source_inputs = put(study / 'INPUTS.json', {'datasets': {'train100': 'hashes only'}})
    audit_path = study / 'verified.json'; comparison_path = study / 'comparison.json'
    audit_sha = put(audit_path, {'status': 'VERIFIED_TERMINAL_SOURCE_ARCHIVE',
        'code_receipt_sha256': source_code, 'files_sha256': {'INPUTS.json': source_inputs}})
    comparison_sha = put(comparison_path, {'status': 'PASS_SOURCE_ONLY_PAIRED_COVERAGE'})
    code['train100-v1/INFER_INPUTS.json'] = put(root / 'INFER_INPUTS.json', {
        'source_audit': {'path': str(audit_path), 'sha256': audit_sha},
        'comparison': {'path': str(comparison_path), 'sha256': comparison_sha},
        'model_assets_root': str(tmp_path / 'huge-assets')})
    put(root / 'CODE.json', code)
    for arm in ('baseline', 'candidate'):
        put(root / 'runs' / arm / 'records.jsonl', b'{"id":"one"}\n{"id":"one"}\n{"id":"unfinished"')
        put(root / 'runs' / arm / 'calls.jsonl', b'{"question_id":"one"}\n{"question_id":"one"}\n{"question_id":')
        put(root / 'runs' / arm / 'submission.jsonl', b'{"id":"one"}\n')
        for name in ('study.json', 'admission.json'):
            put(root / 'runs' / arm / name, {'large_manifest': 'terminal only'})
    put(root / 'state.json', {'phase': 'paired_inference'})
    put(root / 'model-launch.json', {'assets_ready_sha256': 'b' * 64})
    for name in ('env/token.json', 'models/model.safetensors', 'notebook.ipynb', 'raw/business.xlsx', 'db/cache.duckdb'):
        put(root / name, b'FORBIDDEN PAYLOAD')
    return module, root


def test_partial_payload_keeps_complete_journals_controls_and_gates_only(fixture):
    module, root = fixture; payload, manifest = module.payload_at(root)
    assert manifest['actual_worker_exit_recorded'] is False
    assert manifest['questions_completed'] == {'baseline': 1, 'candidate': 1}
    assert manifest['record_rows'] == {'baseline': 2, 'candidate': 2}
    assert manifest['calls_completed'] == {'baseline': 2, 'candidate': 2}
    assert payload['runs/baseline/records.jsonl'] == b'{"id":"one"}\n{"id":"one"}\n'
    assert payload['runs/candidate/calls.jsonl'] == b'{"question_id":"one"}\n{"question_id":"one"}\n'
    assert 'receipts/source_audit.json' in payload and 'receipts/comparison.json' in payload
    assert 'receipts/source_CODE.json' in payload and 'receipts/source_INPUTS.json' in payload
    assert 'runs/baseline/study.json' not in payload and 'runs/candidate/admission.json' not in payload
    assert not any(b'FORBIDDEN PAYLOAD' in blob for blob in payload.values())
    assert set(manifest['files_sha256']) == set(payload) - {'checkpoint.json'}
    assert all(hashlib.sha256(payload[name]).hexdigest() == pin for name, pin in manifest['files_sha256'].items())


def test_terminal_exit_is_read_first_and_includes_full_manifests(fixture, monkeypatch):
    module, root = fixture; put(root / 'worker-exit.json', {'pid': 17, 'returncode': 0})
    reads = []; original = Path.read_bytes
    def read(path):
        reads.append(path)
        return original(path)
    monkeypatch.setattr(Path, 'read_bytes', read)
    payload, manifest = module.payload_at(root)
    assert reads.index(root / 'worker-exit.json') < reads.index(root / 'runs/baseline/records.jsonl')
    assert manifest['actual_worker_exit_recorded'] is True
    assert json.loads(payload['worker-exit.json']) == {'pid': 17, 'returncode': 0}
    assert 'runs/baseline/study.json' in payload and 'runs/candidate/admission.json' in payload


@pytest.mark.parametrize('kind', ['unknown_code', 'missing_code', 'code_bytes', 'gate_bytes', 'source_inputs', 'symlink'])
def test_changed_or_unsafe_inputs_are_rejected(fixture, kind):
    module, root = fixture; code = json.loads((root / 'CODE.json').read_bytes())
    if kind in {'unknown_code', 'missing_code'}:
        if kind == 'unknown_code': code['../env/token'] = '0' * 64
        else: del code['runtime/matched_arm.py']
        put(root / 'CODE.json', code)
    elif kind == 'code_bytes': put(root.parent / 'runtime/matched_arm.py', b'changed')
    elif kind == 'gate_bytes': put(root.parent / 'verified.json', {})
    elif kind == 'source_inputs': put(root.parent / 'INPUTS.json', {})
    else:
        path = root / 'runs/baseline/records.jsonl'; path.unlink(); path.symlink_to(root / 'models/model.safetensors')
    with pytest.raises(ValueError): module.payload_at(root)


def test_environment_secret_is_rejected_without_echoing_value(fixture, monkeypatch):
    module, root = fixture; secret = 'hf_fictional_train_backup_secret'
    monkeypatch.setenv('HF_TOKEN', secret); put(root / 'state.json', {'phase': secret})
    with pytest.raises(ValueError) as error: module.payload_at(root)
    assert secret not in str(error.value)


def test_final_private_upload_uses_new_epoch_and_stops_on_actual_exit(fixture, monkeypatch):
    module, root = fixture; put(root / 'worker-exit.json', {'pid': 17, 'returncode': 1})
    uploads = []
    class FakeApi:
        def __init__(self, token): pass
        def repo_info(self, repo): return SimpleNamespace(private=True)
        def upload_file(self, **kwargs): uploads.append(kwargs); return SimpleNamespace(oid='f' * 40)
    monkeypatch.setenv('HF_TOKEN', 'hf_fictional_backup_token')
    monkeypatch.setitem(sys.modules, 'huggingface_hub', SimpleNamespace(HfApi=FakeApi))
    module.main(root)
    assert len(uploads) == 1 and uploads[0]['path_in_repo'].startswith(module.PREFIX + '/')
    status = json.loads((root / 'checkpoint-status.json').read_bytes())
    assert status['actual_worker_exit_recorded'] is True
    assert status['questions_completed'] == {'baseline': 1, 'candidate': 1}
