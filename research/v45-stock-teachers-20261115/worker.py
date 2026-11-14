"""Run the matched teacher comparison through one original, owned V45 service."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'support'))
from gpu_worker import initialize,save,sha
from study import ARMS,MODEL_OWNER_SHA,recertify,snapshot,validate


def main():
    verified=validate(ROOT)
    for name,pin in json.loads((ROOT/'code-inputs.json').read_text()).items():
        assert sha(ROOT/name)==pin,name
    save(ROOT,'state.json',{'phase':'certifying_teachers','questions_per_arm':20})
    recertify(ROOT)
    assert snapshot(ROOT)==verified['snapshot'],'protected input drift during native teacher certification'
    initialize(ROOT)
    save(ROOT,'preflight.json',{'status':'VERIFIED','questions':20,'teacher_count':4,
        'teacher_pool_sha256':verified['teacher_manifest']['new_pool_sha256'],'protected':verified['snapshot'],'model_calls':0})
    save(ROOT,'state.json',{'phase':'loading_model','questions_per_arm':20})
    owner_path=ROOT/'model-owner-source/docker/predict.py'
    assert sha(owner_path)==MODEL_OWNER_SHA,'original model owner changed'
    spec=importlib.util.spec_from_file_location('original_stock_teacher_model_owner',owner_path)
    owner=importlib.util.module_from_spec(spec);spec.loader.exec_module(owner)
    weights=ROOT/'models/gemma'
    with owner.model_resources(ROOT/'model-logs') as (client,seconds):
        owned=[]
        for directory in Path('/proc').iterdir():
            if not directory.name.isdigit(): continue
            try:
                argv=(directory/'cmdline').read_bytes().decode().strip('\0').split('\0')
                parent=next(s.split()[1] for s in (directory/'status').read_text().splitlines() if s.startswith('PPid:'))
                if parent==str(os.getpid()) and 'vllm.entrypoints.cli.main' in argv and str(weights) in argv:
                    owned.append({'pid':int(directory.name),'start_ticks':(directory/'stat').read_text().split()[21],'argv':argv})
            except (FileNotFoundError,ProcessLookupError): continue
        assert len(owned)==1,owned
        save(ROOT,'model-launch.json',{**owned[0],'expected_model_root':str(weights),'served':client.check_model(str(weights)),
            'load_seconds':seconds,'model_owner_sha256':sha(owner_path),'assets_ready_sha256':sha(ROOT/'assets-ready.json')})
        save(ROOT,'state.json',{'phase':'paired_inference','questions_per_arm':20})
        children,logs={},[]
        try:
            for arm in ARMS:
                log=(ROOT/(arm+'-inference.log')).open('x');logs.append(log)
                children[arm]=subprocess.Popen([str(ROOT/'env/bin/python'),'-I','-B','-u',str(ROOT/'run_arm.py'),'--arm',arm],
                    stdout=log,stderr=subprocess.STDOUT,cwd=ROOT)
            exits={arm:{'pid':child.pid,'returncode':child.wait()} for arm,child in children.items()}
            save(ROOT,'arm-exits.json',exits)
            assert all(row['returncode']==0 for row in exits.values()),exits
        finally:
            for child in children.values():
                if child.poll() is None: child.terminate();child.wait()
            for log in logs: log.close()
        client.check_model(str(weights))
    save(ROOT,'state.json',{'phase':'COMPLETE','questions_per_arm':20,'model_service_cleaned_up':True})


if __name__=='__main__':
    began=time.monotonic()
    try: main()
    except BaseException as error:
        save(ROOT,'state.json',{'phase':'FAILED','error_type':type(error).__name__,'error':str(error)})
        raise
    finally: save(ROOT,'worker-finish.json',{'wall_s':time.monotonic()-began})

