"""Fictional source identities and dates; no benchmark text or target answers."""
from copy import deepcopy

import pytest

from src.plan.intent import question_evidence, check_intent, validate_evidence
from src.plan.names import NameIndex, RAW
from src.plan.scope import check_scope


PROFILE = {
    'fields': ['table'], 'measures': ['revenue', 'order_count'],
    'source_errors': [], 'unmatched_declared_sources': [],
    'source_bindings': [{'table': 'fictional_orders', 'roles': {'ref': 'order_id', 'desk': 'table'},
        'source_identities': [{'extracted': 'fictional.csv', 'declared': 'fictional.csv',
                              'identity': 'fictional.csv', 'transform': 'exact'}]}],
}


def index():
    pairs = {r: [] for r in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}
    pairs['table'] = [(n, n) for n in ('2', '9', '27', '36', '2036')]
    result = NameIndex(pairs, set(), set())
    result.staff_aliases = {}
    return result


def contract(question, names=None):
    return question_evidence(question, names or index(), PROFILE, as_of='2036-09-30')


@pytest.mark.parametrize('question', [
    '9/36 doanh thu ca sáng bao nhiêu?',
    'Doanh thu tháng 9/2036 bao nhiêu?',
    'Ngày 27/9/2036 doanh thu bao nhiêu?',
])
def test_temporal_digits_do_not_prove_table_identity_or_authorize_filter(question):
    names = index()
    proof = contract(question, names)
    assert proof['fields']['period']['state'] == 'known'
    assert proof['fields']['entities']['state'] == 'unknown'
    plan = {'type': 'number', 'measure': 'revenue',
            'period': proof['fields']['period']['value'], 'where': [{'field': 'table', 'value': '9'}]}
    findings = check_scope(plan, question, names, deterministic_intent=proof)
    assert any(f['field'] == 'table' and f['state'] == 'contradiction' for f in findings)


@pytest.mark.parametrize('question', [
    'Doanh thu bàn 9 tháng 2/2036 bao nhiêu?',
    '9/36 doanh thu bàn 9 bao nhiêu?',
    'Doanh thu bàn 9 bao nhiêu?',
])
def test_independent_numeric_table_identity_remains_grounded(question):
    names = index()
    proof = contract(question, names)
    assert proof['fields']['entities']['value'] == [{'value': '9', 'role': 'table'}]
    plan = {'type': 'number', 'measure': 'revenue', 'where': [{'field': 'table', 'value': '9'}]}
    assert not check_scope(plan, question, names, deterministic_intent=proof)


def test_scope_cannot_ground_numeric_table_from_known_date_even_if_plan_is_valid():
    question = '9/36 doanh thu bao nhiêu?'
    proof = contract(question)
    plan = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2036-09'},
            'where': [{'field': 'table', 'value': '9'}]}
    assert check_scope(plan, question, index(), deterministic_intent=proof)


@pytest.mark.parametrize('label', ['Đợt 9/36', 'Dot 9/36'])
def test_period_mask_does_not_remove_full_literal_item_scope_in_share(label):
    names = index()
    names.pairs['item'].append(('9', 'fictional-batch'))
    names.pairs['item'].append(('Đợt 9/36', 'fictional-batch'))
    question = f'Doanh thu mặt hàng {label} chiếm bao nhiêu phần trăm tổng doanh thu?'
    proof = contract(question, names)
    plan = {'type': 'percent', 'measure': 'revenue', 'compare': {'kind': 'share'}}
    assert check_scope(plan, question, names, deterministic_intent=proof)


def test_share_without_table_filter_does_not_invent_numeric_table_requirement():
    question = '9/36 doanh thu ca sáng chiếm bao nhiêu phần trăm tổng doanh thu?'
    proof = contract(question)
    plan = {'type': 'percent', 'measure': 'revenue',
            'where': [{'field': 'shift', 'value': 'morning'}], 'compare': {'kind': 'share'}}
    assert not check_scope(plan, question, index(), deterministic_intent=proof)


@pytest.mark.parametrize('mutation', ['model_origin', 'bad_span'])
def test_untrusted_or_corrupt_temporal_evidence_cannot_remove_literal_scope(mutation):
    question = '9/36 doanh thu bao nhiêu?'
    proof = contract(question)
    if mutation == 'model_origin':
        proof['origin'] = 'model'
    else:
        proof['fields']['period']['evidence'][0]['text'] = 'unrelated'
    plan = {'type': 'number', 'measure': 'revenue', 'where': [{'field': 'table', 'value': '9'}]}
    assert not check_scope(plan, question, index(), deterministic_intent=proof)


def test_unknown_period_does_not_erase_literal_entity_or_unknown_table_fallback():
    question = 'Doanh thu bàn chín bao nhiêu?'
    proof = contract(question)
    assert proof['fields']['period']['state'] == 'unknown'
    plan = {'type': 'number', 'measure': 'revenue', 'where': [{'field': 'table', 'value': '9'}]}
    assert not check_scope(plan, question, index(), deterministic_intent=proof)


@pytest.mark.parametrize('question', [
    'Tháng 2/2036 có bao nhiêu đh rồi?',
    'Thang 2/2036 co may o do roi?',
    'Tính tổng số đh rồi.',
    'Tháng 2/2036 có bao nhiêu đh rồi ?',
])
def test_terminal_discourse_retains_explicit_count_and_rejects_revenue(question):
    names = index()
    proof = contract(question, names)
    assert proof['fields']['measure']['state'] == 'known'
    assert proof['fields']['measure']['value'] == 'order_count'
    assert all(question[e['start']:e['end']] == e['text'] for e in proof['fields']['measure']['evidence'])
    assert validate_evidence(question, proof, names=names, profile=PROFILE)['fields']['measure'] == proof['fields']['measure']
    assert any(f['field'] == 'measure' and f['state'] == 'contradiction' for f in
               check_intent({'type': 'number', 'measure': 'revenue'}, proof))


@pytest.mark.parametrize('question', [
    'Tháng 2/2036 có bao nhiêu đh hủy rồi?',
    'Tháng 2/2036 có bao nhiêu đh trả lại rồi?',
    'Tháng 2/2036 có bao nhiêu đh đang giao rồi?',
    'Tháng 2/2036 có bao nhiêu đh hoàn thành rồi?',
    'Tháng 2/2036 có bao nhiêu đh đã trả rồi?',
    'Có bao nhiêu đh tháng 2/2036 rồi?',
    'Không hỏi có bao nhiêu đh rồi?',
    'Có bao nhiêu đh rồi bao nhiêu khách?',
    'Có bao nhiêu đh rồi? Liệt kê khách.',
    'Ghi lại cụm "bao nhiêu đh rồi".',
    'Có bao nhiêu đh rồi và bao nhiêu khách?',
])
def test_status_negation_compound_and_quoted_requests_remain_unknown(question):
    assert contract(question)['fields']['measure']['state'] == 'unknown'


def test_discourse_change_preserves_source_collision_guard():
    names = index()
    names.pairs['item'].append(('ĐH', 'fictional-sku'))
    assert contract('Có bao nhiêu đh rồi?', names)['fields']['measure']['state'] == 'unknown'


def test_dirty_source_stays_unknown_for_discourse_count():
    profile = deepcopy(PROFILE)
    profile['source_errors'] = ['fictional unreadable source']
    proof = question_evidence('Có bao nhiêu đh rồi?', index(), profile)
    assert proof['fields']['measure']['state'] == 'unknown'
