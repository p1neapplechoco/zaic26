"""Fictional metadata controls only; no running output or official question/label reads."""
import importlib.util
import copy
import json
from pathlib import Path

import pytest

HERE = Path(__file__).parent


@pytest.fixture
def verifier():
    path = HERE / 'verify_terminal.py'
    assert path.exists(), 'independent terminal verifier is not implemented'
    spec = importlib.util.spec_from_file_location('terminal_verifier_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def receipt(v):
    pins = {'run_id': v.RUN_ID, 'pid': 46925, 'pgid': 46925, 'start_ticks': 3745098}
    row = {'snapshot_id': 'a' * 32, 'study_id': v.RUN_ID,
           'completed_cases': 1000, 'total_cases': 1000,
           'terminal_complete': True, 'process_exited': True,
           'pins_sha256': v.digest(pins)}
    return pins, row


def test_terminal_gate_accepts_only_complete_exited_metadata(verifier):
    pins, row = receipt(verifier)
    verifier.terminal_gate(row, pins)
    row.update(trimmed_tail_bytes=0, process={k: pins[k] for k in ('pid', 'pgid', 'start_ticks')})
    row['process'].update(exited=True, state='absent')
    verifier.terminal_gate(row, pins, manifest=True)


@pytest.mark.parametrize('change', [
    {'completed_cases': 999}, {'completed_cases': True}, {'completed_cases': 1000.0},
    {'total_cases': 999}, {'total_cases': 1000.0}, {'terminal_complete': False},
    {'terminal_complete': 1}, {'process_exited': False}, {'process_exited': 1},
    {'study_id': 'foreign'}, {'pins_sha256': '0' * 64}, {'snapshot_id': '../bad'},
])
def test_partial_or_foreign_receipt_rejected(verifier, change):
    pins, row = receipt(verifier)
    row.update(change)
    with pytest.raises(ValueError):
        verifier.terminal_gate(row, pins)


@pytest.mark.parametrize('change', [
    {'trimmed_tail_bytes': 1}, {'trimmed_tail_bytes': False},
    {'process': {'pid': 46925, 'pgid': 46925, 'start_ticks': 1, 'exited': True, 'state': 'absent'}},
    {'process': {'pid': 46925, 'pgid': 46925, 'start_ticks': 3745098, 'exited': True, 'state': 'S'}},
])
def test_terminal_manifest_requires_complete_tail_and_original_exited_process(verifier, change):
    pins, row = receipt(verifier)
    row.update(trimmed_tail_bytes=0, process={**{k: pins[k] for k in ('pid', 'pgid', 'start_ticks')},
                                           'exited': True, 'state': 'absent'})
    row.update(change)
    with pytest.raises(ValueError):
        verifier.terminal_gate(row, pins, manifest=True)


def evaluation():
    return {'scope': 'all', 'reference_n': 1000, 'evaluated_n': 1000,
            'missing_outside_scope_ignored': 0, 'missing_predictions_scored_as_abstain': 0,
            'all': {'n': 1000}}


@pytest.mark.parametrize('change', [
    {'scope': 'recorded'}, {'reference_n': 999}, {'evaluated_n': 999},
    {'all': {'n': 999}}, {'missing_outside_scope_ignored': 1},
    {'missing_predictions_scored_as_abstain': 1}, {'reference_n': 1000.0},
])
def test_partial_metric_scope_rejected(verifier, change):
    row = evaluation()
    verifier.evaluation_gate(row)
    row.update(change)
    with pytest.raises(ValueError):
        verifier.evaluation_gate(row)


def test_actual_partial_receipt_stops_before_archive_or_body_reads(verifier, tmp_path):
    checkpoint = tmp_path / 'checkpoint'
    checkpoint.mkdir()
    pins = json.loads((verifier.V2 / 'identity.json').read_bytes())
    row = {'snapshot_id': 'a' * 32, 'study_id': verifier.RUN_ID,
           'completed_cases': 999, 'total_cases': 1000, 'terminal_complete': False,
           'process_exited': True, 'pins_sha256': verifier.digest(pins)}
    (checkpoint / 'receipt.json').write_text(json.dumps(row))
    with pytest.raises(ValueError, match='terminal_complete_1000_required'):
        verifier.verify(checkpoint, tmp_path / 'no-source', tmp_path / 'extract', tmp_path / 'report.json')
    assert not (tmp_path / 'extract').exists() and not (tmp_path / 'report.json').exists()


def test_source_binding_rejects_R0_metric_or_fixed_runner_drift(verifier):
    pins = {'source_root': '/fictional', 'runner_path': '/tools/full_public.py', 'guard_path': '/tools/train_guard.py'}
    freeze = {'src/plan/examples.jsonl': verifier.CORPUS, 'scripts/score_public.py': verifier.SCORER,
              'src/evaluator.py': verifier.EVALUATOR}
    before = {'fixed': {'/fictional/src/plan/examples.jsonl': verifier.CORPUS,
                       '/fictional/scripts/score_public.py': verifier.SCORER,
                       '/tools/full_public.py': verifier.RUNNER, '/tools/train_guard.py': verifier.GUARD,
                       '/tools/runner_readiness.py': verifier.READINESS}}
    run = {'examples': verifier.CORPUS}
    verifier.source_binding(run, before, freeze, pins)
    for container, key in [(run, 'examples'), (freeze, 'scripts/score_public.py'),
                           (freeze, 'src/evaluator.py'), (before['fixed'], '/tools/full_public.py')]:
        old = container[key]
        container[key] = '0' * 64
        with pytest.raises(ValueError):
            verifier.source_binding(run, before, freeze, pins)
        container[key] = old


@pytest.mark.parametrize('change', [
    {'maximum_records_per_question': 4}, {'maximum_records_per_question': 1},
    {'maximum_records_per_question': 2.0}, {'config': {'changed': True}},
    {'workers': 24}, {'server_max_num_seqs_declared': 32}, {'infrastructure_record_ids': ['fictional']},
])
def test_metrics_must_match_actual_attempt_counts_config_and_capacity(verifier, change):
    config = {'fictional': True}
    run = {'config': config, 'runtime': {'workers': 32}}
    metrics = {'maximum_records_per_question': 2, 'config': config, 'workers': 32,
               'server_max_num_seqs_declared': 48, 'infrastructure_record_ids': []}
    verifier.metrics_gate(metrics, run, config, {'fictional-a': 2, 'fictional-b': 1})
    metrics.update(change)
    with pytest.raises(ValueError):
        verifier.metrics_gate(metrics, run, config, {'fictional-a': 2, 'fictional-b': 1})


def inventory(verifier):
    split = '/fictional/data/public_test'
    question = split + '/questions.jsonl'
    sources = {split + f'/data/biz/file-{i}': 'a' * 64 for i in range(94)}
    sources.update({split + '/calendar.csv': 'b' * 64, split + '/rulebook.md': 'c' * 64})
    before = {'source_inputs': sources, 'fixed': {question: verifier.QUESTIONS},
              'source': {}, 'prepared': {}, 'context_fingerprints': {}, 'prepared_root': '/fictional/work'}
    pins = {'parent_root': '/fictional', 'metadata': {'questions.jsonl': question}}
    native = {'raw_inputs': 97, 'source_freeze_sha256': verifier.FREEZE, 'snapshot': copy.deepcopy(before)}
    return before, pins, native


def test_96_source_inputs_plus_separate_question_pin_form_exact_97_inventory(verifier):
    before, pins, native = inventory(verifier)
    result = verifier.inventory_gate(before, pins, native)
    assert len(result) == 97 and pins['metadata']['questions.jsonl'] not in before['source_inputs']
    assert result[pins['metadata']['questions.jsonl']] == verifier.QUESTIONS


@pytest.mark.parametrize('change', ['95_plus_question', '97_including_question', '96_including_question',
                                  'wrong_question_pin', 'native_hash_drift'])
def test_bad_source_inventory_or_native_hash_set_rejected(verifier, change):
    before, pins, native = inventory(verifier)
    question = pins['metadata']['questions.jsonl']
    if change == '95_plus_question': before['source_inputs'].pop(next(iter(before['source_inputs'])))
    if change == '97_including_question': before['source_inputs'][question] = verifier.QUESTIONS
    if change == '96_including_question':
        before['source_inputs'].pop(next(iter(before['source_inputs'])))
        before['source_inputs'][question] = verifier.QUESTIONS
    if change == 'wrong_question_pin': before['fixed'][question] = '0' * 64
    if change == 'native_hash_drift': native['snapshot']['source_inputs'][next(iter(before['source_inputs']))] = '0' * 64
    with pytest.raises(ValueError):
        verifier.inventory_gate(before, pins, native)


def test_actual_pinned_metadata_confirms_96_plus_question_without_body_reads(verifier):
    core, pins, _ = verifier.dependencies()
    before_bytes = core.bounded_read(verifier.RUNS / 'public-native/initial-frozen-artifacts.before.json')
    assert core.sha(before_bytes) == pins['before_sha256']
    before = json.loads(before_bytes)
    native = json.loads(core.bounded_read(verifier.NATIVE_REUSE))
    actual = verifier.inventory_gate(before, pins, native)
    assert len(before['source_inputs']) == 96 and len(actual) == 97
