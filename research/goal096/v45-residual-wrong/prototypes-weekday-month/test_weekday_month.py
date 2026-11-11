"""Fictional 2049 request/calendar controls; no public requests or target answers."""
from copy import deepcopy
from pathlib import Path

import pandas as pd
import pytest

from src.plan import intent
from src.plan.intent import question_evidence, check_intent, validate_evidence, source_plan
from src.plan.names import NameIndex, RAW


AS_OF = '2049-08-19'
MONTH = {'kind': 'month', 'month': '2049-04'}
PROFILE = {'ticket_ledger': True, 'fields': ['weekday'],
           'measures': ['order_count', 'revenue'], 'source_errors': [], 'unmatched_declared_sources': [],
           'source_bindings': [{'table': 'fictional_tickets',
               'roles': {'record': 'order_id', 'at': 'ordered_at'}, 'source_identities': [{
                   'extracted': 'fictional.csv', 'declared': 'fictional.csv',
                   'identity': 'fictional.csv', 'transform': 'exact'}]}]}


def names():
    result = NameIndex({r: [] for r in set(RAW) | {'item', 'customer', 'job', 'payment_method'}}, set(), set())
    result.staff_aliases = {}
    return result


def calendar():
    dates = pd.date_range('2049-01-01', '2049-12-31')
    return pd.DataFrame({'date': dates, 'weekday': dates.day_of_week + 1})


def proof(question, *, index=None, profile=None, cal=None, as_of=AS_OF):
    return question_evidence(question, index or names(), PROFILE if profile is None else profile,
                             as_of=as_of, calendar=calendar() if cal is None else cal)


def request(day):
    return f'Trong tháng 4/2049, trung bình mỗi ngày {day} có bao nhiêu lượt xe?'


def plan(day, **changes):
    return {'type': 'number', 'measure': 'order_count', 'args': {'per_day': True},
            'period': MONTH, 'where': [{'field': 'weekday', 'value': day}], **changes}


def conflicts(value, contract):
    return [f for f in check_intent(value, contract, as_of=AS_OF, calendar=calendar()) if f['state'] == 'contradiction']


def test_isolated_import():
    assert Path(intent.__file__).resolve().parent.parent == Path(__file__).parent / 'src'


@pytest.mark.parametrize('day,iso', [
    ('thứ 2', 1), ('thứ Hai', 1), ('thu hai', 1),
    ('thứ 3', 2), ('thứ Ba', 2), ('thu ba', 2),
    ('thứ 4', 3), ('thứ Tư', 3), ('thu tu', 3),
    ('thứ 5', 4), ('thứ Năm', 4), ('thu nam', 4),
    ('thứ 6', 5), ('thứ Sáu', 5), ('thu sau', 5),
    ('thứ 7', 6), ('thứ Bảy', 6), ('thu bay', 6),
    ('Chủ nhật', 7), ('chu nhat', 7), ('CN', 7),
])
def test_vietnamese_weekday_maps_to_source_calendar_and_blocks_drift(day, iso):
    question = request(day)
    contract = proof(question)
    assert contract['fields']['predicates']['value'] == [{'field': 'weekday', 'value': iso}]
    assert contract['fields']['measure']['required_args'] == {'per_day': True}
    assert not conflicts(plan(iso), contract)
    assert conflicts(plan(iso % 7 + 1), contract)
    assert conflicts(plan(iso, args={}), contract)
    assert conflicts(plan(iso, where=[]), contract)
    for entry in contract['fields'].values():
        for evidence in entry['evidence']:
            if evidence.get('source') == 'question':
                assert question[evidence['start']:evidence['end']] == evidence['text']


def test_proof_is_rederived_and_model_cannot_forge_weekday_or_required_mean():
    question = request('thứ Ba')
    contract = proof(question)
    contract['origin'] = 'model'
    contract['fields']['predicates']['value'] = [{'field': 'weekday', 'value': 3}]
    contract['fields']['measure']['required_args'] = {'per_day': False}
    checked = validate_evidence(question, contract, names=names(), profile=PROFILE, calendar=calendar(), as_of=AS_OF)
    assert checked['fields']['predicates']['value'] == [{'field': 'weekday', 'value': 2}]
    assert checked['fields']['measure']['required_args'] == {'per_day': True}
    assert conflicts(plan(3), checked)


def test_source_plan_retains_required_mean_argument():
    question = request('thứ Ba')
    contract = proof(question)
    direct = source_plan(question, names(), contract)
    assert direct == plan(2)
    assert not conflicts(direct, contract)


def test_ticket_ledger_rows_do_not_require_a_source_order_id_column():
    profile = deepcopy(PROFILE)
    profile['source_bindings'][0]['roles'] = {'at': 'ordered_at', 'service': 'job', 'money': 'order_total'}
    contract = proof(request('thứ Ba'), profile=profile)
    assert contract['fields']['predicates']['value'] == [{'field': 'weekday', 'value': 2}]
    assert not conflicts(plan(2), contract)


