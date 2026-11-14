"""One fresh-source native planner arm; only the external example pool differs."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path[:0]=[str(ROOT),str(ROOT/'support')]
from protocol import ProtocolClient
from study import ARMS,WORKERS,digest,infrastructure,read_rows,sha,snapshot,validate,write_json


def run(root,arm,client=None):
    root=Path(root).resolve()
    if arm not in ARMS: raise ValueError('unknown comparison arm')
    verified=validate(root)
    source,prepared,split=root/'source',root/'prepared',root/'train20/split'
    examples=source/'src/plan/examples.jsonl' if arm=='baseline' else root/'teachers/examples.jsonl'
    out=root/'runs'/arm
    if out.exists(): raise ValueError('arm output must be fresh')
    sys.path.insert(0,str(source))
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.submit import append_records,plan,terminal_failure
    assert all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in list(sys.modules.items())
               if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)), 'fresh candidate source process required'
    cfg=PlanConfig(**json.loads((source/'research/v45-goal/candidate-config.json').read_text()))
    assert cfg.n_examples==2
    questions=verified['questions']
    pool=ExamplePool.load(examples)
    assert len(pool.rows)==(238 if arm=='baseline' else 242)
    before=verified['snapshot']
    out.mkdir(parents=True)
    for name in ('records.jsonl','calls.jsonl'): (out/name).touch()
    launch=json.loads((root/'model-launch.json').read_text())
    native=client or LLMClient('http://127.0.0.1:8000/v1',launch['served']['id'])
    manifest={'status':'RUNNING','arm':arm,'config':asdict(cfg),'source':str(source),
        'prepared':str(prepared),'protected_before':before,'questions_sha256':sha(split/'questions.jsonl'),
        'example_pool_sha256':sha(examples),'example_pool_rows':len(pool.rows),'workers':WORKERS,
        'teacher_certification_sha256':sha(root/'teachers/certification.json'),'reference_blind':True}
    run_id=digest({k:v for k,v in manifest.items() if k!='status'})
    manifest['run_id']=run_id
    write_json(out/'study.json',manifest)
    try:
        manifest['model']=native.check_model(str(root/'models/gemma'))
        run_id=digest({k:v for k,v in manifest.items() if k not in {'run_id','status'}})
        manifest['run_id']=run_id
        write_json(out/'study.json',manifest)
        traced=ProtocolClient(native,out/'calls.jsonl',mode='base')
        class AuditedPipeline(PlanPipeline):
            def solve(self,q,*args,**kwargs):
                with traced.question(q['id']):
                    return super().solve(q,*args,**kwargs)
        dbs={b:prepared/'db'/f'{b}.duckdb' for b in verified['businesses']}
        pipe=AuditedPipeline(split,dbs,prepared/'sem',traced,pool)
        plan(pipe,sorted(questions,key=lambda q:digest(q['id'])),cfg,out/'records.jsonl',WORKERS,run_id=run_id)
    except Exception as error:
        manifest['error']=f'{type(error).__name__}: {error}'
    finally:
        records=read_rows(out/'records.jsonl')
        missing=[q for q in questions if q['id'] not in {r['id'] for r in records}]
        if missing:
            append_records(out/'records.jsonl',[terminal_failure(q,'solve_failed',manifest.get('error','missing result')) for q in missing],run_id=run_id)
            records=read_rows(out/'records.jsonl')
        assert len(records)==len({r['id'] for r in records})==20
        indexed={r['id']:r for r in records}
        (out/'submission.jsonl').write_text(''.join(json.dumps({'id':q['id'],**(indexed[q['id']].get('prediction') or {'type':'abstain'})},ensure_ascii=False)+'\n' for q in questions))
        manifest['protected_after']=snapshot(root)
        manifest['infrastructure_ids']=[r['id'] for r in records if infrastructure(r)]
        manifest['files_sha256']={n:sha(out/n) for n in ('records.jsonl','calls.jsonl','submission.jsonl')}
        manifest['status']='COMPLETE' if not manifest.get('error') and not manifest['infrastructure_ids'] and manifest['protected_after']==before else 'FAILED'
        write_json(out/'study.json',manifest)
    assert manifest['status']=='COMPLETE',manifest.get('error',manifest['infrastructure_ids'])
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arm',choices=ARMS,required=True)
    args=parser.parse_args()
    run(ROOT,args.arm)

