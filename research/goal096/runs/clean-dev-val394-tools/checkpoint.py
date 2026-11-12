"""Private complete-line VAL394 checkpoints; never controls inference processes."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import uuid

BASE=Path('/marimo/goal096-clean-dev-val394-base-v1')
CONTROL=Path('/marimo/goal096-clean-dev-val394-checkpoints-v1')
UPLOADER=Path('/marimo/goal096-v56-native-cache-backup-v1/hf_upload_essentials.py')
UPLOADER_SHA='845caa157484c5c7ec27476fd4de3776625b293a17121c4e591dcf5567e2d83c'
PINS_SHA='91118eaa5f38237d1a63d8386832eafcfc5877e9f67372576c45ec29c31aafa8'
PREFLIGHT_SHA='7faf03109d02ed1e2e237c548cbe27195a89739c1c8cd0c6dc83fb8a6d7436e8'
SOURCE=Path('/marimo/zaic26-v56-grounding/research/v56-goal/source-freeze.json')
SOURCE_SHA='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
CAP=Path('/marimo/goal096-clean-dev-teacher-recovery-v1')
MANIFEST_SHA='ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c'
REPO='pineapplechoco/zaic26-molab-outputs'


def require(test,message):
 if not test:raise ValueError(message)
def sha(path):
 with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def pin(path):return dict(bytes=path.stat().st_size,sha256=sha(path))
def read(path):return json.loads(Path(path).read_bytes())
def write(path,value):path.write_text(json.dumps(value,indent=2,allow_nan=False)+'\n')
def state(value):
 temp=CONTROL/'STATUS.tmp';write(temp,value|dict(updated_utc=datetime.now(timezone.utc).isoformat()));temp.replace(CONTROL/'STATUS.json')
def dead(identity):
 try:
  fields=Path('/proc',str(identity['pid']),'stat').read_text().rsplit(')',1)[1].split()
  return int(fields[19])!=identity['start_ticks'] or fields[0]=='Z'
 except FileNotFoundError:return True


def prefix_snapshot(path,identities,run_id):
 if not path.exists():return b'',[],0
 require(path.is_file() and not path.is_symlink(),'regular journal')
 with path.open('rb') as stream:data=stream.read(path.stat().st_size)
 boundary=data.rfind(b'\n')+1;prefix=data[:boundary];ids=[]
 for line in prefix.splitlines():
  require(line,'empty journal record');row=json.loads(line)
  qid=row['id'];require(qid in identities and qid not in ids,'unique selected validation journal identity')
  meta=identities[qid]
  require(row['business_id']==meta['business_id'] and row['question_sha256']==meta['question_sha256']
   and row['run_id']==run_id and row['arm']=='base' and row['data_version']=='8:36','frozen validation journal metadata')
  ids.append(qid)
 require(len(ids)<=394,'bounded complete-line denominator')
 return prefix,ids,len(data)-boundary


def prefix_unchanged(path,data):
 if not data:return True
 with path.open('rb') as stream:return stream.read(len(data))==data


def capture(prefix,ids,tail,static,final,launch,identities,run_id):
 checkpoint=CONTROL/('checkpoint-'+str(len(ids)).zfill(3)+'-'+uuid.uuid4().hex[:10]);checkpoint.mkdir()
 stage=checkpoint/'stage';stage.mkdir();members=dict(static)
 journal=checkpoint/'records.complete.jsonl';journal.write_bytes(prefix)
 members['out/inference/records.jsonl']=journal
 if final:
  for name in ('out/inference/RESULT.json','control/inference/terminal.json'):
   path=BASE/name
   if path.is_file():
    try:read(path)
    except (OSError,ValueError):continue
    members[name]=path
  for name in ('control/inference/stdout','control/inference/stderr','inference-controller.log'):
   if (BASE/name).is_file():members[name]=BASE/name
 expected={name:pin(path) for name,path in members.items()}
 require(prefix_unchanged(BASE/'out/inference/records.jsonl',prefix),'journal completed prefix changed')
 archive=stage/'val394-complete-prefix.tar.gz'
 with tarfile.open(archive,'w:gz') as tar:
  for name,path in sorted(members.items()):
   require(path.is_file() and not path.is_symlink() and not Path(name).is_absolute() and '..' not in Path(name).parts,'regular safe archive member')
   info=tarfile.TarInfo(name);info.size=expected[name]['bytes'];info.mode=0o600
   with path.open('rb') as stream:tar.addfile(info,stream)
 with tarfile.open(archive) as tar:
  items=tar.getmembers();require(len(items)==len(expected) and len({m.name for m in items})==len(expected),'reopened archive inventory')
  for item in items:
   require(item.isfile() and item.name in expected,'regular pinned member')
   with tar.extractfile(item) as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
   require(actual==expected[item.name]['sha256'] and item.size==expected[item.name]['bytes'],'reopened member pins')
 require(all(pin(path)==expected[name] for name,path in members.items()) and prefix_unchanged(BASE/'out/inference/records.jsonl',prefix),'snapshot immutable members/completed prefix')
 terminal=read(BASE/'control/inference/terminal.json') if final and 'control/inference/terminal.json' in members else None
 manifest=dict(status='VAL394_COMPLETE_NEWLINE_PREFIX_SNAPSHOT_NOT_EVALUATION',completed= len(ids),selected_denominator=394,pending=394-len(ids),
  ids=ids,run_id=run_id,final_processes_ended=final,actual_child=launch,member_pins=expected,
  complete_prefix_bytes=len(prefix),complete_prefix_sha256=hashlib.sha256(prefix).hexdigest(),unfinished_tail_bytes_excluded=tail,
  final_journal_complete=final and len(ids)==394 and tail==0,inference_controller_PASS=terminal is not None and terminal.get('status')=='PASS' and terminal.get('returncode')==0,
  pins_sha256=PINS_SHA,source_freeze_sha256=SOURCE_SHA,preflight_sha256=PREFLIGHT_SHA,targets=0,training=False,semantic_certification=None)
 write(stage/'CHECKPOINT.json',manifest)
 write(stage/'ARTIFACT_MANIFEST.json',dict(files={p.name:pin(p) for p in stage.iterdir() if p.is_file()},completed=len(ids),final=final))
 return checkpoint,stage


def upload(checkpoint,stage,prefix,count,final):
 require(sha(UPLOADER)==UPLOADER_SHA,'standard uploader pin')
 config=dict(stage=str(stage),repo_id=REPO,prefix=prefix,manifest_sha256=sha(stage/'ARTIFACT_MANIFEST.json'),
  commit_message='Preserve immutable complete-line VAL394 base inference prefix',candidate_fresh_accuracy_measured=False,
  evaluation_checkpoint_status='terminal_reference_blind_inference' if final else 'in_progress_reference_blind_inference',
  verified_results=dict(complete_journal_records=count,selected_denominator=394,targets=0,training=False))
 config_path=checkpoint/'upload-config.json';write(config_path,config)
 env=os.environ.copy();env.update(HF_HUB_OFFLINE='0',HF_HUB_DISABLE_PROGRESS_BARS='1')
 if not env.get('ZAIC26_SCAN_GH_TOKEN'):env['ZAIC26_SCAN_GH_TOKEN']=env.get('GH_TOKEN',env.get('GITHUB_TOKEN',''))
 with (checkpoint/'upload.log').open('xb') as log:
  result=subprocess.run([sys.executable,'-B',str(UPLOADER),str(config_path)],stdout=log,stderr=subprocess.STDOUT,env=env,timeout=1800)
 require(result.returncode==0,'upload failed; no retry; inference unaffected')
 receipt=read(checkpoint/'HF_UPLOAD_RECEIPT.json')
 require(receipt['status']=='uploaded_and_download_verified' and receipt['private'] is True
  and receipt['all_files_redownloaded_and_sha256_verified'] is True and receipt['prefix']==prefix,'private force-download verification required')
 return dict(prefix=prefix,revision=receipt['revision'],receipt_sha256=sha(checkpoint/'HF_UPLOAD_RECEIPT.json'),complete_records=count,final=final)


def main(prefix):
 require(prefix.startswith('experiments/goal096/') and '..' not in Path(prefix).parts,'explicit fresh private experiment prefix')
 require(not CONTROL.exists() and CONTROL.resolve()==CONTROL,'fresh separate backup control root')
 require(os.environ.get('HF_TOKEN') and sha(UPLOADER)==UPLOADER_SHA,'root-provided auth/uploader required')
 require(sha(BASE/'PINS.json')==PINS_SHA and sha(BASE/'out/preflight/RESULT.json')==PREFLIGHT_SHA and sha(SOURCE)==SOURCE_SHA,'held inference/source/preflight pins')
 pins=read(BASE/'PINS.json');require(all(sha(BASE/name)==value for name,value in pins['files'].items()),'reviewed inference tools')
 manifest_path=CAP/'frozen-inputs-v1/MANIFEST.json';require(sha(manifest_path)==MANIFEST_SHA,'frozen validation metadata')
 identities={r['id']:r for r in read(manifest_path)['rows'] if r['fold']=='validation'}
 require(len(identities)==394 and sum(bool(r['protected_ID']) for r in identities.values())==22,'all394 including22protected')
 run=read(BASE/'out/inference/RUN.json');run_id=run['run_id'];launch=read(BASE/'control/inference/launch.json')
 require(launch['argv'][-3:] == ['inference','--runtime-sha256',pins['files']['runtime.py']] and run['universe']['selected']==394 and run['workers']==16,'actual reviewed inference child/denominator')
 names=['PINS.json','infer.py','runtime.py','controller.py','serialization.py','out/inference/RUN.json','control/inference/DISPATCH.json','control/inference/launch.json',
  'out/preflight/RUN.json','out/preflight/RESULT.json','control/preflight/DISPATCH.json','control/preflight/launch.json','control/preflight/terminal.json','control/preflight/stdout','control/preflight/stderr']
 static={name:BASE/name for name in names}
 static.update({'source/source-freeze.json':SOURCE,'source/MANIFEST.json':manifest_path,'source/STUDY_CONFIG.json':CAP/'STUDY_CONFIG.proposed.json','source/checkpoint.py':Path(__file__)})
 require(all(path.is_file() and not path.is_symlink() for path in static.values()),'regular immutable metadata inputs')
 baseline={name:pin(path) for name,path in static.items()};CONTROL.mkdir();next_due=20;last=-1;receipts=[]
 try:
  while True:
   require(all(pin(path)==baseline[name] for name,path in static.items()),'inference source/receipt metadata changed')
   data,ids,tail=prefix_snapshot(BASE/'out/inference/records.jsonl',identities,run_id)
   final=dead(launch) and dead(launch['parent'])
   require(len(ids)>=max(last,0),'journal prefix shrank')
   if len(ids)>=next_due or final:
    checkpoint,stage=capture(data,ids,tail,static,final,launch,identities,run_id)
    state(dict(status='uploading_complete_prefix',complete_records=len(ids),selected=394,final=final,checkpoint=str(checkpoint),durable_receipts=receipts))
    receipts.append(upload(checkpoint,stage,prefix+'/'+checkpoint.name,len(ids),final));last=len(ids)
    while next_due<=last:next_due+=50
    state(dict(status='final_prefix_durable' if final else 'progress_prefix_durable',complete_records=last,selected=394,final=final,durable_receipts=receipts))
   if final:return
   time.sleep(5)
 except Exception as error:
  state(dict(status='STOPPED_BACKUP_FAILURE_NO_RETRY_INFERENCE_UNTOUCHED',error_type=type(error).__name__,complete_records=last,durable_receipts=receipts));raise


if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prefix',required=True);main(p.parse_args().prefix)
