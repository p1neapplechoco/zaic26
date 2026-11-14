"""Offline gate checks; no inference and no TRAIN reference decoding."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


def load_analyzer():
    path = Path(__file__).with_name('analyze.py')
    assert path.is_file(), 'offline analyzer is missing'
    spec = importlib.util.spec_from_file_location('cutoff_analyzer_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_failed_worker_rejected_before_missing_inputs_or_references_are_read(tmp_path):
    analyzer = Path(__file__).with_name('analyze.py')
    exit_path = tmp_path / 'worker-exit.json'
    exit_path.write_text(json.dumps({'returncode': 1}))
    result = subprocess.run([sys.executable, str(analyzer), '--process-exit', str(exit_path),
                             '--source', str(tmp_path / 'missing-source'),
                             '--study', str(tmp_path / 'missing-study'),
                             '--split', str(tmp_path / 'missing-split'),
                             '--prepared', str(tmp_path / 'missing-prepared'),
                             '--references', str(tmp_path / 'unread-references'),
                             '--out', str(tmp_path / 'analysis')], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'actual worker exit is not zero' in result.stderr
    assert not (tmp_path / 'analysis').exists()


def test_native_receipts_and_audits_pass_before_first_reference_access(tmp_path):
    root = Path(__file__).resolve().parents[2]
    artifact = Path(__file__).parent / 'runs/native-pilot20-v1'
    source = Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
    if not artifact.is_dir() or not source.is_dir():
        pytest.skip('native private artifacts are local-only')
    pytest.importorskip('openai')
    reference = tmp_path / 'deliberately-missing-reference.jsonl'
    result = subprocess.run([sys.executable, str(Path(__file__).with_name('analyze.py')),
                             '--source', str(source), '--study', str(artifact / 'runs/pilot'),
                             '--split', str(root / 'local/v45-intent-prefix/train100/split'),
                             '--prepared', str(root / 'research/v45-intent-prefix-20261114/runs/train100-v1/prepared'),
                             '--references', str(reference), '--process-exit', str(artifact / 'worker-exit.json'),
                             '--out', str(tmp_path / 'analysis')], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'FileNotFoundError' in result.stderr and str(reference) in result.stderr
    assert not (tmp_path / 'analysis').exists()


@pytest.mark.parametrize('fault', ['legacy', 'initial', 'no_length', 'no_budget', 'over_context', 'prompt_count'])
def test_8192_requires_larger_fresh_retry_after_length_and_actual_context_evidence(fault):
    module = load_analyzer()
    messages = [{'role': 'system', 'content': 'Plan'}, {'role': 'user', 'content': 'Question'}]
    request = {'messages': messages + [{'role': 'user', 'content': 'Return a concise complete plan in one bare JSON object.'}],
               'kwargs': {'max_tokens': 8192, 'temperature': 0.6, 'thinking': True, 'seed': 7}}
    budget = {'input_tokens': 100, 'max_model_len': 9000, 'max_tokens': 8192}
    previous = {'finish_reason': 'length', 'large_recovery_context': deepcopy(budget)}
    attempt = {'mode': 'cutoff_fresh', 'context_budget': budget, 'prompt_tokens': 100,
               'requested_max_tokens': 8192, 'thinking': True, 'temperature': 0.6}
    arm = 'larger'
    if fault == 'legacy':
        arm = 'legacy'
    elif fault == 'initial':
        attempt['mode'] = 'initial'
    elif fault == 'no_length':
        previous['finish_reason'] = 'stop'
    elif fault == 'no_budget':
        attempt['context_budget'] = None
    elif fault == 'over_context':
        budget['max_model_len'] = 8200
        previous['large_recovery_context'] = deepcopy(budget)
    else:
        attempt['prompt_tokens'] = 101
    with pytest.raises(ValueError):
        module.check_generation(arm, {'max_tokens': 4096, 'temperature': 0.6, 'thinking': True},
                                7, attempt, request, previous, messages)
