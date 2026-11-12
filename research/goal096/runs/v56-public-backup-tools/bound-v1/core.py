"""Bounded inference-only PUBLIC1000 journal checkpoints; no models or scoring."""
from collections import Counter
from datetime import datetime,timezone
from io import BytesIO
from types import SimpleNamespace
import hashlib,importlib.util,json,os,re,stat,tarfile,uuid
from pathlib import Path
MAX_FILE,MAX_TOTAL,MAX_ARCHIVE=512*1024**2,1024*1024**2,64*1024**2
RUNNER='aece3321fd5087197c1ce5a6a1f0e28b892e89a1f0180a09f1be1a25e8096b17'
GUARD='37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
FREEZE='20d5393ae6f9fc8fa2b61f770abecd043dda36edf44a48e4ebeee2b217f26f8c'
CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
QUESTIONS='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
BINDING='b186583b2844d35b99c368d81b886edb9c38f24fe1849336e96ca68f81e1c6f1'
PREPARATION='92b8449c007ce425e62c760e3b7a9440b44fa27b64407116ba9a1f5dbd841cc0'
SERVICE='2833b7b5b07defbe0600d5f911eab7178264249ec01d20cfe613f511a4afdbd0'
MODEL='gemma-43c9d014b231-43c9d014b231';REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
META={'launch.json','preflight.json','source-freeze.json','candidate-config.json','questions.jsonl','examples.jsonl',
      'BINDING.json','PREPARATION.json','base-service-v53.json','PREPARATION_DEPENDENCIES.json','public-runner-manifest.json'}
SAFE={'records.run.json','attempt-records.jsonl','records.jsonl','frozen-artifacts.before.json','runtime-before.json'}
TERMINAL={'metrics.json','submission.jsonl','frozen-artifacts.after.json','runtime-after.json'}
ALLOWED=META|SAFE|TERMINAL|{'manifest.json'}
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


RUN_ID='063aa9004594788d30c4314a74f4619d6b9656dbe77fc8dbbcd48517037accd3'
LAUNCH='ffad38d9cdd5fe42c85e5239b1390661233020197a45b66cac11e1492c20ce22'
PREFLIGHT='a79518dd6b96fc92215aabb6731e355b5c65c36bdf769253895929e0321062cf'
PREFLIGHT_RESULT='eb54dc41e201b8b5c349a267987a05f8a8179739989b3c88cf6d25cd0cbdc119'
SUPERVISOR='3c6fb395409c592dd101d1307f456f5b4f44f0d0fee8e2a449586c087e4defb9'
MANIFEST='443376c0796f4c69c95a476556ebbcb8b72f485eafe554cddfb6e0d9c1e529f5'
BEFORE='7828379644ea1443367df51a244b6387d5a1b021f188c07c19b59d284e7525b2'
RUNTIME='f103f7b068bbc0f5c760f218550afd8c638121342769c1f05f06fd72b4074843'
GATE='d82d5713751c2ac2d7dd14bb7734ba9ff85c1f18003202063dd7f61ca64aed04'
PACKET_MANIFEST='dd9491250009949f7231a12844f31e26e36b502620945fe5dfd659545a21517b'
DEPENDENCIES='2ad2e7734396794236974c0e9e9efcb63177630b1aa21d63f87f15d46fcbec42'
META |= {'preflight-result.json','supervisor-launch.json'}
ALLOWED=META|SAFE|TERMINAL|{'manifest.json'}

def stable_prefix(path):
 path=Path(path)
 if not path.exists():return b'',0
 before=path.stat(follow_symlinks=False)
 first=bounded_read(path,append_only=True);prefix,trimmed=complete_prefix(first)
 second=bounded_read(path,append_only=True);after=path.stat(follow_symlinks=False)
 require((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino) and len(second)>=len(first)
         and second[:len(prefix)]==prefix,'journal_prefix_changed')
 return prefix,trimmed

PROCESS=(60403, 60402, 2515728)

