from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture(scope='module')
def worker():
    path = Path(__file__).with_name('worker.py')
    assert path.exists(), 'native replay worker is missing'
    spec = importlib.util.spec_from_file_location('native_parity_worker', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def context(candidates='- "A" (in: item)\n- "B" (in: item)'):
    return {'messages': [{'role': 'system', 'content': 'system'}, {'role': 'user', 'content':
        '## Business profile\n{"fields":["item"]}\n\n## Name candidates\n' + candidates +
        '\n\n## Examples\n\n## Your task\nQuestion: q\nAs-of date: 2046-01-01\n\n## Established intent evidence\n{"fields":{}}'}],
        'response_format': {'type': 'json_schema'}, 'input_ids': [2, 7, 10],
        'labels': [-100, -100, 10], 'attention_mask': [1, 1, 1],
        'prompt_tokens': 2, 'target_json': '{"type":"number"}'}


def test_candidate_permutation_is_reported_as_drift(worker):
    before = context()
    after = context('- "B" (in: item)\n- "A" (in: item)')
    diff = worker.compare_context(before, after)
    assert not diff['messages_exact'] and not diff['candidates_exact']
    assert diff['candidate_membership_equal'] and diff['candidate_order_only']
    assert not diff['exact_context_and_token_parity']


def test_candidate_membership_or_schema_change_is_not_called_reordering(worker):
    after = context('- "A" (in: customer)\n- "B" (in: item)')
    after['response_format'] = {'type': 'changed'}
    diff = worker.compare_context(context(), after)
    assert not diff['candidate_membership_equal'] and not diff['candidate_order_only']
    assert not diff['response_format_exact']


def test_native_chat_prefix_token_difference_is_not_silently_accepted(worker):
    after = deepcopy(context())
    after['input_ids'][1] = 9
    diff = worker.compare_context(context(), after)
    assert diff['messages_exact'] and not diff['native_prefix_exact'] and not diff['tokens_exact']


def test_unknown_extra_source_file_or_changed_bytes_is_rejected(worker, tmp_path):
    (tmp_path / 'a.csv').write_text('a\n1\n')
    pins = {'a.csv': worker.sha(tmp_path / 'a.csv')}
    worker.verify_inventory(tmp_path, pins)
    (tmp_path / 'extra.csv').write_text('b\n2\n')
    with pytest.raises(ValueError, match='inventory'):
        worker.verify_inventory(tmp_path, pins)


def test_training_gate_requires_explicit_native_export_and_all247_replays(worker):
    good = {'all_247_targets_terminal': True, 'source_typed_execution_matches': 247,
            'request_source_gate_decisions_match_CPU': True, 'quarantine_unchanged': True,
            'teacher_loss_counts': {'train': 153, 'validation': 93},
            'pipeline_validation_denominator': 94, 'native_export_rows_roundtrip_verified': True,
            'input_pins_unchanged': True, 'derivation': 'explicit_native_reexport'}
    assert worker.training_eligible(good)
    for key, value in [('source_typed_execution_matches', 246), ('quarantine_unchanged', False),
                       ('pipeline_validation_denominator', 93), ('derivation', 'CPU_fallback')]:
        changed = {**good, key: value}
        assert not worker.training_eligible(changed)


def test_no_existing_destination_can_be_overwritten(worker, tmp_path):
    (tmp_path / 'marker').write_text('preserve')
    with pytest.raises(ValueError, match='fresh_destination'):
        worker.fresh(tmp_path)
    assert (tmp_path / 'marker').read_text() == 'preserve'


def test_quarantined_validation_remains_in_full_denominator(worker):
    assert worker.pipeline_validation_ids([
        {'teacher_id': 'a', 'split': 'validation', 'cpu_status': 'accepted'},
        {'teacher_id': 'b', 'split': 'validation', 'cpu_status': 'quarantine'},
        {'teacher_id': 'c', 'split': 'train', 'cpu_status': 'accepted'}]) == ['a', 'b']
