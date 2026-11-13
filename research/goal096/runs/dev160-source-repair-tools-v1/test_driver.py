"""Fictional controls for cohort isolation and complete pilot output."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


HERE = Path(__file__).parent


def api():
    path = HERE / 'driver.py'
    assert path.exists(), 'the bounded pilot driver is missing'
    spec = importlib.util.spec_from_file_location('dev160_pilot_driver', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture():
    selected = {'id': 'fictional-selected', 'business_id': 'fictional-dev',
                'question': 'How many orders?', 'as_of_date': '2048-02-01'}
    # An unselected semantic value need not be JSON-decoded at all.
    skipped = {**selected, 'id': 'fictional-opaque', 'business_id': 'fictional-holdout',
               'question': {'opaque': 'not a selected question string'}}
    lines = [json.dumps(v).encode() for v in [selected, skipped]]
    raw = b'\n'.join(lines) + b'\n'
    cohort = {'question_file_sha256': hashlib.sha256(raw).hexdigest(),
              'all_headers': 2, 'selected': 1, 'selected_businesses': 1,
              'rows': [{'id': selected['id'], 'business_id': selected['business_id'],
                        'raw_row_sha256': hashlib.sha256(lines[0]).hexdigest()}]}
    return raw, cohort, selected


def test_unselected_question_values_are_never_decoded():
    raw, cohort, selected = fixture()
    questions, report = api().select_questions(raw, cohort)
    assert questions == [selected]
    assert report == {'headers': 2, 'selected_values_decoded': 1,
                      'unselected_question_values_decoded': 0}


@pytest.mark.parametrize('change', ['file', 'row', 'business', 'missing'])
def test_changed_pool_or_cohort_identity_is_rejected(change):
    raw, cohort, _ = fixture()
    if change == 'file':
        raw += b' '
    elif change == 'row':
        cohort['rows'][0]['raw_row_sha256'] = 'f' * 64
    elif change == 'business':
        cohort['rows'][0]['business_id'] = 'foreign-business'
    else:
        cohort['rows'][0]['id'] = 'missing-id'
    with pytest.raises(ValueError):
        api().select_questions(raw, cohort)


def test_duplicate_headers_are_rejected_before_any_selected_output():
    raw, cohort, _ = fixture()
    raw += raw.splitlines()[0] + b'\n'
    cohort['question_file_sha256'] = hashlib.sha256(raw).hexdigest()
    cohort['all_headers'] = 3
    with pytest.raises(ValueError, match='duplicate'):
        api().select_questions(raw, cohort)


def test_complete_abstentions_remain_in_submission():
    _, _, q = fixture()
    row = {**q, 'status': 'all_failed', 'prediction': None, 'run_id': 'fictional-run'}
    assert api().terminal_submission([q], [row], 'fictional-run') == [
        {'id': q['id'], 'type': 'abstain'}]


@pytest.mark.parametrize('kind', ['missing', 'duplicate', 'foreign', 'infra', 'run'])
def test_partial_mixed_or_infrastructure_population_cannot_close(kind):
    _, _, q = fixture()
    rows = [{**q, 'status': 'agree', 'prediction': {'type': 'number', 'answer': 2},
             'run_id': 'fictional-run'}]
    if kind == 'missing':
        rows = []
    elif kind == 'duplicate':
        rows *= 2
    elif kind == 'foreign':
        rows[0]['id'] = 'foreign-id'
    elif kind == 'infra':
        rows[0].update(status='solve_failed', retryable=True)
    else:
        rows[0]['run_id'] = 'another-run'
    with pytest.raises(ValueError):
        api().terminal_submission([q], rows, 'fictional-run')


def test_bound_arms_change_only_the_registered_factor():
    base = {'n_samples': 3, 'max_repairs': 2, 'max_tokens': 4096,
            'temperature': .6, 'thinking': True, 'intent_checks': True,
            'intent_source': 'deterministic', 'source_fact_checks': True,
            'repair_context': True, 'repair_source_inspection': False}
    arms = {name: copy.deepcopy(base) for name in api().ARMS}
    arms['repair_context_and_source_inspection']['repair_source_inspection'] = True
    arms['repair_context_no_thinking']['thinking'] = False
    api().validate_arm_configs(arms)
    arms['repair_context_no_thinking']['max_tokens'] = 1024
    with pytest.raises(ValueError):
        api().validate_arm_configs(arms)


@pytest.mark.parametrize('field', ['thinking', 'intent_checks', 'repair_context'])
def test_numeric_flags_cannot_masquerade_as_paired_boolean_controls(field):
    base = {'n_samples': 3, 'max_repairs': 2, 'max_tokens': 4096,
            'temperature': .6, 'thinking': True, 'intent_checks': True,
            'intent_source': 'deterministic', 'source_fact_checks': True,
            'repair_context': True, 'repair_source_inspection': False}
    arms = {name: copy.deepcopy(base) for name in api().ARMS}
    for value in arms.values():
        value[field] = 1
    arms['repair_context_and_source_inspection']['repair_source_inspection'] = True
    arms['repair_context_no_thinking']['thinking'] = False
    with pytest.raises(ValueError, match='boolean'):
        api().validate_arm_configs(arms)


def test_altered_held_helper_is_rejected_before_import(tmp_path):
    module = api()
    module.HERE = tmp_path
    (tmp_path / 'json_spans.py').write_text("raise AssertionError('must not import')")
    with pytest.raises(ValueError, match='helper pin'):
        module.load_helper('json_spans.py')


def test_unbound_execution_is_rejected_before_source_import(tmp_path):
    path = tmp_path / 'binding.json'
    path.write_text(json.dumps({'status': 'UNBOUND_PREPARED_ONLY'}))
    with pytest.raises(ValueError, match='binding'):
        api().load_binding(path, hashlib.sha256(path.read_bytes()).hexdigest())
