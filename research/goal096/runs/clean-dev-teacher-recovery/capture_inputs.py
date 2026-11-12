"""Native-only input capture: real run_sample/chat, fake transport, no reply or HTTP."""
import argparse
from collections import Counter
import hashlib
import importlib
import importlib.abc
import inspect
import json
import os
from pathlib import Path
import re
import sys
import types

BASE=Path('/marimo/goal096-clean-dev-teacher-recovery-v1')
SOURCE=Path('/marimo/zaic26-v56-grounding')
TRAIN=Path('/marimo/goal096-v53-recovery/train30-raw/data/train')
WORK=Path('/marimo/goal096-v56-train30-cold-v1')
FREEZE='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
PREP='64b8050bda75872509a4bfc616eebeb3b47411a218a1a34f8e909f9a6a3324a6'
FULL='92d2ffabeb6317d0f13691e4bec666a0d7937717f8dfa0a776030b3e042be5a0'
INPUT_PINS={'MANIFEST.json':'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c',
 'questions.jsonl':'ad61a294b77e061c26c1541108674fe4b8bb78c872da1479df7b5c469c253b35',
 'examples.jsonl':'7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68'}
CONFIG='9ee86dbaefe04aa7e8cc28765182afb18a6ad66e7b859564d7423c708a22479c'
ACTIVE=None
sys.dont_write_bytecode=True


class CaptureStop(BaseException):pass
class Forbidden(BaseException):pass


def require(value,message):
    if not value:raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def read(path):return json.loads(Path(path).read_bytes())


def sha(path):
    path=Path(path);require(path.is_file() and not path.is_symlink(),'regular pinned input required')
    old=ACTIVE.hashing if ACTIVE else None
    if ACTIVE:ACTIVE.hashing=path.resolve()
    try:
        with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
    finally:
        if ACTIVE:ACTIVE.hashing=old


def trip(hits,label):
    hits.append(label);raise Forbidden('forbidden API: '+label)


class IOFence:
    def __init__(self,output,raw_questions,hits):
        self.output=Path(output).resolve();self.raw=Path(raw_questions).resolve();self.hits=hits;self.hashing=None
    def __call__(self,event,args):
        if event.startswith(('socket.','subprocess.Popen','os.system','os.exec','os.spawn','os.posix_spawn')) or event in {'os.fork','os.forkpty'}:
            trip(self.hits,event)
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
            if path==self.raw and self.hashing!=path:trip(self.hits,'opaque_raw_train_questions')
            if path.name.lower() in {'reference.json','reference.jsonl','answers.jsonl','gold.jsonl','scores.json'}:trip(self.hits,'reference_read')
            if path.suffix=='.ipynb' or path.name in {'notebook.py','.env'}:trip(self.hits,'notebook_or_credentials')
            write=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            if write and not path.is_relative_to(self.output):trip(self.hits,'protected_write')
            if path.is_relative_to(TRAIN/'data') and self.hashing!=path:trip(self.hits,'raw_source_body')
        if event in {'os.mkdir','os.remove','os.rmdir','os.rename','os.link','os.symlink'}:
            paths=args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]
            if any(isinstance(p,(str,bytes,os.PathLike)) and not Path(os.fsdecode(p)).resolve().is_relative_to(self.output) for p in paths):trip(self.hits,'protected_mutation')


class ImportFence(importlib.abc.MetaPathFinder):
    def __init__(self,hits):self.hits=hits
    def find_spec(self,fullname,path=None,target=None):
        banned=('transformers','vllm','torch','sentence_transformers','huggingface_hub','src.plan.eval','src.plan.submit','src.plan.launch')
        if any(fullname==n or fullname.startswith(n+'.') for n in banned):trip(self.hits,'import.'+fullname)


class IndexGate:
    def __init__(self,connect,allowed,hits):
        self.original=connect;self.allowed={Path(p).resolve() for p in allowed};self.hits=hits;self.active=False;self.queries=0
    def connect(self,path,*args,**kwargs):
        if not self.active or kwargs.get('read_only') is not True or Path(path).resolve() not in self.allowed or kwargs.get('config',{}).get('enable_external_access') is not False:
            trip(self.hits,'index_connection')
        return IndexConnection(self,self.original(path,*args,**kwargs))


