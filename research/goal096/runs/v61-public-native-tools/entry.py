"""Small proof and read-only adapter for a fresh base-only PUBLIC1000 run."""
import ast
from contextlib import contextmanager
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import sys
import threading
import types
import xml.etree.ElementTree as ET

CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
QUESTIONS='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
RAW='15e676f2697cb236c25a3fd29ac5384f0d2f123d2211cb43f75d88e9aac896dd'
SOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
CAPSULE='5dddd672fe9d3f5718e7591864b87d0499dec882ff8fa14d54e3a62b3ffe5be5'
DEPENDENCIES='4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'
PREPARATION=None
GUARD='ded81ddfd27844073dfbf4711012d973cd71e021906455650b99052a38d4ca3d'
MODEL='gemma-43c9d014b231-43c9d014b231'
MODEL_ROOT='/marimo/goal096-models/gemma-43c9d014b231'
REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
SERVICE=None
READONLY='e39a917c9fe9d1e5ef26c410a762b1a304863024bc9e00a020505caa4ff1c945'
ENDPOINT='http://127.0.0.1:8000/v1/chat/completions'
MODELS='http://127.0.0.1:8000/v1/models'
MODEL_FILES={'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4', 'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9', 'generation_config.json': 'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e', 'processor_config.json': '6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9', 'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb', 'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9', 'model.safetensors': '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}
ACTIVE=None
BOUND=None
FIXED={}
FREEZE=None
FULL_VERIFICATION=None

class PublicAbort(BaseException):pass
def require(value,message):
 if not value:raise PublicAbort(message)
def sha(path):
 p=Path(path);require(p.is_file() and not any(x.is_symlink() for x in (p,*p.parents)),'regular pinned file')
 with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def load(path,pin,name):
 require(sha(path)==pin,'held helper source');m=types.ModuleType(name);m.__file__=str(path);exec(compile(Path(path).read_bytes(),str(path),'exec'),m.__dict__);return m
def is_sha(value):return isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value) is not None

def binding_shape(b):
 require(b.get('status')=='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING' and b.get('source_experiment')=='V61','actual reviewed V61 binding required')
 require(b.get('source_freeze_sha256')==SOURCE and all(is_sha(b.get(k)) for k in ('full_gate_sha256','preparation_sha256','service_sha256')),'actual V61 source/full/cold/service pins')
 require(all(b.get(k)==v for k,v in dict(config_sha256=CONFIG,corpus_sha256=CORPUS,question_sha256=QUESTIONS,raw_manifest_sha256=RAW,selected_model=MODEL).items()),'selected public config/R0/questions/base alias')
 require(all(isinstance(b.get(k),str) and Path(b[k]).is_absolute() for k in ('source_root','split','work','out')) and isinstance(b.get('proofs'),dict),'explicit native roots/proofs')
 roots=[Path(b[k]).resolve() for k in ('source_root','split','work','out')]
 require(all(not x.is_relative_to(y) and not y.is_relative_to(x) for i,x in enumerate(roots) for y in roots[i+1:]),'separate source/raw/cache/output roots')

def check_service(receipt,cards):
 argv=receipt['argv'];require(all(type(receipt[k]) is int and receipt[k]>0 for k in ('pid','pgid','start_ticks')),'actual service identity')
 require(argv[0]=='/marimo/zaic26-evaluation-venv/bin/python' and argv[argv.index('serve')+1]==MODEL_ROOT,'current dedicated local-base service')
 def flag(k):
  require(argv.count(k)==1 and argv.index(k)+1<len(argv),'unique serving flag');return argv[argv.index(k)+1]
 expected={'--served-model-name':MODEL,'--revision':REVISION,'--tokenizer-revision':REVISION,'--dtype':'bfloat16','--max-model-len':'32768','--max-num-seqs':'48','--port':'8000'}
 forbidden={'--enable-lora','--lora-modules','--max-loras','--max-lora-rank','--lora-dtype','--quantization'}
 require(all(flag(k)==v for k,v in expected.items()) and '--enable-prefix-caching' in argv and not forbidden&set(argv),'same base serving policy without adapters')
 rows=cards['data'];require(len(rows)==1 and all(rows[0].get(k)==v for k,v in dict(id=MODEL,root=MODEL_ROOT,parent=None,max_model_len=32768).items()),'exact one base artifact/card')

