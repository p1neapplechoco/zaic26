"""Fictional main-path review; production imports and all runtime I/O are stubbed."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import builtins

import pytest


RUNS = Path(__file__).parents[1]
TOOLS = RUNS / 'dev160-source-repair-tools-v1'


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


# Reuse the peer's wholly fictional main fixture without changing its files.
compat = module(RUNS / 'dev160-source-repair-compat-review-r2/test_compatibility.py',
                'pilot_review_compat_fixture')
pilot = compat.pilot


def test_unbound_main_refuses_before_any_production_import(tmp_path, monkeypatch):
    driver = module(TOOLS / 'driver.py', 'pilot_review_unbound_main')
    path = tmp_path / 'unbound.json'
    path.write_text(json.dumps({'status': 'UNBOUND_PREPARED_ONLY'}))
    imported = []
    original = builtins.__import__

    def import_checked(name, *args, **kwargs):
        if name == 'src' or name.startswith('src.'):
            imported.append(name)
            raise AssertionError('unbound production import')
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', import_checked)
    with pytest.raises(ValueError, match='binding'):
        driver.main(path, hashlib.sha256(path.read_bytes()).hexdigest(),
                    'repair_context_only', 'preflight')
    assert not imported


def result_path(pilot, mode):
    binding = json.loads((pilot.prep.parent / 'binding.json').read_text())
    return Path(binding['native_root']) / 'out' / mode / 'repair_context_only/RESULT.json'


@pytest.fixture
def inference(pilot):
    """Enter the real inference branch with synthetic generation and held ledger checks."""
    pilot.run()  # Real binding, source pins, 3000-header selector and preflight.
    binding_path = pilot.prep.parent / 'binding.json'
    guard = module(TOOLS / 'train_guard.py', 'pilot_review_held_guard')
    pilot.guard.MODEL = guard.MODEL
    pilot.guard.REVISION = guard.REVISION
    pilot.guard.strict_records = guard.strict_records
    pilot.guard.infrastructure_failure = guard.infrastructure_failure
    pilot.guard.runtime_observation = lambda *_: {'stable': {'served': {'fictional': True}}}
    sys.modules['src.agent.llm'].LLMClient = lambda *a, **kw: SimpleNamespace()
    identity = sys.modules['src.plan.run_identity']
    identity.digest = guard.digest
    identity.build_run_identity = lambda *a, **kw: {'run_id': 'replaced', 'fictional': True}
    submit = sys.modules['src.plan.submit']
    submit.make_pipeline = lambda *a, **kw: SimpleNamespace()
    controls = SimpleNamespace(mutate=lambda rows: None, rows=None)

    def plan(pipe, questions, cfg, journal, workers, *, gold, run_id):
        assert workers == 32 and gold is None
        rows = [{**q, 'run_id': run_id, 'question_hash': guard.digest(q),
                 'data_version': '8:38', 'status': 'all_failed', 'prediction': None,
                 'samples': [{'status': 'parse_failed', 'attempts': [
                     {'finish_reason': 'stop', 'prompt_tokens': 11, 'completion_tokens': 7}]}],
                 'source_inspection': {'status': 'empty', 'eligible_failures': 1,
                     'collection_attempts': 1, 'attached_batches': 0,
                     'token_counter_calls': 0, 'added_tokens': 0}}
                for q in questions]
        controls.mutate(rows)
        controls.rows = rows
        journal.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    submit.plan = plan

    def run():
        pilot.driver.main(binding_path, hashlib.sha256(binding_path.read_bytes()).hexdigest(),
                          'repair_context_only', 'inference')
        return json.loads(result_path(pilot, 'inference').read_text())

    return SimpleNamespace(run=run, controls=controls, pilot=pilot)


def test_final_changed_process_return_cannot_leave_success(pilot):
    calls = []

    def observe(_):
        calls.append(True)
        return {'max_num_seqs': 48, 'pid': 99001 if len(calls) == 1 else 99002}

    pilot.guard.process_observation = observe
    with pytest.raises(ValueError):
        pilot.run()
    assert json.loads(pilot.result.read_text())['status'].startswith('FAILED')


def test_inference_metrics_count_the_recorded_attempts(inference):
    report = inference.run()
    assert report['status'] == 'COMPLETE_UNSCORED_DEV160'
    assert report['completed'] == report['model_calls'] == 160
    assert report['recorded_generation_attempts'] == 160
    assert report['prompt_tokens'] == 1760 and report['completion_tokens'] == 1120
    assert report['usage_complete'] is True
    assert report['missing_prompt_token_counts'] == report['missing_completion_token_counts'] == 0
    assert report['cutoffs'] == 0
    assert report['inspection_totals'] == dict(eligible_failures=160,
        collection_attempts=160, attached_batches=0, token_counter_calls=0, added_tokens=0)


def test_missing_or_invalid_usage_remains_explicit(inference):
    def mutate(rows):
        pairs = [(None, None), (False, -1), ('11', 7.0)]
        for row, (prompt, completion) in zip(rows, pairs):
            row['samples'][0]['attempts'][0].update(prompt_tokens=prompt,
                                                   completion_tokens=completion)

    inference.controls.mutate = mutate
    report = inference.run()
    assert report['recorded_generation_attempts'] == report['model_calls'] == 160
    assert report['missing_prompt_token_counts'] == report['missing_completion_token_counts'] == 3
    assert report['usage_complete'] is False
    assert report['prompt_tokens'] == 157 * 11 and report['completion_tokens'] == 157 * 7
    assert 'subtotal' in report['token_usage_basis']
    assert 'retries are not separately counted' in report['model_calls_basis']


@pytest.mark.parametrize('defect', ['dependency', 'rulebook', 'model_counter_bool', 'work_path'])
def test_preparation_lineage_mismatches_refuse_before_output(pilot, defect):
    if defect == 'dependency':
        key = next(iter(pilot.prep_value['preparation_dependencies']))
        pilot.prep_value['preparation_dependencies'][key] = 'f' * 64
    elif defect == 'rulebook':
        (pilot.prep.parent / 'raw/rulebook.md').write_bytes(b'changed fictional policy')
    elif defect == 'model_counter_bool':
        pilot.prep_value['model_calls'] = False
    else:
        key = next(iter(pilot.prep_value['databases']))
        pilot.prep_value['databases'][key] = '/foreign-fictional-context.duckdb'
    pilot.prep.write_text(json.dumps(pilot.prep_value))
    with pytest.raises(ValueError):
        pilot.run()
    assert not pilot.result.exists()


@pytest.mark.parametrize('defect', ['missing', 'duplicate', 'reference', 'infra'])
def test_inference_ledger_defects_cannot_close(inference, defect):
    def mutate(rows):
        if defect == 'missing':
            rows.pop()
        elif defect == 'duplicate':
            rows[-1] = dict(rows[0])
        elif defect == 'reference':
            rows[0]['gold'] = {'type': 'number', 'answer': 999}
        else:
            rows[0].update(status='llm_error', samples=[{'status': 'llm_error',
                'errors': ['APIConnectionError: fictional transport failure']}])

    inference.controls.mutate = mutate
    with pytest.raises((ValueError, RuntimeError)):
        inference.run()
    report = json.loads(result_path(inference.pilot, 'inference').read_text())
    assert report['status'].startswith('FAILED')


def test_inference_runtime_drift_persists_failure(inference):
    calls = []

    def runtime(*_):
        calls.append(True)
        return {'stable': {'served': {'fictional': True}, 'epoch': len(calls)}}

    inference.pilot.guard.runtime_observation = runtime
    with pytest.raises(ValueError, match='same stable'):
        inference.run()
    assert json.loads(result_path(inference.pilot, 'inference').read_text())['status'] == 'FAILED_CLOSED'


def test_inference_final_process_exception_persists_failure(inference):
    calls = []

    def observation(_):
        calls.append(True)
        if len(calls) > 1:
            raise ValueError('fictional process identity lost')
        return {'max_num_seqs': 48, 'pid': 99001}

    inference.pilot.guard.process_observation = observation
    with pytest.raises(ValueError, match='fictional process'):
        inference.run()
    assert json.loads(result_path(inference.pilot, 'inference').read_text())['status'].startswith('FAILED')
