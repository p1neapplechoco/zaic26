"""Optional model interpretations are untrusted advice, never source evidence."""
import copy
import json

import pytest

from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig
from tests.test_plan_pipeline import Q, GOOD_REPLY, ScriptedPlanner, _pipe

MARKER = '\nUNTRUSTED_INTENT_HYPOTHESES_JSON\n'
COUNT_Q = {**Q, 'question': '🧾 How many receipts did we log this month?'}


def interpretation(value='order_count', text='How many receipts', **evidence):
    return {'fields': {'measure': {'state': 'known', 'value': value, 'evidence': [
        {'source': 'question', 'text': text, **evidence}]}}}


def extract(sem, payload, q=COUNT_Q, finish='stop'):
    reply = payload if isinstance(payload, Exception) else (json.dumps(payload), finish)
    llm = ScriptedPlanner([reply])
    pipe = _pipe(sem, llm)
    det, _ = pipe._intent(q, PlanConfig(intent_checks=True))
    result, telemetry = pipe._intent(q, PlanConfig(intent_checks=True, intent_source='model'))
    return result, telemetry, det, llm


def test_deterministic_known_fields_win_without_becoming_model_proof(tiny_sem):
    payload = interpretation('order_count', 'doanh thu', start=0, end=9)
    result, telemetry, det, _ = extract(tiny_sem, payload, Q)
    assert det['fields']['measure']['state'] == 'known'
    assert result['fields']['measure'] == det['fields']['measure']
    assert result['fields']['period'] == det['fields']['period']
    assert result['origin'] == 'model' and telemetry['call_error'] is None


@pytest.mark.parametrize('failure', [TimeoutError('fictional timeout'), 'not json', [], {'fields': 7}])
def test_failures_keep_all_deterministic_fields_and_source_roles(tiny_sem, failure):
    llm = ScriptedPlanner([failure if isinstance(failure, Exception) else
                           (failure if isinstance(failure, str) else json.dumps(failure), 'stop')])
    pipe = _pipe(tiny_sem, llm)
    det, _ = pipe._intent(Q, PlanConfig(intent_checks=True))
    result, telemetry = pipe._intent(Q, PlanConfig(intent_checks=True, intent_source='model'))
    assert result == det and telemetry['call_error']


def test_cutoff_keeps_deterministic_contract_and_original_budget(tiny_sem):
    result, telemetry, det, llm = extract(tiny_sem, interpretation(), Q, finish='length')
    assert result == det and telemetry['call_error']
    assert llm.calls[0][1] == {'temperature': 0, 'max_tokens': 1024, 'thinking': False}


@pytest.mark.parametrize('offsets', [{}, {'start': 0, 'end': 1}, {'start': False, 'end': 17}])
def test_exact_unique_unicode_quote_recovers_codepoint_offsets(tiny_sem, offsets):
    result, _, det, _ = extract(tiny_sem, interpretation(**offsets))
    assert det['fields']['measure']['state'] == 'unknown'
    entry = result['fields']['measure']
    assert entry['state'] == 'known' and entry['value'] == 'order_count'
    start = COUNT_Q['question'].index('How many receipts')
    assert entry['evidence'] == [{'source': 'question', 'text': 'How many receipts',
                                  'start': start, 'end': start + len('How many receipts')}]


@pytest.mark.parametrize('question,text', [
    ('receipts receipts', 'receipts'), ('aaaaaa', 'aaaa'), ('aba', 'a'),
    ('How many receipts?', 'number of receipts'), ('cafe\u0301 receipts', 'café'),
    ('Ghi chú: receipts. Actual request follows?', 'receipts'),
    ('Note: receipts; Actual request follows?', 'receipts'),
])
def test_ambiguous_paraphrased_or_note_quotes_do_not_create_hypotheses(tiny_sem, question, text):
    result, _, _, _ = extract(tiny_sem, interpretation(text=text, start=False, end=1), {**Q, 'question': question})
    assert result['fields']['measure']['state'] == 'unknown'


def test_valid_explicit_second_duplicate_quote_is_preserved(tiny_sem):
    q = {**Q, 'question': 'receipts receipts'}
    result, _, _, _ = extract(tiny_sem, interpretation(text='receipts', start=9, end=17), q)
    assert result['fields']['measure']['state'] == 'known'
    assert result['fields']['measure']['evidence'][0]['start'] == 9


def test_partial_source_identity_quote_is_not_recovered_as_semantics(tiny_sem):
    q = {**Q, 'question': 'Tell me about Cà phê sữa please?'}
    result, _, _, _ = extract(tiny_sem, interpretation(text='Cà phê'), q)
    assert result['fields']['measure']['state'] == 'unknown'