@pytest.mark.parametrize('question', [
    'Ngày 3/4/2049 có bao nhiêu lượt xe?',
    'Thứ Ba tuần trước có bao nhiêu lượt xe?',
    'Tháng 4/2049 thứ Ba đầu tiên có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ Ba và thứ Tư có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ Ba có bao nhiêu lượt xe và doanh thu?',
    'Trong tháng 4/2049, không hỏi trung bình mỗi ngày thứ Ba có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, trung bình mỗi ngày "thứ Ba" có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ Ba có bao nhiêu lượt xe? Liệt kê khách.',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ Ba có bao nhiêu lượt xe thu tiền mặt?',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ 1 có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, trung bình mỗi ngày thứ 8 có bao nhiêu lượt xe?',
    'Trong tháng 4/2049, thứ Ba có bao nhiêu lượt xe?',
])
def test_ambiguous_dates_week_relative_quotes_and_compounds_do_not_bind_weekday(question):
    assert proof(question)['fields']['predicates']['state'] == 'unknown'


@pytest.mark.parametrize('damage', ['wrong_iso', 'duplicate_date', 'missing_weekday', 'empty', 'dirty_source', 'no_index', 'no_calendar', 'missing_field'])
def test_calendar_and_source_proof_are_required(damage):
    cal = calendar(); profile = deepcopy(PROFILE); index = names()
    if damage == 'wrong_iso': cal.loc[0, 'weekday'] = int(cal.loc[0, 'weekday']) % 7 + 1
    if damage == 'duplicate_date': cal = pd.concat([cal, cal.iloc[:1]])
    if damage == 'missing_weekday': cal = cal[cal.weekday != 7]
    if damage == 'empty': cal = cal.iloc[:0]
    if damage == 'dirty_source': profile['source_errors'] = ['fictional unreadable source']
    if damage == 'missing_field': profile['fields'] = []
    if damage == 'no_calendar':
        assert question_evidence(request('thứ Ba'), index, profile, calendar=None, as_of=AS_OF)['fields']['predicates']['state'] == 'unknown'
        return
    if damage == 'no_index':
        assert question_evidence(request('thứ Ba'), None, profile, calendar=cal, as_of=AS_OF)['fields']['predicates']['state'] == 'unknown'
        return
    assert proof(request('thứ Ba'), profile=profile, index=index, cal=cal)['fields']['predicates']['state'] == 'unknown'


def test_named_source_identity_is_not_a_weekday_selector():
    index = names(); index.pairs['customer'].append(('Thứ Ba', 'fictional-customer'))
    assert proof(request('thứ Ba'), index=index)['fields']['predicates']['state'] == 'unknown'


@pytest.mark.parametrize('token', ['Th4', 'th4', 'TH4', 'Th04', 'Th 4', 'T4', 't04', 'tháng 4'])
def test_bare_month_abbreviation_has_native_integer_month_identity(token):
    question = f'{token} doanh thu là bao nhiêu?'
    contract = proof(question)
    assert contract['fields']['period']['value'] == {'kind': 'month', 'month': 4}
    assert not conflicts({'type': 'number', 'measure': 'revenue', 'period': MONTH}, contract)
    assert conflicts({'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2049-05'}}, contract)


def test_bare_future_month_uses_existing_prior_year_policy():
    contract = proof('Th12 doanh thu là bao nhiêu?')
    current = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2048-12'}}
    future = {**current, 'period': {'kind': 'month', 'month': '2049-12'}}
    assert not conflicts(current, contract)
    assert conflicts(future, contract)


@pytest.mark.parametrize('question', [
    'Doanh thu ngày 4/5/2049 bao nhiêu?',
    'Doanh thu thứ 4 bao nhiêu?',
    'Doanh thu mặt hàng "Th4" bao nhiêu?',
    'Th4 và Th5 doanh thu mỗi tháng là bao nhiêu?',
    'Từ Th4 đến Th5 doanh thu bao nhiêu?',
    'Th4 năm sau doanh thu bao nhiêu?',
    'Th4/2049 so với Th5/2049 doanh thu thay đổi bao nhiêu?',
])
def test_ambiguous_bare_month_requests_do_not_gain_new_month_identity(question):
    value = proof(question)['fields']['period']['value']
    assert value != {'kind': 'month', 'month': 4}


def test_bare_month_source_identity_collision_stays_unknown():
    index = names(); index.pairs['item'].append(('Th4', 'fictional-sku'))
    assert proof('Th4 doanh thu là bao nhiêu?', index=index)['fields']['period']['state'] == 'unknown'
