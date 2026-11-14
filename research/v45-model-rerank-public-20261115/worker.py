"""One owned original Gemma service, two fresh original-source PUBLIC1000 arms."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path[:0]=[str(ROOT),str(ROOT/'support')]
from gpu_worker import initialize
from run_study import digest,infrastructure,read_rows,sha,tree_hashes,write_json

ARMS=('lexical','selector')
WORKERS=16
FREEZE_SHA='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL_SHA='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
INPUT_RESTORE_SHA='32e230b6ab65773c0739109744da5d019f25606ac0717983780332d26f1d7eff'
MODEL_OWNER_SHA='bfe65a57a5be7d6c1c097d55b7474625ea8218eec6fc605b2ea1814052ff9aaa'
MODEL_RELEASE_SHA='d7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
RERANK_SHA='69ca4fbd1fc6a2cd38e2e39cafa3c9a202bbfb6f7f9bedf7dff5d9e15a845d48'
REQUIRED_CODE={'worker.py','run_arm.py','launcher.py','checkpoint.py','analyze.py','rerank_pool.py',
    'support/run_study.py','support/protocol.py','support/gpu_worker.py','support/paired_analysis.py','support/rerank_pool.py'}


def require(ok,message):
    if not ok: raise ValueError(message)


def snapshot(root):
    root=Path(root);source=root/'source'
    return {'source':tree_hashes(source/'src'),'source_freeze_sha256':sha(source/'research/v45-goal/source-freeze.json'),
        'configuration_sha256':sha(source/'research/v45-goal/candidate-config.json'),'pool_sha256':sha(source/'src/plan/examples.jsonl'),
        'split':tree_hashes(root/'public1000/split'),'prepared':tree_hashes(root/'prepared',exclude_locks=True),
        'input_restore_sha256':sha(root/'input-restore.json')}


def validate(root):
    root=Path(root).resolve();receipt_path=root/'input-restore.json'
    require(sha(receipt_path)==INPUT_RESTORE_SHA,'pinned public input restoration receipt differs')
    receipt=json.loads(receipt_path.read_text())
    require(type(receipt['returncode']) is int and receipt['returncode']==0 and receipt['raw_files']==97
        and receipt['prepared_files']==56 and receipt['question_count']==1000 and receipt['business_count']==14
        and receipt['cache_version']==8 and receipt['semantic_version']==36
        and receipt['example_business_disjointness_checked'] is True and receipt['reference_content_copied'] is False
        and receipt['prior_predictions_copied'] is False,'public restoration contract differs')
    before=snapshot(root)
    require(before['source_freeze_sha256']==FREEZE_SHA and before['configuration_sha256']==CONFIG_SHA
        and before['pool_sha256']==POOL_SHA,'original source/configuration/pool pins differ')
    freeze=json.loads((root/'source/research/v45-goal/source-freeze.json').read_text())
    expected={n.removeprefix('src/'):h for n,h in freeze.items() if n.startswith('src/')}
    require(len(before['source'])==58 and before['source']==expected,'actual original58 source differs')
    require(len(before['split'])==97 and before['split']==receipt['split_sha256'],'exact public97 raw inputs differ')
    require(len(before['prepared'])==56 and before['prepared']==receipt['baseline_prepared_sha256'],'exact original56 prepared inputs differ')
    questions=read_rows(root/'public1000/split/questions.jsonl')
    require(len(questions)==1000 and all(set(q)=={'id','business_id','question','as_of_date'}
        and all(isinstance(v,str) for v in q.values()) for q in questions),'complete public1000 input rows required')
    require(len({q['id'] for q in questions})==1000,'public question identities differ')
    businesses=sorted({q['business_id'] for q in questions})
    require(len(businesses)==14 and all('/' not in b and b not in {'.','..'} for b in businesses),'public business identities differ')
    names={f'{d}/{b}{s}' for b in businesses for d,s in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}
    require(set(before['prepared'])==names,'prepared inventory must cover exactly every public business')
    examples=read_rows(root/'source/src/plan/examples.jsonl')
    require(len(examples)==238 and not set(businesses)&{r['business_id'] for r in examples},'original238 corpus must be public-business disjoint')
    return {'questions':questions,'businesses':businesses,'snapshot':before}


def validate_code(root):
    root=Path(root);pins=json.loads((root/'code-inputs.json').read_text())
    require(REQUIRED_CODE<=set(pins),'public runtime code inventory incomplete')
    require(all(not Path(n).is_absolute() and '..' not in Path(n).parts and sha(root/n)==h for n,h in pins.items()),'runtime code/input pin differs')
    require(sha(root/'rerank_pool.py')==RERANK_SHA and sha(root/'support/rerank_pool.py')==RERANK_SHA,'approved selector backend differs')
    return pins


def runtime_snapshot(root):
    root=Path(root);pins=validate_code(root)
    names=('model-launch.json','assets-ready.json','bootstrap-exit.json','requirements.lock','runtime-inputs.json','gpu-info.json','worker-launch.json')
    return {'code_inputs_sha256':sha(root/'code-inputs.json'),'code_sha256':{n:sha(root/n) for n in pins},
        'receipts_sha256':{n:sha(root/n) if (root/n).is_file() else None for n in names}}


def execute(root):
    root=Path(root);write_json(root/'state.json',{'phase':'paired_inference','questions_per_arm':1000,'workers_per_arm':WORKERS})
    children,logs={},[]
    try:
        for arm in ARMS:
            log=(root/(arm+'-inference.log')).open('x');logs.append(log)
            children[arm]=subprocess.Popen([str(root/'env/bin/python'),'-I','-B','-u',str(root/'run_arm.py'),'--arm',arm],
                stdout=log,stderr=subprocess.STDOUT,cwd=root)
        exits={arm:{'pid':process.pid,'returncode':process.wait()} for arm,process in children.items()}
        write_json(root/'arm-exits.json',exits)
        require(all(row['returncode']==0 for row in exits.values()),'one or more complete1000 arms failed')
    finally:
        for process in children.values():
            if process.poll() is None: process.terminate();process.wait()
        for log in logs: log.close()


def main(root=ROOT,preflight_only=False):
    root=Path(root).resolve();checked=validate(root);validate_code(root)
    owner_path=root/'model-owner-source/docker/predict.py'
    require((root/'source').resolve()==(root/'model-owner-source').resolve(),'planning and owner must resolve to the same original58 source')
    require(sha(owner_path)==MODEL_OWNER_SHA and sha(owner_path.with_name('release.json'))==MODEL_RELEASE_SHA,'original model owner/release differs')
    write_json(root/'preflight.json',{'status':'VERIFIED','questions':1000,'businesses':14,'workers_per_arm':WORKERS,
        'protected':checked['snapshot'],'model_calls':0})
    if preflight_only: return
    initialize(root)
    write_json(root/'state.json',{'phase':'loading_model','questions_per_arm':1000})
    spec=importlib.util.spec_from_file_location('original_public_selector_model_owner',owner_path)
    owner=importlib.util.module_from_spec(spec);spec.loader.exec_module(owner);weights=root/'models/gemma'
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
        require(len(owned)==1,'expected exactly one owned original model service')
        write_json(root/'model-launch.json',{**owned[0],'expected_model_root':str(weights),'served':client.check_model(str(weights)),
            'load_seconds':seconds,'model_owner_sha256':sha(owner_path),'model_release_sha256':sha(owner_path.with_name('release.json')),
            'assets_ready_sha256':sha(root/'assets-ready.json')})
        execute(root);client.check_model(str(weights))
    require(snapshot(root)==checked['snapshot'],'protected input drift during owned model session')
    write_json(root/'state.json',{'phase':'COMPLETE','questions_per_arm':1000,'model_service_cleaned_up':True})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--preflight-only',action='store_true');args=parser.parse_args();began=time.monotonic()
    try: main(args.root,args.preflight_only)
    except BaseException as error:
        write_json(args.root/'state.json',{'phase':'FAILED','error_type':type(error).__name__,'error':str(error)})
        raise
    finally:
        if not args.preflight_only: write_json(args.root/'worker-finish.json',{'wall_s':time.monotonic()-began})
