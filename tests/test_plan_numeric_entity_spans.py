"""Fictional structural numbers cannot supply unrelated source identities."""
from copy import deepcopy
import unicodedata

import pytest

from src.plan.intent import question_evidence
from src.plan.names import NameIndex, RAW
from src.plan.scope import check_scope


PROFILE = {
    'fields': ['table', 'item', 'customer'], 'measures': ['revenue', 'order_count'],
    'source_errors': [], 'unmatched_declared_sources': [],
    'source_bindings': [{'table': 'fixture_sales',
        'roles': {'desk': 'table', 'sku': 'item_name', 'buyer': 'customer_name'},
        'source_identities': [{'extracted': 'fixture.csv', 'declared': 'fixture.csv',
            'identity': 'fixture.csv', 'transform': 'exact'}]}],
}


def names(role='table', labels=('4', '7', '29', '2029')):
    pairs = {r: [] for r in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}
    pairs[role] = [(label, label) for label in labels]
    index = NameIndex(pairs, set(), set())
    index.staff_aliases = {}
    return index


def plan(role='table', value='7'):
    return {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'all'},
            'where': [{'field': role, 'value': value}]}


@pytest.mark.parametrize('question,label', [
    ('7/29 doanh thu ca sáng bao nhiêu?', '7'),
    ('Doanh thu tháng 7/2029 bao nhiêu?', '2029'),
    ('Doanh thu ngày 4/7/2029 bao nhiêu?', '4'),
    ('Ngày 2029-07-04 doanh thu bao nhiêu?', '2029'),
    ('Doanh thu 4.7.2029 bao nhiêu?', '4'),
    ('Top 4 khách mua nhiều tiền nhất là ai?', '4'),
    ('Liệt kê 4 khách mua nhiều tiền nhất.', '4'),
    ('Có 7 đơn bán hàng?', '7'),
    ('Doanh thu 7 ngày qua?', '7'),
    ('Doanh thu tăng 7%?', '7'),
    ('Có bao nhiêu ngày doanh thu >= 7?', '7'),
])
@pytest.mark.parametrize('repair', [False, True])
def test_date_rank_and_count_numbers_do_not_ground_a_table(question, label, repair):
    index = names()
    proof = question_evidence(question, index, PROFILE, as_of='2029-09-30')
    assert proof['fields']['entities']['state'] == 'unknown'
    previous = {'type': 'number', 'measure': 'revenue'} if repair else None
    findings = check_scope(plan(value=label), question, index, previous=previous,
                           deterministic_intent=proof)
    assert any(f['field'] == 'table' and f['state'] == 'contradiction' for f in findings)


@pytest.mark.parametrize('question', [
    'Doanh thu bàn 7 trong 4/2029 bao nhiêu?',
    'Doanh thu bàn7 trong 4/2029 bao nhiêu?',
    'Doanh thu BÀN   7 tháng 4 năm 2029 bao nhiêu?',
    '4/29 doanh thu bàn số 7 bao nhiêu?',
    'Doanh thu ban so 7 trong 4/2029 bao nhiêu?',
    'Doanh thu bàn7 tăng 7%?',
])
@pytest.mark.parametrize('form', ['NFC', 'NFD'])
def test_explicit_numeric_table_owns_its_number_beside_an_independent_date(question, form):
    question = unicodedata.normalize(form, question)
    index = names()
    proof = question_evidence(question, index, PROFILE, as_of='2029-09-30')
    assert proof['fields']['entities']['value'] == [{'value': '7', 'role': 'table'}]
    assert not check_scope(plan(), question, index, deterministic_intent=proof)
    assert not check_scope(plan(), question, index, previous=plan(), deterministic_intent=proof)


@pytest.mark.parametrize('role,label,question', [
    ('item', '7UP', 'Doanh thu mặt hàng 7UP tháng 4/2029?'),
    ('customer', 'C7', 'Doanh thu khách C7 tháng 4/2029?'),
    ('item', 'Đợt 7/29', 'Doanh thu mặt hàng Đợt 7/29?'),
    ('item', '7/29', 'Doanh thu mặt hàng "7/29"?'),
    ('customer', '7/29', "Doanh thu khách '7/29'?"),
    ('item', '7/29', 'Doanh thu mặt hàng “7/29”?'),
])
def test_whole_source_labels_survive_numeric_ownership_checks(role, label, question):
    index = names(role, (label,))
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': label, 'role': role}]
    assert not check_scope(plan(role, label), question, index, previous=plan(role, label),
                           deterministic_intent=proof)


