"""Fictional2030 delivered-order contracts; no benchmark questions or labels."""
import copy
import datetime as dt
import json

import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex
from src.plan.engine import evaluate
from src.plan.schema import validate
from test_plan_auxiliary import aux, sale

ASOF = '2030-08-10'
QUESTION = 'Có bao nhiêu hoá đơn lập tháng 7/2030 đã giao ít nhất 2 đợt?'
IDENTITY = {'extracted':'fictional_delivery.csv','declared':'fictional_delivery.csv','identity':'fictional_delivery.csv','transform':'exact'}
PROFILE = {'measures':['order_count','delivery_batches'], 'delivery_recorded':True,
           'deliveries_unreadable':False,'source_errors':[],'unmatched_declared_sources':[],
           'source_bindings':[{'table':'fictional_delivery.csv','source_identities':[IDENTITY],
                               'roles':{'ref':'order_id','on':'delivery_date','trip':'delivery_batch'}}]}


def contract(question=QUESTION, profile=None, *, names=None, asof=ASOF):
    return question_evidence(question,names,copy.deepcopy(PROFILE if profile is None else profile),as_of=asof)


def plan(measure='delivery_orders', threshold=2, month='2030-07', **kw):
    p={'type':'number','measure':measure,'period':{'kind':'month','month':month}}
    if measure=='delivery_orders':p['args']={'min_batches':threshold}
    return p|kw


def conflicts(p,c):
    return [f for f in check_intent(p,c,as_of=ASOF) if f['state']=='contradiction']


@pytest.mark.parametrize('q,n,month',[
    (QUESTION,2,'2030-07'),
    ('Cho tôi số hoá đơn lập th8/2030 đã được vận chuyển ít nhất 3 lượt tính tới hôm nay?',3,'2030-08'),
    ('Có mấy đơn hàng đặt tháng 9 năm 2030 đã được chở thành 5 đợt trở lên?',5,'2030-09'),
    ('Bao nhieu hoa don lap thang 7/2030 da giao tu 4 dot tro len?',4,'2030-07'),
    ('Tính tới hnay, có bao nhiêu hoá đơn lập tháng 7/2030 đã giao từ 2 đợt trở lên?',2,'2030-07'),
])
def test_explicit_recorded_delivery_order_request_binds_specific_tool(q,n,month):
    c=contract(q)
    assert c['fields']['measure']['value']=='delivery_orders'
    assert c['fields']['measure']['required_args']=={'min_batches':n}
    assert c['fields']['period']['value']=={'kind':'month','month':month}
    assert not conflicts(plan(threshold=n,month=month),c)
    assert conflicts(plan('order_count',month=month),c)
    for e in c['fields']['measure']['evidence']:
        if e['source']=='question':assert q[e['start']:e['end']]==e['text']


@pytest.mark.parametrize('bad', [plan(threshold=1),plan(threshold=3),plan('order_count'),plan(month='2030-06'),
                                plan('delivery_batches'),plan(type='list')])
def test_qualified_contract_rejects_wrong_threshold_cohort_measure_or_grain(bad):
    assert conflicts(bad,contract())


def test_plain_order_count_remains_strict_and_does_not_accept_delivery_tool():
    c=contract('Có bao nhiêu hoá đơn lập tháng 7/2030?')
    assert c['fields']['measure']['value']=='order_count'
    assert not conflicts(plan('order_count'),c)
    assert conflicts(plan(),c)


@pytest.mark.parametrize('update',[
    {'delivery_recorded':False},{'deliveries_unreadable':True},{'measures':['order_count']},
    {'source_errors':[{'source':'fictional_delivery.csv'}]},{'unmatched_declared_sources':['fictional_delivery.csv']},
    {'source_bindings':[]},{'source_bindings':[{'roles':{'trip':'delivery_batch'},'source_identities':[IDENTITY]}]},
    {'source_bindings':[{'roles':PROFILE['source_bindings'][0]['roles'],'source_identities':[]}]},
])
def test_missing_or_ambiguous_delivery_proof_withholds_generic_count(update):
    p=copy.deepcopy(PROFILE);p.update(update)
    assert contract(profile=p)['fields']['measure']['state']=='unknown'


