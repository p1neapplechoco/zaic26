"""Pinned TRAIN3000 snapshot/verification; no label reads, graders or model imports."""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
from io import BytesIO
import hashlib,importlib.util,json,os,re,stat,tarfile,uuid
from pathlib import Path
MAX_FILE,MAX_TOTAL,MAX_ARCHIVE=512*1024**2,1024*1024**2,64*1024**2
RUNNER='37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
SCORER='e0859b820c10dee2af4e55ea6142f3b0b6df37c8c1015db9105ea7b88730b7e2'
FREEZE='1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
RAW='a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7'
QUESTIONS='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
ANSWERS='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
MODEL='gemma-43c9d014b231-43c9d014b231';REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
META={'launch.json','preflight.json','source-freeze.json','candidate-config.json','preparation.json','service-launch.json','splits.json'}
SAFE={'records.run.json','attempt-records.jsonl','records.jsonl','runtime-before.json','frozen-artifacts.before.json'}
TERMINAL={'metrics.json','scored.jsonl','submission.jsonl','terminal-pins.json','evaluation-oracle-freeze.json','frozen-artifacts.after.json','runtime-after.json'}
ALLOWED=META|SAFE|TERMINAL|{'manifest.json','independent-score.json'}

def require(value,reason):
 if not value:raise ValueError(reason)
def sha(data):return hashlib.sha256(data).hexdigest()
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str,allow_nan=False).encode()
def no_links(path):require(not any(p.is_symlink() for p in (Path(path),*Path(path).parents)),'symlink_path')
def bounded_read(path,maximum=MAX_FILE,*,append_only=False):
 path=Path(path);no_links(path)
 with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as stream:
  before=os.fstat(stream.fileno());require(stat.S_ISREG(before.st_mode) and 0<=before.st_size<=maximum,'bounded_regular_file')
  data=stream.read(before.st_size);after=os.fstat(stream.fileno())
 current=path.stat(follow_symlinks=False)
 require(len(data)==before.st_size and (before.st_dev,before.st_ino)==(after.st_dev,after.st_ino)==(current.st_dev,current.st_ino),'file_identity_changed')
 if append_only:require(after.st_size>=before.st_size and current.st_size>=before.st_size,'journal_truncated')
 else:require((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns)==(current.st_size,current.st_mtime_ns),'file_changed')
 return data

def complete_prefix(data):
 extent=data.rfind(b'\n')+1
 return data[:extent],len(data)-extent

def rows(data):
 require(not data or data.endswith(b'\n'),'uncommitted_jsonl')
 output=[]
 for line in data.splitlines():
  require(bool(line.strip()),'blank_jsonl_row');r=json.loads(line);require(isinstance(r,dict),'jsonl_object');output.append(r)
 return output

