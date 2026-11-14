"""Version-specific gates; shared V1 audit behavior stays covered separately."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent


def load(name):
    path = HERE / (name + '.py')
    assert path.exists(), 'the separate V2 analyzer is not implemented'
    spec = importlib.util.spec_from_file_location('test_lot_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_v2_actual_derivation_passes_and_foreign_argument_parent_fails(tmp_path):
    analyzer, builder, patch = (load(n) for n in ('analysis_v2', 'build_candidate', 'stock_arg_contract'))
    source = tmp_path / 'source'
    builder.build_candidate(source)
    patch.apply_stock_arg_contract(source)
    assert analyzer.sha(source / 'source-freeze.json') == analyzer.CANDIDATE_FREEZE_SHA
    freezes = {'baseline': analyzer.read(source / 'research/v45-goal/source-freeze.json'),
               'candidate': analyzer.read(source / 'source-freeze.json')}
    derivation = analyzer.read(source / 'DERIVATION.json')
    analyzer.verify_v2_derivation(derivation, freezes)
    derivation['stock_argument_contract']['parent_candidate_source_freeze_sha256'] = '0' * 64
    with pytest.raises(ValueError, match='argument contract'):
        analyzer.verify_v2_derivation(derivation, freezes)


def test_v2_worker_failure_still_blocks_all_reference_access(tmp_path):
    analyzer = load('analysis_v2')
    (tmp_path / 'worker-exit.json').write_text('{"returncode":1}')
    with pytest.raises(ValueError, match='worker exit'):
        analyzer.analyze(SimpleNamespace(artifact_root=tmp_path, references=tmp_path / 'missing-reference'))


def test_v2_native_code_names_resolve_to_versioned_local_runners():
    analyzer = load('analysis_v2')
    assert analyzer.local_code_path('gpu_lot_worker.py') == HERE / 'gpu_lot_worker_v2.py'
    assert analyzer.local_code_path('checkpoint.py') == HERE / 'checkpoint_v2.py'
    assert analyzer.local_code_path('run_arm.py') == HERE / 'run_arm.py'
    assert analyzer.local_code_path('stock_arg_contract.py') == HERE / 'stock_arg_contract.py'
