"""Exercise fail-closed V2 orchestration without a GPU or target data."""
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
from types import ModuleType, SimpleNamespace

import pytest


HERE = Path(__file__).resolve().parent


def load_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def worker(monkeypatch, tmp_path, apply):
    events = []
    support = ModuleType('gpu_worker')
    support.initialize = lambda root: events.append('initialize')
    support.sha = lambda path: 'actual'
    support.save = lambda root, name, value: (root / name).write_text(json.dumps(value))
    builder = ModuleType('build_candidate')
    builder.build_candidate = lambda *args, **kwargs: events.append('build_v1')
    contract = ModuleType('stock_arg_contract')
    contract.apply_stock_arg_contract = lambda path: apply(path, events)
    for module in (support, builder, contract):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    module = load_module('lot_native_v2_test', 'gpu_lot_worker_v2.py')
    monkeypatch.setattr(module, 'ROOT', tmp_path)
    (tmp_path / 'code-inputs.json').write_text('{}')
    return module, events


def test_invalid_argument_contract_stops_before_prepare_or_model(monkeypatch, tmp_path):
    def reject(path, events):
        events.append('reject_v1')
        assert path == tmp_path / 'candidate-source'
        raise ValueError('foreign V1 capsule')

    module, events = worker(monkeypatch, tmp_path, reject)
    monkeypatch.setattr(module.subprocess, 'run', lambda *a, **k: pytest.fail('preparation ran'))
    with pytest.raises(ValueError, match='foreign V1'):
        module.main()
    assert events == ['initialize', 'build_v1', 'reject_v1']
    assert not (tmp_path / 'stock-argument-contract.json').exists()
    assert not (tmp_path / 'model-launch.json').exists()


def test_contract_receipt_precedes_fresh_candidate_preparation(monkeypatch, tmp_path):
    receipt = {'source_freeze_sha256': 'fictional-verified-freeze'}
    module, events = worker(monkeypatch, tmp_path, lambda path, seen: receipt)

    class StopBeforeGpu(Exception):
        pass

    def prepare(argv, **kwargs):
        assert json.loads((tmp_path / 'stock-argument-contract.json').read_text()) == receipt
        assert argv[-3:] == ['--arm', 'candidate', '--prepare-only']
        assert json.loads((tmp_path / 'state.json').read_text())['phase'] == 'preparing_candidate'
        raise StopBeforeGpu()

    monkeypatch.setattr(module.subprocess, 'run', prepare)
    with pytest.raises(StopBeforeGpu):
        module.main()
    assert events == ['initialize', 'build_v1']


def test_code_pin_failure_stops_before_runtime_initialization(monkeypatch, tmp_path):
    module, events = worker(monkeypatch, tmp_path, lambda *args: pytest.fail('contract applied'))
    (tmp_path / 'code-inputs.json').write_text('{"foreign.py":"expected"}')
    with pytest.raises(AssertionError, match='foreign.py'):
        module.main()
    assert events == []


def test_terminal_checkpoint_preserves_v2_namespace_and_completed_counts(monkeypatch, tmp_path):
    uploaded = []

    class Api:
        def __init__(self, token):
            assert token == 'fictional-credential'

        def repo_info(self, repo):
            return SimpleNamespace(private=True)

        def upload_file(self, **kwargs):
            uploaded.append(kwargs)
            return SimpleNamespace(oid='fictional-revision')

    hub = ModuleType('huggingface_hub')
    hub.HfApi = Api
    monkeypatch.setitem(sys.modules, 'huggingface_hub', hub)
    monkeypatch.setenv('HF_TOKEN', 'fictional-credential')
    (tmp_path / 'worker-exit.json').write_text('{"returncode":0}')
    (tmp_path / 'state.json').write_text('{"phase":"COMPLETE"}')
    for arm in ['baseline', 'candidate']:
        out = tmp_path / 'runs' / arm
        out.mkdir(parents=True)
        (out / 'records.jsonl').write_text('{"id":"fictional-one"}\n{"id":"fictional-one"}\n')
        (out / 'study.json').write_text('{"status":"COMPLETE"}')
    module = load_module('lot_checkpoint_v2_test', 'checkpoint_v2.py')
    monkeypatch.setattr(module, '__file__', str(tmp_path / 'checkpoint.py'))
    module.main()
    assert len(uploaded) == 1
    item = uploaded[0]
    assert item['path_in_repo'].endswith('/train100-v2/checkpoints/001-001-COMPLETE-1.tar.gz')
    with tarfile.open(fileobj=io.BytesIO(item['path_or_fileobj']), mode='r:gz') as archive:
        manifest = json.load(archive.extractfile('checkpoint.json'))
    assert manifest['questions_completed'] == {'baseline': 1, 'candidate': 1}
    assert manifest['actual_worker_exit_recorded'] is True
    assert json.loads((tmp_path / 'checkpoint-status.json').read_text())['revision'] == 'fictional-revision'
