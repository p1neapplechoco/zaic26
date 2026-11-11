"""Generic TRAIN rulebook §2 and fictional 2052 sources; no holdout labels."""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pandas as pd
import pytest

from src.plan.names import NameIndex, RAW

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
QUESTION='Doanh thu từ đầu tháng này đến hết hôm nay so với cùng kỳ tháng trước tăng hay giảm bao nhiêu %?'
PROFILE={'fields':['weekday'],'measures':['revenue'],'source_errors':[],'unmatched_declared_sources':[],
    'source_bindings':[{'table':'fictional_sales','roles':{'id':'order_id','at':'ordered_at'},
        'source_identities':[{'declared':'sales.csv','extracted':'sales.csv','identity':'sales.csv','transform':'exact'}]}]}


@pytest.fixture(scope='module')
def baseline(tmp_path_factory):
    work=tmp_path_factory.mktemp('historical_mtd_module');path=work/'intent.py'
    path.write_bytes(subprocess.check_output(['git','show','d0fc6ea:src/plan/intent.py'],cwd=ROOT))
    spec=importlib.util.spec_from_file_location('historical_mtd_intent',path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


@pytest.fixture(scope='module')
def module(tmp_path_factory,baseline):
    if os.environ.get('MTD_BASELINE')=='1':return baseline
    work=tmp_path_factory.mktemp('isolated_mtd_module');path=work/'intent.py'
    path.write_bytes(Path(baseline.__file__).read_bytes())
    subprocess.run(['git','apply',str(HERE/'intent.patch')],cwd=work,check=True,capture_output=True)
    spec=importlib.util.spec_from_file_location('isolated_mtd_intent',path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result)
    return result


def index():
    result=NameIndex({role:[] for role in set(RAW)|{'item','customer','job','payment_method'}},set(),set())
    result.staff_aliases={};return result


def plan(**changes):
    return {'type':'percent','measure':'revenue','period':{'kind':'this_month'},
            'compare':{'kind':'pct_change','vs':'previous'},**changes}


def proof(module,question=QUESTION,asof='2052-03-14',profile=None,names=None):
    return module.question_evidence(question,names or index(),PROFILE if profile is None else profile,as_of=asof)


def conflicts(module,value,contract,asof='2052-03-14'):
    return [r for r in module.check_intent(value,contract,as_of=asof) if r['state']=='contradiction']


@pytest.mark.parametrize('asof,cur,prior',[
    ('2052-03-14',('2052-03-01','2052-03-14'),('2052-02-01','2052-02-14')),
    ('2052-03-31',('2052-03-01','2052-03-31'),('2052-02-01','2052-02-29')),
    ('2052-02-29',('2052-02-01','2052-02-29'),('2052-01-01','2052-01-29')),
    ('2051-03-31',('2051-03-01','2051-03-31'),('2051-02-01','2051-02-28')),
    ('2052-01-07',('2052-01-01','2052-01-07'),('2051-12-01','2051-12-07')),
    ('2052-05-30',('2052-05-01','2052-05-30'),('2052-04-01','2052-04-30')),
    ('2052-03-01',('2052-03-01','2052-03-01'),('2052-02-01','2052-02-01')),
])
def test_effective_bounds_accept_equivalent_ranges_and_reject_wrong_endpoint(module,asof,cur,prior):
    contract=proof(module,asof=asof)
    assert contract['fields']['period']['value']=={'period':{'kind':'this_month'},'vs':'previous'}
    assert not conflicts(module,plan(),contract,asof)
    ranged=plan(period={'kind':'range','from':cur[0],'to':cur[1]},
                compare={'kind':'pct_change','vs':{'kind':'range','from':prior[0],'to':prior[1]}})
    assert not conflicts(module,ranged,contract,asof)
    shifted=deepcopy(ranged);shifted['compare']['vs']['from']=prior[1]
    if prior[0]!=prior[1]:assert conflicts(module,shifted,contract,asof)
    assert module.source_plan(QUESTION,index(),contract) is None


@pytest.mark.parametrize('asof,full_equivalent',[('2052-03-14',False),('2052-03-31',True),
    ('2052-02-29',False),('2052-05-30',True)])
def test_full_previous_calendar_month_is_accepted_only_when_effectively_equal(module,asof,full_equivalent):
    value=plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}})
    assert bool(conflicts(module,value,proof(module,asof=asof),asof)) is not full_equivalent