def check_preparation(source,deps,preparation,dependency_proof,full_gate):
 require(source==SOURCE and len(deps)==27 and deps==preparation['preparation_dependencies']==dependency_proof,'all27 fresh actual preparation dependencies')
 require((preparation['source_freeze_sha256'],preparation['source_archive_sha256'],preparation['full_gate_sha256'],preparation['config_sha256'],preparation['cache_version'],preparation['semantic_version'])==(SOURCE,CAPSULE,full_gate,CONFIG,8,38),'same V61 native cold preparation identity')
 require(preparation['status']=='native_public_sources_prepared_no_inference' and preparation['cold'] is True and preparation['old_cache_adopted'] is False
  and preparation['source_before_after_unchanged'] is True and preparation['raw_before_after_unchanged'] is True
  and preparation['preparation_llm_calls']==preparation['model_calls']==preparation['question_payloads_decoded']==preparation['reference_files_opened']==0
  and preparation['metadata_cards_supplied'] is False,'fresh source-only preparation; no adoption or relabel')

def check_full(value,b,expected_files):
 require(value['status']=='PASS_NATIVE_FULL_CPU_GATE' and value['candidate_name']==b['source_experiment'] and value['source_freeze_sha256']==b['source_freeze_sha256']
  and type(value['returncode']) is int and value['returncode']==0 and value['native_duckdb_version']=='1.5.4','actual candidate native full-suite gate')
 require(all(value[k] is True for k in ('source_before_after_unchanged','original_4010_case_ids_preserved','exact_13_skip_ids_and_reasons_preserved'))
  and value['new_skips_or_assertion_edits']==0 and value['skipped']==13 and value['failures']==value['errors']==0 and value['deselected']==1,'original cases/skips and no assertion/filter waiver')
 evidence=value['evidence'];require(set(evidence)=={'launch.json','result.json','full.log','full.xml','SOURCE_BEFORE.json','SOURCE_AFTER.json'},'actual full evidence inventory')
 for p in evidence.values():require(is_sha(p['sha256']) and sha(p['path'])==p['sha256'],'actual full evidence byte pin')
 launch=read(evidence['launch.json']['path']);result=read(evidence['result.json']['path'])
 require(type(result['returncode']) is int and result['returncode']==0 and result['source_freeze_sha256']==b['source_freeze_sha256']
  and all(type(launch[k]) is int and launch[k]>0 and result[k]==launch[k] for k in ('pid','proc_start_ticks')),'actual full child returncode and birth')
 tree=ET.parse(evidence['full.xml']['path']).getroot();cases=list(tree.iter('testcase'));skips=list(tree.iter('skipped'))
 require(len(cases)==value['selected_cases']==value['passed']+13 and len(cases)==4190 and len(skips)==13
  and not list(tree.iter('failure')) and not list(tree.iter('error')),'actual full JUnit counts/no failures')
 before=read(evidence['SOURCE_BEFORE.json']['path']);after=read(evidence['SOURCE_AFTER.json']['path'])
 require(before==after and all(before.get(str(p))==pin for p,pin in expected_files.items()),'complete source/test/support manifest matches source freeze')
 paths={Path(p) if Path(p).is_absolute() else Path(launch['cwd'])/p:pin for p,pin in before.items()}
 require(all(sha(p)==pin for p,pin in paths.items()),'actual source/test/support before/after bytes')
 return {Path(p['path']):p['sha256'] for p in evidence.values()}|paths

