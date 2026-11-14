"""Fresh source59 preselection: real selector, transport-free planner interception.

Only metadata and auxiliary selector traces are exported. This process never
exports its selector cache, predictions, submissions or planner request bodies.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
RERANK_SHA='69ca4fbd1fc6a2cd38e2e39cafa3c9a202bbfb6f7f9bedf7dff5d9e15a845d48'


def require(ok,message):
    if not ok: raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


class PlannerStopped(Exception):
    pass


class PlannerIntercept:
    def __init__(self): self.requests=[]
    def chat(self,messages,**kwargs):
        self.requests.append(dict(message_hash=digest(messages),schema_hash=digest(kwargs.get('response_format'))))
        raise PlannerStopped('preselection stops before planner HTTP')


def capture(pipe,planner,question,cfg):
    require(cfg.intent_source=='deterministic','preselection requires deterministic source intent')
    require(isinstance(planner,PlannerIntercept) and getattr(pipe,'llm',None) is planner,'planner transport must be the interceptor')
    start=len(planner.requests)
    intent,_=pipe._intent(question,cfg)
    candidates=pipe.candidates(question)
    sample=pipe.run_sample(question,0,cfg,candidates=candidates,intent=intent)
    require(len(planner.requests)==start+1 and len(sample.get('attempts',[]))==1,'expected exactly one planner intercept')
    require(sample.get('answer') is None and sample.get('status')=='llm_error','planner intercept returned an unexpected answer')
    request,attempt=planner.requests[-1],sample['attempts'][0]
    require(attempt['message_hash']==request['message_hash'] and attempt['schema_hash']==request['schema_hash'],'intercept hashes differ from production telemetry')
    require(len(sample['example_audit'])==cfg.n_examples==2,'production retrieval did not select two examples')
    return dict(id=question['id'],business_id=question['business_id'],entities=candidates,intent=intent,
        production_input_sha256=digest(dict(entities=candidates,intent=intent)),example_audit=sample['example_audit'],
        planner_message_hash=request['message_hash'],planner_schema_hash=request['schema_hash'],planner_calls_blocked=1)


def run(root):
    root=Path(root).resolve()
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(root),str(root/'support')]
    from study import validate,snapshot,sha,write_json
    verified=validate(root)
    require(sha(root/'rerank_pool.py')==RERANK_SHA,'verified selector wrapper differs')
    paths={name:root/name for name in ('preselection-summary.json','preselection-aux.jsonl','preselection-cases.jsonl')}
    require(not any(p.exists() for p in paths.values()),'preselection artifacts must be fresh')
    source=root/'source'
    sys.path.insert(0,str(source))
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool,plan_measures
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.semantic import SEM_VERSION
    from rerank_pool import LLMBasedExamplePool
    def source_origins():
        return all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in list(sys.modules.items())
            if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None))
    require(SEM_VERSION==37 and source_origins(),'fresh source59 process required')
    cfg=PlanConfig(**json.loads((source/'research/v45-goal/candidate-config.json').read_text()))
    require(cfg.intent_source=='deterministic' and cfg.n_examples==2,'original source intent/configuration required')
    questions=verified['questions'];before=verified['snapshot']
    require(len(questions)==len({q['id'] for q in questions})==20,'preselection requires the complete fixed20 cohort')
    launch=json.loads((root/'model-launch.json').read_text())
    client=LLMClient('http://127.0.0.1:8000/v1',launch['served']['id'])
    client.client=client.client.with_options(max_retries=0,timeout=180)
    model=client.check_model(str(root/'models/gemma'))
    require(model==launch['served'],'preselection must use the owned model identity')
    base=ExamplePool.load(root/'teachers/examples.jsonl')
    require(len(base.rows)==242,'preselection requires the frozen R0+4 pool')
    events=[]
    paths['preselection-aux.jsonl'].touch();paths['preselection-cases.jsonl'].touch()
    def append(path,value):
        with path.open('a') as stream: stream.write(json.dumps(value,ensure_ascii=False,allow_nan=False)+'\n')
    def audit(event):
        events.append(event);append(paths['preselection-aux.jsonl'],event)
    selector=LLMBasedExamplePool(base,client,audit_callback=audit)
    planner=PlannerIntercept()
    dbs={b:root/'prepared/db'/f'{b}.duckdb' for b in verified['businesses']}
    pipe=PlanPipeline(root/'train20/split',dbs,root/'prepared/sem',planner,selector)
    cases=[];added=[];vectors=[]
    for question in questions:
        prior=len(events)
        with selector.question(question['id']): case=capture(pipe,planner,question,cfg)
        sem=pipe.semantic(question['business_id'])
        case['admission']=dict(no_items=sem.no_items,semantic_status=sem.status,profile_sha256=digest(sem.profile),
            semantic_file_sha256=sha(root/'prepared/sem'/f"{question['business_id']}.semantic.json"))
        require(len(events)==prior+1 and events[-1]['question_id']==question['id'],'preselection auxiliary attribution differs')
        require(events[-1]['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in case['example_audit']],
            'actual production example audit differs from selector decision')
        new=[a['row_index'] for a in case['example_audit'] if a['row_index']>=238]
        if new: added.append(question['id'])
        if any('stock_big' in plan_measures(base.rows[i]['plan']) for i in new): vectors.append(question['id'])
        cases.append(case);append(paths['preselection-cases.jsonl'],case)
    after=snapshot(root)
    require(before==after and source_origins(),'protected input/source drift during preselection')
    require(len(cases)==len(events)==len(planner.requests)==20,'preselection did not cover all20 queries')
    usage={}
    for key in ('prompt_tokens','completion_tokens','reasoning_tokens'):
        actual=[e['usage'].get(key) for e in events if e['model_called']]
        usage[key]=sum(v for v in actual if type(v) is int)
        usage[key+'_missing']=sum(type(v) is not int for v in actual)
    summary=dict(status='COMPLETE',question_count=20,selector_events=len(events),planner_calls_blocked=len(planner.requests),
        planner_http_calls=0,model=model,model_calls=sum(e['model_called'] for e in events),aux_usage=usage,
        teacher_pool_sha256=verified['teacher_manifest']['new_pool_sha256'],
        added_teacher_exposure_ids=sorted(added),added_stock_big_exposure_ids=sorted(vectors),
        potential_exercised=bool(vectors),fallback_reasons=dict(Counter(e['fallback_reason'] for e in events if e['fallback_reason'])),
        source_before=before['source'],source_after=after['source'],protected_before=before,protected_after=after,
        files_sha256={n:sha(p) for n,p in paths.items() if n!='preselection-summary.json'},
        limitation='Retrieval potential from real production sample construction; no planner generation, prediction or quality score.')
    write_json(paths['preselection-summary.json'],summary)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT)
    result=run(parser.parse_args().root)
    print(json.dumps({'status':result['status'],'question_count':result['question_count'],
        'potential_exercised':result['potential_exercised'],'planner_http_calls':result['planner_http_calls']}))
