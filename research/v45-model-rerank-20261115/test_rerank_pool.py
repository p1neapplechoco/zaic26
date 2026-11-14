"""Fictional selector clients only: no HTTP, model service, receiving data or labels."""
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
import time

import pytest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,'/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
from src.plan.examples import ExamplePool


def implementation():
    path=HERE/'rerank_pool.py'
    assert path.exists(), 'the bounded model selector is not implemented'
    spec=importlib.util.spec_from_file_location('rerank_pool_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def row(business,question,measure='revenue',**plan):
    return dict(business_id=business,question=question,as_of_date='2037-04-30',
                plan=dict(type='number',measure=measure,**plan))


class Client:
    def __init__(self,content=None,finish='stop',budget=None,error=False):
        self.content,self.finish,self.error=content,finish,error
        self.budget=budget or dict(input_tokens=20,max_model_len=32768,max_tokens=512)
        self.calls,self.budgets=[],[]
        self.identity={'id':'fictional-model','root':'/fictional/weights','parent':None}
    def check_model(self): return dict(self.identity)
    def context_budget(self,messages,max_tokens,thinking=False):
        assert max_tokens==512 and thinking is False
        self.budgets.append(messages)
        if isinstance(self.budget,Exception): raise self.budget
        return self.budget
    def chat(self,messages,**kwargs):
        assert kwargs['temperature']==0 and kwargs['thinking'] is False and kwargs['max_tokens']==512 and kwargs['seed']==0
        self.calls.append((messages,kwargs))
        if self.error: raise RuntimeError('fictional selector unavailable')
        schema=kwargs['response_format']['json_schema']['schema']['properties']['indices']
        content=self.content if self.content is not None else json.dumps({'indices':list(reversed(schema['items']['enum']))[:schema['minItems']]})
        return dict(content=content,raw_content=content,finish_reason=self.finish,prompt_tokens=20,
                    completion_tokens=7,reasoning_tokens=0,request_id='fictional-request',latency_s=.1)


@pytest.fixture
def selection():
    rows=[row('fictional_own','own'),row('fictional_source','query 2031'),row('fictional_source','other'),
          row('fictional_source','last'),row('blocked_shop','blocked'),row('fictional_source','disabled','qty'),
          row('fictional_source','invalid',args={'bogus':True})]
    base=ExamplePool(rows)
    kwargs=dict(enabled={'revenue'},comparisons=set(),allowed_businesses={'fictional_source'},extended_tools=True)
    return rows,base,kwargs


def test_selects_actual_eligible_indices_and_preserves_all_original_audit_values(selection):
    rows,base,kwargs=selection;events=[]
    client=Client('{"indices":[3,2]}')
    pool=implementation().LLMBasedExamplePool(base,client,audit_callback=events.append)
    audit=[];original=[]
    base.pick('query 2031','fictional_own',len(rows),audit=original,**kwargs)
    assert pool.pick('query 2031','fictional_own',2,audit=audit,**kwargs)==[rows[3],rows[2]]
    assert audit==[next(a for a in original if a['row_index']==i) for i in (3,2)]
    event=events[-1]
    assert event['selected_indices']==[3,2] and event['fallback_reason'] is None
    assert [r['row_index'] for r in event['chosen_rows']]==[3,2]
    assert event['model']==client.identity and event['model_called'] and event['usage']['completion_tokens']==7
    bank=json.loads(client.calls[0][0][0]['content'].split('\nBANK\n',1)[1])
    assert [r['index'] for r in bank]==[1,2,3]


def test_bank_prefix_is_stable_and_contains_only_masked_questions_and_structural_summaries():
    source=row('fictional_source','Tồn Toy A 2031','stock_big',args={'unit':'thùng'},where=[{'field':'item','value':'Toy A'}])
    source['plan']['type']='list';source['answer']='SECRET_ROW_ANSWER'
    rows=[source,row('fictional_other','Doanh thu 2032')]
    client=Client();pool=implementation().LLMBasedExamplePool(ExamplePool(rows),client)
    for question in ('Còn Toy B 2042?','Bán Toy B 2043?'):
        pool.pick(question,'fictional_own',1,candidates=iter([{'value':'Toy B'}]))
    first,second=client.calls[0][0],client.calls[1][0]
    assert first[0]==second[0]
    text=json.dumps(first,ensure_ascii=False)
    assert 'Toy A' not in text and 'Toy B' not in text and 'SECRET_ROW_ANSWER' not in text
    assert 'fictional_source' not in text and '2031' not in text and '2042' not in text
    bank=json.loads(first[0]['content'].split('\nBANK\n',1)[1])
    assert bank[0]['units']==['thùng'] and bank[0]['measures']==['stock_big']


@pytest.mark.parametrize('content,finish',[("{\"indices\":[2,2]}",'stop'),('{"indices":[0,2]}','stop'),
    ('{"indices":[true,2]}','stop'),('{"indices":[2]}','stop'),('{"indices":[2,3],"plan":{}}','stop'),
    ('```json\n{"indices":[2,3]}\n```','stop'),('{"indices":[2,3]}','length'),
    ('{"indices":[2,3],"indices":[3,2]}','stop')])
def test_invalid_cutoff_or_foreign_choice_falls_back_to_original_topk(selection,content,finish):
    _,base,kwargs=selection;events=[]
    pool=implementation().LLMBasedExamplePool(base,Client(content,finish),events.append)
    assert pool.pick('query 2031','fictional_own',2,**kwargs)==base.pick('query 2031','fictional_own',2,**kwargs)
    assert events[-1]['fallback_reason'] and events[-1]['selected_indices']==[1,3]


@pytest.mark.parametrize('budget',[dict(input_tokens=20,max_model_len=530,max_tokens=512),
    dict(input_tokens=20,max_model_len=32768,max_tokens=511),RuntimeError('tokenizer unavailable')])
def test_context_failure_never_calls_selector_generation(selection,budget):
    _,base,kwargs=selection;events=[];client=Client(budget=budget)
    pool=implementation().LLMBasedExamplePool(base,client,events.append)
    assert pool.pick('query 2031','fictional_own',2,**kwargs)==base.pick('query 2031','fictional_own',2,**kwargs)
    assert not client.calls and events[-1]['fallback_reason'] and not events[-1]['model_called']


def test_generation_error_is_audited_and_uses_original_fallback(selection):
    _,base,kwargs=selection;events=[];client=Client(error=True)
    pool=implementation().LLMBasedExamplePool(base,client,events.append)
    assert pool.pick('query 2031','fictional_own',2,**kwargs)==base.pick('query 2031','fictional_own',2,**kwargs)
    assert events[-1]['error'] and events[-1]['reply'] is None and events[-1]['model_called']


def test_cache_uses_mask_bank_k_mode_and_model_identity_not_runtime_question_ids(selection):
    rows,base,kwargs=selection;events=[];client=Client()
    pool=implementation().LLMBasedExamplePool(base,client,events.append)
    for qid,year in [('runtime_a','2031'),('runtime_b','2042')]:
        with pool.question(qid): pool.pick('query '+year,'fictional_own',2,**kwargs)
    assert len(client.calls)==1 and events[-1]['cache_hit'] and events[-1]['usage']=={}
    assert not events[-1]['call_attempted'] and not events[-1]['model_called']
    assert [e['question_id'] for e in events]==['runtime_a','runtime_b']
    pool.pick('query 2042','fictional_own',1,**kwargs)
    pool.pick('query 2042','fictional_own',1,policy='intent',**kwargs)
    rows[1]['question']='changed stored source'
    pool.pick('query 2042','fictional_own',1,policy='intent',**kwargs)
    client.identity['id']='another-verified-model'
    pool.pick('query 2042','fictional_own',1,policy='intent',**kwargs)
    assert len(client.calls)==5


def test_requested_k_is_in_cache_identity_even_when_bank_is_smaller():
    base=ExamplePool([row('a','one'),row('b','two')]);client=Client()
    pool=implementation().LLMBasedExamplePool(base,client)
    pool.pick('query','own',3);pool.pick('query','own',4)
    assert len(client.calls)==2


def test_cached_failure_still_uses_fresh_original_intent_ranking():
    base=ExamplePool([row('a','same','revenue'),row('b','same','qty')]);client=Client(error=True)
    pool=implementation().LLMBasedExamplePool(base,client)
    for measure,index in [('qty',1),('revenue',0)]:
        intent={'fields':{'measure':{'state':'known','value':measure}}}
        assert pool.pick('same','own',1,policy='intent',intent=intent)==[base.rows[index]]
    assert len(client.calls)==1


def test_audit_callback_failure_is_visible(selection):
    _,base,kwargs=selection
    def fail(event): raise RuntimeError('audit stopped')
    pool=implementation().LLMBasedExamplePool(base,Client(),fail)
    with pytest.raises(RuntimeError,match='audit stopped'): pool.pick('query 2031','fictional_own',2,**kwargs)


def test_distinct_queries_can_generate_concurrently(selection):
    _,base,kwargs=selection;events=[];barrier=threading.Barrier(2)
    class ConcurrentClient(Client):
        def chat(self,messages,**options):
            barrier.wait(timeout=2)
            return super().chat(messages,**options)
    client=ConcurrentClient();pool=implementation().LLMBasedExamplePool(base,client,events.append)
    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda q:pool.pick(q,'fictional_own',2,**kwargs),['first query','second query']))
    assert len(client.calls)==2 and all(e['fallback_reason'] is None for e in events)


def test_concurrent_identical_queries_still_generate_once(selection):
    _,base,kwargs=selection;events=[]
    class SlowClient(Client):
        def chat(self,messages,**options):
            time.sleep(.02)
            return super().chat(messages,**options)
    client=SlowClient();pool=implementation().LLMBasedExamplePool(base,client,events.append)
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda _:pool.pick('same query','fictional_own',2,**kwargs),range(4)))
    assert len(client.calls)==1 and sum(e['model_called'] for e in events)==1
