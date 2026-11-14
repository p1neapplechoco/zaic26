"""Fictional interface guards for stopping immediately before planner HTTP."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent


def implementation():
    path=HERE/'preselect.py'
    assert path.exists(), 'the isolated preselection child is not implemented'
    spec=importlib.util.spec_from_file_location('preselect_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_interceptor_captures_only_hashes_and_never_has_a_transport():
    module=implementation();planner=module.PlannerIntercept()
    with pytest.raises(module.PlannerStopped):
        planner.chat([{'role':'user','content':'fictional question'}],response_format={'type':'json_schema'},temperature=.6)
    assert len(planner.requests)==1 and set(planner.requests[0])=={'message_hash','schema_hash'}
    assert not hasattr(planner,'client')


class Pipeline:
    def __init__(self,module,planner,stop=True): self.module,self.llm,self.stop=module,planner,stop
    def _intent(self,q,cfg): return {'origin':'fictional-source'},None
    def candidates(self,q): return [{'field':'item','value':'Invented product'}]
    def run_sample(self,q,i,cfg,candidates=None,intent=None):
        assert i==0 and candidates==[{'field':'item','value':'Invented product'}]
        assert intent=={'origin':'fictional-source'}
        messages=[{'role':'user','content':'fictional production prompt'}]
        schema={'type':'json_schema','json_schema':{'schema':{'type':'object'}}}
        if self.stop:
            try: self.llm.chat(messages,response_format=schema)
            except self.module.PlannerStopped: pass
        return dict(status='llm_error',answer=None,example_audit=[{'row_index':239,'row_digest':'fictional-a'},{'row_index':1,'row_digest':'fictional-b'}],
            attempts=[dict(message_hash=self.module.digest(messages),schema_hash=self.module.digest(schema))])


def test_capture_runs_the_sample_interface_and_exports_no_fake_predictions():
    module=implementation();planner=module.PlannerIntercept();pipe=Pipeline(module,planner)
    q={'id':'fictional_q','business_id':'fictional_shop','question':'invented','as_of_date':'2047-06-30'}
    result=module.capture(pipe,planner,q,SimpleNamespace(intent_source='deterministic',n_examples=2))
    assert set(result)=={'id','business_id','entities','intent','production_input_sha256','example_audit','planner_message_hash','planner_schema_hash','planner_calls_blocked'}
    assert result['planner_calls_blocked']==1 and result['example_audit'][0]['row_index']==239
    assert result['planner_message_hash']==planner.requests[0]['message_hash']
    assert result['entities']==[{'field':'item','value':'Invented product'}] and result['intent']=={'origin':'fictional-source'}


def test_capture_rejects_a_path_that_never_reaches_the_planner_intercept():
    module=implementation();planner=module.PlannerIntercept();pipe=Pipeline(module,planner,stop=False)
    with pytest.raises(ValueError,match='intercept'):
        module.capture(pipe,planner,{'id':'fictional_q','business_id':'fictional_shop'},SimpleNamespace(intent_source='deterministic',n_examples=2))


def test_model_intent_is_rejected_before_any_sample_or_selector_call():
    module=implementation();planner=module.PlannerIntercept()
    with pytest.raises(ValueError,match='deterministic'):
        module.capture(None,planner,{},SimpleNamespace(intent_source='model',n_examples=2))


def test_foreign_planner_transport_is_rejected_before_sample_construction():
    module=implementation();planner=module.PlannerIntercept()
    with pytest.raises(ValueError,match='transport'):
        module.capture(SimpleNamespace(llm=object()),planner,{},SimpleNamespace(intent_source='deterministic',n_examples=2))


def test_fresh_source59_production_sample_retrieves_then_stops_before_planner_http(tmp_path):
    code=r'''
import importlib.util,json,sys
from pathlib import Path
here=Path(sys.argv[1]);work=Path(sys.argv[2])
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
lot=here.parent/'v45-lot-stock-20261115'
source=work/'source'
load(lot/'build_candidate.py','toy_builder').build_candidate(source)
load(lot/'stock_arg_contract.py','toy_args').apply_stock_arg_contract(source)
authored=load(here.parent/'v45-stock-teachers-20261115/build_teachers.py','toy_sources')
world=authored.worlds()[1]
split=work/'split';authored.write_split(split,[world])
sys.path.insert(0,str(source))
from src.plan.submit import prepare
from src.plan.pipeline import PlanConfig,PlanPipeline
from src.plan.examples import ExamplePool
dbs,failed=prepare(split,[world['business_id']],work/'prepared',llm=None)
assert not failed
pre=load(here/'preselect.py','toy_preselect')
rerank=load(here.parent/'v45-model-rerank-20261115/rerank_pool.py','toy_rerank')
class Client:
 calls=0
 def check_model(self): return {'id':'fictional','root':'fictional','parent':None}
 def context_budget(self,messages,max_tokens,thinking=False): return dict(input_tokens=100,max_model_len=32768,max_tokens=512)
 def chat(self,messages,**kwargs):
  self.calls+=1
  return dict(content='{"indices":[1,0]}',raw_content='{"indices":[1,0]}',finish_reason='stop',prompt_tokens=100,completion_tokens=7)
rows=[dict(business_id='fictional_other_'+str(i),question='Tồn hàng giả định theo đơn vị lớn?',as_of_date='2041-09-30',plan=world['plan']) for i in range(2)]
client=Client();events=[]
selector=rerank.LLMBasedExamplePool(ExamplePool(rows),client,events.append)
planner=pre.PlannerIntercept();pipe=PlanPipeline(split,dbs,work/'prepared/sem',planner,selector)
cfg=PlanConfig(**json.loads((source/'research/v45-goal/candidate-config.json').read_text()))
q={k:world[k] for k in ('id','business_id','question','as_of_date')}
with selector.question(q['id']): result=pre.capture(pipe,planner,q,cfg)
assert client.calls==len(events)==len(planner.requests)==1
assert [a['row_index'] for a in result['example_audit']]==[1,0]
assert result['planner_calls_blocked']==1
print(json.dumps({'selector_calls':client.calls,'planner_calls_blocked':len(planner.requests),'prediction_exported':'prediction' in result}))
'''
    result=subprocess.run([sys.executable,'-I','-B','-c',code,str(HERE),str(tmp_path)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)=={'selector_calls':1,'planner_calls_blocked':1,'prediction_exported':False}