def make_identity():
 require(PROCESS is not None and all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in (RUN_ID,LAUNCH,PREFLIGHT,PREFLIGHT_RESULT,SUPERVISOR,MANIFEST,BEFORE,RUNTIME)),'checkpoint_identity_unbound')
 here=Path(__file__).resolve().parent;repo=here.parents[3];local=repo/'research/goal096/runs/v56-public-native'
 launch_data=bounded_read(local/'initial/inference-process.json');run_data=bounded_read(local/'initial/run-v1/records.run.json')
 before_data=bounded_read(local/'initial/run-v1/frozen-artifacts.before.json');pf_data=bounded_read(local/'preflight/preflight.stdout')
 pf_result=bounded_read(local/'preflight/preflight-result.json');supervisor=bounded_read(local/'initial/inference-supervisor-launch.json')
 require(tuple(map(sha,(launch_data,run_data,before_data,pf_data,pf_result,supervisor)))==(LAUNCH,MANIFEST,BEFORE,PREFLIGHT,PREFLIGHT_RESULT,SUPERVISOR),'actual_initial_pins')
 launch,run,pf,pfr,superv=map(json.loads,(launch_data,run_data,pf_data,pf_result,supervisor));argv=launch['argv']
 base='/marimo/goal096-v56-public';source='/marimo/zaic26-v56-grounding';split='/marimo/zaic26-v6/data/public_test';work='/marimo/goal096-v56-public14-cold-v1';out=base+'/run-v1'
 def flag(name):
  require(argv.count(name)==1 and argv.index(name)+1<len(argv),'actual_cli');return argv[argv.index(name)+1]
 require((launch['pid'],launch['pgid'],launch['start_ticks'])==PROCESS,'actual_process')
 require(argv[:3]==['/marimo/zaic26-evaluation-venv/bin/python','-B',base+'/tools/full_public.py']
  and '--check-inputs' not in argv and all(flag(k)==v for k,v in [('--root',source),('--split',split),('--work',work),('--out',out),('--workers','32'),('--server-max-num-seqs','48'),('--infra-retries','2'),('--base-url','http://127.0.0.1:8000/v1')]),'actual_launch_controls')
 require(pfr['status']=='passed' and pfr['returncode']==0 and pfr['stdout_sha256']==PREFLIGHT and pf['checked'] is True,'actual_native_preflight')
 require((superv['pid'],superv['pgid'],superv['start_ticks'])==(60402,60402,2515724)
  and launch['pgid']==superv['pid'] and superv['mode']=='inference'
  and superv['supervisor_sha256']==launch['supervisor_sha256']==pfr['supervisor_sha256']=='87f4dd3490e76a9c50f9d20aeda132cb3f9ddb804f88c61cd06bfa01fc8bc469'
  and launch['commands_sha256']==pfr['commands_sha256']=='7a479b99a0e61bff019b9bc91cc3d8a0577a6b36db462a5b4ec53672044b9f36'
  and pf['source_freeze_sha256']==FREEZE and pf['preparation_sha256']==PREPARATION
  and run['full_public']['sealed_binding_sha256']==BINDING and run['full_public']['runner_sha256']==RUNNER,'actual_supervisor')
 require(run['run_id']==RUN_ID==sha(canonical({k:v for k,v in run.items() if k!='run_id'})),'actual_run_digest')
 metadata={'launch.json':base+'/inference-process.json','supervisor-launch.json':base+'/inference-supervisor-launch.json',
  'preflight.json':base+'/preflight.stdout','preflight-result.json':base+'/preflight-result.json',
  'source-freeze.json':source+'/research/v56-goal/source-freeze.json','candidate-config.json':source+'/research/v56-goal/candidate-config.json',
  'questions.jsonl':split+'/questions.jsonl','examples.jsonl':source+'/src/plan/examples.jsonl','BINDING.json':base+'/BINDING.json',
  'PREPARATION.json':work+'/PREPARATION.json','base-service-v53.json':base+'/proofs/base-service-v53.json',
  'PREPARATION_DEPENDENCIES.json':base+'/proofs/PREPARATION_DEPENDENCIES.json','public-runner-manifest.json':base+'/MANIFEST.json'}
 require(set(metadata)==META,'metadata_allowlist')
 return dict(pid=launch['pid'],pgid=launch['pgid'],start_ticks=launch['start_ticks'],argv=argv,run_id=RUN_ID,
  manifest_sha256=MANIFEST,launch_sha256=LAUNCH,preflight_sha256=PREFLIGHT,preflight_result_sha256=PREFLIGHT_RESULT,
  before_sha256=BEFORE,source_freeze_sha256=FREEZE,config_sha256=CONFIG,expected_questions=1000,source_root=source,split=split,
  work=work,run=out,metadata=metadata,guard_path=base+'/tools/train_guard.py',runner_path=argv[2],gate_path=base+'/tools/gate.py',
  snapshot_root=base+'/remote-checkpoints-v1',resume_policy='same_live_service_only_no_run_id_or_runtime_rewrite')

