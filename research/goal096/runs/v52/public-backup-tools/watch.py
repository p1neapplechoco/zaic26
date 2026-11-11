#!/usr/bin/env python3
"""Mirror PUBLIC1000 snapshots with vetted same-origin transport; keep newest two extracts."""
import argparse,hashlib,importlib.util,json,os,re,sys,time,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[4]
TRANSPORT=ROOT/'scripts/diagnostics/watch_generalization_v38.py'
TRANSPORT_SHA='8c9158d639a5c6d38a0d49c2cdb71de30e3fb6a7b22de43b3a76147403baf596'
DOWNLOADER_SHA='5dfbb2a3aadec896a9a2b203cf7d0be9828c6647b7331b1da2833b2fdb09498f'

def load(name,path,pin):
 if hashlib.sha256(path.read_bytes()).hexdigest()!=pin:raise ValueError('observer_dependency_changed')
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def parse_frame(output,pins,c):
 frames=[line.removeprefix('PUBLIC1000_CHECKPOINT=') for line in output.splitlines() if line.startswith('PUBLIC1000_CHECKPOINT=')]
 c.require(len(frames)==1,'one_frame');r=json.loads(frames[0])
 c.require(re.fullmatch('[0-9a-f]{32}',r['snapshot_id']) and re.fullmatch('[0-9a-f]{64}',r['sha256'])
  and r['study_id']==pins['run_id'] and r['total_cases']==1000 and r['pins_sha256']==c.sha(c.canonical(pins))
  and type(r['completed_cases']) is int and 0<=r['completed_cases']<=1000
  and type(r['bytes']) is int and 0<r['bytes']<=c.MAX_ARCHIVE,'frame_identity_bound')
 return r

def once(args,pins,c,retention,transport,guards,questions):
 c.require(c.sha(args.snapshot.read_bytes())==args.snapshot_sha256,'scratch_script_changed')
 command=['bash',transport.EXECUTOR,'--url',os.environ['MARIMO_URL']]
 if args.session:command+=['--session',args.session]
 r=parse_frame(transport.bounded(command+[str(args.snapshot)],120),pins,c)
 c.require(transport.sha(transport.DOWNLOADER)==DOWNLOADER_SHA,'downloader_changed')
 policy=transport.load(transport.POLICY,transport.POLICY_SHA)
 download={'bytes':r['bytes'],'sha256':r['sha256'],'relative_url':policy.download_url(r['component'],r['bytes'])}
 directory=args.evidence_root/'checkpoints'/r['snapshot_id'];c.no_links(directory);directory.mkdir(parents=True,exist_ok=False,mode=0o700)
 transport.write(directory/'receipt.json',{k:v for k,v in r.items() if k!='component'});transport.write(directory/'pins.json',download)
 archive=directory/'checkpoint.tar.xz'
 transport.bounded([sys.executable,str(transport.DOWNLOADER),'--pins',str(directory/'pins.json'),'--destination',str(archive)],300)
 result=c.verify_archive(archive,r,directory/'files',pins,questions,guards)
 result['verified_unix']=time.time();transport.write(directory/'verification.json',result)
 pruned=retention.prune_verified_extracts(args.evidence_root,keep=2)
 return {**result,'latest_checkpoint':str(directory),'pruned_extract_ids':pruned}

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 for name in ['pins','snapshot','evidence-root']:p.add_argument('--'+name,type=Path,required=True)
 for name in ['pins-sha256','snapshot-sha256','core-sha256','retention-sha256']:p.add_argument('--'+name,required=True)
 p.add_argument('--session');p.add_argument('--interval',type=float,default=90);p.add_argument('--once',action='store_true');a=p.parse_args(argv)
 c=load('public_backup_core',HERE/'core.py',a.core_sha256)
 c.require(c.sha(a.pins.read_bytes())==a.pins_sha256 and c.sha(a.snapshot.read_bytes())==a.snapshot_sha256,'local_observer_pins')
 c.require(1<=a.interval<=3600,'interval_bound')
 retention=load('public_backup_retention',HERE/'retention.py',a.retention_sha256)
 transport=load('public_backup_transport',TRANSPORT,TRANSPORT_SHA)
 pins=json.loads(a.pins.read_bytes());guards=c.load_guards(HERE.parent/'public-tools/train_guard.py')
 questions=c.official_questions(ROOT/'data/public_test/questions.jsonl',guards)
 c.no_links(a.evidence_root);a.evidence_root.mkdir(parents=True,exist_ok=True,mode=0o700)
 state={'status':'starting','study_id':pins['run_id'],'completed_cases':0,'total_cases':1000,'consecutive_failures':0}
 while True:
  try:
   state.update(once(a,pins,c,retention,transport,guards,questions));state['consecutive_failures']=0;state.pop('error_type',None)
   if state['process_exited'] and not state['terminal_complete']:state['status']='stopped_incomplete'
  except Exception as error:
   state['consecutive_failures']+=1;state['error_type']=type(error).__name__;state['status']='needs_attention' if a.once or state['consecutive_failures']>=3 else 'retrying'
  state['updated_unix']=time.time();temporary=a.evidence_root/('.state-'+uuid.uuid4().hex)
  transport.write(temporary,state);temporary.replace(a.evidence_root/'WATCH_STATE.json')
  print(json.dumps({k:state[k] for k in ['status','completed_cases','total_cases','consecutive_failures']}),flush=True)
  if state['status'] in {'needs_attention','stopped_incomplete'}:return 1
  if a.once or state['status']=='terminal_backup_verified':return 0
  time.sleep(a.interval)

if __name__=='__main__':raise SystemExit(main())
