"""Synthetic repair-feedback experiments; no benchmark questions or labels."""
import copy
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from conftest import GOOD_REPLY
from src.plan.examples import ExamplePool
from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.prompt import repair_message, repair_context_message, repair_diagnostic
from test_plan_auxiliary import aux, sale
from test_plan_pipeline import Q, ScriptedPlanner, _pipe

ROOT = Path(__file__).resolve().parents[1]
MARKER = '\nUNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n'


def reply(plan):
    return ('```json\n' + json.dumps(plan, ensure_ascii=False) + '\n```', 'stop')


def payload(llm, index):
    messages = llm.calls[index][0]
    assert [m['role'] for m in messages] == ['system', 'user', 'user']
    assert messages[:2] == llm.calls[0][0]
    content = messages[-1]['content']
    assert 'not evidence' in content and 'original question' in content
    raw = content.split(MARKER, 1)[1]
    assert len(raw.encode('ascii')) <= 8192
    return json.loads(raw)


def enabled(**kw):
    return PlanConfig(intent_checks=True, repair_context=True, **kw)


def test_repair_context_defaults_off_and_requires_a_bool():
    assert asdict(PlanConfig())['repair_context'] is False
    for value in ('true', 1, None):
        with pytest.raises(ValueError, match='repair_context'):
            PlanConfig(repair_context=value)


def test_actual_price_effect_sequence_retains_both_errors_and_only_latest_candidate(tmp_path):
    sem = aux(tmp_path, {'sales': [sale('O1', 'A', 100, day='2026-06-09'),
                                 sale('O2', 'A', 100, day='2026-06-10'),
                                 sale('O3', 'A', 100, day='2026-06-10')]})
    good = {'type': 'percent', 'measure': 'price_effect', 'args': {'date': '2026-06-10', 'n': 1},
            'where': [{'field': 'item', 'value': 'A'}]}
    xor = copy.deepcopy(good)
    xor['args']['target_price'] = 200
    bad_where = copy.deepcopy(good)
    bad_where['where'] = {'field': 'item', 'value': 'A'}
    llm = ScriptedPlanner([reply(xor), reply(bad_where), reply(good)])
    pipe = PlanPipeline(ROOT / 'data/train', {}, tmp_path, llm,
                        ExamplePool.load(ROOT / 'src/plan/examples.jsonl'))
    pipe._sems[sem.biz] = (sem, NameIndex.from_semantic(sem))
    q = {**Q, 'business_id': sem.biz,
         'question': 'Hiệu ứng tăng giá của A từ ngày 10/06/2026 trong 1 ngày là bao nhiêu phần trăm?'}
    rec = pipe.run_sample(q, 0, enabled(extended_tools=True))
    assert rec['status'] == 'answered' and rec['answer'] == {'type': 'percent', 'answer': 100}
    p1, p2 = payload(llm, 1), payload(llm, 2)
    assert p1['candidate']['plan'] == xor and p1['candidate']['attempt_index'] == 0
    assert p2['candidate']['plan'] == bad_where and p2['candidate']['attempt_index'] == 1
    assert len(p2['errors']) == 2
    assert 'date or target_price' in p2['errors'][0]['message']
    assert 'where must be a list' in p2['errors'][1]['message']
    assert p1['candidate']['trust'] == p2['candidate']['trust'] == 'UNTRUSTED'
    assert len(llm.calls) == 3
    assert len({k['seed'] for _, k in llm.calls}) == 1
    assert all(k['max_tokens'] == 4096 for _, k in llm.calls)
    assert 'private thought' not in str(llm.calls)


