"""Launch one fresh validation child and record actual process, exit and receipts."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

BASE=Path('/marimo/goal096-clean-dev-val394-base-v1')
RECEIPT=Path('/marimo/goal096-v53-recovery/base-service-v53.json')
SERVICE_SHA='2833b7b5b07defbe0600d5f911eab7178264249ec01d20cfe613f511a4afdbd0'

def require(value,message):
 if not value:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def read(path):return json.loads(Path(path).read_bytes())
def write(path,value):
 with Path(path).open('x') as stream:json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n')
def now():return datetime.now(timezone.utc).isoformat()
def process(pid):
 fields=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
 return dict(pid=pid,pgid=int(fields[2]),start_ticks=int(fields[19]))
def service():
 require(sha(RECEIPT)==SERVICE_SHA,'fixed existing service receipt')
 r=read(RECEIPT);actual=process(r['pid'])
 argv=[v.decode() for v in Path('/proc',str(r['pid']),'cmdline').read_bytes().split(b'\0') if v]
 require(actual=={k:r[k] for k in ('pid','pgid','start_ticks')} and actual['pid']==3089 and actual['start_ticks']==212167 and argv==r['argv'],'same service process/birth/argv')
 return actual|dict(receipt_sha256=SERVICE_SHA,argv_sha256=sha(Path('/proc',str(r['pid']),'cmdline')))
def check_preflight(path,pin):
 require(sha(path)==pin,'actual preflight receipt pin');r=read(path)
 require(r.get('status')=='PREFLIGHT_SOURCE_ONLY_PASS' and r.get('generation_calls')==0 and r.get('protected_closure',{}).get('unchanged') is True,'source-only preflight PASS required')
 return r

def check_preflight_terminal(value,result_pin,pins_pin):
 require(value.get('status')=='PASS' and value.get('mode')=='preflight' and value.get('returncode')==0 and value.get('unchanged') is True
  and value.get('result_sha256')==result_pin and value.get('pins_sha256')==pins_pin,'actual rc0 same-package preflight child required')

def accept_child(mode,rc,result):
 if rc!=0 or result is None or result.get('protected_closure',{}).get('unchanged') is not True:return False
 if mode=='preflight':return result.get('status')=='PREFLIGHT_SOURCE_ONLY_PASS' and result.get('generation_calls')==0
 return result.get('status')=='TERMINAL_VAL394_BASE_INFERENCE' and result.get('completed')==394

def main(mode,pins_sha,preflight_sha):
 require(Path(__file__).resolve().parent==BASE,'fixed deployment root')
 pins_path=BASE/'PINS.json';require(sha(pins_path)==pins_sha,'reviewed package pins');pins=read(pins_path)
 require(all(sha(BASE/name)==pin for name,pin in pins['files'].items()),'all held tool bytes')
 if mode=='inference':
  check_preflight(BASE/'out/preflight/RESULT.json',preflight_sha)
  check_preflight_terminal(read(BASE/'control/preflight/terminal.json'),preflight_sha,pins_sha)
  identity=read(BASE/'out/preflight/RUN.json')['identity']
  require(identity['runtime_sha256']==pins['files']['runtime.py'] and identity['driver_sha256']==pins['files']['infer.py'],'same reviewed preflight runtime/driver')
 control=BASE/'control'/mode;require(not control.exists() and not (BASE/'out'/mode).exists(),'one fresh child; no retry/resume');control.mkdir(parents=True)
 before=service();argv=[sys.executable,'-B','-I',str(BASE/'infer.py'),'--mode',mode,'--runtime-sha256',pins['files']['runtime.py']]
 write(control/'DISPATCH.json',dict(mode=mode,argv=argv,started_utc=now(),retry_permitted=False,preflight_sha256=preflight_sha,pins_sha256=pins_sha))
 env=dict(os.environ);env.pop('PYTHONPATH',None);env['PYTHONDONTWRITEBYTECODE']='1'
 child=None;launch=None;rc=None;timed_out=False
 try:
  with (control/'stdout').open('xb') as out,(control/'stderr').open('xb') as err:
   child=subprocess.Popen(argv,cwd=BASE,env=env,stdout=out,stderr=err,start_new_session=True)
   launch=process(child.pid)|dict(argv=argv,started_utc=now(),parent=process(os.getpid()),service_before=before)
   write(control/'launch.json',launch)
   try:rc=child.wait(timeout=3600)
   except subprocess.TimeoutExpired:
    timed_out=True
    require(process(child.pid)=={k:launch[k] for k in ('pid','pgid','start_ticks')},'only own exact child may be terminated')
    os.killpg(launch['pgid'],signal.SIGTERM)
    try:rc=child.wait(timeout=20)
    except subprocess.TimeoutExpired:
     require(process(child.pid)=={k:launch[k] for k in ('pid','pgid','start_ticks')},'own exact child before kill')
     os.killpg(launch['pgid'],signal.SIGKILL);rc=child.wait()
 finally:
  if child is not None and child.poll() is None:
   require(launch is not None and process(child.pid)=={k:launch[k] for k in ('pid','pgid','start_ticks')},'own child cleanup identity')
   os.killpg(launch['pgid'],signal.SIGTERM)
   try:rc=child.wait(timeout=20)
   except subprocess.TimeoutExpired:os.killpg(launch['pgid'],signal.SIGKILL);rc=child.wait()
  result_path=BASE/'out'/mode/'RESULT.json';result=read(result_path) if result_path.is_file() else None
  after=service();unchanged=before==after and all(sha(BASE/name)==pin for name,pin in pins['files'].items()) and sha(pins_path)==pins_sha
  value=dict(status='PASS' if unchanged and accept_child(mode,rc,result) else 'FAILED_CLOSED',mode=mode,returncode=rc,actual_process=launch,
   timed_out=timed_out,pins_sha256=pins_sha,finished_utc=now(),service_before=before,service_after=after,unchanged=unchanged,
   result_sha256=sha(result_path) if result_path.is_file() else None,stdout_sha256=sha(control/'stdout'),stderr_sha256=sha(control/'stderr'),
   targets=0,training=False,reference_or_score_reads=False)
  write(control/'terminal.json',value)
 require(value['status']=='PASS','actual child/preflight/closure failure')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=('preflight','inference'),required=True);p.add_argument('--pins-sha256',required=True);p.add_argument('--preflight-sha256')
 a=p.parse_args();main(a.mode,a.pins_sha256,a.preflight_sha256)
