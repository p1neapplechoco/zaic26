"""Real native gates for the validation-clean current-source planner export."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture(scope='module')
def exporter():
    path = Path(__file__).with_name('export.py')
    assert path.exists(), 'current-source exporter is missing'
    spec = importlib.util.spec_from_file_location('current_planner_export', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def inputs(exporter):
    return exporter.load_inputs()


@pytest.fixture(scope='module')
def phone(exporter, inputs, tmp_path_factory):
    teacher = inputs['synthetic_train'][0]
    pipe = exporter.synthetic_context(teacher, tmp_path_factory.mktemp('phone'), inputs['pool'])
    return teacher, pipe


def test_filtered_pool_and_all_reserved_contexts_are_isolated(exporter, inputs):
    assert len(inputs['train']) == len(inputs['pool'].rows) == 153
    assert len(inputs['validation']) == 94 and len(inputs['reserved']) == 102
    target = inputs['validation'][0]
    leaked = deepcopy(inputs['pool'].rows)
    leaked[0] = exporter.project(target)
    with pytest.raises(ValueError, match='validation_in_demonstrations'):
        exporter.check_pool(inputs['train'], inputs['reserved'], leaked)


def test_selected_demo_identity_is_bound_to_the_actual_pool(exporter, inputs):
    teacher = inputs['train'][0]
    candidate = next(r for r in inputs['train'] if r['business_id'] != teacher['business_id'])
    assert exporter.selected_ids([exporter.project(candidate)], teacher, inputs) == [exporter.teacher_id(candidate)]
    with pytest.raises(ValueError, match='self_business_retrieval'):
        exporter.selected_ids([exporter.project(teacher)], teacher, inputs)
    changed = exporter.project(candidate)
    changed['question'] += ' changed'
    with pytest.raises(ValueError, match='unrecognized_demonstration'):
        exporter.selected_ids([changed], teacher, inputs)


def test_current_source_pin_rejects_changed_production_bytes(exporter, tmp_path):
    path = tmp_path / 'src/plan/intent.py'
    path.parent.mkdir(parents=True)
    path.write_text('changed')
    with pytest.raises(ValueError, match='source_pin'):
        exporter.verify_files(tmp_path, {'src/plan/intent.py': '0' * 64})


def test_existing_dev_execution_certificate_cannot_certify_a_changed_result(exporter, inputs):
    teacher = inputs['dev_train'][0]
    receipt = inputs['dev_receipts'][teacher['question_id']]
    exporter.verify_dev_result(teacher, receipt, receipt['native_prediction'])
    with pytest.raises(ValueError, match='native_replay_drift'):
        exporter.verify_dev_result(teacher, receipt, {'type': 'number', 'answer': 987654321})


def test_exact_native_prompt_and_schema_match_run_sample(exporter, inputs, phone):
    teacher, pipe = phone
    messages, response, audit, _ = exporter.initial_context(pipe, exporter.question(teacher), inputs['config'])
    class Captured(BaseException):
        pass
    class Capture:
        def chat(self, actual_messages, **kwargs):
            assert actual_messages == messages
            assert kwargs['response_format'] == response
            raise Captured()
    pipe.llm = Capture()
    with pytest.raises(Captured):
        pipe.run_sample(exporter.question(teacher), 0, inputs['config'])
    ids = exporter.selected_ids([inputs['pool'].rows[x['row_index']] for x in audit], teacher, inputs)
    assert ids and not set(ids) & {exporter.teacher_id(r) for r in inputs['reserved']}
    pipe.llm = None


def test_current_surface_rejects_unsupported_daily_ratio_without_rewriting(exporter, inputs, phone):
    teacher, pipe = phone
    changed = deepcopy(teacher)
    changed['plan'] = {'type': 'number', 'measure': 'avg_order_value',
                       'period': {'kind': 'month', 'month': '2046-02'}, 'args': {'per_day': True}}
    with pytest.raises(ValueError, match='per_day'):
        exporter.check_target(pipe, changed, inputs['config'])
    assert changed['plan']['args']['per_day'] is True


def test_native_json_eot_mask_is_exact_and_untruncated(exporter):
    tokenizer = exporter.load_tokenizer()
    messages = [{'role': 'system', 'content': 'Return one JSON plan.'}, {'role': 'user', 'content': 'Doanh thu hôm nay?'}]
    encoded = exporter.encode_target(tokenizer, messages,
        {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'today'}}, 16384)
    row = {'teacher_id': 'test', 'split': 'train', 'messages': messages, **encoded}
    exporter.validate_token_row(row, tokenizer, 16384)
    n = encoded['prompt_tokens']
    assert encoded['labels'] == [-100] * n + encoded['input_ids'][n:]
    assert tokenizer.decode(encoded['input_ids'][n:]).endswith('<turn|>')
    with pytest.raises(ValueError, match='overlength_no_truncation'):
        exporter.encode_target(tokenizer, messages, {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'today'}}, 1)
    changed = deepcopy(row)
    changed['labels'][0] = changed['input_ids'][0]
    with pytest.raises(ValueError, match='contiguous_assistant_mask'):
        exporter.validate_token_row(changed, tokenizer, 16384)
