"""Own the offline worker process and persist its actual exit."""
import json
import os
from pathlib import Path
import subprocess
import time


def command(root):
    root=Path(root)
    argv=['unshare','--user','--map-root-user','--mount','--net','--pid','--fork','--mount-proc',
          str(root/'env/bin/python'),'-I','-B','-u',str(root/'worker.py')]
    env={'PATH':str(root/'env/bin')+':/usr/local/bin:/usr/bin:/bin','HOME':str(root/'offline-home'),
        'PYTHONUNBUFFERED':'1','PYTHONHASHSEED':'0','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1',
        'HF_HUB_DISABLE_TELEMETRY':'1','DO_NOT_TRACK':'1','VLLM_NO_USAGE_STATS':'1','FLASHINFER_NO_DOWNLOAD':'1',
        'MODEL_PATH':str(root/'models/gemma'),'TENSOR_PARALLEL_SIZE':'1',
        'MODEL_REVISION':'43c9d014b231474fa7212dbb48a762566c2b255d','TOKENIZER_REVISION':'43c9d014b231474fa7212dbb48a762566c2b255d'}
    for name in ('LD_LIBRARY_PATH','CUDA_HOME','CUDA_PATH'):
        if os.environ.get(name): env[name]=os.environ[name]
    return argv,env


def main(root):
    root=Path(root).resolve()
    for name in ('worker-launch.json','worker-exit.json'):
        if (root/name).exists(): raise ValueError('worker launch must be fresh')
    (root/'offline-home').mkdir(exist_ok=True)
    argv,env=command(root);began=time.monotonic()
    with (root/'worker.log').open('x') as log:
        child=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT,env=env,cwd=root)
        try:
            try: ticks=Path(f'/proc/{child.pid}/stat').read_text().split()[21]
            except FileNotFoundError: ticks=None
            save(root/'worker-launch.json',{'pid':child.pid,'start_ticks':ticks,'argv':argv,
                'network':'private loopback-only namespace','credential_environment_present':False})
        finally:
            code=child.wait()
            save(root/'worker-exit.json',{'returncode':code,'pid':child.pid,'wall_s':time.monotonic()-began})
    return code


def save(path,value):
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(value,indent=2)+'\n')
    temporary.replace(path)


if __name__=='__main__': raise SystemExit(main(Path(__file__).resolve().parent))

