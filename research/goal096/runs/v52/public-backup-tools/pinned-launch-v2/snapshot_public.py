"""Bounded PUBLIC1000 backup; sealed generic ledger guard, no labels or model calls."""
from collections import Counter
from datetime import datetime,timezone
from io import BytesIO
import hashlib,importlib.util,json,os,re,stat,tarfile,uuid
from pathlib import Path
MAX_FILE,MAX_TOTAL,MAX_ARCHIVE=512*1024**2,1024*1024**2,64*1024**2
ROOT=Path('/home/pineapple/Desktop/projects/zaic26')
HERE=ROOT/'research/goal096/runs/v52/public-backup-tools'
RUNNER='797915e6e467334ddce93229644851c50f3bd156c6e363debb567640ac55a41f'
GUARD='37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
FREEZE='190732797ed6a6a6861dde4c443c23b11f61ad4e1e884f3ebbb4996795243df2'
CONFIG='2878fa5953c482ba17ceb5abd0822c6db037b4a78a5eaf7739a65dfd39544290'
QUESTIONS='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
PREFLIGHT='e2e806838ca5008ea70ed6d466207534abcd203a23be4f12c139eb78427c1e21'
LAUNCH='ac7cd22262ba613509b2bdbe0519f3eb33ff32c5d675bd9a59a9fe657662e27b'
MANIFEST='0a2a02dc02471d382e7203aa213aadaed1a41d024e8588de7ef5ba00d898fb10'
BEFORE='4058b1237ae0828db9edd66f050442a8c140361cdd3f2d194c93517d5bf37f2f'
RUN_ID='76df6424fa8a845d669a971abf727507de324e1b80527cca82a664b2345b9535'
MODEL='gemma-43c9d014b231-43c9d014b231';REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
META={'launch.json','preflight.json','source-freeze.json','candidate-config.json','questions.jsonl'}
SAFE={'records.run.json','attempt-records.jsonl','records.jsonl','frozen-artifacts.before.json'}
TERMINAL={'metrics.json','evaluation.json','per-question-evaluation.jsonl','submission.jsonl','evaluation-oracle-freeze.json','frozen-artifacts.after.json'}
ALLOWED=META|SAFE|TERMINAL|{'manifest.json'}
LOCAL_METADATA={'launch.json':HERE.parent/'public-native/inference-launch.json','preflight.json':HERE.parent/'public-native/public-preflight.json','source-freeze.json':ROOT/'research/goal096/candidate-v52-test-fixed/research/v52-goal/source-freeze.json','candidate-config.json':ROOT/'research/goal096/candidate-v52-test-fixed/research/v52-goal/candidate-config.json','questions.jsonl':ROOT/'data/public_test/questions.jsonl'}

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

