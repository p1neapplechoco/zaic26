"""Fictional hourly ledgers: key types follow the existing integer hour column."""
import copy
import json
from pathlib import Path

import pytest

from src.plan.engine import evaluate
from src.plan.examples import ExamplePool
from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig,PlanPipeline
from src.plan.schema import PlanError,validate
from test_plan_auxiliary import aux,sale
from test_plan_pipeline import Q,ScriptedPlanner

ROOT=Path(__file__).resolve().parents[1]
HINT='hour key output needs type=number with pick.output=key'


def hour_plan(kind='number',output='key',**extra):
    result={'type':kind,'measure':'order_count','by':'hour','period':{'kind':'this_month'}}
    if output is not None:result['pick']={'order':'desc','k':1,'output':output}
    return {**result,**extra}


@pytest.fixture
def hourly_sem(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','Parcel',10,day='2026-06-01 09:10:00'),
                             sale('O2','Parcel',20,day='2026-06-01 09:40:00'),
                             sale('O3','Parcel',1000,day='2026-06-01 16:20:00')]})
    with sem.connect() as con:
        assert con.execute('SELECT hour,count(*) FROM orders GROUP BY hour ORDER BY hour').fetchall()==[(9,2),(16,1)]
    return sem


def ev(sem,plan,trace=None):
    return evaluate(plan,sem,NameIndex.from_semantic(sem),Q['as_of_date'],None,trace)


@pytest.mark.parametrize('kind,output',[('string','key'),('date','key'),('percent','key'),('string',None),('date',None)])
def test_scalar_numeric_hour_key_has_actionable_type_and_selector_error(kind,output):
    plan=hour_plan(kind,output);before=copy.deepcopy(plan)
    with pytest.raises(PlanError,match=HINT):validate(plan)
    assert plan==before


def test_invalid_hour_key_is_rejected_before_sql_without_value_casting(hourly_sem):
    trace=[]
    with pytest.raises(PlanError,match=HINT):ev(hourly_sem,hour_plan('string'),trace)
    assert trace==[]
    assert ev(hourly_sem,hour_plan())=={'type':'number','answer':9}


@pytest.mark.parametrize('kind,plan,expected',[
    ('number',hour_plan(),9),
    ('list',hour_plan('list',pick={'k':2,'output':'key'}),[9,16]),
    ('table',hour_plan('table','table',pick={'output':'table'}),{'columns':['hour','order_count'],'rows':[[9,2],[16,1]]}),
])
def test_valid_hour_key_numbers_and_multiple_key_outputs_keep_existing_shape(hourly_sem,kind,plan,expected):
    assert validate(plan) is plan
    assert ev(hourly_sem,plan)=={'type':kind,'answer':expected}


@pytest.mark.parametrize('plan,kind,expected',[
    (hour_plan('number','value'),'number',2),
    (hour_plan('number',None),'number',2),
    (hour_plan('percent','value'),'percent',2),
    (hour_plan('percent',None),'percent',2),
    (hour_plan('number','count'),'number',2),
    (hour_plan('percent','share',having={'op':'gte','value':2}),'percent',50),
])
def test_measure_values_count_and_share_do_not_become_hour_keys(hourly_sem,plan,kind,expected):
    assert validate(plan) is plan
    assert ev(hourly_sem,plan)=={'type':kind,'answer':expected}


@pytest.mark.parametrize('by,kind,expected_type,expected',[
    ('day','string','date','2026-06-01'),('month','string','date','2026-06'),
    ('day','date','date','2026-06-01'),('item','string','string','Parcel'),
])
def test_date_and_text_group_key_semantics_are_unchanged(hourly_sem,by,kind,expected_type,expected):
    plan={**hour_plan(kind),'by':by}
    assert validate(plan) is plan
    assert ev(hourly_sem,plan)=={'type':expected_type,'answer':expected}


@pytest.mark.parametrize('feedback',[False,True])
@pytest.mark.parametrize('structured',[False,True])
def test_actual_hour_transcription_repairs_type_and_preserves_key_not_measure_value(hourly_sem,feedback,structured):
    bad=hour_plan('string',None);good=hour_plan()
    render=lambda plan:(json.dumps(plan),'stop') if structured else ('```json\n'+json.dumps(plan)+'\n```','stop')
    llm=ScriptedPlanner([render(bad),render(good)])
    pipe=PlanPipeline(ROOT/'data/train',{},hourly_sem.path.parent,llm,ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    pipe._sems[hourly_sem.biz]=(hourly_sem,NameIndex.from_semantic(hourly_sem))
    q={**Q,'business_id':hourly_sem.biz,'question':'Which hour had the most orders this month?'}
    rec=pipe.run_sample(q,0,PlanConfig(intent_checks=True,repair_context=feedback,structured_output=structured))
    assert rec['status']=='answered' and rec['answer']=={'type':'number','answer':9}
    assert HINT in rec['errors'][0] and rec['sql']
    assert rec['plans']==[bad,good]
    assert HINT in llm.calls[1][0][-1]['content']
    assert llm.calls[0][1].get('response_format')==llm.calls[1][1].get('response_format')
    assert all(not a.get('scope_findings') for a in rec['attempts'])
    if feedback:
        data=json.loads(llm.calls[1][0][-1]['content'].split('\nUNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n',1)[1])
        assert data['errors'][0]['stage']=='schema' and data['candidate']['plan']==bad