def immutable_pins():
 return {'launch.json':LAUNCH,'supervisor-launch.json':SUPERVISOR,'preflight.json':PREFLIGHT,'preflight-result.json':PREFLIGHT_RESULT,
  'source-freeze.json':FREEZE,'candidate-config.json':CONFIG,'questions.jsonl':QUESTIONS,'examples.jsonl':CORPUS,
  'BINDING.json':BINDING,'PREPARATION.json':PREPARATION,'base-service-v53.json':SERVICE,
  'PREPARATION_DEPENDENCIES.json':DEPENDENCIES,'public-runner-manifest.json':PACKET_MANIFEST,
  'records.run.json':MANIFEST,'frozen-artifacts.before.json':BEFORE,'runtime-before.json':RUNTIME}

def validate(payload,pins,questions,guards,terminal):
 require(pins['expected_questions']==len(questions)==1000,'public_denominator')
 require(META|SAFE<=payload.keys() and set(payload)<=ALLOWED,'snapshot_inventory')
 require(not TERMINAL&payload.keys() or terminal,'early_terminal_artifact')
 for name,expected in immutable_pins().items():require(sha(payload[name])==expected,'immutable_'+name)
 launch,pf,pfr,run,before=(json.loads(payload[n]) for n in ['launch.json','preflight.json','preflight-result.json','records.run.json','frozen-artifacts.before.json'])
 require(all(launch[k]==pins[k] for k in ['pid','pgid','start_ticks','argv']),'actual_launch_identity')
 require(run['run_id']==pins['run_id']==RUN_ID==guards.digest({k:v for k,v in run.items() if k!='run_id'}),'run_identity')
 model=run['model'];card=model['served'];contract=run['full_public']
 require(model['requested']==card['id']==MODEL and card['root']=='google/gemma-4-12B-it' and card.get('parent') is None
  and model['revision']==model['tokenizer_revision']==REVISION,'base_model_identity')
 require(contract['runner_sha256']==RUNNER and contract['strict_guard_sha256']==GUARD and contract['infra_retry_passes']==2
  and contract['inference_only'] is True and contract['sealed_binding_sha256']==BINDING and contract['server_max_num_seqs_declared']==48,'public_contract')
 require(pfr['status']=='passed' and pfr['returncode']==0 and pfr['stdout_sha256']==PREFLIGHT
  and pf['checked'] is True and pf['n']==1000 and pf['workers']==32 and pf['server_max_num_seqs_declared']==48
  and pf['semantic_version']==36 and pf['source_freeze_sha256']==FREEZE and pf['preparation_sha256']==PREPARATION,'public_preflight')
 runtime=json.loads(payload['runtime-before.json']);runtime_path=pins['run']+'/runtime-before.json'
 reduced={**before,'fixed':{k:v for k,v in before['fixed'].items() if k!=runtime_path}}
 require(reduced==pf['frozen_artifacts'] and before==contract['frozen_artifacts'] and before['fixed'][runtime_path]==RUNTIME
  and before['prepared_root']==pins['work'] and len(before['source'])==59 and len(before['prepared'])==56 and len(before['context_fingerprints'])==14,'frozen_metadata')
 require(runtime['stable']==contract['runtime'],'recorded_runtime_changed')
 require(before['source']=={k:v for k,v in json.loads(payload['source-freeze.json']).items() if k.startswith('src/')}
  and run['config']==pf['config']==json.loads(payload['candidate-config.json']),'source_config_binding')
 for name in ['source-freeze.json','candidate-config.json','questions.jsonl','examples.jsonl','BINDING.json','PREPARATION.json','base-service-v53.json','PREPARATION_DEPENDENCIES.json']:
  require(before['fixed'][pins['metadata'][name]]==sha(payload[name]),'fixed_metadata_pin')
 prep=json.loads(payload['PREPARATION.json'])
 require(before['prepared']==prep['prepared_files'] and before['source_inputs']=={str(Path(pins['split'])/n):pin for n,pin in prep['raw_inputs_sha256'].items() if n!='questions.jsonl'},'recorded_raw_cache_pins')
 require(run['questions']==[guards.digest(q) for q in questions],'official_question_order')
 history=rows(payload['attempt-records.jsonl']);latest,attempts=guards.strict_records(history,questions,pins['run_id'],2);guards.check_preparation_records(latest,attempts,{})
 ordered=[latest[q['id']] for q in questions if q['id'] in latest]
 require([guards.digest(r) for r in rows(payload['records.jsonl'])]==[guards.digest(r) for r in ordered],'canonical_journal_order')
 if terminal:
  require(TERMINAL<=payload.keys() and len(latest)==1000 and not any(guards.infrastructure_failure(r) for r in ordered),'terminal1000')
  guards.check_canonical(rows(payload['records.jsonl']),questions,latest)
  after=json.loads(payload['frozen-artifacts.after.json']);require(after.pop('unchanged',None) is True and after==before,'frozen_inputs_changed')
  require(json.loads(payload['runtime-after.json'])['stable']==runtime['stable'],'terminal_runtime_changed')
  metrics=json.loads(payload['metrics.json'])
  require(metrics['run_id']==RUN_ID and metrics['n']==metrics['expected_questions']==1000 and metrics['strict_terminal_journal_verified'] is True
   and metrics['inference_reference_blind'] is True and metrics['all_terminal_noninfra'] is True and metrics['frozen_artifacts_unchanged'] is True,'terminal_telemetry')
  require(metrics['manifest_sha256']==MANIFEST and metrics['records_sha256']==sha(payload['records.jsonl'])
   and metrics['submission_sha256']==sha(payload['submission.jsonl']) and metrics['record_attempts']==len(history)
   and metrics['statuses']==dict(Counter(r['status'] for r in ordered)) and metrics['historical_infrastructure_records']==sum(guards.is_transient(r) for r in history),'terminal_record_binding')
  require(rows(payload['submission.jsonl'])==[{'id':r['id'],**r['prediction']} if r.get('prediction') else {'id':r['id'],'type':'abstain'} for r in ordered],'submission_drift')
 return ordered,attempts

