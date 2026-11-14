"""Bounded original-R0 example selection; grading belongs to the post-exit analyzer."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path[:0]=[str(ROOT),str(ROOT/'support')]
from gpu_worker import initialize
from run_study import digest,read_rows,sha,tree_hashes,write_json

FREEZE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
POOL_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
MODEL_OWNER_SHA='bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
MODEL_RELEASE_SHA='d7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
MODEL_ID='gemma-43c9d014b231-43c9d014b231'
WORKERS=4
REQUIRED_CODE={'worker.py','rerank_pool.py','launcher.py','checkpoint.py','analyze.py',
    'support/gpu_worker.py','support/run_study.py','support/retrieval_screen.py','support/reranker.py','query-manifest.json'}


def require(ok,message):
    if not ok: raise ValueError(message)


def source_state(root):
    source=Path(root)/'source'
    freeze=source/'research/v45-goal/source-freeze.json'
    require(sha(freeze)==FREEZE_SHA,'original source freeze differs')
    expected={n.removeprefix('src/'):h for n,h in json.loads(freeze.read_text()).items() if n.startswith('src/')}
    actual=tree_hashes(source/'src')
    require(len(actual)==58 and actual==expected,'actual original58 source differs')
    path=source/'src/plan/examples.jsonl'
    require(sha(path)==POOL_SHA,'original R0 pool differs')
    rows=read_rows(path);require(len(rows)==238,'original R0 row count differs')
    return source,rows,actual


def import_source(source):
    sys.path.insert(0,str(source))
    from src.plan.examples import ExamplePool
    require(all(Path(m.__file__).resolve().is_relative_to(source.resolve()) for n,m in list(sys.modules.items())
        if (n=='src' or n.startswith('src.')) and getattr(m,'__file__',None)),'fresh original-source process required')
    return ExamplePool


def prepare(root):
    root=Path(root).resolve()
    require(not (root/'query-manifest.json').exists(),'query manifest must be fresh')
    source,rows,before=source_state(root);import_source(source)
    from src.plan.intent import walk_plans
    indices=[i for i,r in enumerate(rows) if not any(p.get('type') in {'unsupported','unanswerable'} for _,p in walk_plans(r['plan']))]
    require(len(indices)==234,'supported source cohort differs')
    value={'source_freeze_sha256':FREEZE_SHA,'pool_sha256':POOL_SHA,'pool_rows':238,'supported_queries':234,
        'query_indices':indices,'source_before':before,
        'cohort_rule':'only unsupported/unanswerable leaf exclusion; no grading or content-based selection','model_calls':0}
    require(tree_hashes(source/'src')==before,'source changed during CPU cohort preparation')
    write_json(root/'query-manifest.json',value)
    return value


def validate(root):
    root=Path(root).resolve();source,rows,before=source_state(root)
    cohort=json.loads((root/'query-manifest.json').read_text())
    require(cohort['source_freeze_sha256']==FREEZE_SHA and cohort['pool_sha256']==POOL_SHA
        and cohort['source_before']==before and cohort['pool_rows']==238 and cohort['supported_queries']==234,'cohort provenance differs')
    indices=cohort['query_indices']
    require(len(indices)==234 and all(type(i) is int and 0<=i<238 for i in indices)
        and indices==sorted(set(indices)),'frozen query indices differ')
    pins=json.loads((root/'code-inputs.json').read_text())
    require(REQUIRED_CODE<=set(pins),'runtime code or CPU query manifest pin missing')
    require(all(sha(root/n)==h for n,h in pins.items()),'runtime code/input pin differs')
    return source,rows,indices,pins


def protected(root):
    root=Path(root)
    pins=json.loads((root/'code-inputs.json').read_text())
    return {'source':tree_hashes(root/'source/src'),'source_freeze':sha(root/'source/research/v45-goal/source-freeze.json'),
        'pool':sha(root/'source/src/plan/examples.jsonl'),'query_manifest':sha(root/'query-manifest.json'),
        'code_inputs':sha(root/'code-inputs.json'),'code':{n:sha(root/n) for n in pins},
        'runtime':{n:sha(root/n) if (root/n).is_file() else None for n in
            ('model-launch.json','assets-ready.json','bootstrap-exit.json','requirements.lock','runtime-inputs.json','gpu-info.json','worker-launch.json')}}


def run_job(root,client):
    root=Path(root).resolve();source,rows,indices,_=validate(root)
    ExamplePool=import_source(source)
    from src.plan.examples import mask
    from rerank_pool import LLMBasedExamplePool
    for name in ('records.jsonl','selector-audit.jsonl','study.json'):
        require(not (root/name).exists(),'selector journals must be fresh')
    before=protected(root);identity=client.check_model(str(root/'models/gemma'))
    manifest={'status':'RUNNING','source_freeze_sha256':FREEZE_SHA,'pool_sha256':POOL_SHA,'queries':234,'workers':WORKERS,
        'model':identity,'auxiliary_generation':{'temperature':0,'thinking':False,'max_tokens':512,'seed':0,'http_max_retries':0},
        'protected_before':before,'grading':'deferred until actual successful worker exit'}
    manifest['run_id']=digest(manifest);write_json(root/'study.json',manifest)
    lock=threading.Lock()
    def append(name,value):
        with lock:
            with (root/name).open('a') as stream: stream.write(json.dumps(value,ensure_ascii=False,allow_nan=False)+'\n')
    for name in ('records.jsonl','selector-audit.jsonl'): (root/name).touch()
    base=ExamplePool(rows);selector=LLMBasedExamplePool(base,client,lambda event:append('selector-audit.jsonl',event))
    def select(index):
        row=rows[index];baseline,chosen=[],[];qid=f'r0_{index:03d}'
        base.pick(row['question'],row['business_id'],2,policy='lexical',candidates=(),intent=None,audit=baseline)
        with selector.question(qid):
            selector.pick(row['question'],row['business_id'],2,policy='lexical',candidates=(),intent=None,audit=chosen)
        require(len(baseline)==len(chosen)==2 and all(rows[a['row_index']]['business_id']!=row['business_id'] for a in chosen),'selection eligibility differs')
        return {'row_index':index,'question_id':qid,'business_id':row['business_id'],
            'masked_question_sha256':hashlib.sha256(mask(row['question']).encode()).hexdigest(),'baseline':baseline,'selected':chosen}
    errors=[]
    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as executor:
            futures={executor.submit(select,i):i for i in indices}
            for future in as_completed(futures):
                try: append('records.jsonl',future.result())
                except Exception as error: errors.append({'row_index':futures[future],'error':f'{type(error).__name__}: {error}'})
    finally:
        records=read_rows(root/'records.jsonl');events=read_rows(root/'selector-audit.jsonl')
        manifest['errors']=errors;manifest['protected_after']=protected(root)
        expected={f'r0_{i:03d}' for i in indices}
        complete=(len(records)==len({r['row_index'] for r in records})==234 and {r['row_index'] for r in records}==set(indices)
            and len(events)==234 and {e['question_id'] for e in events}==expected)
        manifest['collection']={'queries_completed':len(records),'auxiliary_events':len(events),
            'chat_attempts':sum(bool(e['model_called']) for e in events),'cache_hits':sum(bool(e['cache_hit']) for e in events),
            'fallbacks':dict(Counter(e['fallback_reason'] for e in events if e['fallback_reason']))}
        manifest['files_sha256']={n:sha(root/n) for n in ('records.jsonl','selector-audit.jsonl')}
        manifest['status']='COMPLETE' if complete and not errors and manifest['protected_after']==before else 'FAILED'
        write_json(root/'study.json',manifest)
    require(manifest['status']=='COMPLETE','selector collection failed')
    return manifest


def main(root):
    root=Path(root).resolve();source=validate(root)[0];import_source(source)
    owner_path=root/'model-owner-source/docker/predict.py'
    require(sha(owner_path)==MODEL_OWNER_SHA and sha(owner_path.with_name('release.json'))==MODEL_RELEASE_SHA,'original model owner/release differs')
    initialize(root);write_json(root/'state.json',{'phase':'loading_model','queries':234})
    spec=importlib.util.spec_from_file_location('original_selector_model_owner',owner_path)
    owner=importlib.util.module_from_spec(spec);spec.loader.exec_module(owner)
    weights=root/'models/gemma'
    with owner.model_resources(root/'model-logs') as (client,seconds):
        owned=[]
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit(): continue
            try:
                argv=(directory/'cmdline').read_bytes().decode().strip('\0').split('\0')
                parent=next(s.split()[1] for s in (directory/'status').read_text().splitlines() if s.startswith('PPid:'))
                if parent==str(os.getpid()) and 'vllm.entrypoints.cli.main' in argv and str(weights) in argv:
                    owned.append({'pid':int(directory.name),'start_ticks':(directory/'stat').read_text().split()[21],'argv':argv})
            except (FileNotFoundError,ProcessLookupError): continue
        require(len(owned)==1,'expected one directly owned original model service')
        write_json(root/'model-launch.json',{**owned[0],'served':client.check_model(str(weights)),'expected_model_root':str(weights),
            'model_owner_sha256':sha(owner_path),'model_release_sha256':sha(owner_path.with_name('release.json')),
            'assets_ready_sha256':sha(root/'assets-ready.json'),'load_seconds':seconds})
        client.client=client.client.with_options(max_retries=0,timeout=180)
        write_json(root/'state.json',{'phase':'selecting_examples','queries':234})
        run_job(root,client);client.check_model(str(weights))
    write_json(root/'state.json',{'phase':'COMPLETE','queries':234,'model_service_cleaned_up':True})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--prepare-only',action='store_true')
    parser.add_argument('--root',type=Path,default=ROOT);args=parser.parse_args()
    if args.prepare_only: print(json.dumps({'supported_queries':len(prepare(args.root)['query_indices']),'model_calls':0}))
    else:
        began=time.monotonic()
        try: main(args.root)
        except BaseException as error:
            write_json(args.root/'state.json',{'phase':'FAILED','error_type':type(error).__name__,'error':str(error)})
            raise
        finally: write_json(args.root/'worker-finish.json',{'wall_s':time.monotonic()-began})

