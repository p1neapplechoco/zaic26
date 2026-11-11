#!/usr/bin/env python3
"""Fresh native source-only replay of94 unchanged DEV/fictional target plans."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import importlib.metadata
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import sys

BUNDLE = '466f18d4bda006891a21b8662c58e5b3f510b6a8aeada68214c77292bac1c9ca'
HELPER = '96b8a7de195a47da87b305714a16a986076c78b5a05436ea2e3a234b7029cba7'
DATASET = '4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32'
TARGETS = '7c44aeaf9f1db316489af988d272b42ac1ee5b18e3dc1e7f9f2f40eb6d37ec14'
REFERENCES = '06b8fb6cbba131f4fd1db36b186c2c20157b347a3acc0242fbd9314fca54e904'
sys.dont_write_bytecode = True


def require(value, reason):
    if not value: raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def rows(path):
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m


def certified_population(targets, references):
    ids=[t['teacher_id'] for t in targets]
    require(len(targets)==len(set(ids))==94 and set(ids)==set(references),'unchanged94_reference_population')
    require(all(t['split']=='validation' and digest(references[t['teacher_id']])==t['expected_execution_sha256']
                for t in targets),'unchanged_certified_reference_or_plan')
    return ids


def build_context(job):
    root,biz,split,work,pins,semantic=job
    sys.path.insert(0,str(root))
    from src.agent.data_layer import CACHE_VERSION,build_business_db
    from src.plan.semantic import SEM_VERSION,build_semantic
    require((CACHE_VERSION,SEM_VERSION)==(8,semantic),'candidate_native_versions')
    actual={p.relative_to(split/'data'/biz).as_posix():sha(p) for p in (split/'data'/biz).rglob('*') if p.is_file()}
    require(actual==pins,'raw_context_inventory')
    raw=build_business_db(split/'data'/biz,work/'raw',split/'calendar.csv')
    sem=build_semantic(biz,raw,(split/'data'/biz/'README.md').read_text(),work/'semantic',llm=None)
    require(sem.status=='ok','semantic_context_failure:'+biz)
    return biz,str(raw),str(work/'semantic'),{'raw':sha(raw),'semantic':sha(sem.path),'profile':digest(sem.profile)}


def run(args):
    os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    root=args.candidate_root.resolve();directory=root/'research'/args.label
    require(sha(directory/'source-freeze.json')==args.source_freeze_sha256,'candidate_freeze_pin')
    freeze=json.loads((directory/'source-freeze.json').read_text())
    require(all(sha(root/n)==pin for n,pin in freeze.items()),'candidate_payload_changed')
    guard=load(directory/'candidate_guard.py','source_replay_candidate_guard')
    guard.verify_candidate(root,check_engine=False)
    protocol=json.loads((directory/'candidate-control.json').read_text())
    require(sha(args.bundle/'manifest.json')==BUNDLE and sha(args.bundle/'worker.py')==HELPER,'native_helper_pin')
    native=load(args.bundle/'worker.py','unchanged_native_pure_helpers')
    bundle=json.loads((args.bundle/'manifest.json').read_text())
    native.verify_inventory(args.bundle,{**bundle['files'],'manifest.json':BUNDLE})
    controls=json.loads((args.bundle/'controls.json').read_text())
    require(sha(args.dataset/'manifest.json')==DATASET
            and sha(args.dataset/'evaluation-validation.jsonl')==TARGETS
            and sha(args.dataset/'validation-reference.jsonl')==REFERENCES,'certified_dataset_inputs')
    targets=rows(args.dataset/'evaluation-validation.jsonl')
    references={r['id']:{k:v for k,v in r.items() if k!='id'} for r in rows(args.dataset/'validation-reference.jsonl')}
    ids=certified_population(targets,references)
    require(sha(args.dev_split/'calendar.csv')==controls['DEV_calendar_sha256']
            and sha(args.dev_split/'rulebook.md')==controls['DEV_policy_sha256'],'DEV_calendar_policy')
    for biz,r in controls['DEV_sources'].items():native.verify_inventory(args.dev_split/'data'/biz,r['physical_file_sha256'])
    fixed={str(p):sha(p) for p in (args.dataset/'manifest.json',args.dataset/'evaluation-validation.jsonl',
                                  args.dataset/'validation-reference.jsonl',args.bundle/'manifest.json',args.bundle/'controls.json',
                                  args.dev_split/'calendar.csv',args.dev_split/'rulebook.md')}
    if args.check_inputs:return {'checked':True,'targets':94,'source_only':True,'model_calls':0}
    require(importlib.metadata.version('duckdb')=='1.5.4','fresh_native_DuckDB1.5.4_required')
    for dest in (args.work,args.output):
        require(not dest.exists() and not dest.is_symlink(),'fresh_replay_destination')
        require(not any(dest.resolve().is_relative_to(p.resolve()) for p in (args.dev_split,args.bundle,args.dataset)),
                'replay_output_inside_immutable_inputs')
    args.work.mkdir(parents=True);args.output.mkdir(parents=True)
    jobs=[(root,biz,args.dev_split,args.work/'DEV',r['physical_file_sha256'],protocol['semantic_version'])
          for biz,r in controls['DEV_sources'].items()]
    jobs += [(root,biz,args.bundle/'fictional'/biz,args.work/biz,r['physical_file_sha256'],protocol['semantic_version'])
             for biz,r in controls['fictional_sources'].items()]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context('spawn')) as pool:
        built=list(pool.map(build_context,jobs))
    sys.path.insert(0,str(root))
    import src
    require(Path(src.__file__).resolve().parent==root/'src','wrong_candidate_source_import')
    from src.plan.pipeline import PlanConfig,PlanPipeline
    from src.plan.examples import ExamplePool
    from src.plan.engine import evaluate
    from src.plan.intent import check_intent
    from src.plan.scope import check_scope
    from src.plan.schema import validate
    from src.plan.json_schema import surface_measures,surface_fields,validate_surface
    from src.plan.rules import enabled_measures,enabled_fields
    cfg=PlanConfig(**json.loads((directory/'candidate-config.json').read_text()))
    require(cfg.intent_source=='deterministic','no_intent_model_calls')
    examples=ExamplePool.load(root/'src/plan/examples.jsonl');require(len(examples.rows)==238,'candidate_R0_238')
    pipes={biz:PlanPipeline(args.dev_split if biz in controls['DEV_sources'] else args.bundle/'fictional'/biz,
            {biz:Path(raw)},Path(sem),None,examples) for biz,raw,sem,_ in built}
    records=[]
    for target in targets:
        tid=target['teacher_id'];q={k:target[k] for k in ('business_id','question','as_of_date')};q['id']=tid
        r={'teacher_id':tid,'target_plan_sha256':digest(target['plan']),'old_status':target['cpu_status'],
           'old_gate_decisions':target['cpu_gate_decisions'],'typed_execution_match':False}
        try:
            pipe=pipes[q['business_id']];sem,names=pipe._sem_names(q['business_id'])
            intent,_=pipe._intent(q,cfg);certs=pipe._source_preflight(q)
            r['new_gate_decisions']=native.gate_decisions(certs,check_intent(target['plan'],intent,as_of=q['as_of_date'],calendar=pipe.cal),
                                                         check_scope(target['plan'],q['question'],names,deterministic_intent=intent))
            r['gate_decisions_changed']=r['new_gate_decisions']!=r['old_gate_decisions']
            enabled=surface_measures(enabled_measures(pipe.rulebook,sem.profile),sem.profile,cfg.extended_tools)
            fields=enabled_fields(pipe.rulebook,sem.profile)&surface_fields(sem.profile,cfg.extended_tools)
            try:
                validate(target['plan'],enabled,pipe.comparisons,fields=fields);validate_surface(target['plan'],True,profile=sem.profile)
                r['schema_valid']=True
            except Exception as e:r['schema_valid']=False;r['schema_error']=str(e)
            # Always execute the unchanged target, even if source/request/schema gates reject it.
            answer=evaluate(target['plan'],sem,names,q['as_of_date'],pipe.cal)
            r['actual_execution_sha256']=digest(answer);r['expected_execution_sha256']=target['expected_execution_sha256']
            r['typed_execution_match']=digest(answer)==target['expected_execution_sha256'];r['actual_typed_answer']=answer
            try:
                direct=pipe._execute_source_plan(q,cfg,intent,certs)
                r['new_direct_source_branch_has_result']=bool(direct and 'answer' in direct)
            except Exception as e:r['direct_branch_error']=str(e)
        except Exception as e:r['error']=str(e)
        records.append(r)
    require([r['teacher_id'] for r in records]==ids,'all94_replay_receipts_preserved')
    require(all(sha(root/n)==pin for n,pin in freeze.items()) and all(sha(p)==pin for p,pin in fixed.items()),'replay_inputs_changed')
    native.verify_inventory(args.bundle,{**bundle['files'],'manifest.json':BUNDLE})
    for biz,r in controls['DEV_sources'].items():native.verify_inventory(args.dev_split/'data'/biz,r['physical_file_sha256'])
    summary={'status':'source_only94_replay_complete','source_freeze_sha256':args.source_freeze_sha256,
             'candidate_source':protocol['source'],'targets':94,'typed_execution_matches':sum(r['typed_execution_match'] for r in records),
             'schema_valid':sum(r.get('schema_valid',False) for r in records),'gate_decision_changes':sum(r.get('gate_decisions_changed',False) for r in records),
             'target_intent_contradictions':sum(bool(r.get('new_gate_decisions',{}).get('intent_contradictions')) for r in records),
             'target_scope_rejections':sum(bool(r.get('new_gate_decisions',{}).get('scope_findings')) for r in records),
             'source_preflight_absent':sum(any(f.get('decision')=='absent' for f in r.get('new_gate_decisions',{}).get('source_facts',[])) for r in records),
             'raw_contexts':len(built),'fixed_input_pins':fixed,'model_calls':0,'new_labels':0,'optimizer_steps':0,
             'scope':'Unchanged certified target-plan/source/request replay; not generated answers or model accuracy.'}
    (args.output/'records.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False,default=str)+'\n' for r in records))
    (args.output/'contexts.json').write_text(json.dumps({b:m for b,_,_,m in built},indent=2)+'\n')
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('candidate-root','bundle','dataset','dev-split','work','output'):ap.add_argument('--'+name,type=Path,required=True)
    ap.add_argument('--label',required=True);ap.add_argument('--source-freeze-sha256',required=True)
    ap.add_argument('--workers',type=int,choices=(1,2),default=2);ap.add_argument('--check-inputs',action='store_true')
    print(json.dumps(run(ap.parse_args()),indent=2))
