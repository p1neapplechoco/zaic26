"""Run each preregistered arm once; persist actual child launch and wait status."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,subprocess,sys
BASE=Path('/marimo/goal096-dev160-source-repair-v1')
BIND_SHA='2e9bd94c93846df8d1490a3aef3faba56e6e2ccfb67347bc29ee2236d4478104'
DRIVER_SHA='d7950b478f77fff2f69695b588c96f293b94180d9d3e6788aa8526b6f3f9465c'
ARMS=['repair_context_only','repair_context_and_source_inspection','repair_context_no_thinking']
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,v):
 with p.open('x') as f:json.dump(v,f,indent=2);f.write('\n')
def now():return datetime.now(timezone.utc).isoformat()
mode=sys.argv[1];assert mode in ('preflight','inference')
assert sha(BASE/'BINDING.json')==BIND_SHA and sha(BASE/'tools/driver.py')==DRIVER_SHA
if mode=='inference':
 for arm in ARMS:
  p=BASE/'control/preflight'/arm
  receipt=json.loads((p/'RESULT.json').read_bytes());result=json.loads((BASE/'out/preflight'/arm/'RESULT.json').read_bytes())
  assert type(receipt['returncode']) is int and receipt['returncode']==0 and receipt['result_sha256']==sha(BASE/'out/preflight'/arm/'RESULT.json')
  assert result['status']=='PASS_SOURCE_ONLY_PREFLIGHT' and result['protected_unchanged'] is True and result['generation_calls']==0
control=BASE/'control'/mode;control.mkdir(parents=True)
env=os.environ.copy()
for k in ['HF_TOKEN','GH_TOKEN','GITHUB_TOKEN','MARIMO_TOKEN','HUGGING_FACE_HUB_TOKEN']:env.pop(k,None)
env.update(PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
for arm in ARMS:
 c=control/arm;c.mkdir()
 argv=['/marimo/zaic26-evaluation-venv/bin/python','-B','-I',str(BASE/'tools/driver.py'),'--binding',str(BASE/'BINDING.json'),'--binding-sha256',BIND_SHA,'--arm',arm,'--mode',mode]
 with (c/'stdout').open('xb') as so,(c/'stderr').open('xb') as se:
  p=subprocess.Popen(argv,cwd=BASE,env=env,stdin=subprocess.DEVNULL,stdout=so,stderr=se)
  fields=Path('/proc',str(p.pid),'stat').read_text().rsplit(')',1)[1].split()
  launch=dict(arm=arm,mode=mode,pid=p.pid,pgid=os.getpgid(p.pid),start_ticks=int(fields[19]),argv=argv,binding_sha256=BIND_SHA,driver_sha256=DRIVER_SHA,started_utc=now())
  write(c/'LAUNCH.json',launch);print(json.dumps(launch),flush=True)
  rc=p.wait()
 r={**launch,'returncode':rc,'finished_utc':now(),'stdout_sha256':sha(c/'stdout'),'stderr_sha256':sha(c/'stderr')}
 result=BASE/'out'/mode/arm/'RESULT.json'
 if result.exists():r['result_sha256']=sha(result);r['status']=json.loads(result.read_bytes())['status']
 write(c/'RESULT.json',r);print(json.dumps(r),flush=True)
 if rc!=0:raise SystemExit(rc)
write(control/'COMPLETE.json',dict(status='ACTUAL_ALL_THREE_CHILDREN_EXIT_ZERO',mode=mode,arms=ARMS,finished_utc=now()))
