"""Fictional V61 cold/source/service identity; no real data, SDK or network."""
import ast,importlib.util,json,types
from pathlib import Path
import pytest
HERE=Path(__file__).parent;RUNS=HERE.parent
SOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
def module(name):
 p=HERE/(name+'.py')
 if not p.exists():p=RUNS/'v59-public-native-tools'/(name+'.py')
 s=importlib.util.spec_from_file_location('fictional_v61_'+name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def binding(m):return dict(status='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING',source_experiment='V61',source_root='/fictional/source',split='/fictional/raw',work='/fictional/fresh38',out='/fictional/run',source_freeze_sha256=SOURCE,config_sha256=m.CONFIG,corpus_sha256=m.CORPUS,question_sha256=m.QUESTIONS,raw_manifest_sha256=m.RAW,preparation_sha256='a'*64,service_sha256='b'*64,full_gate_sha256='c'*64,selected_model=m.MODEL,proofs={})
def test_dynamic_fresh_proofs_and_exact_V61_source():
 m=module('entry');b=binding(m);m.binding_shape(b)
 for patch in [dict(source_experiment='V60'),dict(source_freeze_sha256='d'*64),dict(preparation_sha256=None),dict(service_sha256=None),dict(status='PENDING')]:
  with pytest.raises(m.PublicAbort):m.binding_shape(b|patch)
def test_one_base_service_accepts_no_adapter_or_lora_dependency():
 m=module('entry');argv=['/marimo/zaic26-evaluation-venv/bin/python','serve',m.MODEL_ROOT,'--served-model-name',m.MODEL,'--revision',m.REVISION,'--tokenizer-revision',m.REVISION,'--dtype','bfloat16','--max-model-len','32768','--max-num-seqs','48','--port','8000','--enable-prefix-caching']
 r=dict(pid=77,pgid=77,start_ticks=88,argv=argv);cards={'data':[dict(id=m.MODEL,root=m.MODEL_ROOT,parent=None,max_model_len=32768)]};m.check_service(r,cards)
 for rr,cc in [(r|{'argv':argv+['--enable-lora']},cards),(r,{'data':cards['data']*2}),(r,{'data':[cards['data'][0]|{'parent':'adapter'}]}),(r|{'argv':['/wrong/python',*argv[1:]]},cards)]:
  with pytest.raises(m.PublicAbort):m.check_service(rr,cc)
def prep(m):
 deps={f'src/fake{i}.py':str(i).zfill(64) for i in range(27)}
 p=dict(status='native_public_sources_prepared_no_inference',source_freeze_sha256=SOURCE,source_archive_sha256=m.CAPSULE,full_gate_sha256='c'*64,config_sha256=m.CONFIG,cache_version=8,semantic_version=38,preparation_dependencies=deps,cold=True,old_cache_adopted=False,source_before_after_unchanged=True,raw_before_after_unchanged=True,preparation_llm_calls=0,model_calls=0,metadata_cards_supplied=False,question_payloads_decoded=0,reference_files_opened=0)
 return deps,p
@pytest.mark.parametrize('change',[None,{'semantic_version':36},{'semantic_version':37},{'old_cache_adopted':True},{'cold':False},{'source_freeze_sha256':'d'*64},{'full_gate_sha256':'d'*64},{'model_calls':1}])
def test_only_fresh_same_source_SEM38_preparation(change):
 m=module('entry');assert callable(getattr(m,'check_preparation',None)),'fresh preparation proof function missing';d,p=prep(m)
 if change:
  with pytest.raises(m.PublicAbort):m.check_preparation(SOURCE,d,p|change,d,'c'*64)
 else:m.check_preparation(SOURCE,d,p,d,'c'*64)
def test_driver_generation_tail_is_parent_AST_identical_and_pending():
 m=module('derive');assert hasattr(m,'driver'),'V61 driver derivation missing';parent=RUNS/'v59-public-native-tools/full_public.py';text=m.driver(parent,'a'*64)
 before=parent.read_text().split("    os.environ['MODEL_REVISION']",1)[1];after=text.split("    os.environ['MODEL_REVISION']",1)[1]
 assert ast.dump(ast.parse('def tail():\n    os.environ[\'MODEL_REVISION\']'+before))==ast.dump(ast.parse('def tail():\n    os.environ[\'MODEL_REVISION\']'+after))
 assert 'BINDING = None' in text and 'SEM_VERSION != 38' in text
def test_guard_logic_unchanged_only_data_identity():
 m=module('derive');assert hasattr(m,'guard'),'V61 guard derivation missing';p=RUNS/'v59-public-native-tools/train_guard.py';text=m.guard(p)
 assert "DATA_VERSION = '8:38'" in text
 def functions(s):return {n.name:ast.dump(n) for n in ast.parse(s).body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
 assert functions(text)==functions(p.read_text())
@pytest.mark.parametrize('name',['test_real_identity_bulk_hash_is_scoped_outside_workers_without_relaxing_references','test_official_prediction_equivalence_only_inside_real_vote','test_pipeline_wrapper_and_readiness_preserve_real_arguments_and_results','test_readonly_scope_write_credentials_and_loopback_fences','test_only_base_chat_and_scoped_metadata_requests_are_forwarded'])
def test_inherited_real_fences_and_wrappers(name,monkeypatch):
 p=RUNS/'v59-public-native-tools/test_entry.py';s=importlib.util.spec_from_file_location('inherited_public_controls',p);old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
 def fresh():
  m=module('entry');m.REJECTED='fictional-wrong-model';return m
 monkeypatch.setattr(old,'module',fresh);getattr(old.Controls(methodName=name),name)()
def test_exact4190_native_full_proof_and_old_count_refusal(tmp_path):
 import xml.etree.ElementTree as ET
 m=module('entry');source=tmp_path/'source';source.mkdir();p=source/'fake.py';p.write_text('fictional source');pins={str(p):m.sha(p)}
 metadata={'launch.json':dict(pid=71,proc_start_ticks=91,cwd=str(source)),'result.json':dict(pid=71,proc_start_ticks=91,returncode=0,source_freeze_sha256=SOURCE),'SOURCE_BEFORE.json':pins,'SOURCE_AFTER.json':pins}
 for n,v in metadata.items():(tmp_path/n).write_text(json.dumps(v))
 (tmp_path/'full.log').write_text('fictional full pass');suite=ET.Element('testsuite')
 for i in range(4190):
  c=ET.SubElement(suite,'testcase',name='fictional-'+str(i))
  if i<13:ET.SubElement(c,'skipped',message='fictional original skip')
 ET.ElementTree(suite).write(tmp_path/'full.xml')
 v=dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V61',source_freeze_sha256=SOURCE,returncode=0,native_duckdb_version='1.5.4',selected_cases=4190,passed=4177,skipped=13,failures=0,errors=0,deselected=1,source_before_after_unchanged=True,original_4010_case_ids_preserved=True,exact_13_skip_ids_and_reasons_preserved=True,new_skips_or_assertion_edits=0,evidence={n:dict(path=str(tmp_path/n),sha256=m.sha(tmp_path/n)) for n in [*metadata,'full.log','full.xml']})
 m.check_full(v,binding(m),pins)
 for patch in [dict(selected_cases=4167),dict(returncode=True),dict(candidate_name='V60'),dict(source_before_after_unchanged=False)]:
  with pytest.raises(m.PublicAbort):m.check_full(v|patch,binding(m),pins)
def test_new_guard_accepts38_and_refuses36_record_identity():
 m=module('entry');p=HERE/'train_guard.py';g=m.load(p,m.GUARD,'fictional38_guard');q=dict(id='fake',business_id='fake-shop',question='invented request',as_of_date='2042-02-04')
 r=q|dict(run_id='a'*64,data_version='8:38',question_hash=g.digest(q),status='agree',prediction={'type':'number','answer':4})
 latest,_=g.strict_records([r],[q],'a'*64,2);g.check_canonical([r],[q],latest)
 with pytest.raises(RuntimeError):g.strict_records([r|{'data_version':'8:36'}],[q],'a'*64,2)
def test_model_proof_pins_exact_seven_names_hashes_and_base_identity():
 m=module('entry');assert callable(getattr(m,'check_model',None)),'new base model proof gate missing'
 files={n:dict(sha256=v,bytes=1) for n,v in m.MODEL_FILES.items()};p=dict(status='PINNED_BASE_VERIFIED_BEFORE_BASE_ONLY_SERVICE',model_files=files,model_root=m.MODEL_ROOT,revision=m.REVISION,selected_adapter=False)
 m.check_model(p)
 wrong=dict(files);n=next(iter(wrong));wrong[n]=wrong[n]|{'sha256':'a'*64}
 for patch in [dict(status='PENDING'),dict(revision='wrong'),dict(model_root='/wrong'),dict(selected_adapter=True),dict(model_files=wrong)]:
  with pytest.raises(m.PublicAbort):m.check_model(p|patch)
def test_pinned_derivations_reproduce_delivered_files():
 m=module('derive');parent=RUNS/'v59-public-native-tools'
 assert m.entry(parent/'entry.py')==(HERE/'entry.py').read_text()
 assert m.guard(parent/'train_guard.py')==(HERE/'train_guard.py').read_text()
 pin=__import__('hashlib').sha256((HERE/'entry.py').read_bytes()).hexdigest()
 assert m.driver(parent/'full_public.py',pin)==(HERE/'full_public.py').read_text()
 assert (HERE/'runner_readiness.py').read_bytes()==(RUNS/'v61-native-preparation-tools/readiness.py').read_bytes()