def test_repeated_validator_diagnostics_are_deduplicated(tiny_sem):
    bad = {'type': 'number', 'measure': 'revenue', 'where': {}}
    llm = ScriptedPlanner([reply(bad), reply(bad), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    assert len(payload(llm, 2)['errors']) == 1


def test_untrusted_candidate_never_authorizes_an_invented_extra_entity(tmp_path):
    sem = aux(tmp_path, {'sales': [sale('O1', 'A', 100, table='Bàn 9'),
                                 sale('O2', 'B', 900, table='Bàn 10')]})
    invented = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2026-06'},
                'where': [{'field': 'table', 'value': 'Bàn 10'}]}
    llm = ScriptedPlanner([reply(invented)] * 3)
    pipe = PlanPipeline(ROOT / 'data/train', {}, tmp_path, llm,
                        ExamplePool.load(ROOT / 'src/plan/examples.jsonl'))
    pipe._sems[sem.biz] = (sem, NameIndex.from_semantic(sem))
    q = {**Q, 'business_id': sem.biz, 'question': 'Doanh thu tháng 6/2026 là bao nhiêu?'}
    rec = pipe.run_sample(q, 0, enabled(extended_tools=True))
    assert rec['answer'] is None and rec['status'] == 'scope_conflict'
    assert len(rec['scope_findings']) == 3
    assert payload(llm, 2)['candidate']['plan'] == invented
    assert all(x['stage'] == 'scope' for x in payload(llm, 2)['errors'])


@pytest.mark.parametrize('bad,finish,stage', [('PRIVATE_CHAIN no JSON', 'stop', 'parse'),
                                            ('PRIVATE_CUTOFF {"type":', 'length', 'cutoff')])
def test_parse_and_cutoff_diagnostics_never_include_raw_model_text(tiny_sem, bad, finish, stage):
    llm = ScriptedPlanner([(bad, finish), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    p = payload(llm, 1)
    assert p['errors'][0]['stage'] == stage and p['candidate']['plan'] is None
    assert 'PRIVATE_' not in str(llm.calls[1])


def test_parse_failure_retains_last_parsed_candidate_without_raw_reply(tiny_sem):
    bad = {'type': 'number', 'measure': 'revenue', 'where': {}}
    llm = ScriptedPlanner([reply(bad), ('RAW_REASONING_WITH_NO_PLAN', 'stop'), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    p = payload(llm, 2)
    assert p['candidate']['plan'] == bad and p['candidate']['attempt_index'] == 0
    assert [e['stage'] for e in p['errors']] == ['schema', 'parse']
    assert 'RAW_REASONING' not in str(llm.calls[2])


@pytest.mark.parametrize('mode', ['short', 'larger'])
def test_fresh_cutoff_recovery_stays_separate_and_keeps_attempt_budget(tiny_sem, mode):
    llm = ScriptedPlanner([('PRIVATE_CUTOFF', 'length'), ('PRIVATE_PARSE', 'stop'), (GOOD_REPLY, 'stop')],
                          budget={'input_tokens': 50, 'max_model_len': 9000, 'max_tokens': 8192})
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled(cutoff_recovery=mode))
    fresh, kw = llm.calls[1]
    assert fresh == llm.calls[0][0] + [{'role': 'user', 'content': 'Return a concise complete plan in one complete ```json block.'}]
    assert kw['thinking'] is (mode == 'larger') and kw['max_tokens'] == (8192 if mode == 'larger' else 1024)
    assert [a['mode'] for a in rec['attempts']] == ['initial', 'cutoff_fresh', 'repair']
    assert rec['status'] == 'answered' and len(llm.calls) == 3
    assert [e['stage'] for e in payload(llm, 2)['errors']] == ['cutoff', 'parse']
    assert 'PRIVATE_' not in str(llm.calls[2])


@pytest.mark.parametrize('kind', ['oversized', 'non_dsl', 'nonfinite'])
def test_unusable_candidate_is_omitted_whole_not_truncated(tiny_sem, kind):
    bad = {'type': 'number', 'measure': 'revenue', 'where': {}}
    if kind == 'oversized':
        bad['where'] = [{'field': 'item', 'value': 'PRIVATE_LONG_' + 'ế' * 6000}]
        bad['args'] = {'n': 1}  # schema error before a lookup
    elif kind == 'non_dsl':
        bad['period'] = {'kind': 'WRONG', 'sql': 'PRIVATE_SQL_RESULT_REASONING'}
        del bad['where']
    else:
        bad['args'] = {'unit': float('nan')}
    llm = ScriptedPlanner([reply(bad), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    p = payload(llm, 1)
    assert p['candidate']['plan'] is None and p['candidate']['omitted'] == kind
    if kind != 'nonfinite':
        assert len(p['candidate']['sha256']) == 64 and p['candidate']['bytes'] > 0
    assert 'PRIVATE_' not in str(llm.calls[1])


def test_validator_error_text_is_bounded_and_oversized_candidate_does_not_echo_it(tiny_sem):
    bad = {'type': 'number', 'measure': 'PRIVATE_MEASURE_' + 'ế' * 6000}
    llm = ScriptedPlanner([reply(bad), (GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    p = payload(llm, 1)
    assert all(len(e['message'].encode('utf-8')) <= 512 for e in p['errors'])
    assert 'PRIVATE_' not in str(llm.calls[1])


def test_execution_exception_does_not_send_sql_or_results_to_feedback(tiny_sem, monkeypatch):
    import src.plan.pipeline as pipeline
    from src.plan.compiler import ExecError
    real = pipeline.evaluate
    n = 0
    def flaky(*a, **kw):
        nonlocal n
        n += 1
        if n == 1:
            raise ExecError('PRIVATE_SQL SELECT answer FROM reference; RESULT=42')
        return real(*a, **kw)
    monkeypatch.setattr(pipeline, 'evaluate', flaky)
    llm = ScriptedPlanner([(GOOD_REPLY, 'stop')] * 2)
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled())
    assert rec['status'] == 'answered'
    assert payload(llm, 1)['errors'][0]['stage'] == 'execute'
    assert 'PRIVATE_SQL' not in str(llm.calls[1]) and 'RESULT=42' not in str(llm.calls[1])


def test_enabled_feedback_preserves_structured_schema_and_bare_json_contract(tiny_sem):
    bad = json.dumps({'type': 'number', 'measure': 'revenue', 'where': {}})
    good = json.dumps({'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}})
    llm = ScriptedPlanner([(bad, 'stop'), (good, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled(structured_output=True))
    assert rec['status'] == 'answered'
    assert 'one bare JSON object' in llm.calls[1][0][-1]['content']
    assert llm.calls[1][1]['response_format'] == llm.calls[0][1]['response_format']
    assert payload(llm, 1)['errors'][0]['stage'] == 'schema'


def test_enabled_feedback_cannot_override_original_measure_intent(tiny_sem):
    llm = ScriptedPlanner([(GOOD_REPLY, 'stop')] * 3)
    q = {**Q, 'question': 'Tháng này có bao nhiêu đơn?'}
    rec = _pipe(tiny_sem, llm).run_sample(q, 0, enabled())
    assert rec['status'] == 'intent_conflict' and rec['answer'] is None
    assert payload(llm, 2)['errors'][0]['stage'] == 'intent'


def test_enabled_feedback_cannot_turn_unknown_source_fact_into_absence(tiny_sem, monkeypatch):
    import src.plan.pipeline as pipeline
    calls = []
    def verify(*a, **kw):
        calls.append((a, kw))
        return {'decision': 'unknown', 'reason': 'synthetic_unknown', 'fact': 'customer_group'}
    monkeypatch.setattr(pipeline, 'verify_source_fact', verify)
    llm = ScriptedPlanner([reply({'type': 'unanswerable', 'fact': 'customer_group'})] * 3)
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, enabled(source_fact_checks=True))
    assert rec['status'] == 'failed' and rec['answer'] is None and len(calls) == 3
    assert payload(llm, 2)['errors'][0]['stage'] == 'source'


def test_large_validator_diagnostic_is_bounded_as_valid_json_data():
    candidate = {'type': 'number', 'measure': 'revenue'}
    diagnostic = repair_diagnostic('schema', 'é\U0001f680' * 1000, candidate)
    assert len(diagnostic['message'].encode('utf-8')) <= 512
    assert diagnostic['truncated'] is True and len(diagnostic['sha256']) == 64
    message = repair_context_message([diagnostic], candidate)
    raw = message['content'].split(MARKER, 1)[1]
    assert len(raw.encode('ascii')) <= 8192
    data = json.loads(raw)
    assert data['errors'][0]['message'] == diagnostic['message']
    assert data['errors'][0]['occurrences'] == [
        {'attempt_index': None, 'candidate_sha256': diagnostic['candidate_sha256']}]


@pytest.mark.parametrize('checks', [False, True])
@pytest.mark.parametrize('structured', [False, True])
def test_disabled_feedback_preserves_legacy_repair_contract(tiny_sem, checks, structured):
    bad = json.dumps({'type': 'number', 'measure': 'revenue', 'where': {}})
    good = json.dumps({'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}})
    replies = [(bad, 'stop'), (good, 'stop')] if structured else [('```json\n' + bad + '\n```', 'stop'), (GOOD_REPLY, 'stop')]
    llm = ScriptedPlanner(replies)
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, PlanConfig(intent_checks=checks, structured_output=structured))
    assert rec['status'] == 'answered' and len(llm.calls) == 2
    expected = llm.calls[0][0] + ([repair_message('where must be a list', structured_output=structured,
        question=Q['question'], as_of=Q['as_of_date'])] if checks else [
        {'role': 'assistant', 'content': replies[0][0]},
        repair_message('where must be a list', structured_output=structured)])
    assert llm.calls[1][0] == expected and llm.calls[1][1] == llm.calls[0][1]
    if not checks:
        gated = ScriptedPlanner(replies)
        assert _pipe(tiny_sem, gated).run_sample(Q, 0, PlanConfig(repair_context=True, structured_output=structured)) == rec
        assert gated.calls == llm.calls


@pytest.mark.parametrize('structured', [False, True])
@pytest.mark.parametrize('question', [None, 'Tháng này, doanh thu "A"?'])
def test_original_repair_message_preserves_exact_legacy_text(structured, question):
    form = 'one bare JSON object' if structured else 'one ```json block'
    content = f'The plan failed: where must be a list. Return a corrected plan in {form}.'
    if question is not None:
        content += ('\nOriginal question: ' + json.dumps(question, ensure_ascii=False) +
                    '\nAs-of date: 2026-06-15' +
                    '\nCorrect the plan for this original question and the independently established evidence. '
                    'A failed lookup does not authorize a different entity or an extra filter. '
                    'If the requested identity cannot be resolved, return unsupported.')
    assert repair_message('where must be a list', structured_output=structured, question=question,
                          as_of='2026-06-15') == {'role': 'user', 'content': content}
