"""Fictional public runner boundaries; no actual question, model, DB or network."""
import ast
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from dataclasses import dataclass

HERE=Path(__file__).resolve().parent
def module():
 p=HERE/'entry.py';assert p.exists(),'entry adapter missing'
 s=importlib.util.spec_from_file_location('entry',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m

class Controls(unittest.TestCase):
 def test_real_identity_bulk_hash_is_scoped_outside_workers_without_relaxing_references(self):
  m=module();real=HERE.parents[1]/'candidate-v56-grounding/src/plan/run_identity.py'
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);split=root/'public';source=root/'source/src/plan';source.mkdir(parents=True);(source/'run_identity.py').write_bytes(real.read_bytes())
   for n in ('rulebook.md','calendar.csv','data/fictional-A/raw.csv','data/fictional-B/raw.csv'):
    p=split/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fictional raw')
   examples=root/'examples.jsonl';examples.write_text('fictional examples')
   identity=types.ModuleType('src.plan.run_identity');identity.__file__=str(source/'run_identity.py');exec(compile(real.read_bytes(),str(real),'exec'),identity.__dict__)
   @dataclass
   class Cfg:n_samples:int=3
   m.ACTIVE=m.PublicFence(root/'out',split,root/'work',{'fictional-A','fictional-B'});q=[dict(id='fictional',business_id='fictional-A',question='Invented request',as_of_date='2041-04-09')]
   original=Path.open
   def guarded(path,mode='r',*args,**kwargs):m.ACTIVE('open',(str(path),mode,0));return original(path,mode,*args,**kwargs)
   with patch.dict(m.sys.modules,{'src.plan.run_identity':identity}),patch.dict(identity.os.environ,{'MODEL_PATH':''}),patch.object(Path,'open',guarded):
    with self.assertRaisesRegex(m.PublicAbort,'unselected public source'):identity.build_run_identity(split,q,Cfg(),m.MODEL,examples=examples,business_ids=['fictional-A','fictional-B'])
    got=m.build_identity(identity.build_run_identity,split,q,Cfg(),m.MODEL,examples=examples,model_info=None,business_ids=['fictional-A','fictional-B'])
    self.assertEqual(got['business_ids'],['fictional-A','fictional-B']);self.assertEqual(len(got['source_files']),4)
    with m.ACTIVE.scope('fictional-A'):
     with self.assertRaisesRegex(m.PublicAbort,'snapshots outside solve'):m.build_identity(identity.build_run_identity,split,q,Cfg(),m.MODEL,examples=examples)
    with self.assertRaisesRegex(m.PublicAbort,'frozen identity builder only'):m.build_identity(lambda:None)
   ref=source.parent/'answers.jsonl';ref.write_text('fictional forbidden reference')
   with patch.dict(m.sys.modules,{'src.plan.run_identity':identity}),patch.dict(identity.os.environ,{'MODEL_PATH':''}),patch.object(Path,'open',guarded):
    with self.assertRaisesRegex(m.PublicAbort,'reference/notebook/credential'):m.build_identity(identity.build_run_identity,split,q,Cfg(),m.MODEL,examples=examples)
 def test_official_prediction_equivalence_only_inside_real_vote(self):
  m=module();source=HERE.parents[1]/'candidate-v56-grounding/src'
  evaluator=types.ModuleType('fictional_evaluator');exec(compile((source/'evaluator.py').read_bytes(),str(source/'evaluator.py'),'exec'),evaluator.__dict__)
  tree=ast.parse((source/'plan/vote.py').read_bytes());tree.body=tree.body[1:];vote=types.ModuleType('fictional_vote');vote.score_single_prediction=evaluator.score_single_prediction;exec(compile(tree,str(source/'plan/vote.py'),'exec'),vote.__dict__)
  submit=types.SimpleNamespace(score_single_prediction=evaluator.score_single_prediction);m.fence_scoring(evaluator,vote,submit)
  self.assertTrue(vote._agree({'type':'number','answer':7},{'type':'number','answer':7}));self.assertTrue(evaluator.is_number(7))
  for fn,args in [(evaluator.score_single_prediction,({},{})),(submit.score_single_prediction,({},{})),(evaluator.evaluate_dataset,('never-opened','never-opened'))]:
   with self.assertRaises(m.PublicAbort):fn(*args)
 def test_complete_fictional_entry_bundle_and_postcheck_detect_raw_drift(self):
  m=module()
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);source=root/'source';source.mkdir();split=root/'public';split.mkdir();work=root/'cache';work.mkdir();proof=root/'proof';proof.mkdir();out=root/'run'
   def put(folder,name,value):
    path=folder/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value if isinstance(value,bytes) else json.dumps(value).encode());return path
   freeze={}
   for i in range(58):
    p=put(source,f'src/fictional-{i}.py',b'# fictional source');freeze[p.relative_to(source).as_posix()]=m.sha(p)
   p=put(source,'src/plan/examples.jsonl',b'{"fictional":"demonstration"}\n'*238);freeze[p.relative_to(source).as_posix()]=m.sha(p);m.CORPUS=m.sha(p)
   sf=put(proof,'source-freeze.json',freeze);source_pin=m.sha(sf)
   cfg=dict(n_samples=3,max_repairs=2,temperature=.6,thinking=True,max_tokens=4096,intent_source='deterministic',cutoff_recovery='legacy');cf=put(proof,'candidate-config.json',cfg);m.CONFIG=m.sha(cf)
   biz=['fictional-'+str(i) for i in range(14)]
   for i in range(94):put(split,f'data/{biz[i%14]}/raw-{i}.csv',b'fictional raw')
   for n in ['calendar.csv','rulebook.md','questions.jsonl']:put(split,n,b'fictional opaque input')
   raw={p.relative_to(split).as_posix():m.sha(p) for p in split.rglob('*') if p.is_file()};m.QUESTIONS=raw['questions.jsonl'];rf=put(proof,'raw-input-freeze.json',{'public_test':{n:p for n,p in raw.items() if n!='questions.jsonl'}});m.RAW=m.sha(rf)
   prepared={}
   for b in biz:
    for f,s in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]:
     p=put(work,f+'/'+b+s,b'fictional prepared bytes');prepared[p.relative_to(work).as_posix()]=m.sha(p)
   deps={n:p for n,p in list(freeze.items())[:27]};dbs={b:str(work/'db'/(b+'.duckdb')) for b in biz}
   preparation=dict(source_freeze_sha256=m.OLD_SOURCE,cache_version=8,semantic_version=36,businesses=biz,failed={},raw_inputs_sha256=raw,prepared_files=prepared,databases=dbs,readiness=dbs,preparation_dependencies=deps)
   pp=put(proof,'PREPARATION.json',preparation);m.PREPARATION=m.sha(pp)
   cp=put(proof,'PREPARATION_COMPATIBILITY.json',dict(status='EXACT_27_PREPARATION_DEPENDENCY_COMPATIBILITY',preparation_sha256=m.PREPARATION,parent_source_freeze_sha256=m.OLD_SOURCE,candidate_source_freeze_sha256=source_pin,preparation_relabelled=False,dependencies=deps))
   native_full=root/'full';native_full.mkdir();full_files={'launch.json':dict(pid=777,proc_start_ticks=888,cwd=str(source)),'result.json':dict(pid=777,proc_start_ticks=888,returncode=0,source_freeze_sha256=source_pin),'SOURCE_BEFORE.json':freeze,'SOURCE_AFTER.json':freeze}
   for n,v in full_files.items():put(native_full,n,v)
   put(native_full,'full.log',b'fictional pass');suite=ET.Element('testsuite',tests='4011',failures='0',errors='0',skipped='13')
   for i in range(4011):
    case=ET.SubElement(suite,'testcase',name='fictional-'+str(i))
    if i<13:ET.SubElement(case,'skipped',message='fictional optional module')
   ET.ElementTree(suite).write(native_full/'full.xml')
   fg=put(proof,'FULL_GATE.json',dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V59',source_freeze_sha256=source_pin,returncode=0,native_duckdb_version='1.5.4',selected_cases=4011,passed=3998,skipped=13,failures=0,errors=0,deselected=1,source_before_after_unchanged=True,original_4010_case_ids_preserved=True,exact_13_skip_ids_and_reasons_preserved=True,new_skips_or_assertion_edits=0,evidence={n:dict(path=str(native_full/n),sha256=m.sha(native_full/n)) for n in (*full_files,'full.log','full.xml')}))
   m.MODEL_ROOT=str(root/'model');adapter=root/'adapter';adapter.mkdir();put(Path(m.MODEL_ROOT),'model.safetensors',b'fictional base');put(adapter,'adapter.safetensors',b'fictional rejected adapter')
   mp=put(proof,'MODEL_AND_ADAPTER_BEFORE_SERVICE.json',dict(model_files={'model.safetensors':{'sha256':m.sha(Path(m.MODEL_ROOT)/'model.safetensors')}},adapter_files={'adapter.safetensors':m.sha(adapter/'adapter.safetensors')}))
   service,cards,_=self.service(m);service['argv'][-1]=json.dumps(dict(name=m.REJECTED,path=str(adapter),base_model_name=m.MODEL));cards['data'][1]['root']=str(adapter);service['model_and_adapter_proof_sha256']=m.sha(mp)
   sp=put(proof,'SHARED_SERVICE.json',service);m.SERVICE=m.sha(sp);mc=put(proof,'MODEL_CARDS.json',cards)
   er=put(proof,'EVALUATION_RUNTIME.json',dict(python_prefix='/marimo/zaic26-evaluation-venv',packages=dict(duckdb='1.5.4',openai='3.49.0',vllm='0.33.0',torch='2.14.0',transformers='5.20.2')))
   readonly=HERE.parent/'clean-dev-raw-teacher-pilot/worker.py';binding=dict(status='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING',source_experiment='V59',source_root=str(source),split=str(split),work=str(work),out=str(out),source_freeze_sha256=source_pin,config_sha256=m.CONFIG,corpus_sha256=m.CORPUS,question_sha256=m.QUESTIONS,raw_manifest_sha256=m.RAW,preparation_sha256=m.PREPARATION,full_gate_sha256=m.sha(fg),selected_model=m.MODEL,adapter_root=str(adapter),readonly_helper=str(readonly),readonly_helper_sha256=m.READONLY,proofs={p.name:dict(path=str(p),sha256=m.sha(p)) for p in [sf,cf,rf,pp,cp,fg,sp,mc,mp,er]})
   bp=put(root,'BINDING.json',binding);args=types.SimpleNamespace(root=source,split=split,work=work,out=out,base_url='http://127.0.0.1:8000/v1',workers=32,server_max_num_seqs=48,infra_retries=2,check_inputs=True)
   guard=types.SimpleNamespace(__file__=str(HERE/'train_guard.py'))
   with patch.dict(m.sys.modules,{'train_guard':guard}),patch.object(m.sys,'addaudithook') as audit,patch.object(m.platform,'platform',return_value='fictional'),patch.object(m.sys,'pycache_prefix',None),patch.object(m.sys,'dont_write_bytecode',True),patch.dict(m.sys.modules):
    got,_,p,_=m.check_binding(bp,m.sha(bp),args);self.assertEqual(got,binding);audit.assert_called_once();m.check_preflight();m.check_runtime_inputs(args,p)
    with self.assertRaises(m.PublicAbort):m.sys.modules['openai'].OpenAI()
    (split/'calendar.csv').write_bytes(b'changed')
    with self.assertRaises(m.PublicAbort):m.check_runtime_inputs(args,p)
 def test_pipeline_wrapper_and_readiness_preserve_real_arguments_and_results(self):
  m=module()
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);m.ACTIVE=m.PublicFence(r/'out',r/'public',r/'work',{'fictional-A','fictional-B'});calls=[];answer=object()
   def solve(*args,**kwargs):
    self.assertEqual(m.ACTIVE.local.biz,args[0]['business_id']);calls.append((args,kwargs));return answer
   pipe=types.SimpleNamespace(solve=solve);self.assertIs(m.scope_pipeline(pipe),pipe)
   q={'business_id':'fictional-A'};self.assertIs(pipe.solve(q,'config',{},3,.6),answer);self.assertEqual(calls,[((q,'config',{},3,.6),{})])
   self.assertIsNone(m.ACTIVE.local.biz)
   def ready(split,work,businesses):
    self.assertEqual(businesses,[m.ACTIVE.local.biz]);return {businesses[0]:work/'db'/(businesses[0]+'.duckdb')}
   got=m.validate_prepared(ready,r/'public',r/'work',['fictional-A','fictional-B']);self.assertEqual(set(got),{'fictional-A','fictional-B'})
 def test_actual_native_full_gate_junit_process_and_manifest_closure(self):
  m=module()
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);source=root/'source';source.mkdir();(source/'fictional.py').write_text('fictional')
   manifest={str(source/'fictional.py'):m.sha(source/'fictional.py')}
   values={'launch.json':dict(pid=731,proc_start_ticks=999,cwd=str(source)),'result.json':dict(pid=731,proc_start_ticks=999,returncode=0,source_freeze_sha256='a'*64),'SOURCE_BEFORE.json':manifest,'SOURCE_AFTER.json':manifest}
   for name,value in values.items():(root/name).write_text(json.dumps(value))
   (root/'full.log').write_text('fictional pass')
   suite=ET.Element('testsuite',tests='4011',failures='0',errors='0',skipped='13')
   for i in range(4011):
    case=ET.SubElement(suite,'testcase',name='fictional-'+str(i))
    if i<13:ET.SubElement(case,'skipped',message='fictional unchanged optional module')
   ET.ElementTree(suite).write(root/'full.xml')
   v=dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V59',source_freeze_sha256='a'*64,returncode=0,native_duckdb_version='1.5.4',selected_cases=4011,passed=3998,skipped=13,failures=0,errors=0,deselected=1,source_before_after_unchanged=True,original_4010_case_ids_preserved=True,exact_13_skip_ids_and_reasons_preserved=True,new_skips_or_assertion_edits=0,evidence={n:dict(path=str(root/n),sha256=m.sha(root/n)) for n in (*values,'full.log','full.xml')})
   m.check_full(v,dict(source_experiment='V59',source_freeze_sha256='a'*64),{str(source/'fictional.py'):m.sha(source/'fictional.py')})
   for patch in [dict(returncode=True),dict(native_duckdb_version='2.0.0'),dict(selected_cases=4010),dict(original_4010_case_ids_preserved=False),dict(new_skips_or_assertion_edits=1)]:
    with self.subTest(patch=patch),self.assertRaises(m.PublicAbort):m.check_full(v|patch,dict(source_experiment='V59',source_freeze_sha256='a'*64),manifest)
   (root/'SOURCE_AFTER.json').write_text('{}')
   with self.assertRaises(m.PublicAbort):m.check_full(v,dict(source_experiment='V59',source_freeze_sha256='a'*64),manifest)
 def service(self,m):
  adapter='/marimo/fictional/group-0004/adapter';argv=['/marimo/zaic26-evaluation-venv/bin/python','serve',m.MODEL_ROOT,'--served-model-name',m.MODEL,'--revision',m.REVISION,'--tokenizer-revision',m.REVISION,'--dtype','bfloat16','--max-model-len','32768','--max-num-seqs','48','--port','8000','--enable-prefix-caching','--enable-lora','--max-loras','1','--max-lora-rank','8','--lora-dtype','bfloat16','--lora-modules',json.dumps(dict(name=m.REJECTED,path=adapter,base_model_name=m.MODEL))]
  receipt=dict(pid=777,pgid=777,start_ticks=888,argv=argv)
  cards=dict(data=[dict(id=m.MODEL,root=m.MODEL_ROOT,parent=None,max_model_len=32768),dict(id=m.REJECTED,root=adapter,parent=m.MODEL,max_model_len=None)])
  return receipt,cards,adapter
 def test_exact_base_alias_on_local_two_card_service(self):
  m=module();r,c,a=self.service(m);m.check_service(r,c,a)
  for cards in [dict(data=c['data'][:1]),dict(data=c['data']+[c['data'][0]]),dict(data=[c['data'][0]|{'parent':m.REJECTED},c['data'][1]]),dict(data=[c['data'][0],c['data'][1]|{'root':'wrong'}])]:
   with self.assertRaises((ValueError,m.PublicAbort)):m.check_service(r,cards,a)
  r['argv'][0]='/marimo/wrong/bin/python'
  with self.assertRaises((ValueError,m.PublicAbort)):m.check_service(r,c,a)
 def test_old_preparation_is_compatible_only_through_exact_dependencies(self):
  m=module();deps={f'src/fictional-{i}.py':str(i).zfill(64) for i in range(27)}
  p=dict(source_freeze_sha256=m.OLD_SOURCE,preparation_dependencies=deps,cache_version=8,semantic_version=36)
  c=dict(status='EXACT_27_PREPARATION_DEPENDENCY_COMPATIBILITY',preparation_sha256=m.PREPARATION,parent_source_freeze_sha256=m.OLD_SOURCE,candidate_source_freeze_sha256='a'*64,preparation_relabelled=False,dependencies=deps)
  m.check_compatibility('a'*64,deps,p,c)
  for patch in [dict(preparation_relabelled=True),dict(candidate_source_freeze_sha256=m.OLD_SOURCE),dict(dependencies=deps|{'src/fictional-0.py':'wrong'})]:
   with self.assertRaises((ValueError,m.PublicAbort)):m.check_compatibility('a'*64,deps,p,c|patch)
 def test_pending_binding_and_wrong_public_config_are_rejected(self):
  m=module()
  with self.assertRaises((ValueError,m.PublicAbort)):m.binding_shape({'status':'PENDING'})
  b=dict(status='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING',source_root='/marimo/fictional/source',split='/marimo/fictional/public',work='/marimo/fictional/cache',out='/marimo/fictional/run',source_freeze_sha256='a'*64,config_sha256=m.CONFIG,corpus_sha256=m.CORPUS,question_sha256=m.QUESTIONS,raw_manifest_sha256=m.RAW,preparation_sha256=m.PREPARATION,full_gate_sha256='b'*64,selected_model=m.MODEL,source_experiment='V59',proofs={})
  m.binding_shape(b)
  m.binding_shape(b|dict(source_experiment='V60'))
  for patch in [dict(selected_model=m.REJECTED),dict(config_sha256='wrong'),dict(corpus_sha256='wrong'),dict(source_experiment='V56')]:
   with self.assertRaises((ValueError,m.PublicAbort)):m.binding_shape(b|patch)
 def test_readonly_scope_write_credentials_and_loopback_fences(self):
  m=module()
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);f=m.PublicFence(r/'out',r/'public',r/'work',{'fictional-A','fictional-B'})
   with f.scope('fictional-A'):
    f('open',(str(r/'public/data/fictional-A/raw.csv'),'r',0));f('open',(str(r/'work/sem/fictional-A.semantic.json'),'r',0))
    for p in [r/'public/data/fictional-B/raw.csv',r/'work/db/fictional-B.duckdb',r/'public/answers.jsonl',r/'.env',r/'notebook.py']:
     with self.subTest(path=p),self.assertRaises(m.PublicAbort):f('open',(str(p),'r',0))
   with self.assertRaises(m.PublicAbort):f('open',(str(r/'public/data/fictional-A/raw.csv'),'r',0))
   with self.assertRaises(m.PublicAbort):f('open',(str(r/'public/calendar.csv'),'w',0))
   for event,args in [('socket.connect',(None,('example.com',443))),('subprocess.Popen',()),('os.fork',())]:
    with self.assertRaises(m.PublicAbort):f(event,args)
 def test_only_base_chat_and_scoped_metadata_requests_are_forwarded(self):
  m=module()
  with tempfile.TemporaryDirectory() as t:
   r=Path(t);f=m.PublicFence(r/'out',r/'public',r/'work',{'fictional-A'});reply=types.SimpleNamespace(read=lambda:None);sent=[]
   delegate=types.SimpleNamespace(handle_request=lambda req:(sent.append(req),reply)[1])
   req=types.SimpleNamespace(method='POST',url=m.ENDPOINT,content=json.dumps({'model':m.MODEL,'messages':[]}).encode())
   with f.scope('fictional-A'):
    self.assertIs(f.forward(req,delegate),reply)
    bad=types.SimpleNamespace(method='POST',url=m.ENDPOINT,content=json.dumps({'model':m.REJECTED}).encode())
    with self.assertRaises(m.PublicAbort):f.forward(bad,delegate)
   with f.observation():self.assertIs(f.forward(types.SimpleNamespace(method='GET',url=m.MODELS),delegate),reply)
   with self.assertRaises(m.PublicAbort):f.forward(req,delegate)
   self.assertEqual(len(sent),2)
 def test_existing_pure_journal_and_canonical_policy_is_retained(self):
  m=module();g=m.load(HERE/'train_guard.py',m.GUARD,'fictional_guard');q=dict(id='fictional',business_id='fictional-A',question='fictional question',as_of_date='2041-04-09')
  row=q|dict(run_id='a'*64,data_version='8:36',question_hash=g.digest(q),status='agree',prediction={'type':'number','answer':3})
  latest,counts=g.strict_records([row],[q],'a'*64,2);g.check_canonical([row],[q],latest)
  with self.assertRaises(RuntimeError):g.strict_records([row,row],[q],'a'*64,2)
  with self.assertRaises(RuntimeError):g.strict_records([row|{'run_id':'foreign'}],[q],'a'*64,2)

if __name__=='__main__':unittest.main()
