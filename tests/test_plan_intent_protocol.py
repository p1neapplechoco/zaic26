"""Fictional wire controls for the optional MODEL evidence envelope."""
import copy
import hashlib
import json

from jsonschema import Draft202012Validator
import pytest

from src.plan.pipeline import PlanConfig
from tests.test_plan_model_intent import COUNT_Q, MARKER, interpretation
from tests.test_plan_pipeline import Q, GOOD_REPLY, ScriptedPlanner, _pipe


def extract(sem, content, **reply_fields):
    class ReplyClient:
        def __init__(self): self.calls = []
        def chat(self, messages, **kwargs):
            self.calls.append((copy.deepcopy(messages), copy.deepcopy(kwargs)))
            return {'content': content, 'raw_content': content, 'reasoning': '', 'finish_reason': 'stop',
                    'prompt_tokens': 31, 'completion_tokens': 17, 'reasoning_tokens': 0,
                    'latency_s': .1, 'request_id': 'fictional_wire', **reply_fields}
    llm = ReplyClient(); pipe = _pipe(sem, llm)
    deterministic, _ = pipe._intent(COUNT_Q, PlanConfig(intent_checks=True))
    result, telemetry = pipe._intent(COUNT_Q, PlanConfig(intent_checks=True, intent_source='model'))
    return result, telemetry, deterministic, llm


def wire_validator(sem):
    _, telemetry, _, llm = extract(sem, json.dumps(interpretation()))
    fmt = llm.calls[0][1].get('response_format', {})
    assert fmt.get('type') == 'json_schema', 'MODEL extraction must request a constrained envelope'
    assert fmt['json_schema']['strict'] is True and telemetry['output_mode'] == 'json_schema'
    schema = fmt['json_schema']['schema']; Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_request_accepts_evidence_envelope_and_omits_unknown_fields(tiny_sem):
    validator = wire_validator(tiny_sem)
    assert validator.is_valid({'fields': {}})
    assert validator.is_valid(interpretation())
    _, _, _, llm = extract(tiny_sem, json.dumps(interpretation()))
    assert {k: llm.calls[0][1][k] for k in ('temperature', 'max_tokens', 'thinking')} == {
        'temperature': 0, 'max_tokens': 1024, 'thinking': False}


@pytest.mark.parametrize('change', ['flat', 'no_evidence', 'empty_evidence', 'many_evidence', 'source_evidence',
    'extra_top', 'extra_field', 'extra_entry', 'unknown_state', 'wrong_measure', 'wrong_group', 'wrong_operation',
    'scalar_type', 'period_string', 'period_missing_key', 'period_extra', 'period_null', 'offset_boolean'])
def test_constrained_protocol_rejects_unbound_or_non_dsl_shapes(tiny_sem, change):
    validator = wire_validator(tiny_sem)
    payload = interpretation(); entry = payload['fields']['measure']
    if change == 'flat': payload = {'measure': 'revenue', 'operation': 'comparison', 'output': {'type': 'scalar'}}
    elif change == 'no_evidence': del entry['evidence']
    elif change == 'empty_evidence': entry['evidence'] = []
    elif change == 'many_evidence': entry['evidence'] *= 3
    elif change == 'source_evidence': entry['evidence'][0]['source'] = 'semantic'
    elif change == 'extra_top': payload['origin'] = 'deterministic'
    elif change == 'extra_field': payload['fields']['entities'] = copy.deepcopy(entry)
    elif change == 'extra_entry': entry['source_fact'] = 'absent'
    elif change == 'unknown_state': entry['state'] = 'unknown'
    elif change == 'wrong_measure': entry['value'] = 'fictional_non_DSL_measure'
    elif change == 'offset_boolean': entry['evidence'][0]['start'] = False
    else:
        field, value = {'wrong_group': ('grouping', 'fictional_group'), 'wrong_operation': ('operation', 'comparison'),
            'scalar_type': ('output', {'type': 'scalar', 'output': 'value'}),
            'period_string': ('period', {'period': 'month', 'vs': 'previous'}),
            'period_missing_key': ('period', {'kind': 'month'}),
            'period_extra': ('period', {'kind': 'this_month', 'source_fact': 'absent'}),
            'period_null': ('period', None)}[change]
        payload['fields'] = {field: {**entry, 'value': value}}
    assert not validator.is_valid(payload)
    result, telemetry, deterministic, _ = extract(tiny_sem, json.dumps(payload))
    assert result == deterministic and telemetry['call_error'], 'scripted/noncompliant servers must also fail closed'


@pytest.mark.parametrize('value', [
    {'kind': 'this_month'}, {'kind': 'month', 'month': 3, 'year': 2026},
    {'kind': 'month', 'month': '2026-03'},
    {'period': {'kind': 'this_month'}, 'vs': 'previous'},
    {'period': {'kind': 'month', 'month': 3}, 'vs': {'kind': 'month', 'month': 2}},
])
def test_period_grammar_retains_dsl_and_comparison_wrappers(tiny_sem, value):
    entry = interpretation()['fields']['measure']
    assert wire_validator(tiny_sem).is_valid({'fields': {'period': {**entry, 'value': value}}})


@pytest.mark.parametrize('content', [
    '```json\n{"measure":"revenue","operation":"comparison","output":{"type":"scalar","output":"value"},'
    '"period":{"period":"month","vs":"previous"},"unit":"percent"}\n```',
    '{"measure":"revenue","operation":"comparison","output":{"type":"scalar","output":"value"},'
    '"period":{"period":"month","vs":"previous"},"unit":"percent"}',
    '```json\n' + json.dumps(interpretation()) + '\n```',
])
def test_observed_fenced_flat_wire_shape_never_fabricates_evidence(tiny_sem, content):
    result, telemetry, deterministic, _ = extract(tiny_sem, content)
    assert result == deterministic and telemetry['call_error']
    assert MARKER not in json.dumps(result)


def test_response_fingerprints_distinguish_raw_cleaned_and_reasoning_without_bodies(tiny_sem):
    content = json.dumps(interpretation(), ensure_ascii=False)
    raw, thought = '<think>π</think>' + content, 'private π thought'
    result, telemetry, _, _ = extract(tiny_sem, content, raw_content=raw, reasoning=thought)
    assert result['fields']['measure']['value'] == 'order_count' and telemetry['call_error'] is None
    for key, text in [('raw_content', raw), ('content', content), ('reasoning', thought)]:
        assert telemetry.get(key + '_sha256') == hashlib.sha256(text.encode()).hexdigest()
        assert telemetry.get(key + '_chars') == len(text)
    assert not {'raw_content', 'content', 'reasoning'} & telemetry.keys()
    assert thought not in json.dumps(telemetry) and raw not in json.dumps(telemetry)
    assert telemetry.get('response_format_hash')


@pytest.mark.parametrize('structured,context', [(False, False), (True, False), (False, True), (True, True)])
def test_default_mode_makes_only_unchanged_planning_requests(tiny_sem, structured, context):
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    text = json.dumps(plan) if structured else '```json\n' + json.dumps(plan) + '\n```'
    llm = ScriptedPlanner([(text, 'stop')]); cfg = PlanConfig(intent_checks=True, structured_output=structured, repair_context=context)
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, cfg)
    assert rec['status'] == 'answered' and rec['answer'] == {'type': 'number', 'answer': 50000}
    assert len(llm.calls) == 1 and MARKER not in str(llm.calls)
    assert all(not key.endswith(('_chars', '_sha256')) for key in rec['attempts'][0])
