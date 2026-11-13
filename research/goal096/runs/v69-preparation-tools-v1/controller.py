"""Record actual exits for two independent, cold, source-only preparation children."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import argparse,hashlib,json,os,subprocess
BASE=Path(__file__).resolve().parent
PYTHON='/marimo/zaic26-evaluation-venv/bin/python'
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,v):
 with p.open('x') as f:json.dump(v,f,indent=2);f.write('\n')
def now():return datetime.now(timezone.utc).isoformat()
def run(dataset):
 assert all(not (BASE/(dataset+suffix)).exists() for suffix in [".stdout", ".stderr", "-launch.json", "-result.json"])
 env=os.environ.copy()
 for key in ('HF_TOKEN','GH_TOKEN','GITHUB_TOKEN','MARIMO_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(key,None)
 env.update(PYTHONHASHSEED='0',PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
 binding_sha=BINDING_SHA
 assert sha(BASE/'BINDING.json')==binding_sha, 'bound preparation controller SHA differs'
 argv=[PYTHON,'-B',str(BASE/'worker.py'),dataset,'--binding-sha256',binding_sha]
 with (BASE/(dataset+'.stdout')).open('xb') as out,(BASE/(dataset+'.stderr')).open('xb') as err:
  p=subprocess.Popen(argv,cwd=BASE,env=env,stdout=out,stderr=err)
  fields=Path('/proc',str(p.pid),'stat').read_text().rsplit(')',1)[1].split()
  launch=dict(dataset=dataset,pid=p.pid,pgid=int(fields[2]),start_ticks=int(fields[19]),argv=argv,worker_sha256=sha(BASE/'worker.py'),started_utc=now())
  write(BASE/(dataset+'-launch.json'),launch)
  rc=p.wait()
 result={**launch,'returncode':rc,'finished_utc':now(),'stdout_sha256':sha(BASE/(dataset+'.stdout')),'stderr_sha256':sha(BASE/(dataset+'.stderr'))}
 receipt=Path('/marimo/goal096-v69-'+('train30' if dataset=='train' else 'public14')+'-cold-v1/PREPARATION.json')
 if receipt.exists():result['preparation_receipt_sha256']=sha(receipt)
 write(BASE/(dataset+'-result.json'),result)
 print(json.dumps(result),flush=True)
 return rc
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--binding-sha256',required=True);args=parser.parse_args();BINDING_SHA=args.binding_sha256
 assert len(BINDING_SHA)==64 and all(c in '0123456789abcdef' for c in BINDING_SHA)
 with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(run,['public','train']))
 raise SystemExit(0 if results==[0,0] else 1)
