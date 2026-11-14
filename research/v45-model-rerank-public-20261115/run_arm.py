"""Fresh original58 full1000 arm; only the example selector differs."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import threading

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path[:0]=[str(ROOT),str(ROOT/'support')]
from protocol import ProtocolClient
from worker import ARMS,WORKERS,RERANK_SHA,digest,infrastructure,read_rows,sha,snapshot,validate,write_json,require,runtime_snapshot,validate_code


def run(root,arm,planner_client=None,selector_client=None):
    root=Path(root).resolve();require(arm in ARMS,'unknown comparison arm')
    checked=validate(root);validate_code(root)
    source,prepared,split=root/'source',root/'prepared',root/'public1000/split'
    path=source/'src/plan/examples.jsonl'
    out=root/'runs'/arm;require(not out.exists(),'arm output must be fresh')
    sys.path.insert(0,str(source))
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.submit import append_records,plan,terminal_failure
    from rerank_pool import LLMBasedExamplePool
    require(all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in list(sys.modules.items())
        if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)),'fresh original58 process required')
    cfg=PlanConfig(**json.loads((source/'research/v45-goal/candidate-config.json').read_text()))
    require(cfg.n_examples==2 and cfg.n_samples==3 and cfg.early_stop and cfg.max_repairs==2,'original planning configuration required')
    base=ExamplePool.load(path);require(len(base.rows)==238,'original238 example pool differs')
    launch=json.loads((root/'model-launch.json').read_text());endpoint='http://127.0.0.1:8000/v1'
    planner=planner_client or LLMClient(endpoint,launch['served']['id'])
    auxiliary=None
    if arm=='selector':
        auxiliary=selector_client or LLMClient(endpoint,launch['served']['id'])
        if selector_client is None: auxiliary.client=auxiliary.client.with_options(max_retries=0,timeout=180)
    model=planner.check_model(str(root/'models/gemma'))
    require(model==launch['served'],'planner must use the owned model identity')
    if auxiliary: require(model==auxiliary.check_model(str(root/'models/gemma')),'selector must use the same owned model identity')
    before={'inputs':checked['snapshot'],'runtime':runtime_snapshot(root)}
    out.mkdir(parents=True)
    for name in ('records.jsonl','calls.jsonl','selector-audit.jsonl'): (out/name).touch()
    admission={'businesses':{},'rulebook_sha256':sha(split/'rulebook.md'),'calendar_sha256':sha(split/'calendar.csv')}
    for business in checked['businesses']:
        p=prepared/'sem'/f'{business}.semantic.json';record=json.loads(p.read_text())
        admission['businesses'][business]={'semantic_json_sha256':sha(p),'semantic_status':record['status'],
            'no_items':record['no_items'],'profile':record['profile']}
    write_json(out/'admission-profiles.json',admission)
    manifest={'status':'RUNNING','arm':arm,'model':model,'backend':'LLMBasedExamplePool' if arm=='selector' else 'ExamplePool',
        'backend_sha256':RERANK_SHA if arm=='selector' else sha(source/'src/plan/examples.py'),
        'auxiliary_generation':{'temperature':0,'thinking':False,'max_tokens':512,'seed':0,'http_max_retries':0,'timeout_s':180} if arm=='selector' else None,
        'planner_transport':{'http_max_retries':2,'timeout_s':600,'policy':'original source58 LLMClient'},
        'config':asdict(cfg),'source':str(source),'prepared':str(prepared),'workers':WORKERS,'reference_blind':True,
        'example_pool_sha256':sha(path),'example_pool_rows':len(base.rows),
        'admission_profiles_sha256':sha(out/'admission-profiles.json'),'questions_sha256':sha(split/'questions.jsonl'),'protected_before':before}
    run_id=digest({k:v for k,v in manifest.items() if k!='status'});manifest['run_id']=run_id
    write_json(out/'study.json',manifest)
    scope=threading.local();lock=threading.Lock()
    def selector_audit(event):
        index=getattr(scope,'sample_index',None)
        require(type(index) is int and 0<=index<cfg.n_samples,'selector call escaped native planner sample attribution')
        event={**event,'sample_index':index,'stage':'planner_sample','arm':arm}
        with lock:
            with (out/'selector-audit.jsonl').open('a') as stream: stream.write(json.dumps(event,ensure_ascii=False,allow_nan=False)+'\n')
    selector=LLMBasedExamplePool(base,auxiliary,audit_callback=selector_audit) if arm=='selector' else base
    traced=ProtocolClient(planner,out/'calls.jsonl',mode='base')
    class AuditedPipeline(PlanPipeline):
        def solve(self,q,*args,**kwargs):
            with traced.question(q['id']): return super().solve(q,*args,**kwargs)
        def run_sample(self,q,index,*args,**kwargs):
            previous=getattr(scope,'sample_index',None);scope.sample_index=index
            try:
                if arm=='selector':
                    with selector.question(q['id']): return super().run_sample(q,index,*args,**kwargs)
                return super().run_sample(q,index,*args,**kwargs)
            finally: scope.sample_index=previous
    try:
        dbs={b:prepared/'db'/f'{b}.duckdb' for b in checked['businesses']}
        pipeline=AuditedPipeline(split,dbs,prepared/'sem',traced,selector)
        plan(pipeline,sorted(checked['questions'],key=lambda q:digest(q['id'])),cfg,out/'records.jsonl',WORKERS,run_id=run_id)
    except Exception as error: manifest['error']=f'{type(error).__name__}: {error}'
    finally:
        records=read_rows(out/'records.jsonl')
        missing=[q for q in checked['questions'] if q['id'] not in {r['id'] for r in records}]
        if missing:
            append_records(out/'records.jsonl',[terminal_failure(q,'solve_failed',manifest.get('error','missing result')) for q in missing],run_id=run_id)
            records=read_rows(out/'records.jsonl')
        require(len(records)==len({r['id'] for r in records})==len(checked['questions']) and {r['id'] for r in records}=={q['id'] for q in checked['questions']},'full arm did not retain the exact1000 cohort')
        indexed={r['id']:r for r in records}
        (out/'submission.jsonl').write_text(''.join(json.dumps({'id':q['id'],**(indexed[q['id']].get('prediction') or {'type':'abstain'})},ensure_ascii=False)+'\n' for q in checked['questions']))
        manifest['protected_after']={'inputs':snapshot(root),'runtime':runtime_snapshot(root)}
        manifest['infrastructure_ids']=[r['id'] for r in records if infrastructure(r)]
        manifest['files_sha256']={n:sha(out/n) for n in ('records.jsonl','calls.jsonl','selector-audit.jsonl','submission.jsonl','admission-profiles.json')}
        manifest['status']='COMPLETE' if not manifest.get('error') and not manifest['infrastructure_ids'] and before==manifest['protected_after'] else 'FAILED'
        write_json(out/'study.json',manifest)
    require(manifest['status']=='COMPLETE',manifest.get('error',str(manifest['infrastructure_ids'])))
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--arm',choices=ARMS,required=True)
    parser.add_argument('--root',type=Path,default=ROOT);args=parser.parse_args();run(args.root,args.arm)

