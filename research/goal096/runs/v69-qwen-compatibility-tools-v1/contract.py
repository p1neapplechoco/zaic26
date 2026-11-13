"""Read-only retained native proof and complete fictional compatibility joins."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SOURCE_SHA='8d416fc18403be6c6d089053fb6178f894e24f7f7f7a6e12bd97b3625d61b7b0'
COMMIT='4d3065b0baa075bb918c85ebcad03f44f7c7697e'
CONFIG_SHA='e651b52e9513a964db87c602cf896ab9707f83ff45f734eeab778632505329b9'
ARCHIVE_SHA='08701975ba38216f9fb64f40194898167deb795f8694298c38e8aacbf838542b'
WORKER_SHA='ef3e9c63115c2d7dd163b849629567622076119c22ef33bc0ec6e6438ed91e81'
PINNED_GATE={
  "BASELINE_CASES.json": "5bf584f34cfa08acc2c598a33929d3e85a165e336a4acd4b60ba0e7bc9a97f3d",
  "EXPECTED_CASES.json": "94a24a93ce9f0ed8205241176578501cf2d5d992d9824d16ee027843a1c3d1e9",
  "GATE_INPUTS.json": "96a2580578ef81aa4a2da3eb5416340e91e864ebfaff74316b0f8cdadaf693ee",
  "PACKAGE_MANIFEST.json": "8036f9bc5860fe4c21ff7551ede5d70b579fa6487b4afaa68317889aee73ee76",
  "SOURCE_FREEZE.json": "8d416fc18403be6c6d089053fb6178f894e24f7f7f7a6e12bd97b3625d61b7b0",
  "TEST_FIXTURE_RESTORE.json": "3e5365e55ba6d546a773ebdfc5c2535b35166c84ae478c9e5d38323e94f6ca78",
  "run_full.py": "ef3e9c63115c2d7dd163b849629567622076119c22ef33bc0ec6e6438ed91e81"
}
PHASES=('serial1','serial2','parallel_forward','parallel_reverse')
COMPAT_STATUS='COMPLETE_NATIVE_BUDGETED_PRODUCTION_CLIENT_OBSERVATIONS'
POLL_STATUS='ACTUAL_OWNED_COMPATIBILITY_EXIT_ZERO'
TREATMENT=dict(thinking=True,thinking_token_budget=2048,max_tokens=4096,temperature=.6,top_k=64,top_p=.95)

def require(value,reason):
    if not value:raise ValueError(reason)
def sha(path):
    path=Path(path);require(path.is_file() and not any(p.is_symlink() for p in (path,*path.parents)),'regular proof input')
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def integer(value):return type(value) is int and value>=0
def protected(binding,path,pin=None):
    actual=sha(path);require(binding['protected_files'].get(str(path))==actual and (pin is None or actual==pin),'protected proof bytes');return actual

def validate_full(b):
    pin=b.get('full_sha256');require(isinstance(pin,str) and re.fullmatch('[0-9a-f]{64}',pin),'full_sha256 must bind an actual new gate')
    path=Path(b['full_gate']);require(sha(path)==pin,'actual FULL pin');full=read(path)
    counts=dict(selected_cases=4521,passed=4508,skipped=13,deselected=1,failures=0,errors=0)
    require(full.get('status')=='PASS_NATIVE_FULL_CPU_GATE' and full.get('candidate_commit')==COMMIT and full.get('source_freeze_sha256')==SOURCE_SHA
        and type(full.get('returncode')) is int and full['returncode']==0 and all(type(full.get(k)) is int and full[k]==v for k,v in counts.items()),'actual V69 native gate')
    root=path.parent.parent;require(path==root/'out/FULL_GATE.json' and Path(b['source_root'])==root/'candidate' and Path(b['source_map'])==root/'SOURCE_FREEZE.json','registered native proof paths')
    paths=[path,*[root/n for n in PINNED_GATE],root/'ROOT_LAUNCH.json',root/'ROOT_POLL.json',root/'out/FIXTURES_BEFORE.json',root/'out/FIXTURES_AFTER.json']
    for p in paths:protected(b,p,PINNED_GATE.get(p.relative_to(root).as_posix()))
    evidence={'launch.json','result.json','full.log','full.xml','SOURCE_BEFORE.json','SOURCE_AFTER.json'}
    require(set(full['evidence'])==evidence,'complete native evidence')
    for name,item in full['evidence'].items():
        p=root/'out'/name;require(item['path']==str(p),'native evidence path');protected(b,p,item['sha256'])
    spec=read(root/'GATE_INPUTS.json');source=read(root/'SOURCE_FREEZE.json');before=read(root/'out/SOURCE_BEFORE.json')
    live=[p for p in (root/'candidate').rglob('*')];require(not any(p.is_symlink() for p in live),'native candidate symlink')
    actual={p.relative_to(root/'candidate').as_posix():sha(p) for p in live if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
    require(before==read(root/'out/SOURCE_AFTER.json')==actual==spec['capsule_files'] and len(source)==60 and all(actual.get(n)==h for n,h in source.items()),'full source and payload closure')
    require(full['capsule_inventory_sha256']==sha(root/'GATE_INPUTS.json') and full['worker_sha256']==WORKER_SHA
        and all(full.get(k) is True for k in ['source_before_after_unchanged','original_4010_case_ids_preserved','exact_13_skip_ids_and_reasons_preserved','original_tests_and_support_unchanged','exact_candidate_case_ids_preserved','test_fixtures_before_after_unchanged'])
        and type(full['new_skips_or_assertion_edits']) is int and full['new_skips_or_assertion_edits']==0,'retained native assertions')
    for key,name in [('baseline_cases_sha256','BASELINE_CASES.json'),('expected_cases_sha256','EXPECTED_CASES.json'),('test_fixture_restore_sha256','TEST_FIXTURE_RESTORE.json')]:require(full[key]==sha(root/name),'retained native input hash')
    cases=ET.parse(root/'out/full.xml').findall('.//testcase');ids={(c.get('classname',''),c.get('name','')) for c in cases};baseline=read(root/'BASELINE_CASES.json')
    skips={(c.get('classname',''),c.get('name','')):c.find('skipped').get('message','') for c in cases if c.find('skipped') is not None}
    require(len(cases)==len(ids)==4521 and ids=={tuple(v) for v in read(root/'EXPECTED_CASES.json')['cases']} and {tuple(v) for v in baseline['original_4010_case_ids']}<=ids
        and skips=={tuple(v['id']):v['reason'] for v in baseline['skips']} and len(skips)==13 and all(c.find('failure') is None and c.find('error') is None for c in cases),'actual full XML identities/outcomes')
    fixtures=read(root/'TEST_FIXTURE_RESTORE.json')['files'];require(len(fixtures)==14 and read(root/'out/FIXTURES_BEFORE.json')==read(root/'out/FIXTURES_AFTER.json')=={n:v['sha256'] for n,v in fixtures.items()},'fixture closure14')
    launch=read(root/'out/launch.json');result=read(root/'out/result.json');outer=read(root/'ROOT_LAUNCH.json');poll=read(root/'ROOT_POLL.json')
    require(result['status']=='passed' and type(result['returncode']) is int and result['returncode']==0 and all(result[k]==v for k,v in counts.items())
        and (result['pid'],result['proc_start_ticks'])==(launch['pid'],launch['proc_start_ticks']) and launch['pgid']==launch['pid']>1 and launch['proc_start_ticks']>0,'actual native child exit')
    require(poll['status']=='ACTUAL_OWNED_NATIVE_FULL_EXIT_ZERO' and type(poll['actual_returncode']) is int and poll['actual_returncode']==0
        and poll['pid']==outer['pid']==outer['pgid']==launch['supervisor']['pid'] and poll['start_ticks']==outer['start_ticks']==launch['supervisor']['proc_start_ticks']>0
        and outer['source60_sha256']==SOURCE_SHA and outer['archive_sha256']==ARCHIVE_SHA and outer['worker_sha256']==WORKER_SHA,'actual owned native full exit')
    return source

def validate_compatibility(b,source):
    contract=b.get('compatibility');require(isinstance(contract,dict),'complete compatibility proof required')
    names=('receipt','records','launch','poll','worker','bank');require(all(n in contract and n+'_sha256' in contract for n in names),'complete compatibility input paths')
    for name in names:protected(b,Path(contract[name]),contract[name+'_sha256'])
    value=read(contract['receipt']);records=read(contract['records']);launch=read(contract['launch']);poll=read(contract['poll'])
    require(value['status']==COMPAT_STATUS and value['source60_sha256']==SOURCE_SHA and value['candidate_commit']==COMMIT
        and value['client_sha256']==source['src/agent/llm.py'] and value['config_sha256']==CONFIG_SHA
        and value['service_sha256']==b['protected_files'][b['service']] and value['model_manifest_sha256']==b['protected_files'][b['model_proof']]
        and value['request_treatment']==TREATMENT and value['service_process_unchanged'] is True,'same production budget/service/config compatibility')
    require(poll['status']==POLL_STATUS and type(poll['returncode']) is int and poll['returncode']==0 and poll['pid']==launch['pid']==launch['pgid']>1
        and poll['start_ticks']==launch['start_ticks']>0 and poll['root_launch_sha256']==sha(contract['launch']),'actual owned compatibility exit')
    require(value['records_sha256']==contract['records_sha256'] and value['bank_sha256']==contract['bank_sha256'] and value['worker_sha256']==contract['worker_sha256'],'complete compatibility byte joins')
    require(isinstance(records,list) and len(records)==16 and value['case_count']==4 and tuple(value['phases'])==PHASES
        and type(value['attempted']) is type(value['completed']) is int and value['attempted']==value['completed']==16,'all dispatched compatibility attempts recorded')
    bank=read(contract['bank']);require(isinstance(bank,list) and len(bank)==4,'four frozen fictional bank cases');requests={}
    for case in bank:
        case_id=case['case_id'];require(isinstance(case_id,str) and case_id and case_id not in requests,'unique frozen case identity')
        request={k:case[k] for k in ('messages','response_format','seed','max_tokens','thinking','temperature')};request['thinking_token_budget']=2048
        require(request['thinking'] is True and request['max_tokens']==4096 and request['temperature']==.6,'configured effective bank request')
        requests[case_id]=digest(request)
    pairs={(r['case_id'],r['phase']) for r in records};cases={r['case_id'] for r in records};require(len(pairs)==16 and cases==set(requests) and pairs=={(c,p) for c in cases for p in PHASES}
        and all(r['request_sha256']==requests[r['case_id']] for r in records),'complete immutable effective bank requests across all phases')
    for record in records:
        reply=record['reply'];require(type(record['schema_valid']) is bool,'typed schema observation')
        if reply is None:require(isinstance(record['error'],str) and record['error'] and record['schema_valid'] is False and record['raw_reply_sha256'] is None,'visible transport failure')
        else:require(isinstance(reply,dict) and {'content','raw_content','reasoning','finish_reason','prompt_tokens','completion_tokens','reasoning_tokens','latency_s','request_id'}<=reply.keys() and record['raw_reply_sha256']==digest(reply),'per-reply raw retention')
    totals=dict(cutoffs=sum(r['reply'] is not None and r['reply']['finish_reason']=='length' for r in records),errors=sum(r['error'] is not None for r in records),valid_schema=sum(r['schema_valid'] for r in records),stopped=sum(r['reply'] is not None and r['reply']['finish_reason']=='stop' for r in records),reasoning_present=sum(r['reply'] is not None and bool(r['reply']['reasoning']) for r in records))
    require(all(integer(value[k]) and value[k]==v for k,v in totals.items()),'truthful cutoff/schema/error observations')
    require(totals['reasoning_present']>=1 and any(r['error'] is None and r['schema_valid'] is True and r['reply'] is not None
        and r['reply']['finish_reason']=='stop' for r in records),'wire compatibility needs a stopped valid JSON reply and observed reasoning')
    require(value['benchmark_question_values_decoded']==value['reference_files_opened']==0 and value['quality_measured'] is False,'fictional compatibility only')
    budgets=value['tokenizer_budgets'];require(len(budgets)==4 and all(type(v['input_tokens']) is int and v['input_tokens']>=0 and v['max_model_len']==32768 and v['max_tokens']==4096 and v['input_tokens']+v['max_tokens']<=v['max_model_len'] for v in budgets),'exact configured tokenizer observations')
    return value
