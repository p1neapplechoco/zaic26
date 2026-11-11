"""Pinned synthetic initial contexts; no model, network, GPU or training calls."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope='module')
def exporter():
    path = Path(__file__).with_name('export_initial_plans.py')
    assert path.exists(), 'initial-plan exporter is missing'
    spec = importlib.util.spec_from_file_location('initial_export', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def inputs(exporter):
    return exporter.load_inputs(ROOT / 'research/goal096/teaching')


@pytest.fixture(scope='module')
def context(exporter, inputs, tmp_path_factory):
    teacher = inputs['train'][0]
    pipe = exporter.rebuild_context(teacher, ROOT / 'local/goal096-teaching',
                                    tmp_path_factory.mktemp('native'), inputs['policy'], inputs['pool'])
    return teacher, pipe


def test_pinned_inputs_and_native_profile_are_not_answer_targets(exporter, inputs, context):
    teacher, pipe = context
    assert len(inputs['train']) == 18 and len(inputs['validation']) == 6 and len(inputs['pool'].rows) == 256
    exporter.verify_teacher(teacher, inputs['certificates'][teacher['teacher_id']])
    assert exporter.check_profile(teacher, pipe) == teacher['profile_sha256']
    assert not exporter.has_answer_fields(teacher)


@pytest.mark.parametrize('fault', ['pair', 'answer', 'profile'])
def test_mutated_teacher_or_stale_profile_is_rejected(exporter, inputs, context, fault):
    teacher, pipe = context; changed = deepcopy(teacher)
    if fault == 'pair': changed['plan']['measure'] = 'revenue'
    if fault == 'answer': changed['answer'] = 991
    if fault == 'profile':
        changed['profile_sha256'] = '0' * 64
        changed['teacher_pair_sha256'] = exporter.digest({k: v for k, v in changed.items() if k != 'teacher_pair_sha256'})
    with pytest.raises(ValueError, match={'pair': 'teacher_pair', 'answer': 'answer_fields', 'profile': 'teacher_profile_pin'}[fault]):
        exporter.verify_teacher(changed, inputs['certificates'][teacher['teacher_id']])
    stale = deepcopy(teacher); stale['source_profile']['date_range'] = ['1900-01-01', '1900-02-01']
    with pytest.raises(ValueError): exporter.check_profile(stale, pipe)


def test_tampered_physical_source_is_rejected_before_rebuild(exporter, context, tmp_path):
    teacher, _ = context
    source = tmp_path / 'source'; source.mkdir()
    for name in teacher['source_file_pins']:
        (source / name).write_text('changed')
    with pytest.raises(ValueError, match='physical_source_pin'): exporter.verify_source_files(teacher, source)


def test_initial_context_matches_native_run_sample_without_inference(exporter, inputs, context):
    teacher, pipe = context; q = exporter.question(teacher)
    messages, response, audit, _ = exporter.initial_context(pipe, q, inputs['config'])
    class Captured(BaseException): pass
    class Capture:
        def chat(self, actual_messages, **kwargs):
            assert actual_messages == messages and kwargs['response_format'] == response
            raise Captured()
    pipe.llm = Capture()
    with pytest.raises(Captured): pipe.run_sample(q, 0, inputs['config'])
    assert audit and all(row['business_id'] != teacher['business_id'] for row in audit)
    assert not set(row['business_id'] for row in audit) & set(inputs['allowlists']['validation'])


def test_validation_or_self_target_cannot_enter_retrieval_pool(exporter, inputs, context):
    teacher, _ = context
    exporter.check_pool(inputs['pool'].rows, inputs['train'], inputs['validation'])
    leaked = deepcopy(inputs['pool'].rows)
    leaked[0] = exporter.retrieval_row(inputs['validation'][0])
    with pytest.raises(ValueError, match='validation_in_R1'):
        exporter.check_pool(leaked,
                            inputs['train'], inputs['validation'])
    with pytest.raises(ValueError, match='self_business_retrieval'):
        exporter.check_selected([exporter.retrieval_row(teacher)], teacher, inputs['validation'])


def test_native_continuation_masks_only_json_and_eot(exporter):
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(exporter.TOKENIZER, local_files_only=True)
    messages = [{'role': 'user', 'content': 'Trả về một kế hoạch JSON.'}]
    encoded = exporter.encode_target(tokenizer, messages,
        {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'today'}}, 1024)
    n = encoded['prompt_tokens']; target = encoded['input_ids'][n:]
    assert encoded['labels'] == [-100] * n + target
    assert encoded['loss_positions'] == list(range(n, len(encoded['input_ids'])))
    assert tokenizer.decode(target).endswith('<turn|>')
    assert not exporter.has_answer_fields(encoded)
    with pytest.raises(ValueError): exporter.encode_target(tokenizer, messages,
        {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'today'}}, 1)