class IndexConnection:
    def __init__(self,gate,connection):self.gate=gate;self.connection=connection
    def execute(self,sql,*args):
        if not self.gate.active or not re.match(r'\s*(SELECT|WITH|DESCRIBE)\b',sql,re.I) or re.search(r'\b(INSERT|UPDATE|DELETE|COPY|ATTACH|CREATE|DROP|ALTER|EXPORT|INSTALL|LOAD)\b',sql,re.I):trip(self.gate.hits,'index_query')
        self.gate.queries+=1;self.connection.execute(sql,*args);return self
    def fetchall(self):
        if not self.gate.active:trip(self.gate.hits,'index_fetch')
        return self.connection.fetchall()
    def fetchone(self):
        if not self.gate.active:trip(self.gate.hits,'index_fetch')
        return self.connection.fetchone()
    def close(self):self.connection.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


class RecordingTransport:
    def __init__(self):self.requests=[]
    def create(self,**kwargs):
        require(not self.requests,'one initial request only')
        self.requests.append(json.loads(json.dumps(kwargs,ensure_ascii=False)))
        raise CaptureStop()


def initial_metadata(rec):
    attempts=rec.get('attempts') or [];require(len(attempts)==1,'exactly one initial attempt required')
    first=attempts[0]
    require(first.get('attempt_index')==0 and first.get('mode')=='initial' and first.get('sample_index')==0,'repair or noninitial sample forbidden')
    return first


def fence_functions(module,hits,keep=()):
    for name,value in list(vars(module).items()):
        if inspect.isfunction(value) and value.__module__==module.__name__ and name not in keep:
            setattr(module,name,lambda *a,_label=module.__name__+'.'+name,**kw:trip(hits,_label))


def pinned_inputs():
    frozen=read(SOURCE/'research/v56-goal/source-freeze.json')
    fixed={SOURCE/'research/v56-goal/source-freeze.json':FREEZE,
        BASE/'proofs/TRAIN_PREPARATION.json':PREP,BASE/'proofs/V56-VERIFICATION.json':FULL,
        WORK/'PREPARATION.json':PREP,BASE/'STUDY_CONFIG.proposed.json':CONFIG,
        Path(__file__).resolve():sha(Path(__file__))}
    fixed.update({SOURCE/name:pin for name,pin in frozen.items()})
    fixed.update({BASE/'frozen-inputs-v1'/name:pin for name,pin in INPUT_PINS.items()})
    require(all(sha(path)==pin for path,pin in fixed.items()),'fixed input pin')
    full=read(BASE/'proofs/V56-VERIFICATION.json');prep=read(BASE/'proofs/TRAIN_PREPARATION.json')
    require(full['status']=='PASS_V56_grounding_full_CPU_gate' and full['source_freeze_sha256']==FREEZE and full['full']==dict(deselected=1,duration_seconds=947.274,errors=0,failures=0,passed=3997,returncode=0,selected_cases=4010,skipped=13),'full gate identity')
    require(prep['source_freeze_sha256']==FREEZE and prep['source_archive_sha256']==full['archive_sha256'] and prep['full_gate_sha256']==FULL
        and prep['cache_version']==8 and prep['semantic_version']==36 and prep['duckdb_version']=='1.5.4'
        and prep['cold'] is True and prep['old_cache_adopted'] is False and not prep['failed']
        and prep['source_before_after_unchanged'] and prep['raw_before_after_unchanged']
        and prep['preparation_llm_calls']==prep['model_calls']==prep['question_payloads_decoded']==prep['reference_files_opened']==0,'cold preparation identity')
    require(len(frozen)==232 and len(prep['prepared_files'])==120 and len(prep['raw_inputs_sha256'])==161,'complete source/cache/raw inventories')
    require(all(frozen[name]==pin for name,pin in prep['preparation_dependencies'].items()) and len(prep['preparation_dependencies'])==27,'exact preparation dependency map')
    fixed.update({WORK/name:pin for name,pin in prep['prepared_files'].items()})
    fixed.update({TRAIN/name:pin for name,pin in prep['raw_inputs_sha256'].items()})
    def snapshot():
        require(not any(p.is_symlink() for root in (SOURCE,TRAIN,WORK) for p in root.rglob('*')),'protected symlink')
        require({p.relative_to(SOURCE/'src').as_posix() for p in (SOURCE/'src').rglob('*') if p.is_file() and p.suffix!='.pyc'}=={n[4:] for n in frozen if n.startswith('src/')},'source inventory changed')
        require({p.relative_to(TRAIN).as_posix() for p in TRAIN.rglob('*') if p.is_file()}==set(prep['raw_inputs_sha256']),'raw inventory changed')
        for family in ('db','sem'):
            require({p.relative_to(WORK).as_posix() for p in (WORK/family).rglob('*') if p.is_file()}=={n for n in prep['prepared_files'] if n.startswith(family+'/')},'cache inventory changed')
        actual={str(path):sha(path) for path in fixed}
        require(all(actual[str(path)]==pin for path,pin in fixed.items()),'protected input changed')
        return digest(actual),len(actual)
    return frozen,prep,snapshot