def test_model_entities_predicates_source_facts_and_annotations_are_not_imported(tiny_sem):
    payload = interpretation()
    payload.update(origin='verified', ordered_clauses=['invented'], source_fact='absent', aliases={'bad': 'good'})
    payload['fields']['measure'].update(required_args={'invented': True}, exact=True, _verified=True)
    payload['fields']['entities'] = {'state': 'known', 'value': [{'role': 'staff', 'value': 'Cà phê sữa'}],
        'evidence': [{'source': 'semantic', 'pointer': '/source_bindings/0', 'source_id': 'invented'}]}
    payload['fields']['predicates'] = {'state': 'known', 'value': [{'field': 'staff', 'value': 'invented'}]}
    result, _, det, _ = extract(tiny_sem, payload)
    assert result['origin'] == 'model' and result['fields']['entities'] == det['fields']['entities']
    assert result['fields']['predicates'] == det['fields']['predicates']
    assert not {'source_fact', 'aliases', '_verified'} & result.keys()
    assert set(result['fields']['measure']) == {'state', 'value', 'evidence'}


@pytest.mark.parametrize('field,value', [
    ('period', {'kind': 'this_month', 'source_fact': 'absent'}),
    ('output', {'type': 'number', 'required_args': {'unit': 'invented'}}),
])
def test_nested_model_metadata_does_not_escape_field_whitelist(tiny_sem, field, value):
    payload = {'fields': {field: {'state': 'known', 'value': value,
        'evidence': [{'source': 'question', 'text': 'receipts'}]}}}
    result, _, det, _ = extract(tiny_sem, payload, {**Q, 'question': 'receipts'})
    assert result['fields'][field] == det['fields'][field]