@pytest.mark.parametrize('question',[
    'So với cùng kỳ tháng trước, doanh thu từ đầu tháng này đến hôm nay thay đổi bao nhiêu phần trăm?',
    'Doanh thu từ đầu tháng này đến hết hnay hơn hay kém cùng kỳ tháng trước bao nhiêu %?',
    'Doanh thu từ đầu tháng này đến ngày hôm nay so với cùng kỳ tháng trước tăng hay giảm bao nhiêu %?',
])
def test_independent_word_orders_and_existing_today_aliases_bind_same_request(module,question):
    contract=proof(module,question)
    assert contract['fields']['period']['value']=={'period':{'kind':'this_month'},'vs':'previous'}
    assert not conflicts(module,plan(),contract)
    assert conflicts(module,plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}}),contract)


@pytest.mark.parametrize('courtesy',['ạ','nhé','vậy'])
def test_shared_question_courtesy_is_safe_with_source_identity_veto(module,courtesy):
    question=QUESTION.rstrip('?')+' '+courtesy+'?'
    contract=proof(module,question)
    assert contract['fields']['predicates'].get('mtd_comparison') is True
    names=index();names.pairs['customer'].append((courtesy,'fictional_courtesy'))
    assert not proof(module,question,names=names)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('changes',[
    {'measure':'order_count'}, {'period':{'kind':'ytd'}}, {'args':{'per_day':True}},
    {'where':[{'field':'weekday','value':2}]}, {'by':'item'}, {'having':{'op':'gt','value':1}},
    {'pick':{'output':'count'}}, {'compare':{'kind':'diff','vs':'previous'}},
    {'compare':{'kind':'pct_change','vs':'previous','denom_where':[{'field':'weekday','value':2}]}},
    {'type':'list','items':[plan(),plan()]},
])
def test_closed_request_blocks_model_measure_grain_and_scope_drift(module,changes):
    assert conflicts(module,plan(**changes),proof(module))


@pytest.mark.parametrize('question',[
    'Không hỏi '+QUESTION, 'Ghi chú: '+QUESTION,
    QUESTION.replace('cùng kỳ tháng trước','cả tháng trước'),
    QUESTION.replace('cùng kỳ tháng trước','cùng kỳ năm trước'),
    QUESTION.replace('cùng kỳ tháng trước','"cùng kỳ tháng trước"'),
    QUESTION+' Và liệt kê khách.',
    QUESTION.replace('Doanh thu','Doanh thu của khách Aster'),
    QUESTION.replace('tăng hay giảm','giảm'),
    'So với doanh thu tháng này, doanh thu cùng kỳ tháng trước tăng hay giảm bao nhiêu %?',
    'Doanh thu cùng kỳ tháng trước so với từ đầu tháng này đến hết hôm nay tăng hay giảm bao nhiêu %?',
    'So với doanh thu từ đầu tháng này đến hết hôm nay, cùng kỳ tháng trước tăng hay giảm bao nhiêu %?',
    'Doanh thu cùng kỳ tháng trước thay đổi bao nhiêu phần trăm so với từ đầu tháng này đến hết hôm nay?',
])
def test_ambiguous_negated_literal_and_additional_scope_do_not_gain_mtd_proof(module,question):
    assert not proof(module,question)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('asof',[None,'not-a-date',pd.NaT])
def test_invalid_asof_withholds_new_proof(module,asof):
    assert not proof(module,asof=asof)['fields']['predicates'].get('mtd_comparison')


@pytest.mark.parametrize('role,label',[('item','Tháng này'),('customer','Cùng kỳ - 0912345678'),('model','Tháng-Này')])
def test_source_identity_collisions_withhold_temporal_interpretation(module,role,label):
    names=index();names.pairs[role].append((label,'fictional_identity'))
    assert not proof(module,names=names)['fields']['predicates'].get('mtd_comparison')