def actual_inputs(pins,guards):
 path=Path(pins['gate_path']);require(sha(bounded_read(path,1024**2))==GATE,'sealed_public_gate_changed')
 spec=importlib.util.spec_from_file_location('sealed_checkpoint_public_gate',path);gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
 prep=json.loads(bounded_read(pins['metadata']['PREPARATION.json']));gate.check_runtime_inputs(SimpleNamespace(root=Path(pins['source_root']),split=Path(pins['split']),work=Path(pins['work'])),prep)
 service=json.loads(bounded_read(pins['metadata']['base-service-v53.json']));observed=guards.process_observation(service)
 runtime=json.loads(bounded_read(Path(pins['run'])/'runtime-before.json'))
 require(observed==runtime['stable']['process'],'same_live_service_required')

def capture(pins,guards,*,check_inputs=None):
 check_inputs=check_inputs or actual_inputs
 require(sha(bounded_read(pins['runner_path'],1024**2))==RUNNER,'actual_runner_changed')
 check_inputs(pins,guards);run=Path(pins['run']);questions=official_questions(pins['metadata']['questions.jsonl'],guards)
 require(set(pins['metadata'])==META,'metadata_allowlist');start=observe_process(pins)
 for capture_pass in range(2):
  files={n:bounded_read(path) for n,path in pins['metadata'].items()}
  for n in ['records.run.json','frozen-artifacts.before.json','runtime-before.json']:files[n]=bounded_read(run/n)
  journal,trimmed=stable_prefix(run/'attempt-records.jsonl');latest,attempts=guards.strict_records(rows(journal),questions,pins['run_id'],2)
  ordered=[latest[q['id']] for q in questions if q['id'] in latest];files['attempt-records.jsonl']=journal
  files['records.jsonl']=b''.join((json.dumps(r,ensure_ascii=False,default=str,allow_nan=False)+'\n').encode() for r in ordered)
  process=observe_process(pins);require(not start['exited'] or process['exited'],'process_resurrected')
  if not start['exited'] and process['exited'] and capture_pass==0:start=process;continue
  break
 terminal=False
 if process['exited'] and len(latest)==1000 and not any(guards.infrastructure_failure(r) for r in ordered) and all((run/n).is_file() for n in TERMINAL):
  require(bounded_read(run/'records.jsonl')==files['records.jsonl'],'terminal_canonical_bytes');files.update({n:bounded_read(run/n) for n in TERMINAL});terminal=True
 validate(files,pins,questions,guards,terminal);check_inputs(pins,guards)
 require(sum(map(len,files.values()))<=MAX_TOTAL,'total_bound')
 for n,expected in immutable_pins().items():
  path=pins['metadata'][n] if n in META else run/n
  require(sha(bounded_read(path))==expected,'immutable_inputs_changed')
 completed=sum(not guards.infrastructure_failure(r) for r in ordered)
 prefix_id=sha(canonical({'run_id':pins['run_id'],'journal_sha256':sha(journal),'phase':'terminal' if terminal else 'exited_incomplete' if process['exited'] else 'live'}))
 sid=uuid.uuid4().hex;destination=Path(pins['snapshot_root'])/sid;no_links(destination);destination.mkdir(parents=True,exist_ok=False,mode=0o700)
 manifest=dict(snapshot_id=sid,prefix_id=prefix_id,study_id=pins['run_id'],completed_cases=completed,observed_cases=len(latest),total_cases=1000,
  terminal_complete=terminal,process_exited=process['exited'],process=process,created_utc=datetime.now(timezone.utc).isoformat(),trimmed_tail_bytes=trimmed,
  reference_opened=False,score_computed=False,pins_sha256=sha(canonical(pins)),journal_prefix_sha256=sha(journal),source_cache_raw_before_after_verified=True,
  resume_policy='same_live_service_only_no_run_id_or_runtime_rewrite',files={n:{'bytes':len(b),'sha256':sha(b)} for n,b in files.items()})
 archive=destination/'checkpoint.tar.xz'
 with tarfile.open(archive,'w:xz',preset=1) as tar:
  for n,data in sorted({**files,'manifest.json':canonical(manifest)+b'\n'}.items()):
   require(len(data)<=MAX_FILE,'member_bound');entry=tarfile.TarInfo(n);entry.size=len(data);entry.mode=0o600;tar.addfile(entry,BytesIO(data))
 blob=bounded_read(archive,MAX_ARCHIVE)
 receipt={k:manifest[k] for k in ['snapshot_id','prefix_id','study_id','completed_cases','observed_cases','total_cases','terminal_complete','process_exited','pins_sha256','journal_prefix_sha256']}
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
 require(all(manifest[k]==receipt[k] for k in ['snapshot_id','prefix_id','study_id','completed_cases','observed_cases','total_cases','terminal_complete','process_exited','pins_sha256','journal_prefix_sha256']),'receipt_manifest')
 require(manifest['study_id']==pins['run_id'] and manifest['total_cases']==1000 and manifest['pins_sha256']==sha(canonical(pins))
  and manifest['reference_opened'] is False and manifest['score_computed'] is False,'snapshot_identity')
 require(set(manifest['files'])==payload.keys()-{'manifest.json'},'file_inventory')
 for name,pin in manifest['files'].items():
  require(pin=={'bytes':len(payload[name]),'sha256':sha(payload[name])},'member_digest')
  if name.endswith('.jsonl'):require(not payload[name] or payload[name].endswith(b'\n'),'terminal_jsonl_tail')
 require(all(manifest['process'][k]==pins[k] for k in ['pid','pgid','start_ticks']) and manifest['process']['exited']==manifest['process_exited'],'process_binding')
 require(not manifest['terminal_complete'] or manifest['process_exited'],'terminal_process_live')
 ordered,attempts=validate(payload,pins,questions,guards,manifest['terminal_complete'])
 require(len(ordered)==manifest['observed_cases'] and sum(not guards.infrastructure_failure(r) for r in ordered)==manifest['completed_cases'],'completed_count')
 require(manifest['prefix_id']==sha(canonical({'run_id':pins['run_id'],'journal_sha256':sha(payload['attempt-records.jsonl']),'phase':'terminal' if manifest['terminal_complete'] else 'exited_incomplete' if manifest['process_exited'] else 'live'})),'prefix_id')
 require(sha(payload['attempt-records.jsonl'])==manifest['journal_prefix_sha256'] and manifest['source_cache_raw_before_after_verified'] is True and manifest['resume_policy']=='same_live_service_only_no_run_id_or_runtime_rewrite','prefix_provenance')
 destination=Path(destination);no_links(destination);destination.mkdir(mode=0o700,exist_ok=False)
 for name,data in payload.items():(destination/name).write_bytes(data)
 return {'status':'terminal_backup_verified' if manifest['terminal_complete'] else 'checkpoint_verified','snapshot_id':manifest['snapshot_id'],
  'study_id':pins['run_id'],'completed_cases':manifest['completed_cases'],'observed_cases':len(ordered),'total_cases':1000,'terminal_complete':manifest['terminal_complete'],
  'process_exited':manifest['process_exited'],'archive_sha256':receipt['sha256'],'archive_bytes':receipt['bytes']}
