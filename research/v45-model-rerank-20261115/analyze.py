"""Post-exit source-plan grading; never imported by the native selection worker."""
import argparse
from collections import Counter,defaultdict
import hashlib
import importlib.util
import json
from pathlib import Path
from statistics import mean
import sys

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE/'support')]
from worker import FREEZE_SHA,POOL_SHA,MODEL_OWNER_SHA,MODEL_RELEASE_SHA,MODEL_ID,REQUIRED_CODE,digest,require,sha,read_rows,tree_hashes,write_json


def replay_call(event,bank,query,model,base):
    """Replay only the pinned parser/context guard with recorded replies; no HTTP."""
    from rerank_pool import LLMBasedExamplePool,_hash
    from src.agent.llm import strip_reasoning
    require(event['kind']=='example_selector' and event['mode']=='lexical'
        and all(type(event[k]) is bool for k in ('cache_hit','call_attempted','model_called')),'selector audit flags differ')
    if event['request'] is None:
        require(event['fallback_reason']=='identity_error' and event['model'] is None and event['usage']=={}
            and not any(event[k] for k in ('cache_hit','call_attempted','model_called')),'unbound selector identity failure')
        return None
    require(event['model']==model,'selector model identity differs')
    if event['reply'] is not None:
        require(isinstance(event['reply'].get('raw_content'),str)
            and event['reply'].get('content')==strip_reasoning(event['reply']['raw_content']),'raw selector content normalization differs')
    class RecordedClient:
        def context_budget(self,*args,**kwargs): return event['context_budget']
        def chat(self,*args,**kwargs):
            if event['reply'] is None: raise RuntimeError('recorded selector transport failure')
            return event['reply']
    parsed=LLMBasedExamplePool(base,RecordedClient())._select(bank,query,2,model)
    require(parsed['request']==event['request'] and parsed['context_budget']==event['context_budget']
        and parsed['reply']==event['reply'] and parsed['fallback_reason']==event['fallback_reason'],'recorded selector request/reply/context replay differs')
    if not event['fallback_reason']:
        require(parsed['selected_indices']==event['selected_indices'],'selected rows differ from actual parsed model reply')
    expected_usage={} if event['cache_hit'] else parsed['usage']
    attempted=parsed['call_attempted'] and not event['cache_hit']
    require(event['usage']==expected_usage and event['call_attempted']==attempted and event['model_called']==attempted,'selector usage/cache accounting differs')
    return _hash((query,event['bank_hash'],2,'lexical',model))


def paired(baseline,selected):
    a={r['row_index']:r for r in baseline};b={r['row_index']:r for r in selected}
    require(a and len(a)==len(baseline) and len(b)==len(selected) and set(a)==set(b),'paired query identities differ')
    metrics=('neighbor_agreement_at2','hit_at2','top1_agreement')
    def values(row,dimension):
        flags=row['matches'][dimension]
        return dict(zip(metrics,(sum(flags)/2,any(flags),flags[0])))
    def changes(indices):
        return {d:{m:{'gains':sum(x>0 for x in delta),'losses':sum(x<0 for x in delta),
            'ties':sum(x==0 for x in delta),'mean_delta':mean(delta)}
            for m in metrics for delta in [[float(values(b[i],d)[m])-float(values(a[i],d)[m]) for i in indices]]}
            for d in a[indices[0]]['matches']}
    groups=defaultdict(list)
    for i in sorted(a): groups[a[i]['operation']].append(i)
    per_operation={op:{'count':len(indices),'changes':changes(indices)} for op,indices in sorted(groups.items())}
    micro=changes(sorted(a))
    return {'count':len(a),'micro':micro,'macro_by_operation':{d:{m:mean(g['changes'][d][m]['mean_delta']
        for g in per_operation.values()) for m in metrics} for d in micro},'by_operation':per_operation}


