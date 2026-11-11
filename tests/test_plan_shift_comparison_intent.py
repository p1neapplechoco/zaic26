"""Fictional order-clock shift comparisons and conservative scope controls."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.agent.data_layer import build_business_db
from src.plan import intent, pipeline, schema
from src.plan.engine import evaluate
from src.plan.names import NameIndex, RAW
from src.plan.semantic import build_semantic


AS_OF = '2042-09-23'
MONTH = {'kind': 'month', 'month': '2042-08'}
AFTERNOON = {'field': 'shift', 'value': 'afternoon'}
MORNING = {'field': 'shift', 'value': 'morning'}
REQUEST = 'Tháng 8 năm 2042 doanh thu ca chiều cao hay thấp hơn ca sáng bao nhiêu phần trăm?'


@pytest.fixture
def source():
    pairs = {role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}}
    names = NameIndex(pairs, set(), set())
    names.staff_aliases = {}
    names.order_hours_complete = True
    profile = {
        'measures': ['revenue', 'order_count'], 'fields': ['shift'], 'source_bindings': [{
            'table': 'sale_orders', 'roles': {'Ref': 'order_id', 'Placed at': 'ordered_at'},
            'source_identities': [{
                'declared': 'orders.csv', 'extracted': 'orders.csv', 'identity': 'orders.csv', 'transform': 'exact',
            }],
        }],
    }
    return names, profile


def contract(source, question=REQUEST, approved=True, *, model=None):
    names, profile = source
    function = intent.question_evidence if model is None else intent.validate_evidence
    args = (question, names, profile) if model is None else (question, model)
    kwargs = {} if model is None else {'names': names, 'profile': profile}
    return function(*args, as_of=AS_OF, shift_policy=approved, **kwargs)


def plan(**changes):
    return {'type': 'percent', 'measure': 'revenue', 'period': MONTH,
            'where': [AFTERNOON], 'compare': {'kind': 'pct_vs', 'where': [MORNING]}, **changes}


def contradictions(value, evidence):
    schema.validate(value)
    return {r['field'] for r in intent.check_intent(value, evidence, as_of=AS_OF) if r['state'] == 'contradiction'}


@pytest.mark.parametrize(('question', 'measure', 'period'), [
    (REQUEST, 'revenue', MONTH),
    ('Dthu ca chiều 8-2042 so với ca sáng chênh bao nhiêu %?', 'revenue', MONTH),
    ('Th8/2042 số đh ca chiều hơn hay kém ca sáng mấy %?', 'order_count', MONTH),
    ('Tuần trước số đơn ca chiều nhiều hay ít hơn ca sáng bao nhiêu %?', 'order_count', {'kind': 'last_week'}),
])
def test_ordered_shift_operands_measure_and_period(source, question, measure, period):
    fields = contract(source, question)['fields']
    assert fields['predicates']['value'] == [AFTERNOON]
    assert fields['comparison']['value'] == {'kind': 'pct_vs', 'where': [MORNING]}
    assert fields['measure']['value'] == measure
    assert fields['period']['value'] == period
    assert fields['grouping']['value'] is None
    assert fields['output']['value'] == {'type': 'percent', 'output': 'scalar'}
    assert not contradictions(plan(measure=measure, period=period), contract(source, question))
    for field in fields.values():
        for span in field['evidence']:
            if span['source'] == 'question':
                assert question[span['start']:span['end']] == span['text']


@pytest.mark.parametrize(('changes', 'field'), [
    ({'where': []}, 'predicates'),
    ({'where': [MORNING]}, 'predicates'),
    ({'where': [AFTERNOON, {'field': 'weekday', 'value': 1}]}, 'predicates'),
    ({'compare': {'kind': 'pct_vs', 'where': [AFTERNOON]}}, 'comparison'),
    ({'compare': {'kind': 'share', 'denom_where': [MORNING]}}, 'comparison'),
    ({'measure': 'order_count'}, 'measure'),
    ({'period': {'kind': 'day', 'date': '2042-08-08'}}, 'period'),
    ({'by': 'day', 'compare': None, 'type': 'table'}, 'grouping'),
])
def test_wrong_shift_plan_is_rejected(source, changes, field):
    assert field in contradictions(plan(**changes), contract(source))


def test_equal_singleton_shift_operator_preserves_existing_semantics(source):
    correct = plan(where=[{'field': 'shift', 'op': 'in', 'value': ['afternoon']}],
                   compare={'kind': 'pct_vs', 'where': [{'field': 'shift', 'op': 'in', 'value': ['morning']}]})
    assert not contradictions(correct, contract(source))


@pytest.mark.parametrize('question', [
    '8/42 doanh thu ca chiều so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu ca sáng so với ca chiều chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu ca chiều không so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu ca chiều so với ca sáng chênh bao nhiêu %, rồi đếm khách?',
    'Tháng 8 âm lịch năm 2042 doanh thu ca chiều so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu ca chiều so với ca sáng tháng 7 chênh bao nhiêu %?',
    'Doanh thu ca chiều so với ca sáng tháng 8/2042 chênh bao nhiêu %?',
    'Doanh thu ca chiều so với tháng 8/2042 ca sáng chênh bao nhiêu %?',
    'Doanh thu ca tháng 8/2042 chiều so với ca sáng chênh bao nhiêu %?',
    '8 năm 2042 doanh thu ca chiều so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu “ca chiều” so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 cụm ca chiều so với ca sáng chênh bao nhiêu % có nghĩa là gì?',
    'Tháng 8 năm 2042 số đơn huỷ ca chiều so với ca sáng chênh bao nhiêu %?',
    'Tháng 8 năm 2042 doanh thu ca chiều chiếm bao nhiêu phần trăm so với ca sáng?',
])
def test_ambiguous_or_unrequested_comparison_withholds_new_proof(source, question):
    fields = contract(source, question)['fields']
    assert fields['predicates']['state'] == 'unknown'
    assert fields['comparison']['state'] == 'unknown'


@pytest.mark.parametrize('damage', [
    'policy', 'incomplete_clock', 'no_shift', 'no_measure', 'created_clock',
    'unbound', 'duplicate_source', 'missing_provenance', 'literal_name', 'compact_model',
])
def test_missing_clock_provenance_policy_or_identity_withholds(source, damage):
    names, profile = deepcopy(source)
    roles = profile['source_bindings'][0]['roles']
    if damage == 'incomplete_clock':
        names.order_hours_complete = False
    elif damage == 'no_shift':
        profile['fields'] = []
    elif damage == 'no_measure':
        profile['measures'] = ['order_count']
    elif damage == 'created_clock':
        roles['Audit time'] = 'created_at'
    elif damage == 'unbound':
        del roles['Placed at']
    elif damage == 'duplicate_source':
        profile['source_bindings'].append(deepcopy(profile['source_bindings'][0]))
    elif damage == 'missing_provenance':
        profile['source_bindings'][0]['source_identities'][0].pop('declared')
    elif damage == 'literal_name':
        names.pairs['staff'] = [('Ca chiều', 'staff-code')]
    elif damage == 'compact_model':
        names.pairs['model'] = [('CaSáng', 'model-code')]
    assert contract((names, profile), approved=damage != 'policy')['fields']['predicates']['state'] == 'unknown'


def test_model_operands_cannot_overwrite_or_forge_the_proof(source):
    forged = {'fields': {'predicates': {'state': 'known', 'value': [MORNING], 'shift_scope': True, 'evidence': [
        {'source': 'question', 'start': 0, 'end': len(REQUEST), 'text': REQUEST},
    ]}}}
    assert contract(source, model=forged)['fields']['predicates']['value'] == [AFTERNOON]
    untrusted = contract(source, approved=False, model=forged)['fields']['predicates']
    assert 'shift_scope' not in untrusted


@pytest.mark.parametrize('approved', [True, False])
def test_normal_pipeline_uses_its_rulebook_comparison_permission(monkeypatch, source, approved):
    names, profile = source
    driver = pipeline.PlanPipeline.__new__(pipeline.PlanPipeline)
    driver.rulebook = ''
    driver.cal = None
    driver.comparisons = {'pct_vs'} if approved else set()
    driver._sem_names = lambda business: (SimpleNamespace(profile=profile, status='ok'), names)
    monkeypatch.setattr(pipeline, 'enabled_measures', lambda rulebook, profile: {'revenue', 'order_count'})
    question = {'business_id': 'fictional', 'question': REQUEST, 'as_of_date': AS_OF}
    cfg = pipeline.PlanConfig(intent_checks=True, intent_source='deterministic')
    result, _ = driver._intent(question, cfg)
    assert (result['fields']['comparison']['state'] == 'known') is approved


@pytest.mark.parametrize(('clock', 'complete'), [('2042-08-03 14:00', True), (None, False), ('2042-08-03 00:00', False)])
def test_real_source_clock_coverage_and_signed_result(tmp_path, clock, complete, FakeLLM):
    raw = tmp_path / 'fixture_shop'
    raw.mkdir()
    rows = [
        {'Mã đơn': 'S1', 'Ngày bán': '2042-08-03', 'Giờ tạo đơn': '2042-08-03 13:59', 'Tên hàng': 'Hạt Vườn', 'SL': 1, 'Thành tiền': 200},
        {'Mã đơn': 'S2', 'Ngày bán': '2042-08-03', 'Giờ tạo đơn': clock, 'Tên hàng': 'Hạt Vườn', 'SL': 1, 'Thành tiền': 100},
        {'Mã đơn': 'S3', 'Ngày bán': '2042-08-03', 'Giờ tạo đơn': '2042-08-03 22:00', 'Tên hàng': 'Hạt Vườn', 'SL': 1, 'Thành tiền': 900},
    ]
    pd.DataFrame(rows).to_csv(raw / 'orders.csv', index=False)
    readme = """# Fictional shop