def load_guards(path):
 require(sha(bounded_read(path,1024**2))==GUARD,'sealed_guard_changed')
 spec=importlib.util.spec_from_file_location('sealed_public_backup_guards',path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def official_questions(path,guards):
 data=bounded_read(path,4*1024**2);require(sha(data)==QUESTIONS,'official_question_bytes')
 q=guards.project_questions(rows(data));require(len(q)==len({r['id'] for r in q})==1000 and len({r['business_id'] for r in q})==14,'public_population')
 return q

def make_identity():
 launch_data=bounded_read(LOCAL_METADATA['launch.json']);manifest_data=bounded_read(HERE.parent/'public-native/initial-records.run.json');pf_data=bounded_read(LOCAL_METADATA['preflight.json'])
 require((sha(launch_data),sha(manifest_data),sha(pf_data))==(LAUNCH,MANIFEST,PREFLIGHT),'actual_input_pins')
 launch,run,pf=map(json.loads,(launch_data,manifest_data,pf_data));argv=launch['argv']
 def flag(name):
  require(argv.count(name)==1 and argv.index(name)+1<len(argv),'actual_cli');return argv[argv.index(name)+1]
 require((launch['pid'],launch['pgid'],launch['start_ticks'])==(46925,46925,3745098),'actual_process')
 require(flag('--workers')=='32' and flag('--server-max-num-seqs')=='48' and flag('--infra-retries')=='2' and '--check-inputs' not in argv,'launch_controls')
 require(run['run_id']==RUN_ID==sha(canonical({k:v for k,v in run.items() if k!='run_id'})),'actual_run_digest')
 source,parent,work,out=(flag(k) for k in ['--root','--parent','--work','--out'])
 require(source=='/marimo/zaic26-v52-final' and parent=='/marimo/zaic26-v48' and out=='/marimo/goal096-v52-public-evaluation/run-v1','actual_paths')
 base=str(Path(out).parent);fixed=run['full_public']['frozen_artifacts']['fixed']
 protected={k:v for k,v in fixed.items() if '/submissions/public_test_answers_double_checked/' in k}
 require(len(protected)==2,'protected_reference_pins')
 metadata={'launch.json':base+'/inference-launch.json','preflight.json':base+'/preflight.json','source-freeze.json':flag('--freeze'),'candidate-config.json':flag('--config'),'questions.jsonl':parent+'/data/public_test/questions.jsonl'}
 require(set(metadata)==META and not set(metadata.values())&set(protected),'metadata_allowlist')
 return {'pid':launch['pid'],'pgid':launch['pgid'],'start_ticks':launch['start_ticks'],'argv':argv,'run_id':RUN_ID,'manifest_sha256':MANIFEST,'launch_sha256':LAUNCH,'preflight_sha256':PREFLIGHT,'before_sha256':BEFORE,'source_freeze_sha256':FREEZE,'config_sha256':CONFIG,'expected_questions':1000,'source_root':source,'parent_root':parent,'work':work,'run':out,'metadata':metadata,'protected_paths':protected,'guard_path':str(Path(argv[2]).with_name('train_guard.py')),'runner_path':argv[2],'snapshot_root':base+'/remote-checkpoints-v1'}

def validate(payload,pins,questions,guards,terminal):
 require(pins['expected_questions']==1000 and len(questions)==1000,'public_denominator')
 require(META|SAFE<=payload.keys(),'snapshot_inventory')
 require(not TERMINAL&payload.keys() or terminal,'early_scored_artifact')
 require(set(payload)<=ALLOWED,'payload_allowlist')
 for name,expected in [('launch.json',LAUNCH),('preflight.json',PREFLIGHT),('source-freeze.json',FREEZE),('candidate-config.json',CONFIG),('questions.jsonl',QUESTIONS),('records.run.json',MANIFEST),('frozen-artifacts.before.json',BEFORE)]:require(sha(payload[name])==expected,'immutable_'+name)
 launch,pf,run,before=(json.loads(payload[n]) for n in ['launch.json','preflight.json','records.run.json','frozen-artifacts.before.json'])
 require(all(launch[k]==pins[k] for k in ['pid','pgid','start_ticks','argv']),'actual_launch_identity')
 require(run['run_id']==pins['run_id']==RUN_ID==guards.digest({k:v for k,v in run.items() if k!='run_id'}),'run_identity')
 model=run['model'];card=model['served'];contract=run['full_public']
 require(model['requested']==card['id']==MODEL and card['root']=='google/gemma-4-12B-it' and card.get('parent') is None and model['revision']==model['tokenizer_revision']==REVISION,'base_model_identity')
 require(all(launch['base_model'].get(k)==card.get(k) for k in ['id','root','parent']),'launch_model_identity')
 require(contract['runner_sha256']==RUNNER and contract['strict_guard_sha256']==GUARD and contract['infra_retry_passes']==2 and contract['reference_used_only_after_all_terminal'] is True and contract['server_max_num_seqs_declared']==48,'public_contract')
 require(pf['checked'] is True and pf['n']==1000 and pf['workers']==32 and pf['server_max_num_seqs_declared']==48 and pf['semantic_version']==36,'public_preflight')
 require(before==pf['frozen_artifacts']==contract['frozen_artifacts'] and before['prepared_root']==pins['work'] and len(before['source'])==59 and len(before['prepared'])==56 and len(before['context_fingerprints'])==14,'frozen_metadata')
 require(before['source']=={k:v for k,v in json.loads(payload['source-freeze.json']).items() if k.startswith('src/')} and run['config']==pf['config']==json.loads(payload['candidate-config.json']),'source_config_binding')
 for name in ['source-freeze.json','candidate-config.json','questions.jsonl']:require(before['fixed'][pins['metadata'][name]]==sha(payload[name]),'fixed_metadata_pin')
 require(all(before['fixed'].get(k)==v for k,v in pins['protected_paths'].items()),'protected_reference_binding')
 require(run['questions']==[guards.digest(q) for q in questions],'official_question_order')
 history=rows(payload['attempt-records.jsonl']);latest,attempts=guards.strict_records(history,questions,pins['run_id'],2);guards.check_preparation_records(latest,attempts,{})
 ordered=[latest[q['id']] for q in questions if q['id'] in latest]
 require([guards.digest(r) for r in rows(payload['records.jsonl'])]==[guards.digest(r) for r in ordered],'canonical_journal_order')
 if terminal:
  require(TERMINAL<=payload.keys() and len(latest)==1000 and not any(guards.infrastructure_failure(r) for r in ordered),'terminal1000')
  guards.check_canonical(rows(payload['records.jsonl']),questions,latest)
  after=json.loads(payload['frozen-artifacts.after.json']);require(after.pop('unchanged',None) is True and after==before,'frozen_inputs_changed')
  metrics=json.loads(payload['metrics.json']);evaluation=json.loads(payload['evaluation.json'])
  require(metrics['run_id']==RUN_ID and metrics['n']==metrics['expected_questions']==1000 and metrics['strict_terminal_journal_verified'] is True and metrics['inference_reference_blind'] is True and metrics['all_terminal_noninfra'] is True and metrics['frozen_artifacts_unchanged'] is True,'terminal_telemetry')
  require(metrics['manifest_sha256']==MANIFEST and metrics['records_sha256']==sha(payload['records.jsonl']) and metrics['submission_sha256']==sha(payload['submission.jsonl']) and metrics['record_attempts']==len(history) and metrics['statuses']==dict(Counter(r['status'] for r in ordered)) and metrics['historical_infrastructure_records']==sum(guards.is_transient(r) for r in history),'terminal_record_binding')
  require(metrics['evaluation']==evaluation and evaluation['all']['n']==1000,'evaluation_denominator')
  # Evaluation details contain reference answers; preserve bytes without decoding them.
  require(bool(payload['per-question-evaluation.jsonl']) and payload['per-question-evaluation.jsonl'].endswith(b'\n'),'evaluation_details_framing')
  require(rows(payload['submission.jsonl'])==[{'id':r['id'],**r['prediction']} if r.get('prediction') else {'id':r['id'],'type':'abstain'} for r in ordered],'submission_drift')
  oracle=json.loads(payload['evaluation-oracle-freeze.json']);require(oracle['unchanged'] is True and oracle['before']==oracle['after']==pins['protected_paths'],'oracle_receipt')
 return ordered,attempts

def capture(pins,guards):
 require(sha(bounded_read(pins['runner_path'],1024**2))==RUNNER,'actual_runner_changed')
 run=Path(pins['run']);questions=official_questions(pins['metadata']['questions.jsonl'],guards)
 require(set(pins['metadata'])==META and not set(pins['metadata'].values())&set(pins['protected_paths']),'reference_never_read')
 start=observe_process(pins)
 for capture_pass in range(2):
  files={name:bounded_read(path) for name,path in pins['metadata'].items()}
  for name in ['records.run.json','frozen-artifacts.before.json']:files[name]=bounded_read(run/name)
  raw=bounded_read(run/'attempt-records.jsonl',append_only=True) if (run/'attempt-records.jsonl').exists() else b''
  journal,trimmed=complete_prefix(raw);history=rows(journal);latest,attempts=guards.strict_records(history,questions,pins['run_id'],2)
  ordered=[latest[q['id']] for q in questions if q['id'] in latest];files['attempt-records.jsonl']=journal
  files['records.jsonl']=b''.join((json.dumps(r,ensure_ascii=False,default=str,allow_nan=False)+'\n').encode() for r in ordered)
  process=observe_process(pins);require(not start['exited'] or process['exited'],'process_resurrected')
  if not start['exited'] and process['exited'] and capture_pass==0:
   start=process;continue
  break
 terminal=False
 if process['exited'] and len(latest)==1000 and not any(guards.infrastructure_failure(r) for r in ordered) and all((run/n).is_file() for n in TERMINAL):
  require(bounded_read(run/'records.jsonl')==files['records.jsonl'],'terminal_canonical_bytes')
  files.update({n:bounded_read(run/n) for n in TERMINAL});terminal=True
 validate(files,pins,questions,guards,terminal)
 require(sum(map(len,files.values()))<=MAX_TOTAL,'total_bound')
 require(sha(bounded_read(run/'records.run.json'))==MANIFEST and sha(bounded_read(pins['metadata']['launch.json']))==LAUNCH and sha(bounded_read(pins['metadata']['preflight.json']))==PREFLIGHT,'immutable_inputs_changed')
 sid=uuid.uuid4().hex;destination=Path(pins['snapshot_root'])/sid;no_links(destination);destination.mkdir(parents=True,exist_ok=False,mode=0o700)
 manifest={'snapshot_id':sid,'study_id':RUN_ID,'completed_cases':len(latest),'total_cases':1000,'terminal_complete':terminal,'process_exited':process['exited'],'process':process,'created_utc':datetime.now(timezone.utc).isoformat(),'trimmed_tail_bytes':trimmed,'reference_opened':False,'score_computed':False,'pins_sha256':sha(canonical(pins)),'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in files.items()}}
 archive=destination/'checkpoint.tar.xz'
 with tarfile.open(archive,'w:xz',preset=1) as tar:
  for name,data in sorted({**files,'manifest.json':canonical(manifest)+b'\n'}.items()):
   require(len(data)<=MAX_FILE,'member_bound');entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o600;tar.addfile(entry,BytesIO(data))
 blob=bounded_read(archive,MAX_ARCHIVE)
 receipt={k:manifest[k] for k in ['snapshot_id','study_id','completed_cases','total_cases','terminal_complete','process_exited','pins_sha256']};receipt.update(bytes=len(blob),sha256=sha(blob),archive=str(archive));(destination/'receipt.json').write_bytes(canonical(receipt)+b'\n')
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
 require(manifest['study_id']==pins['run_id'] and manifest['total_cases']==1000 and manifest['pins_sha256']==sha(canonical(pins))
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
  'study_id':pins['run_id'],'completed_cases':len(ordered),'total_cases':1000,'terminal_complete':manifest['terminal_complete'],
  'process_exited':manifest['process_exited'],'archive_sha256':receipt['sha256'],'archive_bytes':receipt['bytes']}

PINS={'pid': 46925, 'pgid': 46925, 'start_ticks': 3745098, 'argv': ['/marimo/zaic26-evaluation-venv/bin/python', '-B', '/marimo/goal096-public-tools-v52-v1/full_public.py', '--root', '/marimo/zaic26-v52-final', '--parent', '/marimo/zaic26-v48', '--work', '/marimo/zaic26-v48/local/v48-goal/public', '--config', '/marimo/zaic26-v52-final/research/v52-goal/candidate-config.json', '--freeze', '/marimo/zaic26-v52-final/research/v52-goal/source-freeze.json', '--out', '/marimo/goal096-v52-public-evaluation/run-v1', '--base-url', 'http://127.0.0.1:8000/v1', '--workers', '32', '--server-max-num-seqs', '48', '--infra-retries', '2'], 'run_id': '76df6424fa8a845d669a971abf727507de324e1b80527cca82a664b2345b9535', 'manifest_sha256': '0a2a02dc02471d382e7203aa213aadaed1a41d024e8588de7ef5ba00d898fb10', 'launch_sha256': 'ac7cd22262ba613509b2bdbe0519f3eb33ff32c5d675bd9a59a9fe657662e27b', 'preflight_sha256': 'e2e806838ca5008ea70ed6d466207534abcd203a23be4f12c139eb78427c1e21', 'before_sha256': '4058b1237ae0828db9edd66f050442a8c140361cdd3f2d194c93517d5bf37f2f', 'source_freeze_sha256': '190732797ed6a6a6861dde4c443c23b11f61ad4e1e884f3ebbb4996795243df2', 'config_sha256': '2878fa5953c482ba17ceb5abd0822c6db037b4a78a5eaf7739a65dfd39544290', 'expected_questions': 1000, 'source_root': '/marimo/zaic26-v52-final', 'parent_root': '/marimo/zaic26-v48', 'work': '/marimo/zaic26-v48/local/v48-goal/public', 'run': '/marimo/goal096-v52-public-evaluation/run-v1', 'metadata': {'launch.json': '/marimo/goal096-v52-public-evaluation/inference-launch.json', 'preflight.json': '/marimo/goal096-v52-public-evaluation/preflight.json', 'source-freeze.json': '/marimo/zaic26-v52-final/research/v52-goal/source-freeze.json', 'candidate-config.json': '/marimo/zaic26-v52-final/research/v52-goal/candidate-config.json', 'questions.jsonl': '/marimo/zaic26-v48/data/public_test/questions.jsonl'}, 'protected_paths': {'/marimo/zaic26-v48/submissions/public_test_answers_double_checked/leaderboard-result.json': 'a1da4ba3a83aa474da5cff7dbb6da819761f426743e31e22d82da24af6535c45', '/marimo/zaic26-v48/submissions/public_test_answers_double_checked/submission.jsonl': '39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'}, 'guard_path': '/marimo/goal096-public-tools-v52-v1/train_guard.py', 'runner_path': '/marimo/goal096-public-tools-v52-v1/full_public.py', 'snapshot_root': '/marimo/goal096-v52-public-evaluation/remote-checkpoints-v1'}

import marimo._code_mode as cm
guards=load_guards(PINS['guard_path'])
receipt,blob=capture(PINS,guards)
async with cm.get_context() as ctx:
    checkpoint_download=ctx.globals['mo'].download(blob,
        filename='v52_public_checkpoint_'+receipt['snapshot_id']+'.tar.xz',
        mimetype='application/x-xz',label='Download pinned V52 PUBLIC1000 checkpoint')
receipt['component']=checkpoint_download.text
print('PUBLIC1000_CHECKPOINT='+json.dumps(receipt,sort_keys=True))
