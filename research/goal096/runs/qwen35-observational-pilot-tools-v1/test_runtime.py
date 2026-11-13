"""Fictional process-environment controls; no native/proc/model/data reads."""
import importlib.util
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE=Path(__file__).parent

def api():
    path=HERE/'driver.py'
    assert path.exists(), 'the separately scoped BI0 driver is missing'
    spec=importlib.util.spec_from_file_location('qwen_bi0_controls',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def environment(tmp_path,monkeypatch,raw):
    m=api();proc=tmp_path/'proc';p=proc/'123';p.mkdir(parents=True);(p/'environ').write_bytes(raw)
    monkeypatch.setattr(m,'PROC_ROOT',proc)
    return m,{'pid':123},dict(VLLM_BATCH_INVARIANT='0',VLLM_USE_FLASHINFER_SAMPLER='0')

def test_actual_bi0_capture_returns_only_whitelisted_runtime_fields(tmp_path,monkeypatch):
    m,service,expected=environment(tmp_path,monkeypatch,b'IRRELEVANT=fictional-secret\0VLLM_BATCH_INVARIANT=0\0VLLM_USE_FLASHINFER_SAMPLER=0\0')
    assert m.serving_environment(service,expected)==expected

@pytest.mark.parametrize('raw',[b'VLLM_BATCH_INVARIANT=1\0VLLM_USE_FLASHINFER_SAMPLER=0\0',
    b'VLLM_BATCH_INVARIANT=0\0',b'VLLM_BATCH_INVARIANT=0\0VLLM_BATCH_INVARIANT=0\0VLLM_USE_FLASHINFER_SAMPLER=0\0'])
def test_wrong_missing_or_duplicate_actual_policy_refuses(tmp_path,monkeypatch,raw):
    m,service,expected=environment(tmp_path,monkeypatch,raw)
    with pytest.raises(ValueError):m.serving_environment(service,expected)

def test_binding_cannot_relabel_bi1_as_observational_bi0(tmp_path,monkeypatch):
    m,service,expected=environment(tmp_path,monkeypatch,b'VLLM_BATCH_INVARIANT=1\0VLLM_USE_FLASHINFER_SAMPLER=0\0')
    with pytest.raises(ValueError):m.serving_environment(service,{**expected,'VLLM_BATCH_INVARIANT':'1'})

def test_runtime_records_the_actual_policy_without_replacing_original_guard(tmp_path,monkeypatch):
    m,service,expected=environment(tmp_path,monkeypatch,b'VLLM_BATCH_INVARIANT=0\0VLLM_USE_FLASHINFER_SAMPLER=0\0')
    calls=[]
    def original(llm,receipt):
        calls.append((llm,receipt));return {'stable':{'served':{'fictional':True}}}
    guard=SimpleNamespace(runtime_observation=original)
    result=m.observed_runtime(guard,'fictional-client',service,expected)
    assert calls==[('fictional-client',service)] and guard.runtime_observation is original
    assert result['stable']['serving_environment']==expected and result['stable']['served']=={'fictional':True}

def test_original_protocol_binding_cannot_activate_new_driver(tmp_path):
    m=api();path=tmp_path/'binding.json'
    path.write_text(json.dumps({'status':'BOUND_FROZEN_MODEL_FAMILY_DEV160','family':'qwen35'}))
    with pytest.raises(ValueError,match='isolated BI0'):
        m.load_binding(path,hashlib.sha256(path.read_bytes()).hexdigest(),'qwen35')