def test_missing_profile_is_unknown_not_proof_of_delivery_absence():
    assert contract(profile={})['fields']['measure']['state']=='unknown'
    assert contract(asof=None)['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('q',[
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao nhiều đợt?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao hơn 2 đợt?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao đúng 2 đợt?',
    'Bao nhiêu đơn đặt tháng 7/2030 chưa giao từ 2 đợt trở lên?',
    'Bao nhiêu đơn đặt tháng 7/2030 đang giao từ 2 đợt trở lên?',
    'Bao nhiêu đơn nhập đặt tháng 7/2030 đã giao từ 2 đợt trở lên?',
    'Bao nhiêu đơn đã giao từ 2 đợt trở lên trong tháng 7/2030?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao từ 2 đợt trở lên trong tháng 8/2030?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao từ 2 đợt trở lên tính đến ngày 15/08/2030?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao từ 2 đợt hoặc 3 đợt?',
    QUESTION[:-1]+' tính tới hôm qua?',
    QUESTION[:-1]+' trước hôm nay?',
    QUESTION[:-1]+' trong quý 3/2030?',
    QUESTION[:-1]+' trong tuần này?',
    QUESTION[:-1]+' sau hôm nay?',
    QUESTION[:-1]+', tối đa 3 đợt?',
    'Bao nhiêu đơn đặt tháng 7/2030 đã giao từ 2 đợt đến 4 đợt?',
    QUESTION[:-1]+', dưới 4?',
])
def test_ambiguous_delivery_predicates_time_imports_and_negation_remain_unknown(q):
    assert contract(q)['fields']['measure']['state']=='unknown'


def test_batch_count_request_does_not_bind_order_tool():
    q='Có bao nhiêu đợt giao hàng cho các đơn đặt tháng 7/2030 đã giao ít nhất 2 đợt?'
    assert contract(q)['fields']['measure']['value']!='delivery_orders'


def test_incidental_quoted_or_source_literal_delivery_words_preserve_plain_order_count():
    q='Có bao nhiêu hoá đơn lập tháng 7/2030? Ghi chú "đã giao ít nhất 2 đợt".'
    assert contract(q)['fields']['measure']['value']=='order_count'
    name='Đã giao từ 2 đợt'
    names=NameIndex({'customer':[(name,'C-fictional')]},set(),set())
    q='Có bao nhiêu đơn của khách '+name+' đặt tháng 7/2030?'
    assert contract(q,names=names)['fields']['measure']['value']=='order_count'
    name='Đã giao ít nhất 2 đợt'
    names=NameIndex({'customer':[(name,'C-fictional')]},set(),set())
    q='Bao nhiêu đơn đặt tháng 7/2030 của '+name+'?'
    assert contract(q,names=names)['fields']['measure']['value']=='order_count'


def test_order_count_mention_inside_a_batch_request_does_not_prove_order_grain():
    q='Có bao nhiêu đợt giao cho số đơn đặt tháng 7/2030 đã giao ít nhất 2 đợt?'
    assert contract(q)['fields']['measure']['state']=='unknown'


@pytest.mark.parametrize('identities',[
    [IDENTITY, IDENTITY|{'identity':'other.csv'}],
    [IDENTITY|{'transform':'guessed'}], [{}],
])
def test_noncanonical_or_ambiguous_source_identity_does_not_prove_capability(identities):
    profile=copy.deepcopy(PROFILE);profile['source_bindings'][0]['source_identities']=identities
    assert contract(profile=profile)['fields']['measure']['state']=='unknown'


def test_imported_annotations_cannot_change_the_independent_minimum():
    c=contract();c['origin']='model';c['fields']['measure']['required_args']={'min_batches':999}
    imported=validate_evidence(QUESTION,c,origin='model',profile=PROFILE,as_of=ASOF)
    assert imported['fields']['measure'].get('required_args')=={'min_batches':2}
    assert conflicts(plan(threshold=999),contract())


def test_engine_witness_uses_order_cohort_distinct_batches_and_asof(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('A','X',day='2030-07-02'),sale('B','X',day='2030-07-03'),
                               sale('C','X',day='2030-06-30'),sale('D','X',day='2030-07-04',status_raw='returned')],
        'delivery':[dict(order_id=o,delivery_batch=b,delivery_date=d) for o,b,d in [
            ('A','trip1','2030-07-10'),('A','trip1','2030-07-10'),('A','trip2','2030-08-01'),
            ('B','trip1','2030-07-10'),('B','trip2','2030-08-20'),
            ('C','trip1','2030-07-10'),('C','trip2','2030-07-11'),
            ('D','trip1','2030-07-10'),('D','trip2','2030-07-11'),('D','trip3','2030-07-12')]]})
    sem.data_min,sem.data_end=dt.date(2030,1,1),dt.date(2030,12,31)
    sem.profile.update({k:copy.deepcopy(v) for k,v in PROFILE.items() if k!='measures'})
    names=NameIndex.from_semantic(sem)
    c=contract(profile=sem.profile)
    good=plan();validate(good)
    assert not conflicts(good,c)
    assert evaluate(good,sem,names,ASOF,None)=={'type':'number','answer':2}
    assert evaluate(plan(threshold=3),sem,names,ASOF,None)=={'type':'number','answer':1}
    assert evaluate(plan(month='2030-06'),sem,names,ASOF,None)=={'type':'number','answer':1}
    assert evaluate(good,sem,names,'2030-08-25',None)=={'type':'number','answer':3}
