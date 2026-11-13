"""Private HF progress backups every100 terminal IDs; author does not run uploads."""
import argparse,hashlib,importlib.util,json,os,shutil,subprocess,sys,time,tempfile
from pathlib import Path
REPO='pineapplechoco/zaic26-molab-outputs'
UPLOADER='845caa157484c5c7ec27476fd4de3776625b293a17121c4e591dcf5567e2d83c'
HERE=Path(__file__).resolve().parent

def load(path,pin):
 if hashlib.sha256(path.read_bytes()).hexdigest()!=pin:raise ValueError('checkpoint_helper_changed')
 spec=importlib.util.spec_from_file_location('v56_public_checkpoint_core',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def progress(c,pins,guards):
 data,_=c.stable_prefix(Path(pins['run'])/'attempt-records.jsonl')
 questions=c.official_questions(pins['metadata']['questions.jsonl'],guards)
 latest,_=guards.strict_records(c.rows(data),questions,pins['run_id'],2)
 return sum(not guards.infrastructure_failure(r) for r in latest.values()),c.observe_process(pins)['exited']

def upload(c,receipt,blob,pins,control,prefix,*,verification,run=subprocess.run):
 c.require(len(blob)==receipt["bytes"] and c.sha(blob)==receipt["sha256"],"upload_blob_differs")
 c.require(os.environ.get('HF_TOKEN'),'HF_TOKEN_environment_required')
 c.require(c.sha(c.bounded_read(HERE/'hf_upload_essentials.py'))==UPLOADER,'private_uploader_changed')
 directory=control/receipt['snapshot_id'];c.no_links(directory);directory.mkdir(parents=True,exist_ok=False,mode=0o700)
 stage=directory/'stage';stage.mkdir(mode=0o700)
 (stage/'checkpoint.tar.xz').write_bytes(blob);(stage/'receipt.json').write_bytes(c.canonical(receipt)+b'\n')
 (stage/'identity.json').write_bytes(c.canonical(pins)+b'\n')
 (stage/'archive-verification.json').write_bytes(c.canonical(verification)+b'\n')
 files={p.name:{'bytes':p.stat().st_size,'sha256':c.sha(c.bounded_read(p))} for p in stage.iterdir()}
 manifest=dict(status='strict_inference_only_public_journal_prefix',files=files,run_id=pins['run_id'],prefix_id=receipt['prefix_id'],
  official_or_owner_reference_answers_included=False,existing_frozen_R0_included=True,new_QA_rows=0,accuracy_measured=False,resume_policy='same_live_service_only_no_run_id_or_runtime_rewrite')
 (stage/'ARTIFACT_MANIFEST.json').write_bytes(c.canonical(manifest)+b'\n')
 last=None
 for attempt in range(3):
  dest=directory/('upload-attempt-'+str(attempt+1));dest.mkdir(mode=0o700)
  cfg=dict(stage=str(stage),repo_id=REPO,prefix=prefix+'/'+receipt['prefix_id'][:20]+'/'+receipt['snapshot_id']+'/attempt-'+str(attempt+1),
   manifest_sha256=c.sha(c.bounded_read(stage/'ARTIFACT_MANIFEST.json')),commit_message='Preserve verified source-candidate public journal prefix',
   candidate_fresh_accuracy_measured=False,evaluation_checkpoint_status='inference_only_unscored_journal_checkpoint',
   verified_results={k:receipt[k] for k in ['study_id','completed_cases','observed_cases','total_cases','terminal_complete','process_exited','journal_prefix_sha256']})
  config=dest/'upload-config.json';config.write_bytes(c.canonical(cfg)+b'\n')
  env=dict(os.environ,HF_HUB_OFFLINE='0',PYTHONDONTWRITEBYTECODE='1')
  for key in ('GH_TOKEN','GITHUB_TOKEN','MARIMO_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(key,None)
  with (dest/'upload.log').open('xb') as log:
   result=run([sys.executable,'-B',str(HERE/'hf_upload_essentials.py'),str(config)],stdout=log,stderr=subprocess.STDOUT,env=env,timeout=600)
  if result.returncode==0:
   r=json.loads(c.bounded_read(dest/'HF_UPLOAD_RECEIPT.json'))
   c.require(r['status']=='uploaded_and_download_verified' and r['private'] is True
    and r['all_files_redownloaded_and_sha256_verified'] is True and r['prefix']==cfg['prefix']
    and r['files']['checkpoint.tar.xz']==files['checkpoint.tar.xz'],'private_checkpoint_receipt_differs')
   return dict(prefix_id=receipt['prefix_id'],snapshot_id=receipt['snapshot_id'],revision=r['revision'],prefix=r['prefix'],
    completed_cases=receipt['completed_cases'],observed_cases=receipt['observed_cases'],terminal_complete=receipt['terminal_complete'],
    process_exited=receipt['process_exited'],archive_sha256=receipt['sha256'],receipt=str(dest/'HF_UPLOAD_RECEIPT.json'))
  last=result.returncode
 raise RuntimeError('private_checkpoint_upload_failed_after3_attempts_returncode_'+str(last))

def verified_upload(c,receipt,blob,pins,guards,control,prefix,*,uploader=upload):
 c.no_links(control);control.mkdir(parents=True,exist_ok=True,mode=0o700)
 questions=c.official_questions(pins['metadata']['questions.jsonl'],guards)
 with tempfile.TemporaryDirectory(prefix='verify-',dir=control) as temporary:
  verification=c.verify_archive(Path(receipt['archive']),receipt,Path(temporary)/'files',pins,questions,guards)
 return uploader(c,receipt,blob,pins,control,prefix,verification=verification)

def due(completed,previous,exited,once=False):
 return once or exited or previous<0 and completed>=20 or previous>=0 and completed>=previous+50

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--identity',type=Path,required=True);p.add_argument('--identity-sha256',required=True);p.add_argument('--core-sha256',required=True)
 p.add_argument('--control',type=Path,required=True)
 p.add_argument('--prefix',required=True);p.add_argument('--interval',type=int,default=15)
 p.add_argument('--once',action='store_true');a=p.parse_args(argv)
 c=load(HERE/'core.py',a.core_sha256);c.require(c.sha(c.bounded_read(a.identity))==a.identity_sha256,'checkpoint_identity_changed')
 c.require(1<=a.interval<=60 and a.prefix.startswith('experiments/goal096/') and '..' not in a.prefix.split('/') and '\\' not in a.prefix,'checkpoint_controls')
 pins=json.loads(c.bounded_read(a.identity));c.configure(pins);c.require(a.prefix==pins['private_prefix'] and a.control.resolve()==Path(pins['control_root']),'bound private prefix/control');guards=c.load_guards(pins['guard_path']);c.no_links(a.control);a.control.mkdir(parents=True,exist_ok=True,mode=0o700)
 state_path=a.control/'WATCH_STATE.json';state=json.loads(c.bounded_read(state_path)) if state_path.exists() else dict(run_id=pins['run_id'],completed_cases=-1,failures=0)
 c.require(state['run_id']==pins['run_id'],'checkpoint_run_changed')
 while True:
  try:
   completed,exited=progress(c,pins,guards)
   if due(completed,state['completed_cases'],exited,a.once):
    receipt,blob=c.capture(pins,guards)
    if receipt['prefix_id']!=state.get('prefix_id'):
     state.update(verified_upload(c,receipt,blob,pins,guards,a.control,a.prefix+'/'+pins['run_id']));state['failures']=0
    state['status']='terminal_durable' if receipt['terminal_complete'] else 'stopped_incomplete_durable' if receipt['process_exited'] else 'progress_durable'
   else:state['status']='waiting_for_next100_terminal_ids'
   state.pop('error_type',None)
  except Exception as error:
   state['failures']+=1;state['error_type']=type(error).__name__;state['status']='needs_attention' if state['failures']>=3 or a.once else 'retrying'
  temporary=state_path.with_suffix('.tmp');temporary.write_bytes(c.canonical(state)+b'\n');temporary.replace(state_path)
  print(json.dumps({k:state[k] for k in ('status','completed_cases','failures')},sort_keys=True),flush=True)
  if state['status'] in ('terminal_durable','stopped_incomplete_durable','needs_attention') or a.once:return 0 if state['status'] in ('terminal_durable','progress_durable') else 1
  time.sleep(a.interval)

if __name__=='__main__':raise SystemExit(main())
