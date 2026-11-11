"""Offline regressions for excessive nesting and candidate-specific diagnostics."""
import hashlib
import json

import pytest

from conftest import GOOD_REPLY
from src.plan.pipeline import PlanConfig
from src.plan.prompt import _repair_candidate
from src.plan.schema import validate
from test_plan_pipeline import Q, ScriptedPlanner, _pipe
from test_plan_repair_context import enabled, payload, reply


def nested_candidate(depth):
    value = 'synthetic'
    for _ in range(depth):
        value = [value]
    return {'type': 'number', 'measure': 'revenue', 'where': value}


def digest(plan):
    wire = json.dumps(plan, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(wire).hexdigest(), len(wire)


@pytest.mark.parametrize('depth,omitted', [(31, False), (32, False), (33, True), (600, True)])
def test_candidate_container_depth_is_bounded_without_recursive_inspection(depth, omitted):
    plan = nested_candidate(depth)
    info = _repair_candidate(plan, 0)
    expected_hash, expected_size = digest(plan)
    assert info['sha256'] == expected_hash and info['bytes'] == expected_size
    if omitted:
        assert info['plan'] is None and info['omitted'] == 'depth_limit'
    else:
        assert info['plan'] == plan and 'omitted' not in info


@pytest.mark.parametrize('feedback', [False, True])
def test_600_array_schema_error_recovers_end_to_end_in_two_calls(tiny_sem, feedback):
    bad = nested_candidate(600)
    llm = ScriptedPlanner([reply(bad), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, PlanConfig(intent_checks=True, repair_context=feedback))
    assert rec['status'] == 'answered' and rec['answer'] == {'type': 'number', 'answer': 50000}
    assert len(llm.calls) == 2 and len(rec['errors']) == 1
    if feedback:
        data = payload(llm, 1)
        assert data['candidate']['plan'] is None and data['candidate']['omitted'] == 'depth_limit'
        assert data['candidate']['sha256'] == digest(bad)[0]
        assert data['latest_failure']['attempt_index'] == 0


def test_historical_table_error_does_not_request_obsolete_output_shape(tiny_sem):
    table = {'type': 'table', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    scalar = {'type': 'number', 'measure': 'qty', 'period': {'kind': 'this_month'}}
    validate(scalar)
    llm = ScriptedPlanner([reply(table), reply(scalar), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    data = payload(llm, 2)
    assert data['candidate']['plan'] == scalar
    assert data['errors'][0]['stage'] == 'schema' and 'table output needs' in data['errors'][0]['message']
    assert data['errors'][0]['occurrences'] == [{'attempt_index': 0, 'candidate_sha256': digest(table)[0]}]
    assert data['errors'][1]['stage'] == 'intent'
    assert data['errors'][1]['occurrences'] == [{'attempt_index': 1, 'candidate_sha256': digest(scalar)[0]}]
    assert data['latest_failure'] == {'diagnostic_index': 1, 'attempt_index': 1, 'candidate_sha256': digest(scalar)[0]}
    instruction = llm.calls[2][0][-1]['content'].split('\nUNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n', 1)[0]
    assert 'Prioritize the latest failure' in instruction
    assert 'may already be resolved' in instruction
    assert 'Do not restore an earlier output shape' in instruction
    assert 'Address the retained diagnostics together' not in instruction


@pytest.mark.parametrize('content,finish,stage', [('PRIVATE_PARSE no plan', 'stop', 'parse'),
                                                ('PRIVATE_CUTOFF {"type":', 'length', 'cutoff')])
def test_latest_unparsed_attempt_is_not_associated_with_retained_earlier_candidate(tiny_sem, content, finish, stage):
    first = {'type': 'number', 'measure': 'revenue', 'where': {}}
    llm = ScriptedPlanner([reply(first), (content, finish), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    data = payload(llm, 2)
    assert data['candidate']['attempt_index'] == 0 and data['candidate']['sha256'] == digest(first)[0]
    assert data['errors'][1]['stage'] == stage
    assert data['errors'][1]['occurrences'] == [{'attempt_index': 1, 'candidate_sha256': None}]
    assert data['latest_failure'] == {'diagnostic_index': 1, 'attempt_index': 1, 'candidate_sha256': None}
    assert 'PRIVATE_' not in str(llm.calls[2])


def test_deduplicated_error_retains_provenance_for_each_candidate_and_latest_attempt(tiny_sem):
    first = {'type': 'number', 'measure': 'revenue', 'where': {}}
    second = {'type': 'number', 'measure': 'qty', 'where': {}}
    llm = ScriptedPlanner([reply(first), reply(second), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    data = payload(llm, 2)
    assert len(data['errors']) == 1
    assert data['errors'][0]['occurrences'] == [
        {'attempt_index': 0, 'candidate_sha256': digest(first)[0]},
        {'attempt_index': 1, 'candidate_sha256': digest(second)[0]},
    ]
    assert data['latest_failure'] == {'diagnostic_index': 0, 'attempt_index': 1, 'candidate_sha256': digest(second)[0]}