def analyze(run,source,out):
    run,source,out=Path(run).resolve(),Path(source).resolve(),Path(out).resolve()
    exit_record=json.loads((run/'worker-exit.json').read_text()) if (run/'worker-exit.json').is_file() else {}
    require(type(exit_record.get('returncode')) is int and exit_record['returncode']==0,
        'actual worker exit must be recorded and successful before grading')
    state,study=[json.loads((run/n).read_text()) for n in ('state.json','study.json')]
    require(state['phase']==study['status']=='COMPLETE' and state['model_service_cleaned_up'],'native collection or model cleanup incomplete')
    require(study['source_freeze_sha256']==FREEZE_SHA and study['pool_sha256']==POOL_SHA and study['workers']==4,'study protocol differs')
    launch=json.loads((run/'model-launch.json').read_text())
    require(launch['model_owner_sha256']==MODEL_OWNER_SHA and launch['model_release_sha256']==MODEL_RELEASE_SHA
        and launch['served']==study['model'] and study['model']['id']==MODEL_ID and launch['expected_model_root'] in launch['argv']
        and 'vllm.entrypoints.cli.main' in launch['argv'],'original owned model provenance differs')
    require(launch['assets_ready_sha256']==sha(run/'assets-ready.json'),'model/runtime asset receipt differs')
    worker_launch=json.loads((run/'worker-launch.json').read_text())
    require(type(worker_launch.get('pid')) is int and worker_launch['pid']>0 and exit_record.get('pid')==worker_launch['pid']
        and type(exit_record.get('pid')) is int and worker_launch['credential_environment_present'] is False
        and '--net' in worker_launch['argv'] and '-I' in worker_launch['argv'],'offline worker launch/exit identity differs')
    require(all(sha(run/n)==h for n,h in study['files_sha256'].items()),'selector journals changed')
    pins=json.loads((run/'code-inputs.json').read_text())
    require(all(sha(run/n)==h for n,h in pins.items()),'frozen runtime inputs changed')
    require(all(sha(HERE/n)==pins[n] for n in REQUIRED_CODE if n.endswith('.py')),'approved local runtime/grading code differs from frozen code')
    snapshot=study['protected_before'];require(snapshot==study['protected_after'],'protected source/input drift')
    require(all((sha(run/n) if (run/n).is_file() else None)==h for n,h in snapshot['runtime'].items()),'model/runtime provenance receipt changed')
    require(sha(run/'code-inputs.json')==snapshot['code_inputs'] and sha(run/'query-manifest.json')==snapshot['query_manifest'],'provenance receipts changed')
    initial={k:study[k] for k in ('source_freeze_sha256','pool_sha256','queries','workers','model','auxiliary_generation','protected_before','grading')}
    initial['status']='RUNNING'
    require(digest(initial)==study['run_id'] and study['auxiliary_generation']==
        {'temperature':0,'thinking':False,'max_tokens':512,'seed':0,'http_max_retries':0},'run identity or auxiliary settings differ')
    source_root=run/'source'
    if not source_root.exists(): source_root=source
    require(tree_hashes(source/'src')==snapshot['source']==tree_hashes(source_root/'src') and len(snapshot['source'])==58,'original source58 differs')
    require(sha(source/'research/v45-goal/source-freeze.json')==FREEZE_SHA and sha(source/'src/plan/examples.jsonl')==POOL_SHA,'original source/pool pins differ')
    sys.dont_write_bytecode=True;sys.path.insert(0,str(source))
    from src.plan.examples import ExamplePool,mask
    from src.plan.intent import walk_plans
    require(all(Path(m.__file__).resolve().is_relative_to(source) for n,m in list(sys.modules.items())
        if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)),'fresh original-source grading process required')
    spec=importlib.util.spec_from_file_location('selector_original_proxy_grader',HERE/'support/retrieval_screen.py')
    legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    from rerank_pool import _summary,_hash
    rows=read_rows(source/'src/plan/examples.jsonl');base=ExamplePool(rows)
    cohort=json.loads((run/'query-manifest.json').read_text())['query_indices']
    require(cohort==[i for i,r in enumerate(rows) if not any(p.get('type') in {'unsupported','unanswerable'} for _,p in walk_plans(r['plan']))],'source proxy cohort changed')
    records=read_rows(run/'records.jsonl');events=read_rows(run/'selector-audit.jsonl')
    require(len(records)==len(events)==234 and {r['row_index'] for r in records}==set(cohort)
        and len({e['question_id'] for e in events})==234,'incomplete or duplicate query collection')
    by_event={e['question_id']:e for e in events};tags=[legacy.signature(r['plan']) for r in rows]
    methods={'original_lexical':[],'gemma_selector':[]};fallback_indices=set();cache_groups=defaultdict(list)
    for record in sorted(records,key=lambda r:r['row_index']):
        i=record['row_index'];row=rows[i];eligible=[]
        base.pick(row['question'],row['business_id'],len(rows),policy='lexical',candidates=(),intent=None,audit=eligible)
        bank={r['row_index']:r for r in eligible};event=by_event[record['question_id']]
        require(not event['model_called'] or event['model']==study['model'],'selector served model identity differs')
        require(record['question_id']==f'r0_{i:03d}' and record['business_id']==row['business_id'] and record['baseline']==eligible[:2]
            and record['masked_question_sha256']==hashlib.sha256(mask(row['question']).encode()).hexdigest(),'baseline/query provenance differs')
        require(len(record['selected'])==2 and len({r['row_index'] for r in record['selected']})==2
            and all(r==bank.get(r['row_index']) for r in record['selected']),'selected rows escape original eligible bank')
        require(event['chosen_rows']==[{k:r[k] for k in ('row_index','row_digest')} for r in record['selected']]
            and event['selected_indices']==[r['row_index'] for r in record['selected']],'selector trace choices differ')
        expected_bank=[_summary(j,rows[j]) for j in sorted(bank)]
        require(event['bank_hash']==_hash({'bank':expected_bank,'rows':[(j,bank[j]['row_digest']) for j in sorted(bank)]}),'eligible bank digest differs')
        key=replay_call(event,expected_bank,mask(row['question']),study['model'],base)
        if key is not None: cache_groups[key].append(event)
        if event['fallback_reason']:
            fallback_indices.add(i);require(record['selected']==record['baseline'],'fallback is not original lexical ranking')
        expected=tags[i]
        for method,key in (('original_lexical','baseline'),('gemma_selector','selected')):
            neighbors=[tags[a['row_index']] for a in record[key]]
            matches={d:[n[d]==value for n in neighbors] for d,value in expected.items()}
            matches['all_dimensions']=[n==expected for n in neighbors]
            methods[method].append({'row_index':i,'business_id':row['business_id'],'operation':'+'.join(expected['operation']),'matches':matches,'neighbors':record[key]})
    for events_in_cache in cache_groups.values():
        original=[e for e in events_in_cache if not e['cache_hit']]
        require(len(original)==1,'cache group must contain one original selector attempt')
        require(all(all(e[k]==original[0][k] for k in ('request','reply','context_budget','fallback_reason','error'))
            for e in events_in_cache),'cached selector evidence differs from original attempt')
    require(not out.exists(),'analysis output must be fresh')
    summary={'study':'original R0 leave-business-out selector retrieval proxy','rows':238,'supported_queries':234,
        'methods':{name:legacy.summarize(cases) for name,cases in methods.items()},'paired':paired(*methods.values()),
        'fallback_reasons':dict(Counter(e['fallback_reason'] for e in events if e['fallback_reason'])),
        'chat_attempts':sum(bool(e['model_called']) for e in events),'cache_hits':sum(bool(e['cache_hit']) for e in events),
        'usage_totals':{key:sum(e['usage'].get(key) or 0 for e in events if e['model_called']) for key in ('prompt_tokens','completion_tokens','reasoning_tokens')},
        'successful_selection_queries':234-len(fallback_indices),
        'successful_selection_only':{name:legacy.summarize([r for r in cases if r['row_index'] not in fallback_indices])
            for name,cases in methods.items()} if len(fallback_indices)<234 else None,
        'limitation':'Stored-plan tag agreement is a source-only retrieval proxy, not downstream answer quality.'}
    require(tree_hashes(source/'src')==snapshot['source'],'source changed during post-exit grading')
    out.mkdir(parents=True);write_json(out/'SUMMARY.json',summary);write_json(out/'AUDIT.json',methods)
    write_json(out/'MANIFEST.json',{'actual_worker_exit_sha256':sha(run/'worker-exit.json'),'study_sha256':sha(run/'study.json'),
        'source_before':snapshot['source'],'source_after':tree_hashes(source/'src'),'source_freeze_sha256':FREEZE_SHA,
        'pool_sha256':POOL_SHA,'run_id':study['run_id'],'outputs':{n:sha(out/n) for n in ('SUMMARY.json','AUDIT.json')}})
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('run','source','out'): parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();result=analyze(args.run,args.source,args.out)
    print(json.dumps({'status':'COMPLETE','queries':result['supported_queries'],'fallbacks':result['fallback_reasons']}))

