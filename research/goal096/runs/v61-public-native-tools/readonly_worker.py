"""Held one-context/one-wire-attempt pilot; root review and native mock proof required."""
import argparse
import hashlib
import importlib
import importlib.abc
import inspect
import json
import os
from pathlib import Path
import platform
import re
import sys
import types

BASE=Path('/marimo/goal096-clean-dev-raw-teacher-pilot-v1')
CAPBASE=Path('/marimo/goal096-clean-dev-teacher-recovery-v1')
SOURCE=Path('/marimo/zaic26-v56-grounding')
TRAIN=Path('/marimo/goal096-v53-recovery/train30-raw/data/train')
WORK=Path('/marimo/goal096-v56-train30-cold-v1')
MODEL='gemma-43c9d014b231-43c9d014b231'
ENDPOINT='http://127.0.0.1:8000/v1/chat/completions'
QID='q_001883280e83';BIZ='biz_128'
CORE='3cff3ccd5bf013740be36930cd811b557f3c9fcdece508873c628cc57fb7faae'
SPANS='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'
CAPWORKER='43ce6dcd36fea4665d469215708377a360d441801dd3a2fbb2a12c2386bf780b'
SDK='b069fa9b7fea8f0b86bf0513f518a1fe64b86fab84edd505f770d414820982d9'
EXTRAS='875e243bd546dcd968dd8d2287ca22377fdadd43781acdad3e38a00a177b1d5c'
sys.dont_write_bytecode=True


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_module(name,path,pin):
    if sha(path)!=pin:raise RuntimeError('tool source pin mismatch')
    module=types.ModuleType(name);module.__file__=str(path)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),module.__dict__)
    return module


core=source_module('teacher_core',Path(__file__).with_name('core.py'),CORE)
PilotAbort=core.PilotAbort;require=core.require
spans_path=Path(__file__).with_name('json_spans.py')
spans=source_module('teacher_spans',spans_path,SPANS)


def select_question(lines,qid):
    selected=[]
    for line in lines:
        if spans.value(line,'id')==qid:selected.append(json.loads(line))
    require(len(selected)==1,'selected input absent or duplicate; no substitution')
    return selected[0]


def assert_configuration(base,pilot):
    require(base.get('intent_source')=='deterministic' and pilot==base|{'max_repairs':0} and base.get('max_repairs')==2,'only max_repairs may change')


def assert_clone(original,clone,bounded):
    require(clone._client is bounded and clone.max_retries==0 and clone.base_url==original.base_url and clone.timeout==original.timeout
        and getattr(clone,'_workload_identity_auth',None) is None and getattr(clone,'_provider_runtime',None) is None,'SDK bounded legacy-client identity/options')


def fence_evaluator(module):
    for name,value in list(vars(module).items()):
        if inspect.isfunction(value) and value.__module__==module.__name__ and name not in {'normalize_string','is_number'}:
            def blocked(*args,_label=name,**kwargs):raise PilotAbort('official evaluator API: '+_label)
            setattr(module,name,blocked)


def install_live_fence(fence):
    metadata=platform.platform()
    sys.addaudithook(fence)
    return metadata


