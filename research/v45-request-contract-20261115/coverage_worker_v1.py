"""Offline, read-only source coverage; no model service or references."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
STUDY = ROOT.parent


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(name, value):
    target = ROOT/name
    temporary = target.with_suffix(target.suffix+'.tmp')
    temporary.write_text(json.dumps(value,indent=2)+'\n')
    temporary.replace(target)


def main():
    pins=json.loads((STUDY/'coverage-code.json').read_text())
    assert all(sha(STUDY/name)==expected for name,expected in pins.items())
    assert not any(os.environ.get(name) for name in ('HF_TOKEN','GH_TOKEN','OPENAI_API_KEY'))
    assert [name for _,name in socket.if_nameindex()]==['lo']
    inputs=json.loads((STUDY/'INPUTS.json').read_text())
    sources={'baseline':Path(inputs['baseline_source']),'candidate':STUDY/'source'}
    assert sha(sources['candidate']/'source-freeze.json')==inputs['candidate_freeze_sha256']
    protected=[*sources.values(),STUDY/'support',STUDY/'native_arm.py']
    for dataset in inputs['datasets'].values():
        receipt=Path(dataset['receipt'])
        assert sha(receipt)==dataset['receipt_sha256']
        restored=json.loads(receipt.read_text())
        assert len(restored['split_sha256'])==dataset['raw_files']
        assert len(restored['baseline_prepared_sha256'])==dataset['prepared_files']
        split,prepared=Path(dataset['split']),Path(dataset['prepared'])
        assert all(sha(split/name)==h for name,h in restored['split_sha256'].items())
        assert all(sha(prepared/name)==h for name,h in restored['baseline_prepared_sha256'].items())
        protected.extend((split,prepared))
    # Bind mounts are private to this worker's namespace.
    for path in sorted({p.resolve() for p in protected}):
        subprocess.run(['mount','--bind',str(path),str(path)],check=True)
        subprocess.run(['mount','-o','remount,bind,ro',str(path)],check=True)
    save('read-only-inputs.json',{'paths':list(map(str,protected)),
        'mountinfo':Path('/proc/self/mountinfo').read_text(),'network_interfaces':['lo']})
    save('state.json',{'phase':'source_coverage','model_calls':0})
    children={};logs=[]
    try:
        for cohort,dataset in inputs['datasets'].items():
            for arm,source in sources.items():
                key=cohort+'-'+arm
                argv=[sys.executable,'-I','-B',str(STUDY/'native_arm.py'),'--source',str(source),
                    '--split',dataset['split'],'--prepared',dataset['prepared'],
                    '--helper-dir',str(STUDY/'support'),'--out',str(ROOT/'runs'/key),
                    '--workers','1','--coverage-only']
                log=(ROOT/(key+'.log')).open('x');logs.append(log)
                children[key]=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT)
        exits={key:{'pid':child.pid,'returncode':child.wait()} for key,child in children.items()}
        save('arm-exits.json',exits)
        assert all(row['returncode']==0 for row in exits.values()),exits
        results={}
        for cohort,dataset in inputs['datasets'].items():
            for arm in sources:
                key=cohort+'-'+arm
                result=json.loads((ROOT/'runs'/key/'study.json').read_text())
                assert result['status']=='COMPLETE' and result['inputs_unchanged']
                assert result['question_count']==dataset['questions']
                assert len(result['business_ids'])==dataset['businesses']
                assert result['network_calls']==result['model_calls']==0
                results[key]={k:result[k] for k in ('question_count','outcome_counts','new_proof_counts','finished')}
        assert all(sha(STUDY/name)==expected for name,expected in pins.items())
        save('state.json',{'phase':'COMPLETE','model_calls':0,'results':results,'code_pins_unchanged':True})
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate();child.wait()
        for log in logs:log.close()


if __name__=='__main__':
    began=time.monotonic()
    try:main()
    except BaseException as error:
        save('state.json',{'phase':'FAILED','error':f'{type(error).__name__}: {error}'})
        raise
    finally:save('worker-finish.json',{'wall_s':time.monotonic()-began})
