"""Run in a fresh process against REQUEST_SOURCE; no real data/model is used."""
from copy import deepcopy
import os
from pathlib import Path
import sys

import pytest

SOURCE = Path(os.environ['REQUEST_SOURCE']).resolve()
sys.path.insert(0, str(SOURCE))
from src.plan import intent, scope
from src.plan.names import NameIndex, RAW

assert Path(intent.__file__).resolve().is_relative_to(SOURCE)

AS_OF = '2038-02-04'
PROFILE = {'fields': ['table', 'customer', 'item'],
    'measures': ['revenue', 'qty', 'order_count', 'import_total'],
    'source_errors': [], 'unmatched_declared_sources': [],
    'source_bindings': [{'table': 'fictional_events', 'roles': {'date': 'ordered_at',
        'id': 'order_id', 'amount': 'order_total', 'table': 'table'},
        'source_identities': [{'extracted': 'fictional.csv'}]}]}


def index():
    pairs = {role: [] for role in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}
    pairs['table'] = [('13', '13')]
    names = NameIndex(pairs, set(), set())
    names.staff_aliases = {}
    return names


def contract(question, names=None):
    return intent.question_evidence(question, names or index(), deepcopy(PROFILE), as_of=AS_OF)


def revenue(**changes):
    return {'type': 'number', 'measure': 'revenue',
        'period': {'kind': 'last_n_days', 'n': 13}, **changes}


def contradictions(plan, proof):
    return [f for f in intent.check_intent(plan, proof, as_of=AS_OF) if f['state'] == 'contradiction']


@pytest.mark.parametrize('question', [
    '13 ngày qua tính cả hôm nay doanh thu bao nhiêu?',
    'Doanh thu 13 ngày gần nhất là bao nhiêu?',
])
def test_rolling_request_replaces_unknown_with_the_supported_window(question):
    proof = contract(question)
    assert proof['fields']['period']['state'] == 'known'
    assert proof['fields']['period']['value'] == {'kind': 'last_n_days', 'n': 13}
    assert not contradictions(revenue(), proof)
    assert not contradictions(revenue(period={'kind': 'range', 'from': '2038-01-23', 'to': AS_OF}), proof)


@pytest.mark.parametrize('period', [
    {'kind': 'today'}, {'kind': 'all'}, {'kind': 'last_n_days', 'n': 12},
    {'kind': 'range', 'from': '2038-01-24', 'to': AS_OF},
])
def test_rolling_gate_rejects_competing_default_and_off_by_one_repairs(period):
    proof = contract('Doanh thu 13 ngày gần nhất là bao nhiêu?')
    assert any(f['field'] == 'period' for f in contradictions(revenue(period=period), proof))


def test_rolling_count_does_not_become_a_source_table_or_authorize_a_filter():
    question = 'Doanh thu 13 ngày gần nhất là bao nhiêu?'
    names = index()
    proof = contract(question, names)
    assert proof['fields']['entities']['state'] == 'unknown'
    filtered = revenue(where=[{'field': 'table', 'value': '13'}])
    assert scope.check_scope(filtered, question, names, deterministic_intent=proof)


def test_an_independently_written_table_survives_the_new_span_reservation():
    question = 'Doanh thu bàn 13 trong 13 ngày gần nhất là bao nhiêu?'
    names = index()
    proof = contract(question, names)
    assert proof['fields']['period']['state'] == 'known'
    assert proof['fields']['entities']['value'] == [{'value': '13', 'role': 'table'}]
    filtered = revenue(where=[{'field': 'table', 'value': '13'}])
    assert not scope.check_scope(filtered, question, names, deterministic_intent=proof)


@pytest.mark.parametrize('args', [None, {}, {'per_day': False}])
def test_explicit_total_accepts_default_and_false_daily_scaling(args):
    proof = contract('Tổng doanh thu tháng 1/2038 là bao nhiêu?')
    assert proof['fields']['statistic']['value'] == 'period_total'
    plan = revenue(period={'kind': 'month', 'month': '2038-01'})
    if args is not None:
        plan['args'] = args
    assert not contradictions(plan, proof)


def test_explicit_total_rejects_unsolicited_scaling_including_nested_comparison_operands():
    proof = contract('Tổng doanh thu tháng 1/2038 là bao nhiêu?')
    bad = revenue(period={'kind': 'month', 'month': '2038-01'}, args={'per_day': True})
    findings = contradictions(bad, proof)
    assert any(f['field'] == 'statistic' for f in findings)
    wrapped = {'type': 'list', 'items': [deepcopy(bad)]}
    assert any(f['field'] == 'statistic' and f['plan_path'] == '$.items[0]'
               for f in contradictions(wrapped, proof))
    wrapped = revenue(period={'kind': 'month', 'month': '2038-01'},
                      compare={'kind': 'diff', 'other': bad})
    assert any(f['field'] == 'statistic' and f['plan_path'] == '$.compare.other'
               for f in contradictions(wrapped, proof))


def test_model_annotations_cannot_manufacture_statistic_or_reserved_entity_spans():
    question = 'Doanh thu tháng 1/2038 là bao nhiêu?'
    raw = contract(question)
    raw['fields']['statistic'] = {'state': 'known', 'value': 'period_total', 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(question), 'text': question}]}
    raw['fields']['period'].update(rolling_request=True, owned_span={'start': 0, 'end': len(question)})
    checked = intent.validate_evidence(question, raw, origin='model', profile=deepcopy(PROFILE),
                                       names=index(), as_of=AS_OF)
    assert 'statistic' not in checked['fields']
    assert 'rolling_request' not in checked['fields']['period']
    assert 'owned_span' not in checked['fields']['period']


def test_known_proofs_are_rederived_even_if_raw_model_drops_or_reverses_them():
    question = 'Tổng doanh thu 13 ngày gần nhất là bao nhiêu?'
    raw = intent.unknown_contract('model')
    checked = intent.validate_evidence(question, raw, origin='model', profile=deepcopy(PROFILE),
                                       names=index(), as_of=AS_OF)
    assert checked['fields']['period']['value'] == {'kind': 'last_n_days', 'n': 13}
    assert checked['fields']['statistic']['value'] == 'period_total'
    assert contradictions(revenue(args={'per_day': True}), checked)


@pytest.mark.parametrize('question', [
    'Tổng doanh thu trung bình mỗi ngày tháng 1/2038 là bao nhiêu?',
    'Tổng doanh thu tháng 1/2038 và trung bình mỗi ngày là bao nhiêu?',
    'Doanh thu tháng 1/2038 là bao nhiêu?',
])
def test_unproved_or_mixed_statistic_has_no_new_field(question):
    assert 'statistic' not in contract(question)['fields']
