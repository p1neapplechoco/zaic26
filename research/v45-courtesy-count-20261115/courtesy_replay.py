"""Conditional CPU evaluation using exact saved requests; never fresh inference.

Stage separately from source CODE. The original baseline replay authenticates
all 100 records/214 calls; only verified new direct-source exposures may leave
old replies explicitly unused. No references, scoring or model client exists.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

V2_SHA='987a957be4b7d45d6a7c2fd3d5788b0d9fcc2f8d238ce16fd44a1a6846cd90d9'
OLD_REVISION='fe96f562ab385730d2148624f467391ea0bf12e3'
HINT_SHA='27314942e221abcecbcb59c8ef929b148030abfca6bfd3dd79bb4bb1de2d5ef3'
POLICY_SHA='b16df7595b70965b08b97c9c22b952be3acc98fe509b60d470268840e2e7271e'
CONTROL_SHA='2600057ac4c715eef97b8f4efc9ebb90544beafa8111e5b43e08f7afb723cf2c'
COMPARATOR_SHA='9fe215ec44ed807cb51165c925731ff63bd5529d3621f5306765ff23c646457f'
REPLAY_SHA='5de2bbfa9bc34337f152fc0a029930aaedd07e454d32f0c9d8275456dd324746'
TERMINAL={'agree','all_failed','no_agreement','source_verified','source_plan'}


def require(ok,message):
    if not ok:raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def pinned_module(path,pin,name):
    blob=Path(path).read_bytes();require(hashlib.sha256(blob).hexdigest()==pin,'code pin differs: '+str(path))
    spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec)
    exec(compile(blob,str(path),'exec'),value.__dict__);return value


def canonical_record(replay,value):
    value=deepcopy(value);require('latency_s' in value,'native latency field missing');del value['latency_s']
    return replay.canonical(value)


def DenyClient(replay,ids):
    # The original zero-call client raises ReplayMismatch before returning any reply.
    return replay.RecordedClient([],ids)


def exposure_partition(comparison,baseline,candidate,questions,prepared,validate,trace):
    ids=[q['id'] for q in questions];cohort=comparison['cohorts']['train100']
    exposed=cohort['consumed_exposure_ids'];cases=cohort['cases']
    require(len(set(ids))==len(ids) and [r['id'] for r in baseline]==[r['id'] for r in candidate]==ids
        and [r['question_metadata'] for r in baseline]==[r['question_metadata'] for r in candidate]==questions,
        'full coverage question metadata differs')
    require(type(exposed) is list and len(set(exposed))==len(exposed)>0 and set(exposed)<=set(ids)
        and cohort['question_count']==len(ids)
        and cohort['new_proof_count']==cohort['consumed_exposure_count']==len(exposed)
        and cohort['unchanged_without_new_proof']==len(ids)-len(exposed)
        and [c['id'] for c in cases]==exposed,'complete verified exposure partition differs')
    require([r['id'] for r in candidate if r['new_proof_names']]==exposed
        and all(r['new_proof_names']==([] if r['id'] not in exposed else ['courtesy.debt_count']) for r in candidate),
        'exposure proof inventory differs')
    result={}
    for a,b in zip(baseline,candidate):
        if b['id'] not in exposed:continue
        expected={'id':b['id'],'business_id':b['question_metadata']['business_id'],
            'new_proof_names':['courtesy.debt_count'],'exposure':'changed_direct_source_result',
            'baseline_outcome':'planner_request','candidate_outcome':'source_plan'}
        require(cases[len(result)]==expected,'approved exposure case differs')
        validate(a,b,prepared,trace);result[b['id']]=b
    return result


def replay_questions(replay,pipe,cfg,questions,indexed,calls,exposed,question_digest,infrastructure):
    ids=[q['id'] for q in questions];require(len(set(ids))==len(ids) and set(indexed)==set(ids),'full replay record cohort differs')
    replay.RecordedClient(calls,ids)  # Validate even old replies that will be unused.
    unchanged=[qid for qid in ids if qid not in exposed]
    filtered=[c for c in calls if c['question_id'] not in exposed]
    client=replay.RecordedClient(filtered,unchanged);deny=DenyClient(replay,list(exposed))
    output=[];matched=0;direct=0
    for q in questions:
        qid=q['id'];active=deny if qid in exposed else client;old_llm=pipe.llm
        try:
            pipe.llm=active
            with active.question(qid):record=pipe.solve(q,cfg,{},cfg.n_samples,cfg.temperature)
        finally:pipe.llm=old_llm
        require(not infrastructure(record) and record.get('status') in TERMINAL,'native counterfactual solve failed')
        actual={**q,**record,'data_version':'8:36','question_hash':question_digest(record)}
        if qid in exposed:
            require(record.get('status')=='source_plan' and record.get('samples')==[]
                and record.get('prediction')==record.get('source_plan',{}).get('answer')
                and canonical_record(replay,record)==canonical_record(replay,exposed[qid]['native_result']),
                'fresh direct result differs from approved typed-count proof')
            direct+=1
        else:
            saved=deepcopy(indexed[qid]);saved.pop('run_id')
            require(canonical_record(replay,actual)==canonical_record(replay,saved),'unchanged native record differs: '+qid)
            matched+=1
        output.append(actual)
    client.assert_consumed();deny.assert_consumed()
    unused={qid:sum(c['question_id']==qid for c in calls) for qid in exposed}
    require(len(output)==len(ids) and len({r['id'] for r in output})==len(ids)
        and len(calls)==client.consumed+sum(unused.values()) and deny.consumed==0,
        'saved response accounting does not close')
    return output,{'recorded_calls':len(calls),'consumed_calls':client.consumed,'unused_exposed_calls':sum(unused.values()),
        'unchanged_records_matched':matched,'exposed_direct_records':direct,'new_responses':0,'unused_calls_by_question':unused}


def audit_parent(replay,native,args,questions,origin,metadata):
    audit=replay.parse(Path(args.old_audit).read_bytes());verified=replay.parse(Path(args.baseline_replay).read_bytes())
    require(audit.get('status')=='VERIFIED_TERMINAL_MATCHED_TRAIN_ARCHIVE' and audit.get('revision')==OLD_REVISION
        and audit.get('repo_private_independently_checked') is True and audit.get('actual_worker_exit_recorded') is True
        and audit.get('questions_completed')==audit.get('record_count')=={'baseline':100,'candidate':100}
        and audit.get('logical_calls',{}).get('baseline')==214 and audit.get('worker_exit',{}).get('returncode')==0
        and audit.get('state',{}).get('phase')=='COMPLETE' and audit['state'].get('model_service_cleaned_up') is True
        and audit['state'].get('inputs_unchanged') is True and audit['state'].get('code_pins_unchanged') is True,
        'verified closed original TRAIN archive required')
    run=Path(args.run);names=('study.json','admission.json','records.jsonl','calls.jsonl','submission.jsonl')
    pins={str(run/n):audit['files_sha256'].get('runs/baseline/'+n) for n in names}
    require(all(sha(p)==pin for p,pin in pins.items()),'original native audit file hash differs')
    manifest=replay.parse((run/'study.json').read_bytes());admission=replay.parse((run/'admission.json').read_bytes())
    context=verified.get('matched_context',{});policy=verified.get('replay_trace_policy',{})
    require(verified.get('status')=='COMPLETE' and verified.get('question_count')==verified.get('records_matched')==100
        and verified.get('recorded_calls')==verified.get('consumed_calls')==214
        and verified.get('inputs_unchanged') is True and verified.get('model_calls')==verified.get('network_calls')==0
        and verified.get('source_kind')=='baseline' and verified.get('source_file_count')==58
        and verified.get('config_sha256')==native.CONFIG_SHA and verified.get('example_pool_sha256')==native.POOL_SHA
        and verified.get('source_sha256')==native.digest(origin['source'])
        and verified.get('study_sha256')==sha(run/'study.json') and verified.get('files_sha256')==manifest.get('files_sha256')
        and verified.get('run_id')==manifest.get('run_id') and context.get('code_pins_unchanged') is True
        and context.get('matched_hints_sha256')==HINT_SHA and context.get('cohort')=='train100'
        and context.get('original_replay_sha256')==REPLAY_SHA
        and policy.get('version')==2 and policy.get('v2_helper_sha256')==V2_SHA
        and policy.get('v1_helper_sha256')=='c4a57213a14b8107381f30c1288ef4e99d3ee40214e042d8c7e359f3c40c59fb'
        and policy.get('policy_sha256')==POLICY_SHA and policy.get('code_pins_unchanged') is True,
        'original complete 100-record/214-call V2 replay required')
    require(sha(Path(args.parent_study)/'CODE.json')==context.get('source_code_receipt_sha256')
        ==policy.get('source_code_receipt_sha256')==audit['files_sha256'].get('receipts/source_CODE.json')
        and sha(Path(args.parent_study)/'INPUTS.json')==audit['files_sha256'].get('receipts/source_INPUTS.json'),
        'original source CODE/INPUTS receipt differs')
    ids=[q['id'] for q in questions];before=manifest['protected_before']
    require(len(ids)==100 and manifest.get('status')=='COMPLETE' and manifest.get('mode')=='infer'
        and manifest.get('inputs_unchanged') is True and manifest.get('cohort_complete') is True
        and not manifest.get('error') and manifest.get('infrastructure_ids')==[]
        and manifest.get('reference_blind') is True and manifest.get('preparation_performed') is False
        and manifest.get('question_ids')==ids and manifest.get('question_count')==100
        and manifest.get('business_ids')==sorted({q['business_id'] for q in questions})
        and manifest.get('source_kind')=='baseline' and manifest.get('source_file_count')==58
        and manifest.get('source_freeze_sha256')==native.FREEZE_SHA and manifest.get('config_sha256')==native.CONFIG_SHA
        and manifest.get('example_pool_sha256')==native.POOL_SHA and manifest.get('example_pool_rows')==238
        and manifest.get('prepared_metadata')==metadata and manifest.get('questions_sha256')==origin['split']['questions.jsonl']
        and isinstance(manifest.get('run_id'),str) and len(manifest['run_id'])==64
        and set(manifest.get('files_sha256',{}))=={'records.jsonl','calls.jsonl','submission.jsonl'}
        and before==manifest.get('protected_after')
        and all(before[k]==origin[k] for k in ('source','split','prepared'))
        and native.digest(replay.normalized_snapshot(before,manifest['source_root']))==verified.get('inputs_sha256'),
        'original complete native cohort/source/input bindings differ')
    require(admission.get('status')=='ADMITTED' and admission.get('run_id')==manifest['run_id']
        and admission.get('question_ids')==ids and admission.get('question_count')==100
        and admission.get('protected_inputs')==before and admission.get('config_sha256')==native.CONFIG_SHA
        and admission.get('example_pool_sha256')==native.POOL_SHA,'original native admission differs')
    records,raw=replay.raw_rows(run/'records.jsonl');indexed={r['id']:r for r in records}
    hashes={r['id']:hashlib.sha256(line).hexdigest() for r,line in zip(records,raw)}
    require(len(records)==len(indexed)==100 and set(indexed)==set(ids)
        and hashes==manifest.get('raw_record_sha256_by_id')==audit['raw_record_sha256_by_arm']['baseline']
        and native.digest(hashes)==verified.get('raw_records_sha256')
        and all(r.get('run_id')==manifest['run_id'] and r.get('status') in TERMINAL and not {'gold','correct'}&set(r)
            and all(r.get(k)==v for k,v in q.items()) for q in questions for r in [indexed[q['id']]]),
        'original native raw record bindings differ')
    submissions,_=replay.raw_rows(run/'submission.jsonl')
    require(submissions==[{'id':qid,**(indexed[qid].get('prediction') or {'type':'abstain'})} for qid in ids],
        'original native submission differs')
    calls,_=replay.raw_rows(run/'calls.jsonl')
    require(len(calls)==manifest.get('model_calls')==manifest.get('logical_chat_calls')==214,'original call closure differs')
    replay.RecordedClient(calls,ids)
    return manifest,indexed,calls,pins


def replay_candidate(args):
    out=Path(args.out).resolve();require(not out.exists(),'counterfactual output must be fresh');out.mkdir(parents=True)
    receipt={'format':1,'status':'FAILED','evaluation':'conditional CPU counterfactual; not fresh native inference',
        'model_calls':0,'network_calls':0,'new_responses':0,'inputs_unchanged':False,
        'comparison_policy':{'original_v2_helper_sha256':V2_SHA,'sample_trace_policy_sha256':POLICY_SHA,
            'rule':'Exact requests/replies and complete native records; only existing latency and pinned final-record SQL row-bag policies apply.'}}
    counts=None;protected={}
    try:
        require(not any(n=='src' or n.startswith('src.') for n in sys.modules),'fresh process required: src already imported')
        sys.dont_write_bytecode=True
        root=Path(args.study).resolve();parent=Path(args.parent_study).resolve();runtime=parent/'runtime'
        for name in ('old_audit','baseline_replay','coverage_audit','comparison'):
            path=Path(getattr(args,name)).resolve();require(sha(path)==getattr(args,name+'_sha256'),'gate pin differs: '+name)
            protected[str(path)]=sha(path)
        v2=pinned_module(runtime/'matched_replay_v2.py',V2_SHA,'_courtesy_original_v2')
        old_inputs=json.loads((parent/'INPUTS.json').read_bytes());inputs=json.loads((root/'INPUTS.json').read_bytes())
        source=Path(inputs['baseline_source']).resolve();child=root/'source';dataset=inputs['datasets']['train100']
        split,prepared=Path(dataset['split']).resolve(),Path(dataset['prepared']).resolve();hints=parent/'context/MATCHED_HINTS.json'
        require(inputs['parent_study']==str(parent) and source==Path(old_inputs['baseline_source']).resolve()
            and dataset==old_inputs['datasets']['train100'],'original full TRAIN input selection differs')
        for path in (source,child,split,prepared,Path(args.run).resolve(),runtime/'support'):
            require(out!=path and out not in path.parents and path not in out.parents,'output overlaps protected inputs')
        old_args=argparse.Namespace(source=source,split=split,prepared=prepared,run=args.run,out=out,
            helper_dir=runtime/'support',hints=hints,hints_sha256=HINT_SHA,cohort='train100')
        replay=v2.configured(old_args,runtime=runtime)
        audit=replay.parse(Path(args.coverage_audit).read_bytes());comparison=replay.parse(Path(args.comparison).read_bytes())
        code=replay.parse((root/'CODE.json').read_bytes());code_sha=sha(root/'CODE.json')
        require(audit.get('status')=='VERIFIED_TERMINAL_SOURCE_ARCHIVE' and audit.get('phase')=='COMPLETE'
            and audit.get('actual_worker_exit_recorded') is True and audit.get('repo_private_independently_checked') is True
            and audit.get('model_calls')==0 and audit.get('code_pins_unchanged') is True
            and audit.get('source_file_counts')=={'baseline':58,'candidate':58}
            and audit.get('questions_completed')=={'train100-baseline':100,'train100-candidate':100,'public1000-baseline':1000,'public1000-candidate':1000}
            and code_sha==audit.get('code_receipt_sha256')
            and all(audit['files_sha256'].get(n)==pin and sha(root/n)==pin for n,pin in code.items()),
            'independently verified complete courtesy coverage required')
        require(code.get('compare_coverage.py')==COMPARATOR_SHA,'approved comparison code differs')
        comparator=pinned_module(root/'compare_coverage.py',COMPARATOR_SHA,'_courtesy_approved_comparator')
        native=pinned_module(runtime/'native_arm.py',v2.pinned_module(runtime/'matched_replay.py',v2.V1_SHA,'_courtesy_v1_pins').NATIVE_SHA,'_courtesy_replay_native')
        matched=pinned_module(runtime/'matched_arm.py',code['runtime/matched_arm.py'],'_courtesy_replay_matched')
        control=pinned_module(root/'runtime/native_control.py',CONTROL_SHA,'_courtesy_replay_control')
        trace=pinned_module(root/'trace_compare.py',code['trace_compare.py'],'_courtesy_replay_trace')
        for path in [Path(__file__).resolve(),root/'CODE.json',parent/'CODE.json',parent/'INPUTS.json',*map(lambda n:root/n,code)]:protected[str(path)]=sha(path)
        for name in ('native_arm.py','matched_arm.py','matched_hints.py','matched_replay.py','matched_replay_v2.py','replay_arm.py','replay_trace_policy.py','support/protocol.py','support/run_study.py'):
            protected[str(runtime/name)]=sha(runtime/name)
        protected[str(parent/'trace_compare.py')]=sha(parent/'trace_compare.py');protected[str(hints)]=sha(hints)
        with native.no_network() as counts:
            require(comparator.compare(root)==comparison and comparison.get('status')=='PASS_SOURCE_ONLY_PAIRED_COVERAGE'
                and comparison.get('shared_hints_sha256')==HINT_SHA
                and comparison.get('baseline_reproduction_counts')=={'train100':100,'public1000':1000},'verified comparison or baseline reproduction differs')
            require(all(audit['files_sha256'].get('coverage-v1/'+n)==pin and sha(root/'coverage-v1'/n)==pin
                for n,pin in comparison['input_files_sha256'].items()),'verified coverage journal pins differ')
            for n,pin in comparison['input_files_sha256'].items():protected[str(root/'coverage-v1'/n)]=pin
            helpers=runtime/'support';support=native.load_helpers(helpers);study=support['run_study'];questions=study.load_questions(split)
            businesses=sorted({q['business_id'] for q in questions});metadata=native.prepared_inputs(prepared,businesses)
            with control.controlled(native,matched,parent_source=source,candidate_manifest=root/'CANDIDATE.json',
                candidate_manifest_sha256=code['CANDIDATE.json'],hints=hints,hints_sha256=HINT_SHA,cohort='train100',
                source=child,split=split,prepared=prepared,helpers=helpers):
                before={name:native.snapshot(selected,split,prepared,helpers) for name,selected in (('baseline',source),('candidate',child))}
                receipt['protected_before']=before
                try:
                    require(audit.get('baseline_freeze_sha256')==native.FREEZE_SHA
                        and audit.get('candidate_manifest_sha256')==code['CANDIDATE.json']==comparison['candidate_manifest_sha256']
                        and audit.get('candidate_freeze_sha256')==inputs['candidate_freeze_sha256']==comparison['candidate_freeze_sha256']
                        and audit.get('configuration_sha256')==native.CONFIG_SHA
                        and before['candidate']['split']==audit['raw_sha256']['train100']
                        and before['candidate']['prepared']==audit['prepared_sha256']['train100'],
                        'verified coverage source/raw/prepared lineage differs')
                    manifest,indexed,calls,old_pins=audit_parent(replay,native,args,questions,before['baseline'],metadata);protected.update(old_pins)
                    rows={}
                    for arm in ('baseline','candidate'):
                        rows[arm],_=replay.raw_rows(root/f'coverage-v1/runs/train100-{arm}/coverage.jsonl')
                    exposed=exposure_partition(comparison,rows['baseline'],rows['candidate'],questions,metadata,comparator.validate_exposure,trace)
                    from src.plan.pipeline import PlanConfig,PlanPipeline
                    from src.agent.data_layer import CACHE_VERSION
                    from src.plan.semantic import SEM_VERSION
                    from src.plan.examples import ExamplePool
                    from src.plan.run_identity import question_digest
                    checked=native.validate_source(child);cfg=PlanConfig(**checked['config'])
                    require(CACHE_VERSION==8 and SEM_VERSION==36 and manifest['config']==asdict(cfg)
                        and cfg.retrieval=='lexical' and cfg.intent_source=='deterministic'
                        and not set(businesses)&{r['business_id'] for r in checked['pool_rows']},'original configuration or R0 isolation differs')
                    pipe=PlanPipeline(split,{b:prepared/'db'/(b+'.duckdb') for b in businesses},prepared/'sem',DenyClient(replay,[]),ExamplePool.load(child/'src/plan/examples.jsonl'))
                    records,account=replay_questions(replay,pipe,cfg,questions,indexed,calls,exposed,question_digest,study.infrastructure)
                    run_id=native.digest({'source':before['candidate'],'parent_run_id':manifest['run_id'],'comparison':args.comparison_sha256,'replay':sha(__file__)})
                    with (out/'records.jsonl').open('x') as stream:
                        for record in records:stream.write(json.dumps({**record,'run_id':run_id},ensure_ascii=False,default=str,allow_nan=False)+'\n')
                    with (out/'submission.jsonl').open('x') as stream:
                        for record in records:stream.write(replay.canonical({'id':record['id'],**(record.get('prediction') or {'type':'abstain'})})+'\n')
                    receipt.update(account,question_count=100,run_id=run_id,parent_run_id=manifest['run_id'],exposed_ids=list(exposed),
                        files_sha256={n:sha(out/n) for n in ('records.jsonl','submission.jsonl')},source_file_count=58,
                        source_sha256=native.digest(checked['source_files']),candidate_manifest_sha256=code['CANDIDATE.json'],
                        source_code_receipt_sha256=code_sha,coverage_audit_sha256=args.coverage_audit_sha256,
                        comparison_sha256=args.comparison_sha256,old_audit_sha256=args.old_audit_sha256,
                        baseline_replay_sha256=args.baseline_replay_sha256,matched_hints_sha256=HINT_SHA)
                    receipt['imported_source_paths']=native.source_imports(child)
                    require(counts['network_calls']==0,'network attempted during counterfactual evaluation')
                    receipt['status']='COMPLETE'
                finally:
                    after={name:native.snapshot(selected,split,prepared,helpers) for name,selected in (('baseline',source),('candidate',child))}
                    receipt['protected_after']=after
                    receipt['inputs_unchanged']=before==after and all(sha(p)==pin for p,pin in protected.items())
                    require(receipt['inputs_unchanged'],'source/data/code/original audit changed during counterfactual evaluation')
        require(all(sha(p)==pin for p,pin in protected.items()),'code or original assets changed after context cleanup')
    except BaseException as error:receipt.update(status='FAILED',error=f'{type(error).__name__}: {error}')
    finally:
        if counts is not None:receipt['network_calls']=counts['network_calls']
        if receipt['network_calls']:receipt['status']='FAILED'
        receipt['code_and_audit_pins']=protected
        (out/'REPLAY.json').write_text(json.dumps(receipt,sort_keys=True,ensure_ascii=False,indent=2,default=str,allow_nan=False)+'\n')
    return receipt


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('study','parent-study','run','old-audit','baseline-replay','coverage-audit','comparison','out'):
        parser.add_argument('--'+name,type=Path,required=True)
    for name in ('old-audit','baseline-replay','coverage-audit','comparison'):parser.add_argument('--'+name+'-sha256',required=True)
    args=parser.parse_args(argv);result=replay_candidate(args);print(json.dumps(result,ensure_ascii=False,default=str))
    return 0 if result['status']=='COMPLETE' else 1


if __name__=='__main__':raise SystemExit(main())
