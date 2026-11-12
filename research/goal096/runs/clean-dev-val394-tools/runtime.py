"""Frozen VAL394 runtime: production solve/vote, selected readonly sources, no labels."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import importlib
import json
import os
from pathlib import Path
import platform
import sys
import threading
import types

BASE=Path('/marimo/goal096-clean-dev-val394-base-v1')
PILOT=Path('/marimo/goal096-clean-dev-raw-teacher-pilot-v1')
CAPBASE=Path('/marimo/goal096-clean-dev-teacher-recovery-v1')
SOURCE=Path('/marimo/zaic26-v56-grounding')
TRAIN=Path('/marimo/goal096-v53-recovery/train30-raw/data/train')
WORK=Path('/marimo/goal096-v56-train30-cold-v1')
VAL={'biz_112','biz_113','biz_127','biz_130'}
ENDPOINT='http://127.0.0.1:8000/v1/chat/completions'
WORKER='e39a917c9fe9d1e5ef26c410a762b1a304863024bc9e00a020505caa4ff1c945'
CAPWORKER='43ce6dcd36fea4665d469215708377a360d441801dd3a2fbb2a12c2386bf780b'
CAPTURE='14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d'
SDK='b069fa9b7fea8f0b86bf0513f518a1fe64b86fab84edd505f770d414820982d9'
EXTRAS='875e243bd546dcd968dd8d2287ca22377fdadd43781acdad3e38a00a177b1d5c'
sys.dont_write_bytecode=True


class RuntimeAbort(BaseException):pass


def require(value,message):
    if not value:raise RuntimeAbort(message)


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(name,path,pin):
    require(sha(path)==pin,'held helper bytes: '+str(path))
    module=types.ModuleType(name);module.__file__=str(path)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),module.__dict__)
    return module


class ValidationFence:
    """A worker can read only its own business; hashing stays opaque/outside workers."""
    def __init__(self,output):
        self.output=Path(output).resolve();self.local=threading.local()
        self.hashing=None;self.hits=[];self.lock=threading.Lock();self.attempts=0
    def abort(self,label):
        with self.lock:self.hits.append(label)
        raise RuntimeAbort(label)
    @contextmanager
    def scope(self,biz):
        require(biz in VAL and getattr(self.local,'biz',None) is None,'one selected validation business scope')
        self.local.biz=biz
        try:yield
        finally:self.local.biz=None
    def network_calls(self):
        with self.lock:return self.attempts
    def forward(self,request,delegate):
        require(getattr(self.local,'biz',None) in VAL and request.method=='POST' and str(request.url)==ENDPOINT,'selected loopback chat endpoint only')
        require(not getattr(self.local,'network_active',False),'nested transport scope')
        with self.lock:self.attempts+=1
        self.local.network_active=True
        try:
            response=delegate.handle_request(request)
            response.read()  # Include actual socket reads in the transport's thread-local scope.
            return response
        finally:self.local.network_active=False
    def __call__(self,event,args):
        if event.startswith('socket.'):
            if not getattr(self.local,'network_active',False):self.abort('socket outside selected transport')
            if event=='socket.connect' and args[1] not in {('127.0.0.1',8000),(b'127.0.0.1',8000)}:self.abort('nonlocal socket')
            if event=='socket.getaddrinfo' and (args[0] not in {'127.0.0.1',b'127.0.0.1'} or args[1]!=8000):self.abort('unexpected DNS')
        if event.startswith(('subprocess.Popen','os.system','os.exec','os.spawn','os.posix_spawn')) or event in {'os.fork','os.forkpty'}:self.abort('child process')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
            if path.name.lower() in {'answers.jsonl','reference.json','reference.jsonl','gold.jsonl','scores.json'} or path.suffix=='.ipynb' or path.name in {'notebook.py','.env'}:self.abort('reference/notebook/credential access')
            if path==TRAIN/'questions.jsonl' and self.hashing!=path:self.abort('raw train question body')
            if path.is_relative_to(TRAIN/'data') and self.hashing!=path:
                biz=getattr(self.local,'biz',None)
                if biz not in VAL or not path.is_relative_to(TRAIN/'data'/biz):self.abort('unselected raw source body')
            if any(path.is_relative_to(WORK/family) for family in ('db','sem')) and self.hashing!=path:
                biz=getattr(self.local,'biz',None)
                if biz not in VAL or path.parent not in {WORK/'db',WORK/'sem'} or not path.name.startswith(biz+'.'):self.abort('unselected prepared business artifact')
            write=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            if write and not path.is_relative_to(self.output):self.abort('protected write')
        if event in {'os.mkdir','os.remove','os.rmdir','os.rename','os.link','os.symlink'}:
            paths=args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]
            if any(isinstance(p,(str,bytes,os.PathLike)) and not Path(os.fsdecode(p)).resolve().is_relative_to(self.output) for p in paths):self.abort('protected mutation')


def select_validation(lines,rows,spans,digest):
    metadata={r['id']:r for r in rows if r['fold']=='validation'};questions=[];seen=set()
    require(len(rows)==1808 and len({r['id'] for r in rows})==1808 and Counter(r['fold'] for r in rows)=={'train':1414,'validation':394},'frozen1808/394 denominator')
    require(len(metadata)==394 and {r['business_id'] for r in metadata.values()}==VAL and sum(bool(r.get('protected_ID')) for r in metadata.values())==22,'all394 validation including22 protected')
    for line in lines:
        qid=spans.value(line,'id')
        require(qid not in seen,'duplicate frozen question header');seen.add(qid)
        if qid not in metadata:continue  # Training question values remain opaque.
        q=json.loads(line);meta=metadata[qid]
        require(set(q)=={'id','business_id','question','as_of_date'} and q['business_id']==meta['business_id'] and digest(q)==meta['question_sha256'],'validation full question identity')
        questions.append(q)
    require(seen=={r['id'] for r in rows} and {q['id'] for q in questions}==set(metadata),'complete frozen question identities')
    return questions


def fence_voting(evaluator,vote):
    original=evaluator.score_single_prediction;allowed=vote._agree.__code__
    def prediction_equivalence(*args,**kwargs):
        require(sys._getframe(1).f_code is allowed,'prediction comparator only inside frozen vote._agree')
        return original(*args,**kwargs)
    def blocked(*args,**kwargs):raise RuntimeAbort('dataset evaluator forbidden')
    evaluator.score_single_prediction=vote.score_single_prediction=prediction_equivalence
    evaluator.evaluate_dataset=blocked


def build_runtime(output,inference:bool):
    output=Path(output)
    require(type(inference) is bool and output.resolve()==BASE/'out'/('inference' if inference else 'preflight') and output.is_dir(),'fixed fresh driver-created output')
    require(not any(n=='src' or n.startswith('src.') or n=='openai' for n in sys.modules),'fresh source child required')
    live=load('held_pilot_helpers',PILOT/'worker.py',WORKER)
    cap=load('held_capture_helpers',CAPBASE/'capture_inputs.py',CAPWORKER)
    fixed={PILOT/'worker.py':WORKER,PILOT/'core.py':live.CORE,PILOT/'json_spans.py':live.SPANS,
        CAPBASE/'capture_inputs.py':CAPWORKER,CAPBASE/'out/full/CAPTURE.json':CAPTURE,
        CAPBASE/'frozen-inputs-v1/MANIFEST.json':cap.INPUT_PINS['MANIFEST.json'],
        CAPBASE/'frozen-inputs-v1/questions.jsonl':cap.INPUT_PINS['questions.jsonl'],
        CAPBASE/'frozen-inputs-v1/examples.jsonl':cap.INPUT_PINS['examples.jsonl'],
        CAPBASE/'STUDY_CONFIG.proposed.json':cap.CONFIG,PILOT/'input/SDK_EVIDENCE.json':SDK,PILOT/'input/SDK_EXTRAS_EVIDENCE.json':EXTRAS}
    fixed.update({p:sha(p) for p in BASE.glob('*.py')})
    require(all(sha(p)==pin for p,pin in fixed.items()),'fixed validation inputs')
    for filename in ('SDK_EVIDENCE.json','SDK_EXTRAS_EVIDENCE.json'):
        evidence=cap.read(PILOT/'input'/filename)
        fixed.update({Path(evidence['site_packages'])/name:item['sha256'] for name,item in evidence['files'].items()})
    require(all(sha(p)==pin for p,pin in fixed.items()),'inspected SDK source bytes')
    manifest=cap.read(CAPBASE/'frozen-inputs-v1/MANIFEST.json');rows=manifest['rows']
    with (CAPBASE/'frozen-inputs-v1/questions.jsonl').open() as stream:questions=select_validation(stream,rows,live.spans,cap.digest)
    captured=cap.read(CAPBASE/'out/full/CAPTURE.json')
    require(captured['source_freeze_sha256']==cap.FREEZE and captured['config_sha256']==cap.CONFIG and captured['filtered_view_sha256']==cap.INPUT_PINS['examples.jsonl'] and len(captured['rows'])==1808,'same full frozen input capture')
    initial={r['id']:r for r in captured['rows'] if r['id'] in {q['id'] for q in questions}}
    require(len(initial)==394 and all(r['fold']=='validation' and r['route']=='captured_initial_transport' and r['question_sha256']==next(m['question_sha256'] for m in rows if m['id']==r['id']) for r in initial.values()),'394 original initial capture metadata')
    config=cap.read(CAPBASE/'STUDY_CONFIG.proposed.json')
    require((config['n_samples'],config['max_repairs'],config['temperature'],config['thinking'],config['max_tokens'])==(3,2,.6,True,4096) and config['intent_source']=='deterministic' and config['cutoff_recovery']=='legacy','unchanged full production configuration')
    fence=ValidationFence(output);cap.ACTIVE=fence
    platform_metadata=platform.platform()  # Exact known stdlib prewarm, before strict audit.
    sys.addaudithook(fence)
    frozen,prep,snapshot=cap.pinned_inputs();before,count=snapshot()
    prefix=output/'empty-pycache';require(not prefix.exists(),'fresh bytecode namespace');sys.pycache_prefix=str(prefix)
    sys.meta_path.insert(0,live.ImportFence());sys.path.insert(0,str(SOURCE))
    if not inference:
        stub=types.ModuleType('openai')
        def no_sdk(*args,**kwargs):raise RuntimeAbort('preflight SDK constructor forbidden')
        stub.OpenAI=no_sdk;sys.modules['openai']=stub
    evaluator=importlib.import_module('src.evaluator');vote=importlib.import_module('src.plan.vote');fence_voting(evaluator,vote)
    import duckdb
    from importlib.metadata import version
    require(version('duckdb')=='1.5.4' and version('openai')=='3.49.0','inspected DB and SDK versions')
    class ScopedGate(live.DatabaseGate):
        def connect(self,path,*args,**kwargs):
            biz=getattr(fence.local,'biz',None)
            require(biz in VAL and Path(path).resolve() in {WORK/'db'/(biz+'.duckdb'),WORK/'sem'/(biz+'.sem.duckdb')},'DB belongs to this worker business')
            return super().connect(path,*args,**kwargs)
    gate=ScopedGate(duckdb.connect,{WORK/family/(biz+suffix) for biz in VAL for family,suffix in [('db','.duckdb'),('sem','.sem.duckdb')]})
    duckdb.connect=gate.connect
    def blocked(*args,**kwargs):raise RuntimeAbort('unexpected DB/tokenizer/model-discovery API')
    for name in ('sql','query','execute'):setattr(duckdb,name,blocked)
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.plan.examples import ExamplePool
    LLMClient.context_budget=LLMClient.check_model=blocked
    original=bounded=None
    if inference:
        import httpx
        class ScopedTransport(httpx.BaseTransport):
            def __init__(self):self.delegate=httpx.HTTPTransport(retries=0)
            def handle_request(self,request):return fence.forward(request,self.delegate)
            def close(self):self.delegate.close()
        llm=LLMClient('http://127.0.0.1:8000/v1',live.MODEL,api_key='EMPTY',timeout=600)
        original=llm.client
        bounded=httpx.Client(transport=ScopedTransport(),follow_redirects=False,trust_env=False,timeout=600)
        clone=original.with_options(max_retries=2,http_client=bounded)
        require(clone._client is bounded and clone.max_retries==original.max_retries==2 and clone.base_url==original.base_url and clone.timeout==original.timeout and getattr(clone,'_workload_identity_auth',None) is None and getattr(clone,'_provider_runtime',None) is None,'unchanged SDK retries and inspected legacy bounded transport')
        llm.client=clone
    else:
        llm=LLMClient.__new__(LLMClient);llm.model=live.MODEL;llm.chat=blocked
    pool=ExamplePool.load(CAPBASE/'frozen-inputs-v1/examples.jsonl');cfg=PlanConfig(**config)
    require(len(pool.rows)==115 and set(cfg.allowed_example_businesses)=={r['business_id'] for r in rows if r['fold']=='train'},'same115 train-only demonstrations')
    pipeline=PlanPipeline(TRAIN,{biz:WORK/'db'/(biz+'.duckdb') for biz in VAL},WORK/'sem',llm,pool)
    def close():
        if bounded is not None:bounded.close()
        if original is not None:original.close()
    def verify():
        after,after_count=snapshot()
        origins=all(Path(m.__file__).resolve().is_relative_to(SOURCE) and cap.sha(m.__file__)==frozen[Path(m.__file__).relative_to(SOURCE).as_posix()] for n,m in sys.modules.items() if n=='src' or n.startswith('src.'))
        unchanged=before==after and count==after_count and origins and not fence.hits and all(cap.sha(p)==pin for p,pin in fixed.items())
        require(unchanged,'source/data/code closure or forbidden API')
        return dict(unchanged=True,before_sha256=before,after_sha256=after,protected_files=count,source_origins_verified=origins,blocked_API_attempts=list(fence.hits),readonly_DB_queries=gate.queries,question_payloads_decoded=394,training_question_payloads_decoded=0,reference_payloads_decoded=0,preaudit_platform_metadata=platform_metadata,SDK_max_retries=2 if inference else None)
    return types.SimpleNamespace(pipeline=pipeline,cfg=cfg,questions=questions,questions394=questions,manifest_rows=rows,validation_rows=[r for r in rows if r['fold']=='validation'],snapshot=snapshot,before_hash=before,protected_count=count,cap=cap,live=fence,scope=fence.scope,network_calls=fence.network_calls,close=close,verify=verify,initial_captures=initial,source_freeze_sha256=cap.FREEZE,config_sha256=cap.CONFIG,view_sha256=cap.INPUT_PINS['examples.jsonl'],manifest_sha256=cap.INPUT_PINS['MANIFEST.json'],capture_sha256=CAPTURE)
