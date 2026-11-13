"""Fictional client only: accounting, direct kwargs and pre-generation context guard."""
import copy
import importlib.util
from pathlib import Path

import pytest

HERE=Path(__file__).parent
def api():
    path=HERE/'worker.py';assert path.exists(),'the V69 compatibility producer is missing'
    spec=importlib.util.spec_from_file_location('v69_compat_controls',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def bank():
    return [dict(case_id=k,messages=[{'role':'user','content':k}],response_format={'type':'json_schema','json_schema':{'schema':{'type':'object','properties':{'answer':{'type':'integer'}},'required':['answer']}}},seed=i,max_tokens=4096,thinking=True,temperature=.6) for i,k in enumerate(['good','json-error','schema-error','transport-error'])]

class FakeClient:
    def __init__(self,overflow=False):self.calls=[];self.overflow=overflow
    def context_budget(self,messages,max_tokens,thinking,*,request_timeout):
        assert max_tokens==4096 and thinking is True and request_timeout==2
        return dict(input_tokens=30000 if self.overflow else 1,max_model_len=32768,max_tokens=4096)
    def chat(self,**request):
        self.calls.append(copy.deepcopy(request));kind=request['messages'][0]['content']
        if kind=='transport-error':raise ConnectionError('fictional transport failure')
        content='{' if kind=='json-error' else '{"answer":"wrong"}' if kind=='schema-error' else '{"answer":1}'
        return dict(content=content,raw_content=content,reasoning='fictional reasoning',finish_reason='stop',prompt_tokens=1,completion_tokens=3,reasoning_tokens=2,latency_s=.01,request_id='fictional')

def test_every_error_reply_and_phase_is_retained_before_parse():
    m=api();client=FakeClient();snapshots=[]
    records,budgets=m.produce(client,bank(),lambda rows:snapshots.append(copy.deepcopy(rows)))
    assert len(client.calls)==len(records)==16 and len(budgets)==4
    assert {r['phase'] for r in records}==set(m.C.PHASES)
    assert sum(r['error'] is not None for r in records)==4
    assert sum(r['schema_valid'] for r in records)==4
    assert sum(r['parse_error'] is not None for r in records)==8
    assert all(r['state']=='complete' for r in records)
    assert any(r['reply'] is not None and r['state']=='returned' and r['parse_error'] is None for rows in snapshots for r in rows)

def test_direct_client_kwargs_and_case_request_hashes_are_stable():
    m=api();client=FakeClient();records,_=m.produce(client,bank(),lambda rows:None)
    assert all(r['thinking_token_budget']==2048 and r['thinking'] is True and r['max_tokens']==4096 for r in client.calls)
    for case in bank():
        request={k:case[k] for k in ('messages','response_format','seed','max_tokens','thinking','temperature')};request['thinking_token_budget']=2048
        expected=m.C.digest(request)
        assert {r['request_sha256'] for r in records if r['case_id']==case['case_id']}=={expected}

def test_context_overflow_refuses_before_any_generation():
    m=api();client=FakeClient(overflow=True)
    with pytest.raises(ValueError,match='context'):m.produce(client,bank(),lambda rows:None)
    assert client.calls==[]
