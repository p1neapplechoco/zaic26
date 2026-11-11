"""Fictional2033 relative-month contracts; no benchmark questions or labels."""
from copy import deepcopy
import unicodedata

import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex, RAW
from src.plan.schema import validate

ASOF = '2033-08-18'
PROFILE = {
    'fields': ['item', 'customer', 'staff'], 'measures': ['revenue', 'order_count', 'debt_collected'],
    'source_errors': [], 'unmatched_declared_sources': [],
    'source_bindings': [{'table': 'fictional_sales', 'source_identities': [
        {'extracted': 'fictional_sales.csv', 'transform': 'exact'}],
        'roles': {'date': 'date', 'label': 'item_name', 'buyer': 'customer_name'}}],
}


def names():
    pairs = {role: [] for role in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}
    pairs.update(item=[('Nexa', 'nexa')], customer=[('Lumen', 'lumen')], staff=[('Sora', 'sora')])
    index = NameIndex(pairs, {'lumen'}, set())
    index.staff_aliases = {}
    return index


def evidence(question='Doanh thu th nay là bao nhiêu?', *, index=None, profile=None):
    return question_evidence(question, names() if index is None else index,
                             PROFILE if profile is None else profile, as_of=ASOF)


def period(question='Doanh thu th nay là bao nhiêu?', **kwargs):
    return evidence(question, **kwargs)['fields']['period']


def period_conflicts(plan, contract):
    return [f for f in check_intent(plan, contract, as_of=ASOF)
            if f['field'] == 'period' and f['state'] == 'contradiction']


@pytest.mark.parametrize('question', [
    'Doanh thu th nay là bao nhiêu?',
    'TH nay tổng doanh thu là bao nhiêu?',
    'Th này khách trả nợ được bao nhiêu tiền?',
    'Trong th nay, doanh thu là bao nhiêu?',
    'Doanh thu trong th\tnay là bao nhiêu?',
    'Cho biết doanh thu th nay.',
    'Th nay bán được bao nhiêu đơn?',
])
def test_explicit_temporal_short_month_binds_with_original_spans(question):
    contract = evidence(question)
    entry = contract['fields']['period']
    assert entry['state'] == 'known' and entry['value'] == {'kind': 'this_month'}
    assert len(entry['evidence']) == 1
    span = entry['evidence'][0]
    assert question[span['start']:span['end']] == span['text']
    assert span['text'].lower().replace('\t', ' ') in {'th nay', 'th này'}
    assert validate_evidence(question, contract, names=names(), profile=PROFILE)['fields']['period'] == entry


def test_short_relative_month_rejects_today_and_wrong_month_but_accepts_resolved_month():
    contract = evidence()
    for scope in [{'kind': 'this_month'}, {'kind': 'month', 'month': '2033-08'}]:
        plan = {'type': 'number', 'measure': 'revenue', 'period': scope}
        validate(plan)
        assert not period_conflicts(plan, contract)
    for scope in [{'kind': 'today'}, {'kind': 'month', 'month': '2033-07'},
                  {'kind': 'day', 'date': '2033-08-18'}, {'kind': 'quarter', 'q': 3, 'year': 2033}]:
        plan = {'type': 'number', 'measure': 'revenue', 'period': scope}
        validate(plan)
        assert period_conflicts(plan, contract)


@pytest.mark.parametrize('case', ['none', 'missing_role', 'staff_aliases', 'ckeys', 'pmc'])
def test_incomplete_identity_inventory_does_not_prove_short_month(case):
    index = names()
    if case == 'none':
        assert question_evidence('Doanh thu th nay là bao nhiêu?', None, PROFILE)['fields']['period']['state'] == 'unknown'
        return
    if case == 'missing_role': index.pairs.pop('ingredient')
    else: delattr(index, case)
    assert period(index=index)['state'] == 'unknown'


@pytest.mark.parametrize('update', [
    {'source_errors': ['fictional unreadable source']},
    {'unmatched_declared_sources': ['fictional_missing.csv']},
    {'source_bindings': []},
    {'source_bindings': [{'source_identities': [], 'roles': {'date': 'date'}}]},
])
def test_source_uncertainty_withholds_only_new_alias(update):
    profile = deepcopy(PROFILE); profile.update(update)
    assert period(profile=profile)['state'] == 'unknown'
    assert period('Doanh thu tháng 8/2033?', profile=profile)['value'] == {'kind': 'month', 'month': '2033-08'}


@pytest.mark.parametrize('role,label,mention', [
    ('item', 'Th Nay', 'th nay'), ('brand', 'Th-Nay', 'th nay'),
    ('job', 'Th Nay Plus', 'th nay plus'), ('model', 'THNay', 'th nay'),
    ('model', 'THNay-1', 'th nay-1'), ('item', 'TH_Nay', 'th nay'),
    ('customer', 'Th Nay - 0907654321', 'th nay'),
])
def test_source_identity_overlapping_short_month_is_not_a_temporal_fact(role, label, mention):
    index = names(); index.pairs[role].append((label, 'fictional-key'))
    assert period(f'Doanh thu {mention} là bao nhiêu?', index=index)['state'] == 'unknown'