class PublicFence:
 def __init__(self,output,split,work,businesses):
  self.output=Path(output).resolve();self.split=Path(split).resolve();self.work=Path(work).resolve();self.businesses=set(businesses);self.local=threading.local();self.hits=[];self.calls=0;self.lock=threading.Lock()
 def abort(self,message):
  with self.lock:self.hits.append(message)
  raise PublicAbort(message)
 @contextmanager
 def scope(self,biz):
  require(biz in self.businesses and getattr(self.local,'biz',None) is None,'one selected public business');self.local.biz=biz
  try:yield
  finally:self.local.biz=None
 @contextmanager
 def observation(self):
  require(getattr(self.local,'biz',None) is None,'metadata outside solve');self.local.observation=True
  try:yield
  finally:self.local.observation=False
 @contextmanager
 def opaque(self):
  require(getattr(self.local,'biz',None) is None,'snapshots outside solve');self.local.opaque=True
  try:yield
  finally:self.local.opaque=False
 def forward(self,request,delegate):
  allowed=request.method=='POST' and str(request.url)==ENDPOINT and getattr(self.local,'biz',None) in self.businesses
  if allowed:require(json.loads(request.content)['model']==MODEL,'rejected adapter must never receive chat')
  require(allowed or request.method=='GET' and str(request.url)==MODELS and getattr(self.local,'observation',False),'only selected base chat or explicit loopback model metadata')
  require(not getattr(self.local,'network',False),'no nested transport');self.local.network=True
  with self.lock:self.calls+=1
  try:response=delegate.handle_request(request);response.read();return response
  finally:self.local.network=False
 def __call__(self,event,args):
  if event.startswith('socket.'):
   if not getattr(self.local,'network',False):self.abort('socket outside bounded transport')
   if event=='socket.connect' and args[1] not in {('127.0.0.1',8000),(b'127.0.0.1',8000)}:self.abort('nonlocal socket')
   if event=='socket.getaddrinfo' and (args[0] not in {'127.0.0.1',b'127.0.0.1'} or args[1]!=8000):self.abort('unexpected DNS')
  if event.startswith(('subprocess.Popen','os.system','os.exec','os.spawn','os.posix_spawn')) or event in {'os.fork','os.forkpty'}:self.abort('child process')
  if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
   p=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
   if p.name.lower() in {'answers.jsonl','reference.json','reference.jsonl','gold.jsonl','scores.json','notebook.py','token','stored_tokens','.netrc','.git-credentials'} or p.suffix=='.ipynb' or p.name.startswith('.env'):self.abort('reference/notebook/credential read')
   biz=getattr(self.local,'biz',None)
   if not getattr(self.local,'opaque',False):
    if p.is_relative_to(self.split/'data') and (biz not in self.businesses or not p.is_relative_to(self.split/'data'/biz)):self.abort('unselected public source')
    if any(p.is_relative_to(self.work/f) for f in ('db','sem','metadata')) and (biz not in self.businesses or p.parent not in {self.work/'db',self.work/'sem',self.work/'metadata'} or not p.name.startswith(biz+'.')):self.abort('unselected public prepared artifact')
   write=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
   if write and not p.is_relative_to(self.output):self.abort('protected write')
  if event in {'os.mkdir','os.remove','os.rmdir','os.rename','os.link','os.symlink'}:
   paths=args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]
   if any(isinstance(p,(str,bytes,os.PathLike)) and not Path(os.fsdecode(p)).resolve().is_relative_to(self.output) for p in paths):self.abort('protected mutation')

def scope_pipeline(pipe):
 original=pipe.solve
 def solve(question,*args,**kwargs):
  with ACTIVE.scope(question['business_id']):return original(question,*args,**kwargs)
 pipe.solve=solve;return pipe

def validate_prepared(function,split,work,businesses):
 databases={}
 for biz in businesses:
  with ACTIVE.scope(biz):databases.update(function(split,work,[biz]))
 return databases

