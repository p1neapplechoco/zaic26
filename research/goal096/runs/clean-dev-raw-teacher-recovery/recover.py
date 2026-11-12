"""Offline cached-response reexecution; no SDK client, network, generation or labels."""
import argparse
import hashlib
import importlib.abc
import json
from pathlib import Path
import sys
import time
import types

BASE=Path('/marimo/goal096-raw-teacher-offline-recovery-v1')
LIVE=Path('/marimo/goal096-clean-dev-raw-teacher-pilot-v1')
CAPBASE=Path('/marimo/goal096-clean-dev-teacher-recovery-v1')
SOURCE=Path('/marimo/zaic26-v56-grounding')
ORIGINAL=LIVE/'out/live-v1'
LIVE_PIN='e39a917c9fe9d1e5ef26c410a762b1a304863024bc9e00a020505caa4ff1c945'
CORE_PIN='3cff3ccd5bf013740be36930cd811b557f3c9fcdece508873c628cc57fb7faae'
SERIALIZER_PIN='c2e416d59966f19330ab6faf78844b62189241a4818da66bedaee7359cf2c62c'
CHILD_PIN='6593d7bdd3105f9dc653e8308e48c09a86810a337a73e7161b2b0c68fd7fd955'
REQUIRED={'RESULT.json','ATTEMPT_CONSUMED.json','original-create-kwargs.json','enriched-create-kwargs.json','wire-request.json','wire-response.json','wire-response-meta.json','sdk-response.json','sample-record.json'}
KNOWN={'RESULT.json':'1ad83a8680173ec2ed4d89d94a28d2957d219ef91f27b6564dc4717d932390ed',
 'wire-response.json':'cb4357ea567d11aa323667668ffb8e3844c76aea1b9ce60551d91e7191b17646',
 'sdk-response.json':'ca5450c23c892b621d70f1cca4fb822fa35dd80a758acbc301d094dd50fc6b45',
 'sample-record.json':'39395e28c77dd1d1486cd4a5f71b24d8e67d6114dc40f525fe64b3e6a4915406',
 'original-create-kwargs.json':'7e4b9779f84fe1709aa09512acbc9ed4fbc711fe121c49d2a72db4ad9a126b86'}
sys.dont_write_bytecode=True


class ReplayAbort(BaseException):pass


def require(test,message):
    if not test:raise ReplayAbort(message)


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):return json.loads(Path(path).read_bytes())


def load_source(name,path,pin):
    require(sha(path)==pin,'source tool pin')
    module=types.ModuleType(name);module.__file__=str(path)
    exec(compile(Path(path).read_bytes(),str(path),'exec'),module.__dict__);return module


spans_path=Path(__file__).with_name('json_spans.py')
spans=load_source('recovery_spans',spans_path,'2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05')


def sdk_object(value):
    if isinstance(value,dict):return types.SimpleNamespace(**{k:sdk_object(v) for k,v in value.items()})
    if isinstance(value,list):return [sdk_object(v) for v in value]
    return value


class ReplayTransport:
    def __init__(self,expected,sdk):self.expected=expected;self.reply=sdk_object(sdk);self.calls=0
    def create(self,**kwargs):
        self.calls+=1;require(self.calls==1 and kwargs==self.expected,'one exact original cached request only')
        return self.reply


def validate_response(sdk,wire,prompt_ids):
    require(sdk.get('prompt_token_ids')==wire.get('prompt_token_ids')==prompt_ids,'original SDK/wire/prompt-ID mismatch')
    require(len(sdk.get('choices',[]))==len(wire.get('choices',[]))==1,'single cached choice required')
    a,b=sdk['choices'][0],wire['choices'][0]
    for key in ('token_ids','finish_reason','stop_reason'):require(a.get(key)==b.get(key),'cached completion metadata mismatch')
    for key in ('content','reasoning'):require(a['message'].get(key)==b['message'].get(key),'cached message mismatch')
    ids=a.get('token_ids');require(isinstance(ids,list) and ids and all(type(x) is int for x in ids),'original completion IDs')
    require(sdk['usage']['prompt_tokens']==len(prompt_ids) and sdk['usage']['completion_tokens']==len(ids),'cached usage/ID mismatch')


def closed_prefix_fields(text):
    selected={}
    for key,value in spans.members(text):
        if key in {'answer','plans'}:selected[key]=json.loads(value)
        if set(selected)=={'answer','plans'}:return selected
    raise ReplayAbort('closed original answer/plan prefix unavailable')


def forbidden_constructor(*args,**kwargs):raise ReplayAbort('SDK/model constructor forbidden in offline replay')


def deny_network(event,args):
    if event.startswith('socket.'):raise ReplayAbort('all network forbidden in offline replay')