def run(mode):
    global ACTIVE
    output=BASE/'out'/mode;require(not output.exists() and output.resolve()==output,'fresh fixed output required')
    hits=[];ACTIVE=IOFence(BASE/'out',TRAIN/'questions.jsonl',hits);sys.addaudithook(ACTIVE)
    frozen,prep,snapshot=pinned_inputs();before,count=snapshot()
    manifest=read(BASE/'frozen-inputs-v1/MANIFEST.json');config=read(BASE/'STUDY_CONFIG.proposed.json')
    require(config['intent_source']=='deterministic' and config['intent_checks'] and config['structured_output'] and not config['repair_context'],'initial deterministic configuration')
    rows=[json.loads(line) for line in (BASE/'frozen-inputs-v1/questions.jsonl').read_text().splitlines()]
    metadata={r['id']:r for r in manifest['rows']}
    require(len(rows)==len(metadata)==1808 and Counter(r['fold'] for r in metadata.values())=={'train':1414,'validation':394},'complete study denominator')
    require(len({q['id'] for q in rows})==1808 and all(set(q)=={'id','business_id','question','as_of_date'} and digest(q)==metadata[q['id']]['question_sha256'] for q in rows),'question-only frozen universe')
    selected=set(manifest['pilot_ids']) if mode=='pilot' else set(metadata)
    require(mode!='pilot' or len(selected)==4,'fixed two-per-fold pilot')
    require(not any(n=='src' or n.startswith('src.') or n=='openai' for n in sys.modules),'fresh child required')
    prefix=BASE/'out'/(mode+'.empty-pycache');require(not prefix.exists(),'fresh bytecode namespace');sys.pycache_prefix=str(prefix)
    sys.meta_path.insert(0,ImportFence(hits));sys.path.insert(0,str(SOURCE))
    forbidden=lambda *a,**kw:trip(hits,'OpenAI_constructor_or_unexpected_transport')
    stub=types.ModuleType('openai');stub.OpenAI=forbidden;sys.modules['openai']=stub
    evaluator=importlib.import_module('src.evaluator');fence_functions(evaluator,hits,keep=('normalize_string',))
    compiler=importlib.import_module('src.plan.compiler');fence_functions(compiler,hits)
    engine=importlib.import_module('src.plan.engine');fence_functions(engine,hits)
    facts=importlib.import_module('src.plan.source_facts');facts.verify_source_fact=forbidden
    answers=importlib.import_module('src.agent.answers');answers.coerce_answer=forbidden
    import duckdb
    from importlib import metadata as packages
    require(packages.version('duckdb')=='1.5.4','native DuckDB required')
    businesses={q['business_id'] for q in rows}
    allowed={WORK/family/(biz+suffix) for biz in businesses for family,suffix in [('db','.duckdb'),('sem','.sem.duckdb')]}
    gate=IndexGate(duckdb.connect,allowed,hits);duckdb.connect=gate.connect
    for name in ('sql','query','execute'):setattr(duckdb,name,forbidden)
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.agent.llm import LLMClient
    from src.plan.names import NameIndex
    from src.agent.grounding import Grounder
    from src.plan.examples import ExamplePool
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION
    require(CACHE_VERSION==8 and SEM_VERSION==36,'source cache versions')
    for cls in (NameIndex,Grounder):
        method='from_semantic' if cls is NameIndex else 'from_db';original=getattr(cls,method)
        def scoped(_cls,*args,_original=original,**kwargs):
            require(not gate.active,'nested index scope');gate.active=True
            try:return _original(*args,**kwargs)
            finally:gate.active=False
        setattr(cls,method,classmethod(scoped))
    PlanPipeline.solve=forbidden;LLMClient.__init__=forbidden;LLMClient.context_budget=forbidden
    client=LLMClient.__new__(LLMClient);client.model='gemma-43c9d014b231-43c9d014b231'
    pool=ExamplePool.load(BASE/'frozen-inputs-v1/examples.jsonl');cfg=PlanConfig(**config)
    require(len(pool.rows)==115 and set(cfg.allowed_example_businesses)=={r['business_id'] for r in metadata.values() if r['fold']=='train'},'train-only pool/config')
    pipeline=PlanPipeline(TRAIN,{biz:WORK/'db'/(biz+'.duckdb') for biz in businesses},WORK/'sem',client,pool)
    output.mkdir(parents=True);(output/'requests').mkdir();ledger=[]
    for q in rows:
        meta=metadata[q['id']];entry={k:meta[k] for k in ('id','business_id','fold','question_sha256')}
        if q['id'] not in selected:entry['route']='outside_fixed_pilot';ledger.append(entry);continue
        if meta['fold']=='train' and not meta['training_allowed']:entry['route']='protected_context_copy_excluded';ledger.append(entry);continue
        recorder=RecordingTransport();client.client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=recorder))
        try:
            returned=pipeline.run_sample(q,0,cfg)
            entry.update(route='no_chat_return',status=returned.get('status'),errors_sha256=digest(returned.get('errors')))
        except CaptureStop as stop:
            frame=stop.__traceback__;callers={}
            while frame:
                callers[(frame.tb_frame.f_code.co_filename,frame.tb_frame.f_code.co_name)]=frame.tb_frame.f_locals;frame=frame.tb_next
            loc=callers.get((str(SOURCE/'src/plan/pipeline.py'),'run_sample'))
            require(loc is not None and (str(SOURCE/'src/agent/llm.py'),'chat') in callers,'actual run_sample/chat boundary required')
            require(len(recorder.requests)==1,'exactly one captured request');attempt=initial_metadata(loc['rec']);request=recorder.requests[0]
            require(request['messages']==loc['messages'] and request['response_format']==loc['response_format'] and attempt['message_hash']==digest(request['messages']),'request identity')
            name=digest(q['id'])+'.json';path=output/'requests'/name;path.write_text(json.dumps(request,ensure_ascii=False,indent=2)+'\n')
            entry.update(route='captured_initial_transport',request_file='requests/'+name,request_sha256=sha(path),attempt=attempt,
                candidate_sha256=digest(loc['candidates']),retrieval_sha256=digest(loc['examples']),intent_sha256=digest(loc['intent']),
                deterministic_intent_sha256=digest(loc['deterministic_intent']),example_audit=loc['rec']['example_audit'])
        ledger.append(entry)
    after,_=snapshot();require(before==after and not hits,'protected mutation or forbidden API')
    require(all(Path(m.__file__).resolve().is_relative_to(SOURCE) and sha(Path(m.__file__))==frozen[Path(m.__file__).relative_to(SOURCE).as_posix()] for n,m in sys.modules.items() if n=='src' or n.startswith('src.')),'source module origin')
    result=dict(status='input_only_capture_not_teachers',mode=mode,source_freeze_sha256=FREEZE,config_sha256=CONFIG,
        worker_sha256=sha(Path(__file__)),
        filtered_view_sha256=INPUT_PINS['examples.jsonl'],all_universe_identities=1808,training_universe=1414,validation_universe=394,
        selected_for_capture=len(selected),route_counts=dict(Counter(r['route'] for r in ledger)),rows=ledger,
        protected_snapshot=dict(before_sha256=before,after_sha256=after,files=count,unchanged=True),
        source_index_queries=gate.queries,forbidden_API_attempts=hits,HTTP_model_reply_answer_target_tokenizer_calls=0,
        complete_selected_request_capture=sum(r['route']=='captured_initial_transport' for r in ledger)==len(selected),
        prompt_truncation=False,token_lengths_measured=False,semantic_certification=False)
    (output/'CAPTURE.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--mode',choices=['pilot','full'],default='pilot')
    run(parser.parse_args().mode)
