"""Fictional preparation-mode controls for the versioned V69 runner."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE=Path(__file__).parent

def api():
    path=HERE/'driver.py';assert path.exists(),'the V69 pilot derivative is missing'
    spec=importlib.util.spec_from_file_location('v69_pilot_controls',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

@pytest.fixture
def prep(tmp_path,monkeypatch):
    m=api();path=HERE.parent/'dev160-source-repair-compat-review-r2/test_compatibility.py'
    spec=importlib.util.spec_from_file_location('v69_fictional_cache_fixture',path)
    old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old);f=old.pilot.__wrapped__(tmp_path,monkeypatch)
    source=json.loads((tmp_path/'SOURCE_FREEZE.json').read_bytes())
    f.prep_value.update(source_freeze_sha256=m.SOURCE_SHA,full_gate_sha256='d'*64)
    f.prep.write_text(json.dumps(f.prep_value))
    b=dict(preparation=str(f.prep),preparation_mode='fresh_v69',preparation_sha256=hashlib.sha256(f.prep.read_bytes()).hexdigest(),full_sha256='d'*64)
    return m,f,b,source,tmp_path/'candidate',tmp_path/'raw',tmp_path/'fresh-work'

def test_fresh_v69_receipt_preserves_its_own_history_and_proves_all_inputs(prep):
    m,f,b,source,root,split,work=prep;before=f.prep.read_bytes()
    value=m.validate_preparation(b,root,split,work,source)
    assert value['preparation_mode']=='fresh_v69' and value['new_preparation_performed'] is True
    assert value['cache_reuse_by_exact_dependency_proof'] is False and f.prep.read_bytes()==before

@pytest.mark.parametrize('defect',['mode','old_source','old_full','adopted','drift'])
def test_unknown_or_mismatched_preparation_cannot_enter_qa(prep,defect):
    m,f,b,source,root,split,work=prep
    if defect=='mode':b['preparation_mode']='unknown'
    elif defect=='old_source':f.prep_value['source_freeze_sha256']=m.OLD_SOURCE_SHA
    elif defect=='old_full':f.prep_value['full_gate_sha256']=m.OLD_FULL_SHA
    elif defect=='adopted':f.prep_value['old_cache_adopted']=True
    else:f.db.write_bytes(b'fictional prepared bytes changed')
    f.prep.write_text(json.dumps(f.prep_value));b['preparation_sha256']=hashlib.sha256(f.prep.read_bytes()).hexdigest()
    with pytest.raises(ValueError):m.validate_preparation(b,root,split,work,source)

def test_reuse_mode_cannot_relabel_an_unproven_cache_as_original(prep):
    m,_,b,source,root,split,work=prep;b['preparation_mode']='exact_original_reuse'
    with pytest.raises(ValueError):m.validate_preparation(b,root,split,work,source)

def test_unbound_template_refuses_before_question_selection(tmp_path,monkeypatch):
    m=api();p=tmp_path/'binding.json';p.write_text(json.dumps({'status':'UNBOUND_PREPARED_ONLY'}))
    def forbidden(*a,**k):raise AssertionError('unbound question selection')
    monkeypatch.setattr(m.P,'select_questions',forbidden)
    with pytest.raises(ValueError):m.main(p,hashlib.sha256(p.read_bytes()).hexdigest(),'qwen35','preflight')

def test_runtime_records_actual_static_gpu_without_generation(tmp_path,monkeypatch):
    m=api();proc=tmp_path/'proc';(proc/'123').mkdir(parents=True);(proc/'123/environ').write_bytes(b'VLLM_BATCH_INVARIANT=0\0VLLM_USE_FLASHINFER_SAMPLER=0\0')
    monkeypatch.setattr(m,'PROC_ROOT',proc);calls=[]
    def query(argv,**kwargs):
        calls.append((argv,kwargs));return SimpleNamespace(stdout='GPU-fictional, fictional card, 96000, fictional driver\n')
    monkeypatch.setattr(m.subprocess,'run',query)
    guard=SimpleNamespace(runtime_observation=lambda *a:{'stable':{'packages':{'fictional':'1'}}})
    value=m.observed_runtime(guard,None,{'pid':123},m.EXPECTED_ENV)
    assert value['stable']['gpu_hardware_csv']==['GPU-fictional, fictional card, 96000, fictional driver']
    assert value['stable']['serving_environment']==m.EXPECTED_ENV and calls[0][1]['timeout']==5 and calls[0][1]['check'] is True