class LiveFence:
    def __init__(self,output,biz,wire):self.output=Path(output).resolve();self.biz=biz;self.wire=wire;self.hashing=None;self.hits=[]
    def abort(self,label):self.hits.append(label);raise PilotAbort(label)
    def __call__(self,event,args):
        if event.startswith('socket.'):
            if not self.wire.network_active:self.abort('socket outside single wire scope')
            if event=='socket.connect' and args[1] not in {('127.0.0.1',8000),(b'127.0.0.1',8000)}:self.abort('nonlocal socket')
            if event=='socket.getaddrinfo' and (args[0] not in {'127.0.0.1',b'127.0.0.1'} or args[1]!=8000):self.abort('unexpected DNS')
        if event.startswith(('subprocess.Popen','os.system','os.exec','os.spawn','os.posix_spawn')) or event in {'os.fork','os.forkpty'}:self.abort('child process')
        if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
            path=Path(os.fsdecode(args[0])).resolve();mode,flags=args[1:3]
            if path.name.lower() in {'answers.jsonl','reference.json','reference.jsonl','gold.jsonl','scores.json'} or path.suffix=='.ipynb' or path.name in {'notebook.py','.env'}:self.abort('reference/notebook/credential read')
            if path==TRAIN/'questions.jsonl' and self.hashing!=path:self.abort('raw train question body')
            if path.is_relative_to(TRAIN/'data') and not path.is_relative_to(TRAIN/'data'/self.biz) and self.hashing!=path:self.abort('unselected source body')
            write=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            if write and not path.is_relative_to(self.output):self.abort('protected write')
        if event in {'os.mkdir','os.remove','os.rmdir','os.rename','os.link','os.symlink'}:
            paths=args[:2] if event in {'os.rename','os.link','os.symlink'} else args[:1]
            if any(isinstance(p,(str,bytes,os.PathLike)) and not Path(os.fsdecode(p)).resolve().is_relative_to(self.output) for p in paths):self.abort('protected mutation')