def load_guards(path):
 require(sha(bounded_read(path,1024**2))==RUNNER,'sealed_runner_changed')
 spec=importlib.util.spec_from_file_location('sealed_train_backup_guards',path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 return module

def official_questions(path,guards):
 data=bounded_read(path,4*1024**2);require(sha(data)==QUESTIONS,'official_question_bytes')
 return guards.project_questions(rows(data))

def observe_process(pins):
 root=Path('/proc')/str(pins['pid'])
 def read(name):
  with(root/name).open('rb') as f:data=f.read(65537)
  require(len(data)<=65536,'proc_bound');return data
 try:fields=read('stat').decode().rsplit(') ',1)[1].split()
 except FileNotFoundError:return {'pid':pins['pid'],'pgid':pins['pgid'],'start_ticks':pins['start_ticks'],'state':'absent','exited':True}
 state,pgid,ticks=fields[0],int(fields[2]),int(fields[19])
 require((pgid,ticks)==(pins['pgid'],pins['start_ticks']),'process_identity_reused')
 exited=state in {'Z','X'}
 if not exited:
  try:argv=[x.decode() for x in read('cmdline').split(b'\0') if x];again=read('stat').decode().rsplit(') ',1)[1].split()
  except FileNotFoundError:return observe_process(pins)
  require((int(again[2]),int(again[19]))==(pgid,ticks),'process_identity_changed')
  exited=again[0] in {'Z','X'}
  if not exited:require(argv==pins['argv'],'process_argv_changed')
 return {'pid':pins['pid'],'pgid':pgid,'start_ticks':ticks,'state':state,'exited':exited}

def validate(payload,pins,questions,guards,terminal):
 require(META|SAFE<=payload.keys(),'snapshot_inventory')
 require(not (TERMINAL|{'independent-score.json'})&payload.keys() or terminal,'early_scored_artifact')
 require(pins['source_freeze_sha256']==FREEZE and pins['config_sha256']==CONFIG and pins['raw_manifest_sha256']==RAW,'identity_source')
 for name,key in [('launch.json','launch_sha256'),('preflight.json','preflight_sha256')]:require(sha(payload[name])==pins[key],'immutable_'+name)
 require(sha(payload['source-freeze.json'])==FREEZE and sha(payload['candidate-config.json'])==CONFIG,'actual_source_config')
 require(sha(payload['records.run.json'])==pins['manifest_sha256'],'run_manifest_bytes')
 launch,pf,run=(json.loads(payload[n]) for n in ['launch.json','preflight.json','records.run.json'])
 require(all(launch.get(k)==pins[k] for k in ['pid','pgid','start_ticks','argv']),'actual_launch_identity')
 expected_flags={'--root':pins['source_root'],'--split':pins['split'],'--work':pins['work'],'--out':pins['run'],
  '--reference':pins['reference'],'--raw-manifest':pins['raw_manifest'],'--workers':'32','--server-max-num-seqs':'48','--infra-retries':'2'}
 argv=pins['argv'];require(all(argv.count(k)==1 and argv.index(k)+1<len(argv) and argv[argv.index(k)+1]==v for k,v in expected_flags.items()),'launch_cli_controls')
 require(run['run_id']==pins['run_id']==guards.digest({k:v for k,v in run.items() if k!='run_id'}),'run_identity')
 contract=run['full_train'];model=run['model'];card=model['served']
 require(model['requested']==card['id']==MODEL and card['root']=='google/gemma-4-12B-it' and card.get('parent') is None
  and model['revision']==model['tokenizer_revision']==REVISION,'base_model_identity')
 require(contract['runner_sha256']==RUNNER and contract['scorer_sha256']==SCORER and contract['source_freeze_sha256']==FREEZE
  and contract['raw_manifest_sha256']==RAW and contract['questions_sha256']==QUESTIONS and contract['reference_sha256']==ANSWERS
  and contract['official_references_used_only_after_all_3000_records'] is True and contract['strict_journal_before_labels'] is True
  and contract['preparation_llm_calls']==contract['optimizer_updates']==0 and contract['infra_retry_passes']==2,'train_contract')
 require(all(contract[k]==pins[v] for k,v in [('root_path','source_root'),('split_path','split'),('work_path','work'),('reference_path','reference'),('raw_manifest_path','raw_manifest')]),'train_paths')
 before=json.loads(payload['frozen-artifacts.before.json']);original=deepcopy(before)
 require(run.get('examples')==CORPUS,'R0_corpus_identity')
 for name,path in pins['metadata'].items():
  if name not in {'launch.json','preflight.json'}:require(before['fixed'].get(path)==sha(payload[name]),'metadata_fixed_pin:'+name)
 runtime=original['fixed'].pop(pins['run']+'/runtime-before.json',None)
 require(runtime==sha(payload['runtime-before.json']) and original==pf['frozen_artifacts']==pins['preflight_frozen_artifacts'],'preflight_runtime_only_addition')
 require(before==contract['frozen_artifacts'] and before['prepared_root']==pins['work'],'prepared_snapshot')
 require(json.loads(payload['runtime-before.json'])['stable']==contract['runtime'] and contract['runtime']['served']==card,'runtime_before_binding')
 freeze=json.loads(payload['source-freeze.json']);config=json.loads(payload['candidate-config.json'])
 require(before['source']=={k:v for k,v in freeze.items() if k.startswith('src/')} and run['config']==pf['config']==config,'source_config_payload')
 require(pf.get('checked') is True and pf.get('scope')=='full_official_TRAIN' and pf.get('n')==3000
  and pf.get('source_freeze_sha256')==FREEZE and pf.get('reference_contents_decoded') is False
  and pf.get('model_network_calls')==0 and pf['preparation_receipt_sha256']==sha(payload['preparation.json']),'actual_preflight_schema')
 prep=json.loads(payload['preparation.json']);require(prep['failed']==pf['preparation_failures'] and prep['source']==FREEZE and prep['config']==CONFIG
  and prep['raw_freeze']==RAW and prep['preparation_llm_calls']==0 and prep['metadata_cards_supplied'] is False
  and prep['prepared_files']==before['prepared'],'preparation_identity')
 guards.check_cohort(questions,json.loads(payload['splits.json']))
 require(run['questions']==[guards.digest(q) for q in questions],'official_question_manifest')
 history=rows(payload['attempt-records.jsonl']);latest,attempts=guards.strict_records(history,questions,pins['run_id'],2)
 guards.check_preparation_records(latest,attempts,prep['failed'])
 ordered=[latest[q['id']] for q in questions if q['id'] in latest]
 require([guards.digest(r) for r in rows(payload['records.jsonl'])]==[guards.digest(r) for r in ordered],'canonical_journal_order')
 if terminal:
  require(TERMINAL<=payload.keys() and len(latest)==3000 and all(not guards.needs_attempt(r,attempts[q],2) for q,r in latest.items()),'terminal3000')
  terminal_pins=json.loads(payload['terminal-pins.json'])
  require(set(terminal_pins)==guards.TERMINAL_FILES and all(sha(payload[n])==h for n,h in terminal_pins.items()),'terminal_file_pins')
  metrics=json.loads(payload['metrics.json']);after=json.loads(payload['frozen-artifacts.after.json'])
  require(after.pop('unchanged',None) is True and after==before,'frozen_inputs_changed')
  require(metrics['run_id']==pins['run_id'] and metrics['expected_questions']==metrics['all']['n']==3000
   and metrics['strict_terminal_journal_verified'] is True and metrics['inference_reference_blind'] is True
   and metrics['frozen_artifacts_unchanged'] is True and metrics['manifest_sha256']==pins['manifest_sha256']
   and metrics['records_sha256']==sha(payload['records.jsonl']) and metrics['submission_sha256']==sha(payload['submission.jsonl'])
   and metrics['record_attempts']==len(history) and metrics['statuses']==dict(Counter(r['status'] for r in ordered))
   and metrics['historical_infrastructure_records']==sum(guards.is_transient(r) for r in history),'terminal_telemetry')
  require([r.get('id') for r in rows(payload['scored.jsonl'])]==[r['id'] for r in ordered],'scored_population_order')
  require(rows(payload['submission.jsonl'])==[{'id':r['id'],**r['prediction']} if r.get('prediction') else {'id':r['id'],'type':'abstain'} for r in ordered],'submission_drift')
  rb=json.loads(payload['runtime-before.json']);ra=json.loads(payload['runtime-after.json'])
  require(rb['stable']==ra['stable']==contract['runtime'],'runtime_drift')
  oracle=json.loads(payload['evaluation-oracle-freeze.json'])
  require(oracle['unchanged'] is True and oracle['before']==oracle['after']=={pins['reference']:ANSWERS},'oracle_receipt')
 return ordered,attempts

def capture(pins,guards):
 run=Path(pins['run']);start=observe_process(pins);questions=official_questions(pins['split']+'/questions.jsonl',guards)
 require(set(pins['metadata'])==META,'metadata_allowlist')
 require(all(x!=pins['reference'] for x in pins['metadata'].values()),'reference_never_read')
 files={name:bounded_read(path) for name,path in pins['metadata'].items()}
 for name in ['records.run.json','runtime-before.json','frozen-artifacts.before.json']:files[name]=bounded_read(run/name)
 raw=bounded_read(run/'attempt-records.jsonl',append_only=True) if (run/'attempt-records.jsonl').exists() else b''
 journal,trimmed=complete_prefix(raw);history=rows(journal);latest,attempts=guards.strict_records(history,questions,pins['run_id'],2)
 ordered=[latest[q['id']] for q in questions if q['id'] in latest]
 files['attempt-records.jsonl']=journal
 files['records.jsonl']=b''.join((json.dumps(r,ensure_ascii=False,default=str,allow_nan=False)+'\n').encode() for r in ordered)
 process=observe_process(pins);require(not start['exited'] or process['exited'],'process_resurrected')
 terminal=False
 if process['exited'] and len(latest)==3000 and all(not guards.needs_attempt(r,attempts[q],2) for q,r in latest.items()) and all((run/n).is_file() for n in TERMINAL):
  require(bounded_read(run/'records.jsonl')==files['records.jsonl'],'terminal_canonical_bytes')
  files.update({n:bounded_read(run/n) for n in TERMINAL});terminal=True
  if (run/'independent-score.json').is_file():files['independent-score.json']=bounded_read(run/'independent-score.json')
 validate(files,pins,questions,guards,terminal)
 require(sum(map(len,files.values()))<=MAX_TOTAL,'total_bound')
 require(sha(bounded_read(run/'records.run.json'))==pins['manifest_sha256'] and sha(bounded_read(pins['metadata']['launch.json']))==pins['launch_sha256'],'immutable_inputs_changed')
 sid=uuid.uuid4().hex;destination=Path(pins['snapshot_root'])/sid;no_links(destination);destination.mkdir(parents=True,exist_ok=False,mode=0o700)
 manifest={'snapshot_id':sid,'study_id':pins['run_id'],'completed_cases':len(latest),'total_cases':3000,'terminal_complete':terminal,
  'process_exited':process['exited'],'process':process,'created_utc':datetime.now(timezone.utc).isoformat(),'trimmed_tail_bytes':trimmed,
  'reference_opened':False,'score_computed':False,'pins_sha256':sha(canonical(pins)),
  'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in files.items()}}
 archive=destination/'checkpoint.tar.xz'
 with tarfile.open(archive,'w:xz',preset=3) as tar:
  for name,data in sorted({**files,'manifest.json':canonical(manifest)+b'\n'}.items()):
   require(len(data)<=MAX_FILE,'member_bound');entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o600;tar.addfile(entry,BytesIO(data))
 blob=bounded_read(archive,MAX_ARCHIVE)
 receipt={k:manifest[k] for k in ['snapshot_id','study_id','completed_cases','total_cases','terminal_complete','process_exited','pins_sha256']}
 receipt.update(bytes=len(blob),sha256=sha(blob),archive=str(archive));(destination/'receipt.json').write_bytes(canonical(receipt)+b'\n')
 return receipt,blob

def verify_archive(path,receipt,destination,pins,questions,guards):
 require(type(receipt['bytes']) is int and 0<receipt['bytes']<=MAX_ARCHIVE,'archive_bound')
 blob=bounded_read(path,MAX_ARCHIVE);require(len(blob)==receipt['bytes'] and sha(blob)==receipt['sha256'],'archive_digest')
 payload={};total=0
 with tarfile.open(fileobj=BytesIO(blob),mode='r:xz') as tar:
  for member in tar:
   require(member.name in ALLOWED and member.name not in payload and member.isreg(),'safe_archive_member')
   total+=member.size;require(0<=member.size<=MAX_FILE and total<=MAX_TOTAL,'archive_expansion_bound')
   payload[member.name]=tar.extractfile(member).read(member.size+1);require(len(payload[member.name])==member.size,'member_size')
 manifest=json.loads(payload['manifest.json'])
 require(all(manifest[k]==receipt[k] for k in ['snapshot_id','study_id','completed_cases','total_cases','terminal_complete','process_exited','pins_sha256']),'receipt_manifest')
 require(manifest['study_id']==pins['run_id'] and manifest['total_cases']==3000 and manifest['pins_sha256']==sha(canonical(pins))
  and manifest['reference_opened'] is False and manifest['score_computed'] is False,'snapshot_identity')
 require(set(manifest['files'])==payload.keys()-{'manifest.json'},'file_inventory')
 for name,pin in manifest['files'].items():
  require(pin=={'bytes':len(payload[name]),'sha256':sha(payload[name])},'member_digest')
  if name.endswith('.jsonl'):require(not payload[name] or payload[name].endswith(b'\n'),'terminal_jsonl_tail')
 require(all(manifest['process'][k]==pins[k] for k in ['pid','pgid','start_ticks']) and manifest['process']['exited']==manifest['process_exited'],'process_binding')
 require(not manifest['terminal_complete'] or manifest['process_exited'],'terminal_process_live')
 ordered,attempts=validate(payload,pins,questions,guards,manifest['terminal_complete'])
 require(len(ordered)==manifest['completed_cases'],'completed_count')
 destination=Path(destination);no_links(destination);destination.mkdir(mode=0o700,exist_ok=False)
 for name,data in payload.items():(destination/name).write_bytes(data)
 return {'status':'terminal_backup_verified' if manifest['terminal_complete'] else 'checkpoint_verified','snapshot_id':manifest['snapshot_id'],
  'study_id':pins['run_id'],'completed_cases':len(ordered),'total_cases':3000,'terminal_complete':manifest['terminal_complete'],
  'process_exited':manifest['process_exited'],'archive_sha256':receipt['sha256'],'archive_bytes':receipt['bytes']}
