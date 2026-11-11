"""Fictional 2049 request/calendar controls; no public requests or target answers."""
from copy import deepcopy
import json

import pandas as pd
import pytest

from src.plan.intent import question_evidence, check_intent, validate_evidence, source_plan
from src.plan.names import NameIndex, RAW
from tests.test_plan_quantity_unit_roles import unit_shop


AS_OF = '2049-08-19'
MONTH = {'kind': 'month', 'month': '2049-04'}
PROFILE = {'ticket_ledger': True, 'fields': ['weekday'],
           'measures': ['order_count', 'revenue'], 'source_errors': [], 'unmatched_declared_sources': [],
           'date_range': ['2049-01-01', '2049-12-31'],
           'counted_date_coverage': {'counted_rows': 10, 'dated_counted_rows': 10},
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


class AuthoredPlanner:
    """Replace only the external model; source binding and execution stay real."""
    def __init__(self, value):
        self.value = value
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        return {'content': json.dumps(self.value), 'finish_reason': 'stop',
                'prompt_tokens': 1, 'completion_tokens': 1, 'latency_s': 0}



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


def test_weekday_request_checks_model_plan_without_automatic_answer():
    question = request('thứ Ba')
    contract = proof(question)
    assert contract['fields']['measure']['required_args'] == {'per_day': True}
    assert not conflicts(plan(2), contract)
    assert source_plan(question, names(), contract) is None


@pytest.mark.parametrize('question', [request('thứ Ba'), 'Doanh thu tháng 4/2049 là bao nhiêu?'])
def test_null_profile_fields_withhold_weekday_proof_without_crashing(question):
    profile = deepcopy(PROFILE); profile['fields'] = None
    assert proof(question, profile=profile)['fields']['predicates']['state'] == 'unknown'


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
    assert source_plan(question, names(), contract) is None


def test_bare_future_month_uses_existing_prior_year_policy():
    contract = proof('Th12 doanh thu là bao nhiêu?')
    current = {'type': 'number', 'measure': 'revenue', 'period': {'kind': 'month', 'month': '2048-12'}}
    future = {**current, 'period': {'kind': 'month', 'month': '2049-12'}}
    assert not conflicts(current, contract)
    assert conflicts(future, contract)


@pytest.mark.parametrize('month', ['Th4', 'Th04', 'tháng 4'])
def test_compact_month_keeps_native_quantity_contract_without_expanding_automatic_plans(unit_shop,month):
    sem,index=unit_shop()
    question=f'{month} cộng mọi mặt hàng tính theo ly bán ra được bao nhiêu ly?'
    contract=question_evidence(question,index,sem.profile,as_of='2038-08-05')
    assert contract['fields']['period']['value']=={'kind':'month','month':4}
    authored={'type':'number','measure':'qty','args':{'base_unit':'ly'},
              'period':{'kind':'month','month':'2038-04'}}
    assert not [f for f in check_intent(authored,contract,as_of='2038-08-05') if f['state']=='contradiction']
    assert source_plan(question,index,contract) is None
    # The older source-plan branch remains available for explicit year/month.
    explicit='Th4/2038 cộng mọi mặt hàng tính theo ly bán ra được bao nhiêu ly?'
    explicit_contract=question_evidence(explicit,index,sem.profile,as_of='2038-08-05')
    assert source_plan(explicit,index,explicit_contract)==authored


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


@pytest.mark.parametrize('cal', [
    calendar().iloc[:7],
    calendar().drop(index=100),
    calendar().query("date.dt.month != 4"),
])
def test_sparse_or_missing_requested_month_calendar_keeps_weekday_unknown(cal):
    assert proof(request('thứ Ba'), cal=cal)['fields']['predicates']['state'] == 'unknown'


@pytest.mark.parametrize('as_of', [None, 'not-a-date'])
def test_new_weekday_and_compact_month_proofs_require_valid_as_of(as_of):
    assert proof(request('thứ Ba'), as_of=as_of)['fields']['predicates']['state'] == 'unknown'
    assert proof('Th4 doanh thu là bao nhiêu?', as_of=as_of)['fields']['period']['state'] == 'unknown'


@pytest.mark.parametrize('role,label', [('customer', 'Thứ Ba - 0907654321'), ('model', 'ThuBa'), ('brand', 'Thứ-Ba')])
def test_source_alias_normalization_also_prevents_weekday_binding(role, label):
    index=names();index.pairs[role].append((label,'fictional-key'))
    assert proof(request('thứ Ba'), index=index)['fields']['predicates']['state'] == 'unknown'


def test_unexplained_residue_cannot_establish_a_weekday_mean():
    question='Trong tháng 4/2049, trung bình mỗi ngày thứ Ba có bao nhiêu lượt xe sau phép biến đổi lạ?'
    assert proof(question)['fields']['predicates']['state'] == 'unknown'


@pytest.fixture(scope='module')
def native_source(tmp_path_factory):
    from src.agent.data_layer import build_business_db
    from src.plan.semantic import build_semantic
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    root=tmp_path_factory.mktemp('weekday_native')
    split=root/'split';directory=split/'data'/'fictional_weekday';directory.mkdir(parents=True)
    cal=calendar()
    cal.to_csv(split/'calendar.csv',index=False)
    repo=__import__('pathlib').Path(__file__).resolve().parents[1]
    (split/'rulebook.md').write_bytes((repo/'data/train/rulebook.md').read_bytes())
    readme='# Fictional weekday shop\n## Cột trong `sales.csv`\n- **order_id**: mã đơn\n- **ordered_at**: ngày bán\n- **item_name**: tên hàng\n- **qty**: số lượng\n- **unit**: đơn vị tính\n- **amount**: thành tiền sau giảm\n- **status_raw**: trạng thái đơn\n## Quy ước\n- Dữ liệu có đến hết 30/04/2049.\n'
    (directory/'README.md').write_text(readme)
    pd.DataFrame([
        {'order_id':order,'ordered_at':day,'item_name':'Fictional Quartz','qty':1,'unit':'cái','amount':money,'status_raw':status}
        for order,day,money,status in [
            ('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
            ('C','2049-04-07',900,'hoàn thành'),('X','2049-04-20',1000,'hủy')]
    ]).to_csv(directory/'sales.csv',index=False)
    db=build_business_db(directory,root/'db',split/'calendar.csv')
    sem=build_semantic('fictional_weekday',db,readme,root/'sem');assert sem.status=='ok',sem.checks
    pipe=PlanPipeline(split,{'fictional_weekday':db},root/'sem',
                      AuthoredPlanner({'type':'unsupported','reason':'no authored plan'}),ExamplePool([]))
    cfg=PlanConfig(n_samples=2,n_examples=0,max_repairs=0,early_stop=False,intent_checks=True,
                   source_fact_checks=True,extended_tools=True,structured_output=True)
    return sem,NameIndex.from_semantic(sem),pipe,cfg


@pytest.mark.parametrize('measure,want',[('order_count',0.5),('revenue',100)])
def test_native_weekday_average_counts_zero_sale_tuesdays(native_source,measure,want):
    from src.plan.engine import evaluate
    sem,index,_,_=native_source
    value=plan(2,measure=measure)
    # April 2049 has four Tuesdays (6,13,20,27). Only A and B are paid sales;
    # Wednesday C and cancelled Tuesday X do not contribute: 2/4 and (100+300)/4.
    assert evaluate(value,sem,index,AS_OF,calendar())=={'type':'number','answer':want}


@pytest.mark.parametrize('measure,question,want',[
    ('order_count','Trong tháng 4/2049, trung bình mỗi ngày thứ Ba có bao nhiêu đơn hàng?',0.5),
    ('revenue','Trong tháng 4/2049, trung bình mỗi ngày thứ Ba doanh thu là bao nhiêu?',100),
])
def test_real_pipeline_checks_authored_weekday_plan_after_model_sampling(native_source,measure,question,want):
    sem,index,pipe,cfg=native_source
    contract=question_evidence(question,index,sem.profile,as_of=AS_OF,calendar=calendar())
    authored=plan(2,measure=measure)
    assert not conflicts(authored,contract)
    assert source_plan(question,index,contract) is None
    pipe.llm=AuthoredPlanner(authored)
    record=pipe.solve({'id':'fictional_weekday_request','business_id':'fictional_weekday',
                       'question':question,'as_of_date':AS_OF},cfg,{},2,0)
    assert record['status']=='agree'
    assert len(record['samples'])==pipe.llm.calls==2
    assert 'source_plan' not in record
    assert record['prediction']=={'type':'number','answer':want}


def test_retail_source_does_not_establish_repair_visit_grain(native_source):
    sem,index,_,_=native_source
    assert not sem.profile.get('ticket_ledger')
    contract=question_evidence(request('thứ Ba'),index,sem.profile,as_of=AS_OF,calendar=calendar())
    assert contract['fields']['predicates']['state']=='unknown'


def test_ordinary_month_question_does_not_read_an_unused_calendar():
    class UnusedCalendar:
        def __getitem__(self, key):
            raise AssertionError('ordinary revenue request has no weekday mean')

    contract=proof('Doanh thu tháng 4/2049 là bao nhiêu?',cal=UnusedCalendar())
    assert contract['fields']['measure']['value']=='revenue'
    assert contract['fields']['predicates']['state']=='unknown'


@pytest.mark.parametrize('coverage', [None, {}, {'counted_rows': 3},
    {'counted_rows': 3, 'dated_counted_rows': 2},
    {'counted_rows': 3, 'dated_counted_rows': 4},
    {'counted_rows': -1, 'dated_counted_rows': -1},
    {'counted_rows': 0, 'dated_counted_rows': 0},
    {'counted_rows': True, 'dated_counted_rows': True},
    {'counted_rows': 3.0, 'dated_counted_rows': 3.0},
    {'counted_rows': '3', 'dated_counted_rows': '3'},
])
def test_missing_incomplete_or_malformed_counted_dates_withhold_weekday_proof(coverage):
    profile=deepcopy(PROFILE)
    profile['counted_date_coverage']=coverage
    # Old readable health-check prose cannot stand in for typed row coverage.
    profile['checks']=[{'name':'dated_orders','passed':True,'detail':'3 of 3 orders dated'}]
    assert proof(request('thứ Ba'),profile=profile)['fields']['predicates']['state']=='unknown'


def test_legacy_profile_without_counted_date_certificate_stays_unknown():
    profile=deepcopy(PROFILE);profile.pop('counted_date_coverage')
    assert proof(request('thứ Ba'),profile=profile)['fields']['predicates']['state']=='unknown'


@pytest.mark.parametrize('date_range', [None, [], [None,None], ['not-a-date','2049-04-30'],
    ['2049-05-01','2049-04-01'], ['2049-04-07','2049-04-30'],
    ['2049-04-01','2049-04-26'],
])
def test_matching_weekdays_need_valid_shop_date_coverage(date_range):
    profile=deepcopy(PROFILE);profile['date_range']=date_range
    assert proof(request('thứ Ba'),profile=profile)['fields']['predicates']['state']=='unknown'


def test_coverage_checks_matching_weekdays_not_unrequested_other_days():
    profile=deepcopy(PROFILE);profile['date_range']=['2049-04-06','2049-04-27']
    assert proof(request('thứ Ba'),profile=profile)['fields']['predicates']['value']==[{'field':'weekday','value':2}]
    assert proof(request('thứ Tư'),profile=profile)['fields']['predicates']['state']=='unknown'


def test_source_coverage_is_checked_only_through_as_of():
    profile=deepcopy(PROFILE);profile['date_range']=['2049-04-06','2049-04-13']
    assert proof(request('thứ Ba'),profile=profile,as_of='2049-04-15')['fields']['predicates']['value']==[{'field':'weekday','value':2}]


@pytest.fixture(scope='module')
def coverage_sources(tmp_path_factory):
    """Fresh sources independently expose date holes and partial shop coverage."""
    from pathlib import Path
    from src.agent.data_layer import build_business_db
    from src.plan.semantic import build_semantic
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    root=tmp_path_factory.mktemp('weekday_coverage');split=root/'split';split.mkdir()
    calendar().to_csv(split/'calendar.csv',index=False)
    (split/'rulebook.md').write_bytes((Path(__file__).resolve().parents[1]/'data/train/rulebook.md').read_bytes())
    readme='# Fictional date coverage shop\n## Cột trong `sales.csv`\n- **order_id**: mã đơn\n- **ordered_at**: ngày bán\n- **item_name**: tên hàng\n- **qty**: số lượng\n- **unit**: đơn vị tính\n- **amount**: thành tiền sau giảm\n- **status_raw**: trạng thái đơn\n## Quy ước\n- Dữ liệu có đến hết 30/04/2049.\n'
    cfg=PlanConfig(n_samples=2,n_examples=0,max_repairs=0,early_stop=False,intent_checks=True,
                   source_fact_checks=True,extended_tools=True,structured_output=True)
    result={}
    for mode,rows in {
        'complete':[('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
                    ('C','2049-04-07',900,'hoàn thành')],
        'bad_counted':[('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
                       ('Z','#VALUE!',1000,'hoàn thành')],
        'bad_cancelled':[('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
                         ('X','#VALUE!',1000,'hủy')],
        'partial':[('A','2049-04-13',100,'hoàn thành'),('B','2049-04-20',300,'hoàn thành'),
                   ('C','2049-04-14',900,'hoàn thành')],
        'blank_money':[('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
                       ('C','2049-04-20','','hoàn thành')],
        'leading_blank_id':[('','2049-04-06',100,'hoàn thành'),('B','2049-04-06',300,'hoàn thành')],
        'infinite_money':[('A','2049-04-06',100,'hoàn thành'),('B','2049-04-13',300,'hoàn thành'),
                          ('C','2049-04-20','+inf','hoàn thành')],
    }.items():
        biz='fictional_coverage_'+mode;directory=split/'data'/biz;directory.mkdir(parents=True)
        (directory/'README.md').write_text(readme)
        pd.DataFrame([{'order_id':order,'ordered_at':day,'item_name':'Fictional Quartz','qty':1,
                       'unit':'cái','amount':money,'status_raw':status}
                      for order,day,money,status in rows]).to_csv(directory/'sales.csv',index=False)
        db=build_business_db(directory,root/'db',split/'calendar.csv')
        sem=build_semantic(biz,db,readme,root/'sem');assert sem.status=='ok',sem.checks
        pipe=PlanPipeline(split,{biz:db},root/'sem',
                          AuthoredPlanner({'type':'unsupported','reason':'no authored plan'}),ExamplePool([]))
        result[mode]=(sem,NameIndex.from_semantic(sem),pipe,cfg,db,readme)
    return result


@pytest.mark.parametrize('mode,want', [
    ('complete',{'counted_rows':3,'dated_counted_rows':3}),
    ('bad_counted',{'counted_rows':3,'dated_counted_rows':2}),
    ('bad_cancelled',{'counted_rows':2,'dated_counted_rows':2}),
    ('partial',{'counted_rows':3,'dated_counted_rows':3}),
])
def test_semantic_coverage_counts_only_contributing_orders(coverage_sources,mode,want):
    sem,_,_,_,_,_=coverage_sources[mode]
    assert sem.profile.get('counted_date_coverage')==want


@pytest.mark.parametrize('mode', ['bad_counted','partial'])
def test_native_incomplete_source_does_not_get_automatic_weekday_answer(coverage_sources,mode):
    sem,index,pipe,cfg,_,_=coverage_sources[mode]
    question='Trong tháng 4/2049, trung bình mỗi ngày thứ Ba doanh thu là bao nhiêu?'
    contract=question_evidence(question,index,sem.profile,as_of=AS_OF,calendar=calendar())
    assert contract['fields']['predicates']['state']=='unknown'
    assert source_plan(question,index,contract) is None
    record=pipe.solve({'id':'fictional_coverage_request','business_id':sem.biz,
                       'question':question,'as_of_date':AS_OF},cfg,{},2,0)
    assert record['status']!='source_plan'
    assert len(record['samples'])==pipe.llm.calls==2


@pytest.mark.parametrize('mode', ['complete','bad_cancelled'])
def test_native_valid_weekday_request_uses_model_route_and_counts_zero_days(coverage_sources,mode):
    sem,index,pipe,cfg,_,_=coverage_sources[mode]
    question='Trong tháng 4/2049, trung bình mỗi ngày thứ Ba doanh thu là bao nhiêu?'
    contract=question_evidence(question,index,sem.profile,as_of=AS_OF,calendar=calendar())
    authored=plan(2,measure='revenue')
    assert not conflicts(authored,contract)
    assert source_plan(question,index,contract) is None
    pipe.llm=AuthoredPlanner(authored)
    record=pipe.solve({'id':'fictional_coverage_request','business_id':sem.biz,
                       'question':question,'as_of_date':AS_OF},cfg,{},2,0)
    assert record['status']=='agree'
    assert len(record['samples'])==pipe.llm.calls==2
    assert 'source_plan' not in record
    assert record['prediction']=={'type':'number','answer':100}


@pytest.mark.parametrize('mode', ['blank_money','leading_blank_id','infinite_money'])
def test_native_projection_gaps_cannot_trigger_new_automatic_weekday_answer(coverage_sources,mode):
    sem,index,pipe,cfg,_,_=coverage_sources[mode]
    question='Trong tháng 4/2049, trung bình mỗi ngày thứ Ba doanh thu là bao nhiêu?'
    assert not sem.profile['source_errors']
    coverage=sem.profile['counted_date_coverage']
    assert coverage['counted_rows']==coverage['dated_counted_rows']>0
    contract=question_evidence(question,index,sem.profile,as_of=AS_OF,calendar=calendar())
    assert contract['fields']['predicates'].get('weekday_mean') is True
    assert source_plan(question,index,contract) is None
    # This checks route containment, not whether the generic executor can
    # establish a complete answer from these unhealthy raw projections.
    record=pipe.solve({'id':'fictional_projection_request','business_id':sem.biz,
                       'question':question,'as_of_date':AS_OF},cfg,{},2,0)
    assert record['status']!='source_plan'
    assert 'source_plan' not in record
    assert len(record['samples'])==pipe.llm.calls==2


@pytest.mark.parametrize('extended_tools', [False,True])
def test_date_coverage_proof_is_not_added_to_model_profile(coverage_sources,extended_tools):
    from src.plan.prompt import profile_for_surface
    sem,_,_,_,_,_=coverage_sources['complete']
    assert 'counted_date_coverage' not in profile_for_surface(sem.profile,extended_tools=extended_tools)
    assert sem.profile.get('counted_date_coverage')=={'counted_rows':3,'dated_counted_rows':3}


def test_legacy_semantic_cache_rebuilds_instead_of_trusting_forged_coverage(coverage_sources,tmp_path):
    import json
    from src.plan.semantic import build_semantic
    sem,_,_,_,db,readme=coverage_sources['complete']
    cache=tmp_path/'legacy';cache.mkdir()
    current=build_semantic(sem.biz,db,readme,cache)
    path=cache/(sem.biz+'.semantic.json');record=json.loads(path.read_text())
    record['version']=36
    record['profile']['counted_date_coverage']={'counted_rows':99,'dated_counted_rows':99}
    path.write_text(json.dumps(record))
    rebuilt=build_semantic(sem.biz,db,readme,cache)
    assert rebuilt.profile.get('counted_date_coverage')=={'counted_rows':3,'dated_counted_rows':3}