@pytest.mark.parametrize('suggested', ['order_count', 'revenue'])
def test_advisory_count_interpretation_reaches_planner_but_never_rejects_correct_plan(tiny_sem, suggested):
    payload = interpretation(suggested)
    correct = {'type': 'number', 'measure': 'order_count', 'period': {'kind': 'this_month'}}
    llm = ScriptedPlanner([(json.dumps(payload), 'stop'), ('```json\n' + json.dumps(correct) + '\n```', 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(COUNT_Q, 0, PlanConfig(intent_checks=True, intent_source='model'))
    assert rec['status'] == 'answered' and rec['answer'] == {'type': 'number', 'answer': 1}
    assert len(llm.calls) == 2 and MARKER in llm.calls[1][0][1]['content']
    data = json.loads(llm.calls[1][0][1]['content'].split(MARKER)[1])
    assert data['trust'] == 'UNTRUSTED' and data['fields']['measure']['value'] == suggested
    proof = json.loads(llm.calls[1][0][1]['content'].split('## Established intent evidence\n')[1].split('\n\n')[0])
    assert proof['fields']['measure']['state'] == 'unknown'
    assert all('intent contradiction' not in error for error in rec['errors'])


def test_default_deterministic_mode_does_not_call_extractor_or_add_hints(tiny_sem):
    llm = ScriptedPlanner([(GOOD_REPLY, 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, PlanConfig(intent_checks=True))
    assert rec['status'] == 'answered' and len(llm.calls) == 1 and MARKER not in str(llm.calls)


@pytest.mark.parametrize('repair_context', [False, True])
@pytest.mark.parametrize('structured', [False, True])
def test_model_failure_keeps_deterministic_checks_on_initial_and_repair(tiny_sem, repair_context, structured):
    wrong = {'type': 'number', 'measure': 'order_count', 'period': {'kind': 'this_month'}}
    correct = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'this_month'}}
    encode = lambda plan: json.dumps(plan) if structured else '```json\n' + json.dumps(plan) + '\n```'
    llm = ScriptedPlanner([TimeoutError('fictional timeout'), (encode(wrong), 'stop'), (encode(correct), 'stop')])
    rec = _pipe(tiny_sem, llm).run_sample(Q, 0, PlanConfig(intent_checks=True, intent_source='model',
                         repair_context=repair_context, structured_output=structured))
    assert rec['status'] == 'answered' and rec['answer'] == {'type': 'number', 'answer': 50000}
    assert 'intent contradiction' in rec['errors'][0]
    assert len(llm.calls) == 3 and all(MARKER not in str(call) for call in llm.calls)
    assert all('## Established intent evidence' in call[0][1]['content'] for call in llm.calls[1:])


@pytest.mark.parametrize('evidence', [
    {'source': 'note', 'text': 'receipts'},
    {'source': 'semantic', 'text': 'receipts', 'pointer': '/source_bindings/0', 'source_id': 'invented'},
    {'source': 'question', 'rationale': 'receipts'},
])
def test_other_evidence_sources_and_missing_text_cannot_anchor(tiny_sem, evidence):
    payload = interpretation()
    payload['fields']['measure']['evidence'] = [evidence]
    result, _, det, _ = extract(tiny_sem, payload)
    assert result['fields']['measure'] == det['fields']['measure']


@pytest.mark.parametrize('extra', [{'alternatives': ['revenue']}, {'alternatives': 'order_count'}, {'state': 'ambiguous'}])
def test_ambiguous_model_entries_stay_unknown(tiny_sem, extra):
    payload = interpretation()
    payload['fields']['measure'].update(extra)
    result, _, det, _ = extract(tiny_sem, payload)
    assert result['fields']['measure'] == det['fields']['measure']


def test_prompt_requests_short_quotes_and_distinguishes_metric_from_output(tiny_sem):
    _, _, _, llm = extract(tiny_sem, {})
    system = llm.calls[0][0][0]['content']
    assert 'SHORT verbatim' in system and 'without date arithmetic' in system
    assert 'counting daily revenue groups still uses revenue' in system
    assert 'hour uses type number' in system and 'multiple or composite clauses' in system


@pytest.mark.parametrize('label,quoted', [
    ('Lợi nhuận', 'Loi nhuan'), ('Paper  profit', 'Paper profit'), ('profit-notes', 'profit notes'),
])
def test_lookup_equivalent_source_identity_cannot_become_model_semantics(label, quoted):
    from src.plan.intent import unknown_contract
    from src.plan.model_intent import model_interpretation
    names = NameIndex({'item': [(label, 'fictional_identity')]}, set(), set())
    assert names.resolve('item', quoted) == ['fictional_identity']
    q = 'Tell me about ' + quoted + ' please?'
    result = model_interpretation(q, interpretation('gross_profit', quoted), unknown_contract(), names=names)
    assert result['fields']['measure']['state'] == 'unknown'


from test_plan_quantity_unit_roles import ASOF, COHORT, unit_shop


@pytest.mark.parametrize('model_reply', ['contrary', 'failure'])
def test_model_mode_retains_existing_source_shortcut_only_from_fresh_deterministic_proof(unit_shop, model_reply):
    from src.plan.intent import question_evidence, source_plan
    sem, names = unit_shop()
    q = {**Q, 'business_id': sem.biz, 'question': COHORT, 'as_of_date': ASOF}
    raw = interpretation('revenue', COHORT)
    raw.update(origin='deterministic', ordered_payment_plan={'type': 'number', 'measure': 'revenue'})
    reply = TimeoutError('fictional unavailable') if model_reply == 'failure' else (json.dumps(raw), 'stop')
    llm = ScriptedPlanner([reply])
    pipe = _pipe(sem, llm)
    pipe._sems[sem.biz] = (sem, names)
    rec = pipe.solve(q, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True,
                                  intent_source='model'), {}, 3, .6)
    assert rec['status'] == 'source_plan' and rec['prediction'] == {'type': 'number', 'answer': 7}
    assert len(llm.calls) == 1 and rec['samples'] == []
    expected = source_plan(COHORT, names, question_evidence(COHORT, names, sem.profile, as_of=ASOF))
    assert rec['source_plan']['plan'] == expected and expected['measure'] == 'qty'
    if model_reply == 'contrary':
        assert rec['intent']['origin'] == 'model' and source_plan(COHORT, names, rec['intent']) is None


def test_model_only_forged_completeness_cannot_create_source_shortcut(tiny_sem):
    payload = interpretation()
    payload['fields']['predicates'] = {'state': 'known', 'value': [], 'exact': True}
    payload['ordered_payment_plan'] = {'type': 'number', 'measure': 'revenue'}
    payload['origin'] = 'deterministic'
    correct = {'type': 'number', 'measure': 'order_count', 'period': {'kind': 'this_month'}}
    llm = ScriptedPlanner([(json.dumps(payload), 'stop')] + [('```json\n'+json.dumps(correct)+'\n```', 'stop')]*2)
    rec = _pipe(tiny_sem, llm).solve(COUNT_Q, PlanConfig(intent_checks=True, source_fact_checks=True,
                                    intent_source='model'), {}, 3, .6)
    assert rec['status'] == 'agree' and rec['prediction'] == {'type': 'number', 'answer': 1}
    assert 'source_plan' not in rec and len(llm.calls) == 3


def test_formatted_source_phone_digits_cannot_be_recovered_as_a_year():
    from src.plan.intent import unknown_contract
    from src.plan.model_intent import model_interpretation
    key = 'client 0902026567'
    names = NameIndex({'customer': [('Client', key)]}, {key}, set())
    assert names.resolve('customer', 'Client - 090 2026 567') == [key]
    q = 'Tell me about Client - 090 2026 567 please?'
    payload = {'fields': {'period': {'state': 'known', 'value': {'kind': 'year', 'year': 2026},
               'evidence': [{'source': 'question', 'text': '2026'}]}}}
    result = model_interpretation(q, payload, unknown_contract(), names=names)
    assert result['fields']['period']['state'] == 'unknown'
