"""One owned original service; source59 children preselect then run the fixed pair."""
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
from study import ARMS,MODEL_OWNER_SHA,TEACHER_POOL_SHA,recertify,snapshot,validate,read_rows,sha,write_json,require

MODEL_RELEASE_SHA='d7bb042d8995bf1e364d03355ff67a11b18c4e7e52321d240b3bfbbf4072d77a'
RERANK_SHA='69ca4fbd1fc6a2cd38e2e39cafa3c9a202bbfb6f7f9bedf7dff5d9e15a845d48'
REQUIRED_CODE={'worker.py','run_arm.py','launcher.py','checkpoint.py','preselect.py','analyze.py','study.py',
    'build_teachers.py','rerank_pool.py','support/run_study.py','support/protocol.py','support/gpu_worker.py'}


def validate_code(root):
    root=Path(root);pins=json.loads((root/'code-inputs.json').read_text())
    require(REQUIRED_CODE<=set(pins),'pilot runtime code inventory incomplete')
    require(all(sha(root/n)==h for n,h in pins.items()),'pilot runtime code/input pin differs')
    require(sha(root/'rerank_pool.py')==RERANK_SHA,'approved selector backend differs')
    return pins


def runtime_snapshot(root):
    root=Path(root);pins=validate_code(root)
    names=('model-launch.json','assets-ready.json','bootstrap-exit.json','requirements.lock','runtime-inputs.json',
        'gpu-info.json','worker-launch.json','native-teacher-certification.json','preselect-exit.json',
        'preselection-summary.json','preselection-aux.jsonl','preselection-cases.jsonl')
    return {'code_inputs_sha256':sha(root/'code-inputs.json'),'code_sha256':{n:sha(root/n) for n in pins},
        'receipts_sha256':{n:sha(root/n) if (root/n).is_file() else None for n in names}}


def selection_gate(root,questions,before):
    root=Path(root);exit_record=json.loads((root/'preselect-exit.json').read_text())
    require(type(exit_record.get('returncode')) is int and exit_record['returncode']==0
        and type(exit_record.get('pid')) is int and exit_record['pid']>0,'preselection child did not exit successfully')
    summary=json.loads((root/'preselection-summary.json').read_text())
    names={'preselection-aux.jsonl','preselection-cases.jsonl'}
    require(set(summary['files_sha256'])==names and all(sha(root/n)==h for n,h in summary['files_sha256'].items()),'preselection journal bytes differ')
    require(summary['status']=='COMPLETE' and summary['question_count']==summary['selector_events']==summary['planner_calls_blocked']==20
        and summary['planner_http_calls']==0 and summary['teacher_pool_sha256']==TEACHER_POOL_SHA,'preselection counts/pool differ')
    require(summary['protected_before']==summary['protected_after']==before
        and summary['source_before']==summary['source_after']==before['source'],'preselection protected source/input drift')
    cases,events=[read_rows(root/n) for n in ('preselection-cases.jsonl','preselection-aux.jsonl')]
    ids={q['id'] for q in questions}
    require(len(ids)==len(questions)==len(cases)==len(events)==20
        and {c['id'] for c in cases}==ids and {e['question_id'] for e in events}==ids,'preselection is not the complete fixed20 cohort')
    by_event={e['question_id']:e for e in events};added=[];vectors=[]
    for case in cases:
        audit=case['example_audit']
        require(case['planner_calls_blocked']==1 and len(audit)==2 and len({a['row_index'] for a in audit})==2
            and all(type(a['row_index']) is int and 0<=a['row_index']<242 for a in audit),'invalid preselection example audit')
        require(by_event[case['id']]['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in audit],'preselection decision/audit mismatch')
        if any(a['row_index']>=238 for a in audit): added.append(case['id'])
        if any(a['row_index'] in {239,240,241} for a in audit): vectors.append(case['id'])
    require(summary['added_teacher_exposure_ids']==sorted(added) and summary['added_stock_big_exposure_ids']==sorted(vectors)
        and summary['potential_exercised'] is bool(vectors),'preselection exposure declaration differs from actual selected rows')
    return bool(vectors)


def child(root,name,script,*arguments):
    root=Path(root)
    argv=[str(root/'env/bin/python'),'-I','-B','-u',str(root/script),*arguments]
    with (root/(name+'.log')).open('x') as log:
        process=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT,cwd=root)
        code=process.wait()
    write_json(root/(name+'-exit.json'),{'returncode':code,'pid':process.pid,'argv':argv})
    require(code==0,name+' child failed')
    return process


def execute(root,checked):
    root=Path(root);write_json(root/'state.json',{'phase':'preselecting','questions_per_arm':20})
    child(root,'preselect','preselect.py','--root',str(root))
    require(snapshot(root)==checked['snapshot'],'protected input drift after preselection')
    if not selection_gate(root,checked['questions'],checked['snapshot']): return False
    write_json(root/'state.json',{'phase':'paired_inference','questions_per_arm':20})
    children,logs={},[]
    try:
        for arm in ARMS:
            log=(root/(arm+'-inference.log')).open('x');logs.append(log)
            children[arm]=subprocess.Popen([str(root/'env/bin/python'),'-I','-B','-u',str(root/'run_arm.py'),'--arm',arm],
                stdout=log,stderr=subprocess.STDOUT,cwd=root)
        exits={arm:{'pid':process.pid,'returncode':process.wait()} for arm,process in children.items()}
        write_json(root/'arm-exits.json',exits)
        require(all(row['returncode']==0 for row in exits.values()),'one or more complete20 arms failed')
    finally:
        for process in children.values():
            if process.poll() is None: process.terminate();process.wait()
        for log in logs: log.close()
    return True


def main(root=ROOT):
    root=Path(root).resolve();checked=validate(root);validate_code(root)
    write_json(root/'state.json',{'phase':'certifying_teachers','questions_per_arm':20})
    recertify(root)
    require(snapshot(root)==checked['snapshot'],'input drift during native teacher certification')
    owner_path=root/'model-owner-source/docker/predict.py'
    require(sha(owner_path)==MODEL_OWNER_SHA and sha(owner_path.with_name('release.json'))==MODEL_RELEASE_SHA,'original model owner/release differs')
    initialize(root)
    write_json(root/'preflight.json',{'status':'VERIFIED','questions':20,'teacher_count':4,'protected':checked['snapshot'],'model_calls':0})
    write_json(root/'state.json',{'phase':'loading_model','questions_per_arm':20})
    spec=importlib.util.spec_from_file_location('original_rerank_stock_model_owner',owner_path)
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
        admitted=execute(root,checked);client.check_model(str(weights))
    require(snapshot(root)==checked['snapshot'],'protected input drift during owned model session')
    write_json(root/'state.json',{'phase':'COMPLETE' if admitted else 'HELD','questions_per_arm':20,
        'model_service_cleaned_up':True,'held_reason':None if admitted else 'no newly reachable stock_big teacher in complete20 preselection'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=ROOT);args=parser.parse_args()
    began=time.monotonic()
    try: main(args.root)
    except BaseException as error:
        write_json(args.root/'state.json',{'phase':'FAILED','error_type':type(error).__name__,'error':str(error)})
        raise
    finally: write_json(args.root/'worker-finish.json',{'wall_s':time.monotonic()-began})

