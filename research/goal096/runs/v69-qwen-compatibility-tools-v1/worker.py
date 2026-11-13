"""Four fictional cases only; direct V69 client, complete per-attempt observations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
from threading import Lock
import time

import jsonschema

HERE=Path(__file__).resolve().parent
CLIENT_SHA='1a709becd4c98731f8c808f15f1ac25d2511db389327a491cf793885185418ca'
MODEL_SHA='72f420c3f459cb6b170bdec154e793bffb3e9b491a60ac66fae6072d8f393f18'
BANK_SHA='137b916ca8415ebda17cc4da17385342407a5a6409bb44871b10541a138c8a16'
MODEL_ROOT='/marimo/goal096-models/qwen35-c20223623576'
MODEL='qwen35-9b-c2022362'
REVISION='c202236235762e1c871ad0ccb60c8ee5ba337b9a'

def require(value,reason):
    if not value:raise ValueError(reason)
def sha(path):
    path=Path(path);require(path.is_file() and not any(p.is_symlink() for p in (path,*path.parents)),'regular pinned input')
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def load(path,pin,name):
    require(sha(path)==pin,'pinned '+name);spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def now():return datetime.now(timezone.utc).isoformat()
def write(name,value):
    pending=HERE/('.'+name+'.pending');pending.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');pending.replace(HERE/name)

C=load(HERE/'contract.py','738b58b37810bd46a7eee273e791ae83a4d07d89b8a94d3d1e13afe1d04dd27d','v69_compat_contract')

def request(case):
    value={k:case[k] for k in ('messages','response_format','seed','max_tokens','thinking','temperature')}
    value['thinking_token_budget']=2048
    require(value['max_tokens']==4096 and value['thinking'] is True and value['temperature']==.6,'fixed fictional treatment')
    return value

def produce(client,bank,save):
    require(isinstance(bank,list) and len(bank)==len({c['case_id'] for c in bank})==4,'four unique fictional cases')
    budgets=[client.context_budget(request(c)['messages'],4096,True,request_timeout=2) for c in bank]
    require(all(all(type(v.get(k)) is int for k in ('input_tokens','max_model_len','max_tokens')) and v['input_tokens']>=0
        and v['max_model_len']==32768 and v['max_tokens']==4096 and v['input_tokens']+4096<=32768 for v in budgets),'context must reserve complete output')
    records=[];lock=Lock()
    def call(case,phase):
        kwargs=request(case)
        row=dict(case_id=case['case_id'],phase=phase,request_sha256=C.digest(kwargs),state='started',reply=None,error=None,schema_valid=False,parse_error=None,raw_reply_sha256=None)
        with lock:records.append(row);save(records)
        try:
            reply=client.chat(**kwargs)
            with lock:row.update(reply=reply,raw_reply_sha256=C.digest(reply),state='returned');save(records)
            try:
                plan=json.loads(reply['content']);jsonschema.Draft202012Validator(case['response_format']['json_schema']['schema']).validate(plan)
                with lock:row.update(schema_valid=True,plan_sha256=C.digest(plan))
            except Exception as error:
                with lock:row['parse_error']=type(error).__name__+': '+str(error)
        except Exception as error:
            with lock:row['error']=type(error).__name__+': '+str(error)
        finally:
            with lock:row['state']='complete';save(records)
    for phase in C.PHASES:
        order=list(reversed(bank)) if phase=='parallel_reverse' else bank
        if phase.startswith('serial'):
            for case in order:call(case,phase)
        else:
            with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda case:call(case,phase),order))
    return records,budgets

def run(metadata_path,metadata_sha):
    require(sha(metadata_path)==metadata_sha,'root metadata pin');meta=json.loads(Path(metadata_path).read_bytes())
    require(meta.get('status')=='BOUND_V69_FICTIONAL_COMPATIBILITY_PRODUCER','actual source/config/model/service metadata required')
    root=Path(meta['source_root']);client_path=root/'src/agent/llm.py'
    pins={Path(meta['source_map']):C.SOURCE_SHA,Path(meta['config']):C.CONFIG_SHA,Path(meta['model_proof']):MODEL_SHA,
        Path(meta['service']):meta['service_sha256'],HERE/'bank.json':BANK_SHA,client_path:CLIENT_SHA,Path(metadata_path):metadata_sha}
    require(all(sha(p)==h for p,h in pins.items()),'source/config/model/service identity')
    source=json.loads(Path(meta['source_map']).read_bytes());require(len(source)==60 and all(sha(root/n)==h for n,h in source.items()),'exact source60')
    require(not (HERE/'RESULT.json').exists() and not (HERE/'records.json').exists(),'fresh diagnostic; no resume or row replacement')
    guard=load(HERE/'train_guard.py','ded81ddfd27844073dfbf4711012d973cd71e021906455650b99052a38d4ca3d','v69_compat_guard')
    guard.MODEL_ROOT,guard.MODEL,guard.REVISION=MODEL_ROOT,MODEL,REVISION
    service=json.loads(Path(meta['service']).read_bytes());process=guard.process_observation(service);require(process['max_num_seqs']==48,'declared service capacity')
    environ=Path('/proc',str(service['pid']),'environ').read_bytes().split(b'\0')
    require(all((key+'=0').encode() in environ for key in ('VLLM_BATCH_INVARIANT','VLLM_USE_FLASHINFER_SAMPLER')),'actual BI0/sampler0')
    client=load(client_path,CLIENT_SHA,'v69_production_client').LLMClient('http://127.0.0.1:8000/v1',MODEL)
    client.client=client.client.with_options(max_retries=0,timeout=600)
    started=time.monotonic();records=[]
    result=dict(status='FAILED_CLOSED',source60_sha256=C.SOURCE_SHA,candidate_commit=C.COMMIT,client_sha256=CLIENT_SHA,config_sha256=C.CONFIG_SHA,
        service_sha256=pins[Path(meta['service'])],model_manifest_sha256=MODEL_SHA,bank_sha256=BANK_SHA,worker_sha256=sha(__file__),request_treatment=C.TREATMENT,
        case_count=4,phases=list(C.PHASES),started_utc=now(),benchmark_question_values_decoded=0,reference_files_opened=0,quality_measured=False,batch_independence_guaranteed=False,SDK_max_retries=0)
    def save(rows):
        nonlocal records
        records=rows;write('records.json',rows)
    try:
        runtime=guard.runtime_observation(client,service)
        records,budgets=produce(client,json.loads((HERE/'bank.json').read_bytes()),save)
        require(runtime['stable']==guard.runtime_observation(client,service)['stable'] and guard.process_observation(service)==process,'unchanged service runtime')
        require(Path('/proc',str(service['pid']),'environ').read_bytes().split(b'\0')==environ,'unchanged service environment')
        require(all(sha(p)==h for p,h in pins.items()) and all(sha(root/n)==h for n,h in source.items()),'unchanged pinned inputs')
        result.update(status=C.COMPAT_STATUS,tokenizer_budgets=budgets,tokenizer_RPCs=4,service_process_unchanged=True,runtime=runtime['stable'])
    finally:
        result.update(attempted=len(records),completed=sum(r['state']=='complete' for r in records),generation_calls=len(records),
            errors=sum(r['error'] is not None for r in records),valid_schema=sum(r['schema_valid'] for r in records),
            cutoffs=sum(r['reply'] is not None and r['reply']['finish_reason']=='length' for r in records),stopped=sum(r['reply'] is not None and r['reply']['finish_reason']=='stop' for r in records),
            reasoning_present=sum(r['reply'] is not None and bool(r['reply']['reasoning']) for r in records),finished_utc=now(),wall_s=round(time.monotonic()-started,3))
        if (HERE/'records.json').exists():result['records_sha256']=sha(HERE/'records.json')
        result['plan_variants']={case:len({r['plan_sha256'] for r in records if r['case_id']==case and r['schema_valid'] and r['reply']['finish_reason']=='stop'}) for case in {r['case_id'] for r in records}}
        result['repeat_plan_agreement']=sum(sum(r['case_id']==case and r['schema_valid'] and r['reply']['finish_reason']=='stop' for r in records)==4 and count==1 for case,count in result['plan_variants'].items())
        write('RESULT.json',result);client.client.close()
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--metadata',type=Path,required=True);p.add_argument('--metadata-sha256',required=True)
    args=p.parse_args();run(args.metadata,args.metadata_sha256)