def artifact_snapshot(function,*args,**kwargs):
 with ACTIVE.opaque():value=function(*args,**kwargs)
 return value|{'entry_protected':{str(p):pin for p,pin in FIXED.items()},'selected_model_alias':MODEL}

def build_identity(function,*args,**kwargs):
 module=sys.modules.get('src.plan.run_identity')
 require(module is not None and function is getattr(module,'build_run_identity',None),'frozen identity builder only')
 with ACTIVE.opaque():return function(*args,**kwargs)

def runtime_observation(function,llm,service):
 with ACTIVE.observation():value=function(llm,service)
 check_service(service,value['model_response'])
 require(value['stable']['served']=={'id':MODEL,'root':MODEL_ROOT,'parent':None},'only base runtime selected')
 return value

def fenced_llm(factory,base_url,model):
 require(base_url=='http://127.0.0.1:8000/v1' and model==MODEL,'only current local base')
 import httpx
 class Transport(httpx.BaseTransport):
  def __init__(self):self.delegate=httpx.HTTPTransport(retries=0)
  def handle_request(self,request):return ACTIVE.forward(request,self.delegate)
  def close(self):self.delegate.close()
 llm=factory(base_url,model);original=llm.client;bounded=httpx.Client(transport=Transport(),follow_redirects=False,trust_env=False,timeout=600)
 clone=original.with_options(max_retries=2,http_client=bounded)
 require(clone._client is bounded and clone.max_retries==original.max_retries==2 and clone.base_url==original.base_url and clone.timeout==original.timeout
  and getattr(clone,'_workload_identity_auth',None) is None and getattr(clone,'_provider_runtime',None) is None,'unchanged inspected SDK retry/auth behavior')
 llm.client=clone;return llm

def fence_scoring(evaluator,vote,submit):
 original=evaluator.score_single_prediction
 def comparator(*args,**kwargs):
  require(sys._getframe(1).f_code is vote._agree.__code__,'prediction equivalence only within vote');return original(*args,**kwargs)
 def blocked(*args,**kwargs):raise PublicAbort('dataset scoring or external DB API forbidden')
 evaluator.score_single_prediction=vote.score_single_prediction=comparator;evaluator.evaluate_dataset=submit.score_single_prediction=blocked

def install_readonly():
 import duckdb
 from src.plan import vote,submit
 from src import evaluator
 fence_scoring(evaluator,vote,submit)
 def blocked(*args,**kwargs):raise PublicAbort('external DB API forbidden')
 # These exact reviewed classes keep the existing selected readonly SQL policy.
 path=Path(BOUND['readonly_helper']);require(sha(path)==READONLY==BOUND['readonly_helper_sha256'],'reviewed readonly helper')
 tree=ast.parse(path.read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name in {'ReadonlyConnection','DatabaseGate'}]
 require(len(nodes)==2,'exact readonly helper classes');ns=dict(Path=Path,re=re,require=require);exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns)
 allowed={Path(BOUND['work'])/f/(b+s) for b in ACTIVE.businesses for f,s in [('db','.duckdb'),('sem','.sem.duckdb')]}
 gate=ns['DatabaseGate'](duckdb.connect,allowed)
 def connect(path,*args,**kwargs):
  biz=getattr(ACTIVE.local,'biz',None)
  require(biz in ACTIVE.businesses and Path(path).resolve() in {Path(BOUND['work'])/f/(biz+s) for f,s in [('db','.duckdb'),('sem','.sem.duckdb')]},'this worker business DB only')
  return gate.connect(path,*args,**kwargs)
 duckdb.connect=connect
 for name in ('sql','query','execute'):setattr(duckdb,name,blocked)