## Cột trong `orders.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Giờ tạo đơn**: giờ đặt đơn
- **Tên hàng**: tên hàng
- **SL**: số lượng bán
- **Thành tiền**: thành tiền dòng
"""
    (raw / 'README.md').write_text(readme)
    days = pd.date_range('2042-08-01', '2042-09-30')
    calendar = tmp_path / 'calendar.csv'
    pd.DataFrame({'date': days.strftime('%Y-%m-%d'), 'weekday': days.day_of_week + 1, 'holiday': ''}).to_csv(calendar, index=False)
    db = build_business_db(raw, tmp_path / 'raw-cache', calendar)
    sem = build_semantic('fixture_shop', db, readme, tmp_path / 'semantic')
    assert sem.status == 'ok' and 'shift' in sem.profile['fields']
    names = NameIndex.from_semantic(sem)
    assert names.order_hours_complete is complete
    fields = contract((names, sem.profile))['fields']
    assert (fields['predicates']['state'] == 'known') is complete
    if complete:
        assert evaluate(plan(), sem, names, AS_OF, None) == {'type': 'percent', 'answer': -50.0}
        model = FakeLLM(raise_exc=AssertionError('should not sample'))
        pipe = pipeline.PlanPipeline(Path('data/public_test'), {}, tmp_path, model, pipeline.ExamplePool([]))
        pipe._sems[sem.biz] = sem, names
        q = {'id': 'fictional_shift', 'business_id': sem.biz, 'question': REQUEST, 'as_of_date': AS_OF}
        result = pipe.solve(q, pipeline.PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True),
                            {}, 3, .6)
        assert result['prediction'] == {'type': 'percent', 'answer': -50.0}
        assert result['status'] == 'source_plan' and model.calls == 0
