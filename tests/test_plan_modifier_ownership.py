"""Fictional noisy modifiers may remove a shorter proof, never invent a new one."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.plan import intent, rules
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import PlanConfig, PlanPipeline

ASOF = '2048-09-21'


def context(label=None, role='item', incomplete=False):
    pairs = {r: [] for r in {*RAW, 'item', 'customer', 'job', 'payment_method'}}
    if label: pairs[role] = [(label, label)]
    names = NameIndex(pairs, set(), set()); names.staff_aliases = {}
    if incomplete: names.pairs.pop('ingredient')
    profile = {'measures': ['order_count', 'revenue', 'avg_order_value'], 'fields': ['item', 'customer'],
        'source_errors': [], 'unmatched_declared_sources': [], 'source_bindings': [
        {'table': 'fictional_orders', 'roles': {'Ref': 'order_id', 'Date': 'ordered_at', 'Total': 'order_total'},
         'source_identities': [{'declared': 'fictional.csv', 'extracted': 'fictional.csv', 'identity': 'fictional.csv', 'transform': 'exact'}]}]}
    return names, profile


def contract(question, ctx=None):
    return intent.question_evidence(question, *(context() if ctx is None else ctx), as_of=ASOF)


@pytest.mark.parametrize('marker,q,year', [('quys', 3, 2046), ('QUYS', 2, 2048), ('quys', 1, 2047)])
def test_noisy_quarter_cannot_certify_its_shorter_numeric_month(marker, q, year):
    question = f'Số đơn {marker} {q}/{year} là bao nhiêu?'; c = contract(question)
    assert c['fields']['period']['state'] == 'unknown'
    assert c['fields']['measure']['value'] == 'order_count'
    plan = {'type': 'number', 'measure': 'order_count', 'period': {'kind': 'quarter', 'q': q, 'year': year}}
    assert not any(f['field'] == 'period' and f['state'] == 'contradiction' for f in intent.check_intent(plan, c))
    assert intent.source_plan(question, context()[0], c) is None


@pytest.mark.parametrize('phrase', ['bình quaan mooix đơn', 'bình quân mooix đơn', 'bình quaan mỗi đơn', 'binh quaan mooix don'])
@pytest.mark.parametrize('year,month', [(2046, 8), (2048, 2)])
def test_local_noisy_average_withholds_total_without_binding_average(phrase, year, month):
    q = f'Tháng {month}/{year} doanh thu {phrase} là bao nhiêu?'; c = contract(q)
    assert c['fields']['measure']['state'] == 'unknown'
    assert c['fields']['period']['value'] == {'kind': 'month', 'month': f'{year}-{month:02}'}
    plan = {'type': 'number', 'measure': 'avg_order_value', 'period': c['fields']['period']['value']}
    assert not any(f['field'] == 'measure' and f['state'] == 'contradiction' for f in intent.check_intent(plan, c))
    assert intent.source_plan(q, context()[0], c) is None


@pytest.mark.parametrize('question,field,value', [
    ('Số đơn quý 3/2046 là bao nhiêu?', 'period', {'kind': 'quarter', 'q': 3, 'year': 2046}),
    ('Số đơn tháng 3/2046 là bao nhiêu?', 'period', {'kind': 'month', 'month': '2046-03'}),
    ('Số đơn 3/2046 là bao nhiêu?', 'period', {'kind': 'month', 'month': '2046-03'}),
    ('Tổng doanh thu tháng 3/2046 là bao nhiêu?', 'measure', 'revenue'),
])
def test_canonical_period_and_total_certificates_stay_known(question, field, value):
    assert contract(question)['fields'][field]['value'] == value


def test_canonical_average_stays_unknown_and_wrong_explicit_month_still_fails():
    assert contract('Tháng 3/2046 doanh thu bình quân mỗi đơn là bao nhiêu?')['fields']['measure']['state'] == 'unknown'
    c = contract('Số đơn tháng 3/2046 là bao nhiêu?')
    assert any(f['field'] == 'period' and f['state'] == 'contradiction' for f in intent.check_intent(
        {'type': 'number', 'measure': 'order_count', 'period': {'kind': 'month', 'month': '2046-04'}}, c))


@pytest.mark.parametrize('role', ['item', 'customer'])
def test_observed_modifier_like_operand_preserves_independent_base_fields(role):
    names, profile = context('Bình quaan mooix đơn', role)
    q = 'Tổng doanh thu tháng 3/2046 của Bình quaan mooix đơn là bao nhiêu?'
    c = contract(q, (names, profile)); assert c['fields']['measure']['value'] == 'revenue'
    c = contract('Số đơn Quys tháng 3/2046 là bao nhiêu?', context('Quys', role))
    assert c['fields']['period']['value'] == {'kind': 'month', 'month': '2046-03'}


def test_unquoted_full_name_is_ambiguous_but_detached_note_keeps_independent_total():
    q = 'Doanh thu Bình quaan mooix đơn tháng 3/2046 là bao nhiêu?'
    assert contract(q, context('Bình quaan mooix đơn', 'customer'))['fields']['measure']['state'] == 'unknown'
    q = 'Tổng doanh thu tháng 3/2046 là bao nhiêu? Ghi chú: "bình quaan mooix đơn".'
    assert contract(q)['fields']['measure']['value'] == 'revenue'


@pytest.mark.parametrize('observed', [True, False])
def test_immediate_quoted_phrase_needs_observed_whole_name_to_be_an_operand(observed):
    q = 'Doanh thu "Bình quaan mooix đơn" tháng 3/2046 là bao nhiêu?'
    c = contract(q, context('Bình quaan mooix đơn' if observed else None, 'customer'))
    assert c['fields']['measure']['state'] == ('known' if observed else 'unknown')
    if observed: assert c['fields']['measure']['value'] == 'revenue'


@pytest.mark.parametrize('origin', ['question', 'model', 'deterministic'])
def test_source_name_cannot_extend_beyond_the_quoted_operand(origin):
    q = 'Doanh thu "Bình quaan mooix đơn" tháng 3/2046 là bao nhiêu?'
    names, profile = context('Bình quaan mooix đơn tháng 3/2046', 'customer')
    if origin == 'question': c = contract(q, (names, profile))
    else:
        fake = intent.unknown_contract(origin)
        fake['fields']['measure'] = {'state': 'known', 'value': 'revenue',
            'evidence': [{'source': 'question', 'start': 0, 'end': 9, 'text': q[:9]}]}
        c = intent.validate_evidence(q, fake, origin=origin, names=names, profile=profile, as_of=ASOF)
    assert c['fields']['measure']['state'] == 'unknown'


@pytest.mark.parametrize('label,role,question,field', [
    ('Bình', 'customer', 'Doanh thu bình quaan mooix đơn tháng 3/2046 là bao nhiêu?', 'measure'),
    ('Thu', 'item', 'Doanh thu bình quaan mooix đơn tháng 3/2046 là bao nhiêu?', 'measure'),
    ('Quys', 'customer', 'Số đơn Quys 3/2046 là bao nhiêu?', 'period'),
])
def test_partial_or_ambiguous_name_does_not_restore_the_shorter_certificate(label, role, question, field):
    assert contract(question, context(label, role))['fields'][field]['state'] == 'unknown'


@pytest.mark.parametrize('q,field', [
    ('Số đơn quys 3/2046 là bao nhiêu?', 'period'),
    ('Doanh thu bình quaan mooix đơn tháng 3/2046 là bao nhiêu?', 'measure'),
])
def test_incomplete_inventory_cannot_strengthen_suspicious_shorter_proof(q, field):
    assert contract(q, context(incomplete=True))['fields'][field]['state'] == 'unknown'


def test_revalidation_cannot_restore_a_shorter_claim_from_a_literal_quote():
    for q, field, value, token in [
        ('Số đơn quys 3/2046 là bao nhiêu?', 'period', {'kind': 'month', 'month': '2046-03'}, '3/2046'),
        ('Doanh thu bình quaan mooix đơn tháng 3/2046 là bao nhiêu?', 'measure', 'revenue', 'Doanh thu'),
    ]:
        forged = intent.unknown_contract('model'); start = q.index(token)
        forged['fields'][field] = {'state': 'known', 'value': value,
            'evidence': [{'source': 'question', 'start': start, 'end': start+len(token), 'text': token}]}
        checked = intent.validate_evidence(q, forged, origin='model', names=context()[0], profile=context()[1], as_of=ASOF)
        assert checked['fields'][field]['state'] == 'unknown'


def test_real_pipeline_intent_consumer_uses_the_same_negative_proof_without_llm():
    names, profile = context(); sem = SimpleNamespace(profile=profile, status='ok')
    pipe = object.__new__(PlanPipeline); pipe._sem_names = lambda biz: (sem, names)
    pipe.rulebook = Path('data/train/rulebook.md').read_text(); pipe.comparisons = rules.enabled_comparisons(pipe.rulebook); pipe.cal = None
    class NoLLM:
        def chat(self, *a, **kw): raise AssertionError('deterministic contract must not select a model')
    pipe.llm = NoLLM()
    for text, field in [('Số đơn quys 3/2046 là bao nhiêu?', 'period'), ('Doanh thu bình quaan mooix đơn tháng 3/2046 là bao nhiêu?', 'measure')]:
        c, extraction = pipe._intent(dict(id='fictional', business_id='fictional_orders', question=text, as_of_date=ASOF), PlanConfig(intent_checks=True, extended_tools=True))
        assert extraction is None and c['fields'][field]['state'] == 'unknown'