def check_runtime_inputs(args,preparation):
 def checks():
  require(all(sha(p)==pin for p,pin in FIXED.items()),'all source/test/support/proof/model/service files unchanged')
  source=Path(args.root);freeze=read(Path(BOUND['proofs']['source-freeze.json']['path']))
  actual={p.relative_to(source).as_posix() for p in (source/'src').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
  require(actual=={n for n in freeze if n.startswith('src/')} and len(actual)==59,'complete actual candidate source inventory')
  for name,module in list(sys.modules.items()):
   if name=='src' or name.startswith('src.'):
    path=Path(module.__file__).resolve();require(path.is_relative_to(source) and sha(path)==freeze.get(path.relative_to(source).as_posix()),'every imported production module has the frozen origin')
  for folder,expected in [(Path(args.split),preparation['raw_inputs_sha256']),(Path(args.work),preparation['prepared_files'])]:
   entries=list(folder.rglob('*')) if folder==Path(args.split) else [p for f in ('db','sem','metadata') for p in (folder/f).rglob('*')]
   require(not any(p.is_symlink() for p in entries),'no runtime source/cache symlinks')
   require({p.relative_to(folder).as_posix():sha(p) for p in entries if p.is_file()}==expected,'exact raw97/prepared56 inventory')
  require(not (Path(args.split)/'answers.jsonl').exists(),'no runtime reference file')
 if ACTIVE is None:checks()
 else:
  with ACTIVE.opaque():checks()

def check_binding(binding_path,pin,args):
 global ACTIVE,BOUND,FIXED,FREEZE,FULL_VERIFICATION,PREPARATION,SERVICE
 require(ACTIVE is None and is_sha(pin) and sha(binding_path)==pin,'one actual finalized binding')
 b=read(binding_path);binding_shape(b);BOUND=b
 FREEZE=b['source_freeze_sha256'];FULL_VERIFICATION=b['full_gate_sha256'];PREPARATION=b['preparation_sha256'];SERVICE=b['service_sha256']
 require(all(str(getattr(args,k).resolve())==b[n] for k,n in [('root','source_root'),('split','split'),('work','work'),('out','out')]) and args.base_url=='http://127.0.0.1:8000/v1'
  and (args.workers,args.server_max_num_seqs,args.infra_retries)==(32,48,2),'exact public deployment/serving controls')
 names={'source-freeze.json','candidate-config.json','raw-input-freeze.json','PREPARATION.json','PREPARATION_DEPENDENCIES.json','FULL_GATE.json','SHARED_SERVICE.json','MODEL_CARDS.json','MODEL_BEFORE_SERVICE.json','EVALUATION_RUNTIME.json'}
 require(set(b['proofs'])==names,'bounded actual proof inventory')
 proofs={n:Path(v['path']) for n,v in b['proofs'].items()}
 for flag,name in [('freeze','source-freeze.json'),('config','candidate-config.json')]:
  value=getattr(args,flag,None);require(value is None or value.resolve()==proofs[name].resolve(),'no alternate freeze/config')
 FIXED={Path(binding_path):pin,Path(__file__).resolve():sha(__file__),Path(b['readonly_helper']):READONLY}
 for n,p in proofs.items():require(sha(p)==b['proofs'][n]['sha256'],'actual entry proof pin');FIXED[p]=b['proofs'][n]['sha256']
 require(all(b['proofs'][n]['sha256']==v for n,v in [('source-freeze.json',b['source_freeze_sha256']),('candidate-config.json',CONFIG),('raw-input-freeze.json',RAW),('PREPARATION.json',PREPARATION),('FULL_GATE.json',b['full_gate_sha256']),('SHARED_SERVICE.json',SERVICE)]),'exact source/config/raw/preparation/native/service proof')
 freeze=read(proofs['source-freeze.json']);source=Path(b['source_root'])
 require(all(not Path(n).is_absolute() and '..' not in Path(n).parts and is_sha(v) for n,v in freeze.items()),'safe source freeze')
 FIXED.update({source/n:v for n,v in freeze.items()});FIXED.update(check_full(read(proofs['FULL_GATE.json']),b,freeze))
 require(sha(source/'src/plan/examples.jsonl')==CORPUS,'unchanged R0-238 corpus')
 cfg=read(proofs['candidate-config.json']);require((cfg['n_samples'],cfg['max_repairs'],cfg['temperature'],cfg['thinking'],cfg['max_tokens'],cfg['intent_source'],cfg['cutoff_recovery'])==(3,2,.6,True,4096,'deterministic','legacy'),'unchanged public production configuration')
 p=read(proofs['PREPARATION.json']);biz=p['businesses'];require(len(biz)==len(set(biz))==14 and not p['failed'],'all14 prepared public contexts')
 require(p['raw_inputs_sha256']==read(proofs['raw-input-freeze.json'])['public_test']|{'questions.jsonl':QUESTIONS} and len(p['raw_inputs_sha256'])==97,'original raw97 identity')
 expected={f+'/'+business+s for business in biz for f,s in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}
 require(set(p['prepared_files'])==expected and p['databases']==p['readiness']=={business:str(Path(args.work)/'db'/(business+'.duckdb')) for business in biz},'exact56 prepared artifacts and original paths')
 require(sha(proofs['PREPARATION_DEPENDENCIES.json'])==DEPENDENCIES,'reviewed V61 dependencies')
 check_preparation(b['source_freeze_sha256'],{n:sha(source/n) for n in p['preparation_dependencies']},p,read(proofs['PREPARATION_DEPENDENCIES.json']),FULL_VERIFICATION)
 service=read(proofs['SHARED_SERVICE.json']);check_service(service,read(proofs['MODEL_CARDS.json']))
 model=read(proofs['MODEL_BEFORE_SERVICE.json']);require(sha(proofs['MODEL_BEFORE_SERVICE.json'])==service['model_proof_sha256'],'actual base model-before-service proof')
 FIXED.update({Path(MODEL_ROOT)/n:v['sha256'] for n,v in model['model_files'].items()});check_model(model)
 runtime=read(proofs['EVALUATION_RUNTIME.json']);require(runtime['python_prefix']=='/marimo/zaic26-evaluation-venv' and all(runtime['packages'][n].split('+')[0]==v for n,v in {'duckdb':'1.5.4','openai':'3.49.0','vllm':'0.33.0','torch':'2.14.0','transformers':'5.20.2'}.items()),'dedicated current evaluation runtime')
 check_runtime_inputs(args,p)
 guards=sys.modules['train_guard'];require(sha(guards.__file__)==GUARD,'unchanged journal/runtime guard');guards.MODEL_ROOT=MODEL_ROOT
 prefix=Path(args.out).parent/'unused-bytecode';require(not prefix.exists(),'fresh absent bytecode namespace');sys.pycache_prefix=str(prefix);sys.dont_write_bytecode=True
 require(not any(n=='src' or n.startswith('src.') for n in sys.modules),'fresh source process')
 platform.platform()  # Known SDK platform header prewarm before subprocess fence.
 ACTIVE=PublicFence(args.out,args.split,args.work,biz);sys.addaudithook(ACTIVE)
 if args.check_inputs:
  stub=types.ModuleType('openai')
  def forbidden_sdk(*args,**kwargs):raise PublicAbort('source-only preflight SDK constructor forbidden')
  stub.OpenAI=forbidden_sdk;sys.modules['openai']=stub
 return b,[Path(binding_path),*proofs.values(),Path(__file__).resolve(),Path(b['readonly_helper'])],p,service

def check_preflight():
 require(ACTIVE.calls==0 and not ACTIVE.hits,'source-only preflight zero transport/forbidden calls')

def check_model(proof):
 require(proof['status']=='PINNED_BASE_VERIFIED_BEFORE_BASE_ONLY_SERVICE' and proof['revision']==REVISION and proof['model_root']==MODEL_ROOT and proof['selected_adapter'] is False,'actual pinned base-only model proof')
 require({n:v['sha256'] for n,v in proof['model_files'].items()}==MODEL_FILES and all(type(v['bytes']) is int and v['bytes']>0 for v in proof['model_files'].values()),'exact official seven base model filenames and hashes')
