"""Fictional SEM38/fresh-work guards; no actual data, DB or source preparation."""
import ast
import importlib.util
import json
from pathlib import Path
import sys
import types
from unittest.mock import patch
import pytest
HERE=Path(__file__).parent
def derive():
 path=HERE/'derive.py';assert path.exists(),'deriver missing';s=importlib.util.spec_from_file_location('derive',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def ready_module():
 d=derive();source=d.readiness(HERE/d.READINESS_PARENT);m=types.ModuleType('ready38');exec(compile(source,'<ready38>','exec'),m.__dict__);return m
@pytest.mark.parametrize('version',[36,37])
def test_old_semantic_source_version_rejected_before_any_db(version,tmp_path):
 ready=ready_module();modules={'src':types.ModuleType('src'),'src.agent':types.ModuleType('src.agent'),'src.plan':types.ModuleType('src.plan'),'src.agent.data_layer':types.SimpleNamespace(CACHE_VERSION=8,_fingerprint=lambda *a:'fingerprint'),'src.plan.semantic':types.SimpleNamespace(SEM_VERSION=version,load_semantic=lambda *a:None)}
 with patch.dict(sys.modules,modules),pytest.raises(RuntimeError,match='SEM38'):ready.validate_prepared(tmp_path,tmp_path,['fictional'])
def test_derivation_keeps_no_llm_prepare_and_requires_new_native_gate():
 d=derive();text=d.worker(HERE.parent/'v56-native-preparation-tools/worker.py')
 assert 'BINDING = None' in text and "'8:38'" in text and 'llm=None' in text
 assert "'PASS_NATIVE_FULL_CPU_GATE'" in text and 'native full gate before cold preparation' in text
 assert 'never adopt or resume' in text and 'old_cache_adopted=False' in text
 assert '/marimo/goal096-v61-train30-cold-v1' in text and '/marimo/goal096-v61-public14-cold-v1' in text
 assert "semantic_version=38" in text
def test_stock_readiness_accepts_only_new_version_and_leaves_files_unchanged(tmp_path):
 ready=ready_module();work=tmp_path/'cache';(work/'db').mkdir(parents=True);(work/'sem').mkdir();biz='fictional'
 (work/'db'/f'{biz}.duckdb').write_text('fake raw');(work/'db'/f'{biz}.meta.json').write_text(json.dumps({'fingerprint':'fingerprint'}));(work/'sem'/f'{biz}.sem.duckdb').write_text('fake sem')
 meta=work/'sem'/f'{biz}.semantic.json';meta.write_text(json.dumps({'version':38,'fingerprint':'fingerprint'}));queries=[]
 class Connection:
  def __enter__(self):return self
  def __exit__(self,*a):pass
  def execute(self,q):queries.append(q);return self
  def fetchone(self):return (1,1)
 sem=types.SimpleNamespace(status='ok',connect=Connection)
 modules={'src':types.ModuleType('src'),'src.agent':types.ModuleType('src.agent'),'src.plan':types.ModuleType('src.plan'),'src.agent.data_layer':types.SimpleNamespace(CACHE_VERSION=8,_fingerprint=lambda *a:'fingerprint'),'src.plan.semantic':types.SimpleNamespace(SEM_VERSION=38,load_semantic=lambda *a:sem)}
 before={p:p.read_bytes() for p in work.rglob('*') if p.is_file()}
 with patch.dict(sys.modules,modules):assert ready.validate_prepared(tmp_path,work,[biz])=={biz:work/'db'/f'{biz}.duckdb'}
 assert before=={p:p.read_bytes() for p in before} and len(queries)==1
 meta.write_text(json.dumps({'version':36,'fingerprint':'fingerprint'}))
 with patch.dict(sys.modules,modules),pytest.raises(RuntimeError):ready.validate_prepared(tmp_path,work,[biz])
def test_pending_binding_cannot_prepare_or_adopt_old_work(tmp_path):
 d=derive();source=d.worker(HERE.parent/'v56-native-preparation-tools/worker.py');m=types.ModuleType('cold38');m.__file__=str(HERE/'worker.py');exec(compile(source,'<worker38>','exec'),m.__dict__)
 m.SPECS['fixture']={'split':str(tmp_path/'raw'),'work':str(tmp_path/'new')}
 with pytest.raises(RuntimeError,match='native full gate before cold preparation'):m.main('fixture')
 assert not (tmp_path/'new').exists()
def test_raw_manifests_are_staged_with_packet_not_dead_pod_paths():
 d=derive();text=d.worker(HERE.parent/'v56-native-preparation-tools/worker.py')
 assert "raw='/marimo/goal096-v61-preparation-control-v1/proofs/PUBLIC_RAW.json'" in text
 assert "raw='/marimo/goal096-v61-preparation-control-v1/proofs/TRAIN_RAW.json'" in text
def test_controller_derivation_is_exact_reproducible_and_strips_credentials():
 d=derive();text=d.controller(HERE.parent/'v56-native-preparation-tools/controller.py')
 assert text==(HERE/'controller.py').read_text()
 assert '/marimo/goal096-v61-' in text and 'env.pop' in text
 assert 'p.wait()' in text and 'ThreadPoolExecutor(max_workers=2)' in text