def test_model_cannot_replace_trusted_comparison_bounds(module):
    contract=proof(module);contract['origin']='model'
    contract['fields']['period']['value']={'period':{'kind':'this_month'},'vs':{'kind':'last_month'}}
    checked=module.validate_evidence(QUESTION,contract,names=index(),profile=PROFILE,as_of='2052-03-14')
    assert conflicts(module,plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}}),checked)


@pytest.fixture(scope='module')
def native(tmp_path_factory):
    from src.agent.data_layer import build_business_db
    from src.plan.semantic import build_semantic
    root=tmp_path_factory.mktemp('mtd_native');split=root/'split';directory=split/'data/fictional_mtd';directory.mkdir(parents=True)
    days=pd.date_range('2051-01-01','2053-12-31');pd.DataFrame({'date':days,'weekday':days.day_of_week+1}).to_csv(split/'calendar.csv',index=False)
    (split/'rulebook.md').write_bytes((ROOT/'data/train/rulebook.md').read_bytes())
    readme='# Fictional shop\n## Cột trong `sales.csv`\n- **order_id**: mã đơn\n- **ordered_at**: ngày bán\n- **item_name**: tên hàng\n- **qty**: số lượng\n- **amount**: thành tiền sau giảm\n- **status_raw**: trạng thái đơn\n## Quy ước\n- Dữ liệu đến hết 31/03/2052.\n'
    (directory/'README.md').write_text(readme)
    pd.DataFrame([dict(order_id=o,ordered_at=d,item_name='Quartz',qty=1,amount=a,status_raw=s) for o,d,a,s in [
        ('A','2052-02-10',100,'hoàn thành'),('B','2052-02-20',900,'hoàn thành'),
        ('C','2052-03-10',300,'hoàn thành'),('X','2052-03-11',1000,'hủy')]]).to_csv(directory/'sales.csv',index=False)
    db=build_business_db(directory,root/'db',split/'calendar.csv')
    sem=build_semantic('fictional_mtd',db,readme,root/'sem');assert sem.status=='ok',sem.checks
    return root,split,db,sem,NameIndex.from_semantic(sem)


def test_actual_production_gap_is_proved_by_fictional_sources(native,baseline):
    from src.plan.engine import evaluate
    _,_,_,sem,names=native
    wrong=plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}})
    contract=baseline.question_evidence(QUESTION,names,sem.profile,as_of='2052-03-14')
    assert not conflicts(baseline,wrong,contract)
    assert evaluate(wrong,sem,names,'2052-03-14',None)=={'type':'percent','answer':-70}
    assert evaluate(plan(),sem,names,'2052-03-14',None)=={'type':'percent','answer':200}


def test_native_pipeline_repairs_wrong_bounds_without_automatic_answer(module,native,monkeypatch):
    from src.plan import pipeline
    from src.plan.examples import ExamplePool
    root,split,db,_,_=native
    for name in ['question_evidence','validate_evidence','check_intent','source_plan']:monkeypatch.setattr(pipeline,name,getattr(module,name))
    class Planner:
        calls=0
        def chat(self,messages,**kwargs):
            self.calls+=1;value=plan(compare={'kind':'pct_change','vs':{'kind':'last_month'}}) if self.calls%2 else plan()
            return dict(content=json.dumps(value),finish_reason='stop',prompt_tokens=1,completion_tokens=1,latency_s=0)
    llm=Planner();pipe=pipeline.PlanPipeline(split,{'fictional_mtd':db},root/'sem',llm,ExamplePool([]))
    cfg=pipeline.PlanConfig(n_samples=2,n_examples=0,max_repairs=1,early_stop=False,intent_checks=True,source_fact_checks=True,extended_tools=True)
    record=pipe.solve(dict(id='fictional_request',business_id='fictional_mtd',question=QUESTION,as_of_date='2052-03-14'),cfg,{},2,0)
    assert record['prediction']=={'type':'percent','answer':200}
    assert record['status']=='agree' and llm.calls==4 and 'source_plan' not in record
    assert all([a['mode'] for a in s['attempts']]==['initial','repair'] for s in record['samples'])