def annotate_record(record,child_pin,original_returncode):
    value=dict(record);require('replay_provenance' not in value,'replay provenance collision')
    value['replay_provenance']=dict(original_child_receipt_sha256=child_pin,original_acquisition_returncode=original_returncode,usage_origin='original_live_response',
        timing_origin='fresh_offline_replay',original_llm_latency_s=None,original_sample_timings_recoverable=False,
        new_generation_calls=0,new_generated_tokens=0,quorum_contribution=0,original_python_SDK_instance_restored=False)
    return value


class ImportFence(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        banned=('openai','httpx','httpx2','requests','transformers','vllm','torch','sentence_transformers','huggingface_hub','src.plan.eval','src.plan.submit','src.plan.launch','src.agent.sft')
        if any(fullname==n or fullname.startswith(n+'.') for n in banned):raise ReplayAbort('forbidden offline import '+fullname)


def main(child_pin):
    output=BASE/'out/replay-v1';require(not output.exists() and output.resolve()==output,'fresh separate recovery output required')
    child_path=LIVE/'live-child-result.json';require(child_pin==CHILD_PIN and sha(child_path)==child_pin,'actual original child receipt pin')
    child=read(child_path)
    require(child['pid']==32435 and child['pgid']==32434 and child['start_ticks']==3633062 and child['returncode']==1
        and child['script_sha256']==LIVE_PIN and child['service_before_after_unchanged'] is True,'original failed acquisition receipt')
    members=child['output_files'];require(set(members)=={'out/live-v1/'+name for name in REQUIRED},'complete original file-pin inventory')
    serializer_path=Path(__file__).with_name('serialization.py')
    fixed={child_path:child_pin,LIVE/'worker.py':LIVE_PIN,LIVE/'core.py':CORE_PIN,Path(__file__):sha(Path(__file__)),spans_path:sha(spans_path),serializer_path:SERIALIZER_PIN}
    for rel,item in members.items():
        path=LIVE/rel;require(path.is_file() and path.stat().st_size==item['bytes'],'original file missing/size changed');fixed[path]=item['sha256']
    require(all(fixed[ORIGINAL/n]==pin for n,pin in KNOWN.items()) and all(sha(p)==pin for p,pin in fixed.items()),'original provenance drift')
    original_result=read(ORIGINAL/'RESULT.json')
    require(original_result['create_calls']==original_result['physical_attempts_seen']==original_result['physical_forwarded']==1
        and original_result['SDK_response_identity_preserved'] is True and original_result['unchanged'] is True
        and original_result['protected_files']==522 and not original_result['blocked_API_attempts'] and original_result['targets']==0
        and original_result['error_type']=='TypeError','original single-call/preservation/serialization failure')
    partial=(ORIGINAL/'sample-record.json').read_text()
    try:json.loads(partial)
    except ValueError:pass
    else:raise ReplayAbort('expected original partial remains invalid; do not relabel')
    original_prefix=closed_prefix_fields(partial)
    live=load_source('held_original_worker',LIVE/'worker.py',LIVE_PIN)
    cap=live.source_module('frozen_capture',CAPBASE/'capture_inputs.py',live.CAPWORKER)
    base=read(ORIGINAL/'original-create-kwargs.json');sdk=read(ORIGINAL/'sdk-response.json');wire=read(ORIGINAL/'wire-response.json')
    require(read(ORIGINAL/'enriched-create-kwargs.json')==live.core.enrich(base)
        and read(ORIGINAL/'wire-request.json')==live.core.flatten_wire(live.core.enrich(base)),'original three-metadata-flag request chain')
    pre=read(LIVE/'input/premeasured.json');require(sha(LIVE/'input/premeasured.json')=='2b5c6e1c03b6e5282d58043fa815daeda140222a1a1a9bcf3a13d7dac7842aa7','original premeasure pin')
    validate_response(sdk,wire,pre['tokens'])
    pilot=read(LIVE/'PILOT_CONFIG.json');require(sha(LIVE/'PILOT_CONFIG.json')=='2afa52b0f3af9adbd4007df41592d174bfcedd037a2c28976652270c5b0a645d','same initial-only configuration')
    live.assert_configuration(read(CAPBASE/'STUDY_CONFIG.proposed.json'),pilot)
    metadata=next(r for r in read(CAPBASE/'frozen-inputs-v1/MANIFEST.json')['rows'] if r['id']==live.QID)
    require(metadata['training_allowed'] and metadata['fold']=='train' and metadata['business_id']==live.BIZ,'same fixed eligible training context')
    with (CAPBASE/'frozen-inputs-v1/questions.jsonl').open() as stream:q=live.select_question(stream,live.QID)
    require(cap.digest(q)==metadata['question_sha256'],'same complete question identity')
    output.mkdir(parents=True)
    class OfflineFence(live.LiveFence):
        def __call__(self,event,args):deny_network(event,args);super().__call__(event,args)
    fence=OfflineFence(output,live.BIZ,types.SimpleNamespace(network_active=False));cap.ACTIVE=fence;sys.addaudithook(fence)
    frozen,prep,snapshot=cap.pinned_inputs();before,count=snapshot();started=time.time_ns()
    require(before==original_result['protected_before_sha256']==original_result['protected_after_sha256'],'same original source/cache/raw snapshot')
    require(not any(n=='src' or n.startswith('src.') or n=='openai' for n in sys.modules),'fresh offline child required')
    prefix=output/'empty-pycache';require(not prefix.exists(),'fresh bytecode namespace');sys.pycache_prefix=str(prefix)
    sys.meta_path.insert(0,ImportFence());sys.path.insert(0,str(SOURCE))
    stub=types.ModuleType('openai');stub.OpenAI=forbidden_constructor;stub.AsyncOpenAI=forbidden_constructor;sys.modules['openai']=stub
    evaluator=__import__('src.evaluator',fromlist=['']);live.fence_evaluator(evaluator)
    import duckdb
    from importlib.metadata import version
    require(version('duckdb')=='1.5.4','same native DuckDB version')
    gate=live.DatabaseGate(duckdb.connect,{live.WORK/'db'/(live.BIZ+'.duckdb'),live.WORK/'sem'/(live.BIZ+'.sem.duckdb')});duckdb.connect=gate.connect
    for name in ('sql','query','execute'):setattr(duckdb,name,forbidden_constructor)
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanPipeline,PlanConfig
    from src.plan.examples import ExamplePool
    LLMClient.__init__=forbidden_constructor;LLMClient.context_budget=forbidden_constructor;PlanPipeline.solve=forbidden_constructor
    client=LLMClient.__new__(LLMClient);client.model=live.MODEL;replay=ReplayTransport(base,sdk)
    client.client=types.SimpleNamespace(chat=types.SimpleNamespace(completions=replay))
    pipeline=PlanPipeline(live.TRAIN,{live.BIZ:live.WORK/'db'/(live.BIZ+'.duckdb')},live.WORK/'sem',client,ExamplePool.load(CAPBASE/'frozen-inputs-v1/examples.jsonl'))
    serializer=load_source('trace_serializer',serializer_path,SERIALIZER_PIN)
    record=pipeline.run_sample(q,0,PlanConfig(**pilot));require(replay.calls==1,'one cached response consumption required')
    record=annotate_record(record,child_pin,child['returncode'])
    text=serializer.serialize_record(record)
    with (output/'replay-record.json').open('x') as stream:stream.write(text)
    comparison={key:dict(original_sha256=cap.digest(original_prefix[key]),replay_sha256=cap.digest(record[key]),matches=original_prefix[key]==record[key]) for key in ('answer','plans')}
    after,_=snapshot();require(before==after and not fence.hits and all(sha(p)==pin for p,pin in fixed.items()),'protected/original artifact mutation')
    require(all(Path(m.__file__).resolve().is_relative_to(SOURCE) and sha(m.__file__)==frozen[Path(m.__file__).relative_to(SOURCE).as_posix()]
        for n,m in sys.modules.items() if n=='src' or n.startswith('src.')),'source module origin drift')
    result=dict(status='OFFLINE_CACHED_RESPONSE_REEXECUTION_NOT_ORIGINAL_SAMPLE_OR_TEACHER',id=live.QID,business_id=live.BIZ,
        original_child_receipt_sha256=child_pin,original_acquisition_returncode=child['returncode'],original_RESULT_sha256=KNOWN['RESULT.json'],original_partial_invalid_preserved=True,
        original_physical_forward_count=1,new_generation_calls=0,new_generated_tokens=0,quorum_contribution=0,new_network_SDK_constructor_or_tokenizer_calls=0,
        cached_create_calls=replay.calls,usage_origin='original_live_response',timing_origin='fresh_offline_replay',original_sample_timings_recoverable=False,
        original_llm_latency_s=None,replay_started_ns=started,replay_finished_ns=time.time_ns(),original_python_SDK_instance_restored=False,
        response_origin='new offline namespace retaining original saved SDK fields; no SDK client',sample_status=record['status'],
        replay_record_sha256=sha(output/'replay-record.json'),serializer_sha256=sha(serializer_path),original_prefix_comparison=comparison,
        protected_input_pins={str(p):pin for p,pin in fixed.items()},protected_before_sha256=before,protected_after_sha256=after,protected_files=count,
        readonly_source_queries=gate.queries,official_reference_or_scorer_calls=0,semantic_certification=False,targets=0,accepted_teacher=None)
    with (output/'REPLAY_RESULT.json').open('x') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    require(all(item['matches'] for item in comparison.values()),'replay plan/answer differs from closed original fragments; no scoring involved')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--child-result-sha256',required=True)
    main(p.parse_args().child_result_sha256)
