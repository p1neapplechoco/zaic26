"""Fictional optional thinking budgets; real SDK uses an in-memory transport."""
from dataclasses import asdict
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.run_identity import build_run_identity
from tests.conftest import GOOD_REPLY
from tests.test_plan_pipeline import Q, ScriptedPlanner
from tests.test_plan_source_repair import client

ROOT = Path(__file__).resolve().parents[1]

def reply():
    return {'id':'fictional-request','object':'chat.completion','created':0,'model':'fictional-model',
            'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':'{}','reasoning':'fictional'}}],
            'usage':{'prompt_tokens':7,'completion_tokens':9,'total_tokens':16}}

def wire_client(client):
    payloads=[]
    def receive(endpoint,body,timeout):
        payloads.append(body); return reply()
    return client(receive),payloads

def test_none_preserves_exact_legacy_sdk_wire(client):
    llm,payloads=wire_client(client)
    options=dict(thinking=True,temperature=.6,max_tokens=4096,seed=7,
                 response_format={'type':'json_schema','json_schema':{'name':'fictional','schema':{'type':'object'}}})
    llm.chat([{'role':'user','content':'fictional request'}],**options)
    llm.chat([{'role':'user','content':'fictional request'}],thinking_token_budget=None,**options)
    assert payloads[0]==payloads[1] and 'thinking_token_budget' not in payloads[0]

@pytest.mark.parametrize('budget',[0,2048])
def test_budget_merges_without_replacing_schema_template_or_sampler(client,budget):
    llm,payloads=wire_client(client)
    options=dict(thinking=True,temperature=.6,max_tokens=4096,seed=7,
                 response_format={'type':'json_schema','json_schema':{'name':'fictional','schema':{'type':'object'}}})
    llm.chat([],**options); llm.chat([],thinking_token_budget=budget,**options)
    assert payloads[1].pop('thinking_token_budget')==budget and payloads[1]==payloads[0]
    assert payloads[0]['chat_template_kwargs']=={'enable_thinking':True}
    assert payloads[0]['top_k']==64 and payloads[0]['top_p']==.95 and payloads[0]['skip_special_tokens'] is False

@pytest.mark.parametrize('budget,thinking,max_tokens',[(True,True,4096),(-1,True,4096),(1.5,True,4096),
    (4096,True,4096),(8192,True,4096),(0,False,4096),(0,1,4096),(0,True,True)])
def test_direct_client_refuses_invalid_budget_before_transport(client,budget,thinking,max_tokens):
    def forbidden(*args): raise AssertionError('invalid request reached transport')
    with pytest.raises(ValueError,match='thinking_token_budget'):
        client(forbidden).chat([],thinking=thinking,max_tokens=max_tokens,thinking_token_budget=budget)

@pytest.mark.parametrize('budget,thinking,max_tokens',[(True,True,4096),(-1,True,4096),(1.5,True,4096),
    (4096,True,4096),(0,False,4096),(0,1,4096),(0,True,True)])
def test_plan_config_refuses_invalid_budget(budget,thinking,max_tokens):
    with pytest.raises(ValueError,match='thinking_token_budget'):
        PlanConfig(thinking_token_budget=budget,thinking=thinking,max_tokens=max_tokens)

def pipe(sem,llm):
    return PlanPipeline(ROOT/'data/train',{},sem.path.parent,llm,ExamplePool([]))

def test_pipeline_initial_and_repair_forward_and_record_budget(tiny_sem):
    llm=ScriptedPlanner([('not-json','stop'),(GOOD_REPLY,'stop')])
    record=pipe(tiny_sem,llm).run_sample(Q,0,PlanConfig(thinking_token_budget=2048,max_repairs=1,n_examples=0))
    assert record['status']=='answered'
    assert [options['thinking_token_budget'] for _,options in llm.calls]==[2048,2048]
    assert [a['thinking_token_budget'] for a in record['attempts']]==[2048,2048]

def test_default_pipeline_preserves_kwargs_and_attempt_shape(tiny_sem):
    a=ScriptedPlanner([(GOOD_REPLY,'stop')]); b=ScriptedPlanner([(GOOD_REPLY,'stop')])
    first=pipe(tiny_sem,a).run_sample(Q,0,PlanConfig(n_examples=0))
    second=pipe(tiny_sem,b).run_sample(Q,0,PlanConfig(n_examples=0,thinking_token_budget=None))
    assert a.calls==b.calls and first==second
    assert 'thinking_token_budget' not in a.calls[0][1] and 'thinking_token_budget' not in first['attempts'][0]

def test_non_thinking_short_recovery_omits_budget_then_repairs_restore_it(tiny_sem):
    llm=ScriptedPlanner([('cut','length'),('not-json','stop'),(GOOD_REPLY,'stop')])
    record=pipe(tiny_sem,llm).run_sample(Q,0,PlanConfig(thinking_token_budget=2048,cutoff_recovery='short',n_examples=0))
    assert record['status']=='answered'
    assert [kw.get('thinking_token_budget') for _,kw in llm.calls]==[2048,None,2048]
    assert [kw['thinking'] for _,kw in llm.calls]==[True,False,True]
    assert 'thinking_token_budget' not in llm.calls[1][1]
    assert [a['thinking_token_budget'] for a in record['attempts']]==[2048,None,2048]

def test_large_recovery_validates_cap_against_effective_output_before_chat(tiny_sem):
    llm=ScriptedPlanner([('cut','length'),(GOOD_REPLY,'stop')],{'input_tokens':1,'max_model_len':32768,'max_tokens':8192})
    record=pipe(tiny_sem,llm).run_sample(Q,0,PlanConfig(thinking_token_budget=12000,max_tokens=16384,cutoff_recovery='larger',n_examples=0))
    assert record['status']=='llm_error' and len(llm.calls)==1
    assert 'thinking_token_budget' in record['attempts'][1]['call_error']

def test_model_intent_extraction_stays_non_thinking_without_budget(tiny_sem):
    llm=ScriptedPlanner([('{}','stop')])
    _,attempt=pipe(tiny_sem,llm)._intent(Q,PlanConfig(thinking_token_budget=2048,intent_checks=True,intent_source='model'))
    assert llm.calls[0][1]['thinking'] is False and 'thinking_token_budget' not in llm.calls[0][1]
    assert 'thinking_token_budget' not in attempt

def test_config_identity_distinguishes_budget_without_changing_other_fields(tmp_path):
    split=tmp_path/'split';split.mkdir();(split/'rulebook.md').write_text('fictional policy');(split/'calendar.csv').write_text('date\n2048-02-01\n')
    examples=tmp_path/'examples.jsonl';examples.write_text('')
    q={'id':'fictional','business_id':'fictional','question':'fictional request','as_of_date':'2048-02-01'}
    before=build_run_identity(split,[q],PlanConfig(),'fictional',examples=examples)
    after=build_run_identity(split,[q],PlanConfig(thinking_token_budget=2048),'fictional',examples=examples)
    assert asdict(PlanConfig())['thinking_token_budget'] is None
    assert after['config']=={**before['config'],'thinking_token_budget':2048}
    assert after['run_id']!=before['run_id']