def test_partial_numeric_table_is_not_proved_inside_a_whole_quoted_date_like_item():
    index = names()
    index.pairs['item'] = [('7/29', 'batch')]
    question = 'Doanh thu mặt hàng "7/29"?'
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': '7/29', 'role': 'item'}]
    assert check_scope(plan(), question, index, deterministic_intent=proof)


def test_structural_exclusion_does_not_depend_on_model_period_claims():
    question = '7/29 doanh thu bao nhiêu?'
    index = names()
    proof = question_evidence(question, index, PROFILE)
    changed = deepcopy(proof)
    changed['origin'] = 'model'
    changed['fields']['period'] = {'state': 'known', 'value': {'kind': 'all'}, 'evidence': []}
    assert check_scope(plan(), question, index, deterministic_intent=changed)


@pytest.mark.parametrize('role,label', [('customer', '701'), ('item', '0042')])
def test_unowned_numeric_source_identifiers_remain_literal(role, label):
    question = f'Doanh thu mã {label}?'
    index = names(role, (label,))
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': label, 'role': role}]
    assert not check_scope(plan(role, label), question, index,
                           previous={'type': 'number', 'measure': 'revenue'}, deterministic_intent=proof)


def test_share_does_not_reinterpret_a_temporal_numerator_after_punctuation_removal():
    question = '7/29 doanh thu ca sáng chiếm bao nhiêu phần trăm tổng doanh thu?'
    candidate = {'type': 'percent', 'measure': 'revenue',
                 'where': [{'field': 'shift', 'value': 'morning'}], 'compare': {'kind': 'share'}}
    index = names()
    assert not check_scope(candidate, question, index,
                           deterministic_intent=question_evidence(question, index, PROFILE))


def test_table_noun_prefix_cannot_take_digits_from_a_longer_alphanumeric_item():
    index = names()
    index.pairs['item'] = [('bàn7UP', 'fixture-drink')]
    question = 'Doanh thu mặt hàng bàn7UP?'
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': 'bàn7UP', 'role': 'item'}]
    assert check_scope(plan(), question, index, deterministic_intent=proof)


@pytest.mark.parametrize('compound', ['7/29', '7.29'])
@pytest.mark.parametrize('cue', ['bàn', 'bàn ', 'bàn "'])
def test_numeric_table_fragment_cannot_stand_for_a_compound_identity(compound, cue):
    ending = '"' if cue.endswith('"') else ''
    question = f'Doanh thu {cue}{compound}{ending}?'
    index = names(labels=('7', compound))
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': compound, 'role': 'table'}]
    assert check_scope(plan(value='7'), question, index, deterministic_intent=proof)
    assert not check_scope(plan(value=compound), question, index, deterministic_intent=proof)


@pytest.mark.parametrize('question', [
    'Doanh thu bàn7/29?', 'Doanh thu bàn 7/29?',
    'Doanh thu bàn7.29?', 'Doanh thu bàn "7.29"?',
])
def test_unobserved_compound_does_not_allow_an_arbitrary_known_numeric_table(question):
    index = names(labels=('7',))
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['state'] == 'unknown'
    assert check_scope(plan(), question, index, deterministic_intent=proof)
    assert check_scope(plan(), question, index, previous={'type': 'number', 'measure': 'revenue'},
                       deterministic_intent=proof)


@pytest.mark.parametrize('question', [
    'Doanh thu bàn7, tháng 7/2029?',
    'Doanh thu bàn7 tháng 7/2029?',
    'Doanh thu bàn 7 ngày 4/7/2029?',
])
def test_independent_date_does_not_turn_a_whole_numeric_table_into_a_fragment(question):
    index = names(labels=('7',))
    proof = question_evidence(question, index, PROFILE)
    assert proof['fields']['entities']['value'] == [{'value': '7', 'role': 'table'}]
    assert not check_scope(plan(), question, index, deterministic_intent=proof)