@pytest.mark.parametrize('store', ['ckeys', 'pmc', 'staff_aliases'])
def test_source_aliases_outside_pairs_also_protect_identity(store):
    index = names()
    if store == 'staff_aliases': index.staff_aliases['Th Nay'] = ['sora']
    else: getattr(index, store).add('th nay')
    assert period(index=index)['state'] == 'unknown'


def test_unrelated_and_longer_source_labels_do_not_blanket_disable_alias():
    index = names(); index.pairs['model'].extend([('Nebula200', 'nebula'), ('THNay-7', 'future')])
    assert period(index=index)['value'] == {'kind': 'this_month'}


@pytest.mark.parametrize('question', [
    'Doanh thu "th nay" là bao nhiêu?', 'Doanh thu “th nay” là bao nhiêu?',
    "Doanh thu 'th nay' là bao nhiêu?", 'Doanh thu ‘th nay’ là bao nhiêu?',
    'Doanh thu `th nay` là bao nhiêu?', 'Doanh thu «th nay» là bao nhiêu?',
    'Cụm th nay có nghĩa là gì?', 'Th nay là mã gì?', 'Th nay là ai?',
    'Khách th nay mua bao nhiêu?', 'Mặt hàng th nay bán được bao nhiêu?',
    'Ghi chú th nay doanh thu là bao nhiêu?',
    'Không tính th nay doanh thu là bao nhiêu?', 'Đừng tính th nay doanh thu là bao nhiêu?',
    'Nếu th nay doanh thu là bao nhiêu?', 'Từ th nay doanh thu là bao nhiêu?',
    'Doanh thu đến hết th nay là bao nhiêu?',
    'Doanh thu th nay theo năm tài chính là bao nhiêu?', 'Doanh thu th nay fiscal là bao nhiêu?',
    'Doanh thu th nay tính theo niên độ riêng là bao nhiêu?',
    'Th nay là tháng thứ ba của năm tài khóa?',
    'Doanh thu th nay theo chu kỳ kế toán?',
    'Doanh thu th nay theo âm lịch là bao nhiêu?',
    'Doanh thu th nay theo lịch âm là bao nhiêu?',
    'Doanh thu th nay 2034 là bao nhiêu?',
    'Doanh thu th nay 2134 là bao nhiêu?',
    'Th nay, 2134 doanh thu là bao nhiêu?',
    'Doanh thu th nay - 2134 là bao nhiêu?',
    'Doanh thu th nay: 2134 là bao nhiêu?',
    'Doanh thu th nay / 2134 là bao nhiêu?',
    'Doanh thu th nay, (2134) là bao nhiêu?',
    'Th nay Nexa nhận hàng, doanh thu là bao nhiêu?',
    'Th nay nghĩa gì?', 'Th nay là thương hiệu nào?',
    'Th nay doanh thu? Th nay số đơn?', 'Doanh thu th nay so với th trước?',
    'Doanh thu th nay trong 7 ngày gần nhất?',
    'Doanh thu thnay là bao nhiêu?', 'Doanh thu th trước là bao nhiêu?',
])
def test_ambiguous_or_non_temporal_short_form_stays_unknown(question):
    assert period(question)['state'] == 'unknown'


@pytest.mark.parametrize('question,expected', [
    ('Doanh thu th7/33?', {'kind': 'month', 'month': '2033-07'}),
    ('Doanh thu th 7/33?', {'kind': 'month', 'month': '2033-07'}),
    ('Doanh thu Q3/33?', {'kind': 'quarter', 'q': 3, 'year': 2033}),
    ('Doanh thu ngày 7/8/2033?', {'kind': 'day', 'date': '2033-08-07'}),
    ('Mặt hàng "Th Nay" tháng 7/2033 có doanh thu bao nhiêu?', {'kind': 'month', 'month': '2033-07'}),
    ('Không tính th nay; doanh thu hôm qua là bao nhiêu?', {'kind': 'yesterday'}),
    ('Doanh thu th nay và quý 2/2033?', {'kind': 'quarter', 'q': 2, 'year': 2033}),
])
def test_established_period_contracts_are_preserved(question, expected):
    assert period(question)['value'] == expected


def test_amount_after_threshold_does_not_become_an_adjacent_year_modifier():
    assert period('Doanh thu th nay trên 2134 đồng là bao nhiêu?')['value'] == {'kind': 'this_month'}


def test_unicode_length_change_keeps_offsets_unknown():
    question = unicodedata.normalize('NFD', 'Doanh thu th này là bao nhiêu?')
    assert period(question)['state'] == 'unknown'