class ImportFence(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        banned=('transformers','vllm','torch','sentence_transformers','huggingface_hub','src.plan.eval','src.plan.submit','src.plan.launch','src.agent.sft')
        if any(fullname==n or fullname.startswith(n+'.') for n in banned):raise PilotAbort('forbidden import '+fullname)


class ReadonlyConnection:
    def __init__(self,connection,gate):self.connection=connection;self.gate=gate
    def execute(self,sql,*args):
        require((re.match(r'\s*(SELECT|WITH|DESCRIBE)\b',sql,re.I) or sql.strip().upper()=='SHOW TABLES')
            and not re.search(r'\b(INSERT|UPDATE|DELETE|COPY|ATTACH|CREATE|DROP|ALTER|EXPORT|INSTALL|LOAD)\b',sql,re.I),'readonly source/executor SQL required')
        self.gate.queries+=1;self.connection.execute(sql,*args);return self
    def fetchall(self):return self.connection.fetchall()
    def fetchone(self):return self.connection.fetchone()
    def fetchmany(self,n):return self.connection.fetchmany(n)
    @property
    def description(self):return self.connection.description
    def interrupt(self):return self.connection.interrupt()
    def close(self):self.connection.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


class DatabaseGate:
    def __init__(self,connect,allowed):self.original=connect;self.allowed=allowed;self.queries=0
    def connect(self,path,*args,**kwargs):
        require(Path(path).resolve() in self.allowed and kwargs.get('read_only') is True and kwargs.get('config',{}).get('enable_external_access') is False,'selected-business readonly DB only')
        return ReadonlyConnection(self.original(path,*args,**kwargs),self)


def main(compat_pin):
    output=BASE/'out/live-v1'
    require(not output.exists() and output.resolve()==output,'fresh fixed pilot output; no rerun/resume')
    require(len(compat_pin)==64 and all(c in '0123456789abcdef' for c in compat_pin),'actual native mock receipt required')
    cap=source_module('frozen_capture',CAPBASE/'capture_inputs.py',CAPWORKER)
    fixed={BASE/'core.py':CORE,BASE/'worker.py':sha(Path(__file__)),BASE/'json_spans.py':SPANS,
        BASE/'PILOT_CONFIG.json':'2afa52b0f3af9adbd4007df41592d174bfcedd037a2c28976652270c5b0a645d',
        BASE/'input/SDK_EVIDENCE.json':SDK,BASE/'input/SDK_EXTRAS_EVIDENCE.json':EXTRAS,BASE/'sdk-compat-v3/RESULT.json':compat_pin,
        BASE/'input/original-request.json':'7e4b9779f84fe1709aa09512acbc9ed4fbc711fe121c49d2a72db4ad9a126b86',
        BASE/'input/premeasured.json':'2b5c6e1c03b6e5282d58043fa815daeda140222a1a1a9bcf3a13d7dac7842aa7',
        CAPBASE/'out/full/CAPTURE.json':'14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d',
        CAPBASE/'frozen-inputs-v1/MANIFEST.json':'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c',
        CAPBASE/'frozen-inputs-v1/questions.jsonl':'ad61a294b77e061c26c1541108674fe4b8bb78c872da1479df7b5c469c253b35',
        CAPBASE/'frozen-inputs-v1/examples.jsonl':'7ecbff0d1ceedf26ac76414a5b186eca5d9a8fad1211f5e3ef0519ec829e2d68'}
    require(all(sha(p)==pin for p,pin in fixed.items()),'pilot input pin mismatch')
    evidence=cap.read(BASE/'input/SDK_EVIDENCE.json')
    fixed.update({Path(evidence['site_packages'])/name:item['sha256'] for name,item in evidence['files'].items()})
    extras=cap.read(BASE/'input/SDK_EXTRAS_EVIDENCE.json')
    fixed.update({Path(extras['site_packages'])/name:item['sha256'] for name,item in extras['files'].items()})
    require(all(sha(p)==pin for p,pin in fixed.items()),'installed SDK source drift')
    compat=cap.read(BASE/'sdk-compat-v3/RESULT.json')
    require(compat['status']=='PASS_NATIVE_FAKE_SDK_COMPATIBILITY' and compat['core_sha256']==CORE and compat['SDK_EVIDENCE_sha256']==SDK and compat['SDK_EXTRAS_EVIDENCE_sha256']==EXTRAS
        and compat['mock_forwarded']==1 and compat['physical_attempts_seen']==2 and compat['second_refused'] is True
        and compat['sockets_blocked'] is True and compat['model_generation_calls']==0,'actual native SDK mock proof failed')
    manifest=cap.read(CAPBASE/'frozen-inputs-v1/MANIFEST.json');meta=next(r for r in manifest['rows'] if r['id']==QID)
    require(sorted(r['id'] for r in manifest['rows'] if r['fold']=='train' and r['training_allowed'])[0]==QID and meta['business_id']==BIZ,'fixed clean training selection')
    with (CAPBASE/'frozen-inputs-v1/questions.jsonl').open() as stream:q=select_question(stream,QID)
    require(cap.digest(q)==meta['question_sha256'] and q['business_id']==BIZ,'selected context identity')
    entry=next(r for r in cap.read(CAPBASE/'out/full/CAPTURE.json')['rows'] if r['id']==QID)
    require(entry['route']=='captured_initial_transport' and entry['fold']=='train' and entry['request_sha256']==fixed[BASE/'input/original-request.json']
        and entry['request_file']=='requests/acae634be88db869441d58a95e2a23e35e687f5159fd9771f1534b2e0a4830d4.json','selected original request binding')
    original=cap.read(BASE/'input/original-request.json');measured=cap.read(BASE/'input/premeasured.json')
    require(isinstance(measured['tokens'],list) and all(type(x) is int and x>=0 for x in measured['tokens'])
        and measured['count']==len(measured['tokens'])==9228 and measured['max_model_len']==32768 and measured['count']+original['max_tokens']<=32768,'full premeasured budget fit')
    baseconfig=cap.read(CAPBASE/'STUDY_CONFIG.proposed.json');pilot=cap.read(BASE/'PILOT_CONFIG.json');assert_configuration(baseconfig,pilot)
    require(pilot['intent_checks'] is True and pilot['intent_source']=='deterministic' and pilot['max_repairs']==0 and original['model']==MODEL,'deterministic initial-only policy')
    output.mkdir(parents=True);wire=core.WireGuard(core.flatten_wire(core.enrich(original)),ENDPOINT,output)
    fence=LiveFence(output,BIZ,wire);cap.ACTIVE=fence;platform_metadata=install_live_fence(fence)
    frozen,prep,snapshot=cap.pinned_inputs();before,protected=snapshot()
    require(not any(n=='src' or n.startswith('src.') or n=='openai' for n in sys.modules),'fresh child/source required')
    prefix=output/'empty-pycache';require(not prefix.exists(),'fresh source pycache prefix');sys.pycache_prefix=str(prefix)
    sys.meta_path.insert(0,ImportFence());sys.path.insert(0,str(SOURCE))
    evaluator=importlib.import_module('src.evaluator');fence_evaluator(evaluator)
    import httpx
    import duckdb
    from importlib.metadata import version
    require(version('openai')=='3.49.0' and version('duckdb')=='1.5.4','inspected SDK/native DB versions')
    gate=DatabaseGate(duckdb.connect,{WORK/'db'/(BIZ+'.duckdb'),WORK/'sem'/(BIZ+'.sem.duckdb')})
    duckdb.connect=gate.connect
    blocked=lambda *a,**kw:(_ for _ in ()).throw(PilotAbort('unexpected DB/solve/tokenize API'))
    for name in ('sql','query','execute'):setattr(duckdb,name,blocked)
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.plan.examples import ExamplePool
    PlanPipeline.solve=blocked;LLMClient.context_budget=blocked
    llm=LLMClient('http://127.0.0.1:8000/v1',MODEL,api_key='EMPTY',timeout=600)
    existing=llm.client
    bounded=httpx.Client(transport=core.make_transport(httpx,httpx.HTTPTransport(retries=0),wire),follow_redirects=False,trust_env=False,timeout=600)
    clone=existing.with_options(max_retries=0,http_client=bounded);assert_clone(existing,clone,bounded)
    proxy=core.RecordingProxy(clone.chat.completions.create,original,output,measured['tokens'])
    clone.chat.completions.create=proxy.create;llm.client=clone
    pool=ExamplePool.load(CAPBASE/'frozen-inputs-v1/examples.jsonl')
    pipeline=PlanPipeline(TRAIN,{BIZ:WORK/'db'/(BIZ+'.duckdb')},WORK/'sem',llm,pool)
    report=dict(status='running_one_attempt_pilot_not_teacher',id=QID,business_id=BIZ,source_freeze_sha256=cap.FREEZE,
        preaudit_platform_metadata=platform_metadata,
        selected_request_sha256=fixed[BASE/'input/original-request.json'],config_sha256=fixed[BASE/'PILOT_CONFIG.json'],SDK_compat_sha256=compat_pin,
        targets=0,accepted_teacher=None,semantic_certification=False,official_reference_or_scorer_calls=0)
    try:
        record=pipeline.run_sample(q,0,PlanConfig(**pilot))
        require(proxy.calls==1 and wire.attempts==wire.forwarded==1,'exactly one original request and physical forward required')
        require(record['attempts'] and len(record['attempts'])==1 and record['attempts'][0]['mode']=='initial','initial attempt only')
        core.dump(output/'sample-record.json',record)
        report.update(status='terminal_raw_pilot_not_semantic_certification',sample_status=record['status'],sample_record_sha256=sha(output/'sample-record.json'))
    except BaseException as error:
        report.update(status='failed_closed_attempt_not_reusable',error_type=type(error).__name__,error=str(error));raise
    finally:
        bounded.close();existing.close()
        after,_=snapshot();unchanged=before==after and all(sha(p)==pin for p,pin in fixed.items()) and not fence.hits
        require(all(Path(m.__file__).resolve().is_relative_to(SOURCE) and sha(m.__file__)==frozen[Path(m.__file__).relative_to(SOURCE).as_posix()]
            for n,m in sys.modules.items() if n=='src' or n.startswith('src.')),'source module origin drift')
        report.update(create_calls=proxy.calls,physical_attempts_seen=wire.attempts,physical_forwarded=wire.forwarded,
            protected_before_sha256=before,protected_after_sha256=after,protected_files=protected,unchanged=unchanged,
            DB_readonly_queries=gate.queries,blocked_API_attempts=fence.hits,SDK_response_identity_preserved=proxy.last_sdk_object is not None)
        core.dump(output/'RESULT.json',report)
        require(unchanged,'protected mutation or forbidden API')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--sdk-compat-sha256',required=True)
    main(parser.parse_args().sdk_compat_sha256)
