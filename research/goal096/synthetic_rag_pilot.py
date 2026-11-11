"""Paired end-to-end R0/R1 smoke test on six disjoint fictional source questions."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import asdict
import hashlib,json,os
from pathlib import Path
import sys


def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('source_root','fixtures','questions','reference_plans','r0','r1','config','out'):ap.add_argument('--'+name.replace('_','-'),type=Path,required=True)
    args=ap.parse_args();root=args.source_root.resolve();sys.path.insert(0,str(root))
    import src
    from src.agent.llm import LLMClient
    from src.evaluator import score_single_prediction
    from src.plan.engine import evaluate
    from src.plan.examples import ExamplePool
    from src.plan.names import NameIndex
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.run_identity import digest
    from src.plan.submit import append_records, prepare
    assert Path(src.__file__).resolve().parent==root/'src'
    assert not args.out.exists(),'Preserving existing pilot'
    args.out.mkdir(parents=True)
    cfg=PlanConfig(**json.loads(args.config.read_text()));assert cfg.n_examples==2 and cfg.extended_tools and cfg.n_samples==3
    questions=[json.loads(x) for x in args.questions.read_text().splitlines() if x.strip()];assert len(questions)==6 and len({q['id'] for q in questions})==6 and len({q['business_id'] for q in questions})==3
    assert all(set(q)=={'id','business_id','question','as_of_date'} for q in questions)
    source_freeze=root/'research/v46-goal/source-freeze.json';freeze=json.loads(source_freeze.read_text());assert all(sha(root/p)==h for p,h in freeze.items())
    fixture_pins={p.relative_to(args.fixtures).as_posix():sha(p) for p in sorted(args.fixtures.rglob('*')) if p.is_file()}
    fixed={str(p):sha(p) for p in (args.questions,args.reference_plans,args.r0,args.r1,args.config,Path(__file__))}
    assert len(ExamplePool.load(args.r0).rows)==238 and len(ExamplePool.load(args.r1).rows)==256
    llm=LLMClient('http://127.0.0.1:8000/v1','gemma-43c9d014b231-43c9d014b231');served=llm.check_model('google/gemma-4-12B-it')
    manifest={'kind':'six_synthetic_validation_paired_pilot','source_freeze_sha256':sha(source_freeze),'fixed':fixed,'fixtures':fixture_pins,'config':asdict(cfg),'served_model':served,'reference_plans_parsed_only_after_both_arms_terminal':True,'workers':6}
    (args.out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    native=args.out.parent/'prepared-fixtures'
    assert not native.exists(), 'Preserving existing native synthetic preparation'
    databases={}
    for biz in sorted({q['business_id'] for q in questions}):
        dbs,failed=prepare(args.fixtures/biz/'split',[biz],native/biz,llm=None)
        assert not failed and set(dbs)=={biz}, failed
        databases.update(dbs)
    prepared_pins={p.relative_to(native).as_posix():sha(p) for p in sorted(native.rglob('*')) if p.is_file()}
    manifest['native_preparation']={'llm_calls':0,'prepared_root':str(native),'files':prepared_pins}
    (args.out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    all_records={};pipes_by_arm={}
    for arm,pool_path in [('R0',args.r0),('R1',args.r1)]:
        pool=ExamplePool.load(pool_path);assert not {q['business_id'] for q in questions}&{r['business_id'] for r in pool.rows}
        pipes={b:PlanPipeline(args.fixtures/b/'split',{b:databases[b]},native/b/'sem',llm,pool) for b in sorted({q['business_id'] for q in questions})};pipes_by_arm[arm]=pipes
        run_id=digest({'manifest':manifest,'arm':arm,'pool_sha256':sha(pool_path)})
        records=[]
        with ThreadPoolExecutor(max_workers=6) as ex:
            pending={ex.submit(pipes[q['business_id']].solve,q,cfg,{},cfg.n_samples,cfg.temperature):q for q in questions}
            for fut in as_completed(pending):
                q=pending[fut];result=fut.result();record={**q,**result};append_records(args.out/(arm+'-records.jsonl'),[record],run_id=run_id);records.append(record)
                print(json.dumps({'arm':arm,'completed':len(records),'n':6}),flush=True)
        assert len(records)==6 and not any(r.get('retryable') or r.get('status') in {'prepare_failed','solve_failed','llm_error'} or any(s.get('status')=='llm_error' for s in r.get('samples',[])) for r in records),'Infrastructure failure; refuse score'
        all_records[arm]={r['id']:r for r in records}
    assert {str(p):sha(p) for p in map(Path,fixed)}==fixed and fixture_pins=={p.relative_to(args.fixtures).as_posix():sha(p) for p in sorted(args.fixtures.rglob('*')) if p.is_file()}
    assert prepared_pins=={p.relative_to(native).as_posix():sha(p) for p in sorted(native.rglob('*')) if p.is_file()}
    # Evaluation-only plans are opened only after all12 selected predictions are terminal.
    refs={r['id']:r for r in map(json.loads,args.reference_plans.read_text().splitlines())};assert set(refs)=={q['id'] for q in questions}
    results={}
    for arm,records in all_records.items():
        details=[]
        for q in questions:
            p=pipes_by_arm[arm][q['business_id']];sem=p.semantic(q['business_id']);names=NameIndex.from_semantic(sem);expected=evaluate(refs[q['id']]['plan'],sem,names,q['as_of_date'],p.cal)
            prediction=records[q['id']].get('prediction');score=score_single_prediction(prediction,expected);details.append({'id':q['id'],'score':score,'prediction':prediction,'expected':expected,'status':records[q['id']].get('status')})
        counts={name:sum(d['score']==value for d in details) for name,value in [('correct',1),('wrong',-1),('abstain',0)]}
        results[arm]={'n':6,**counts,'PA':sum(d['score'] for d in details)/6,'details':details}
    result={'status':'both_arms_terminal_independently_source_scored','results':results,'fresh_public_accuracy_measured':False,'limits':'Six authored synthetic validation questions; no real-business generalization estimate. Scoring uses previously raw-source-certified plans.','inputs_unchanged':True}
    (args.out/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n');print(json.dumps({a:{k:v for k,v in r.items() if k!='details'} for a,r in results.items()}),flush=True)

if __name__=='__main__':main()
