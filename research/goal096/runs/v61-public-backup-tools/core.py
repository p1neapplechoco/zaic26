from collections import Counter
from datetime import datetime,timezone
from io import BytesIO
from types import SimpleNamespace
import hashlib,importlib.util,json,os,re,stat,tarfile,uuid
from pathlib import Path
MAX_FILE,MAX_TOTAL,MAX_ARCHIVE=512*1024**2,1024*1024**2,64*1024**2
GUARD='ded81ddfd27844073dfbf4711012d973cd71e021906455650b99052a38d4ca3d'
CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
QUESTIONS='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
CORPUS='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3'
PREPARATION=None
MODEL='gemma-43c9d014b231-43c9d014b231'
REVISION='43c9d014b231474fa7212dbb48a762566c2b255d'
SAFE={'records.run.json','attempt-records.jsonl','records.jsonl','frozen-artifacts.before.json','runtime-before.json'}
TERMINAL={'metrics.json','submission.jsonl','frozen-artifacts.after.json','runtime-after.json'}
SERVICE=None
SOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
CAPSULE='5dddd672fe9d3f5718e7591864b87d0499dec882ff8fa14d54e3a62b3ffe5be5'
DEPENDENCIES='4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893'
MODEL_ROOT='/marimo/goal096-models/gemma-43c9d014b231'
META=set(['BINDING.json', 'EVALUATION_RUNTIME.json', 'FULL_GATE.json', 'MODEL_BEFORE_SERVICE.json', 'MODEL_CARDS.json', 'PREPARATION.json', 'PREPARATION_DEPENDENCIES.json', 'SHARED_SERVICE.json', 'candidate-config.json', 'entry.py', 'examples.jsonl', 'full_public.py', 'launch.json', 'preflight-result.json', 'preflight.json', 'public-runner-manifest.json', 'questions.jsonl', 'raw-input-freeze.json', 'readonly_worker.py', 'runner_readiness.py', 'source-freeze.json', 'supervisor-launch.json', 'train_guard.py'])
ALLOWED=META|SAFE|TERMINAL|{'manifest.json'}
MODEL_FILES={'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4', 'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9', 'generation_config.json': 'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e', 'processor_config.json': '6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9', 'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb', 'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9', 'model.safetensors': '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}
IDENTITY=RUN_ID=RUNNER=FREEZE=BINDING=GATE=MANIFEST=RUNTIME=None
"""Identity-only replacement functions; assembled with the executed prefix core."""

def configure(pins):
 global IDENTITY,RUN_ID,RUNNER,FREEZE,BINDING,GATE,MANIFEST,RUNTIME,PREPARATION,SERVICE
 require(pins.get('status')=='BOUND_PUBLIC1000_PROGRESS_IDENTITY' and pins.get('source_experiment')=='V61','actual fresh public identity required')
 require(pins.get('expected_questions')==1000 and pins.get('selected_model')==MODEL,'fixed full public base-only scope')
 require(set(pins.get('metadata',{}))==META and set(pins.get('immutable',{}))==META|{'records.run.json','frozen-artifacts.before.json','runtime-before.json'},'exact immutable metadata inventory')
 require(all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in pins['immutable'].values()),'actual immutable file pins')
 require(all(type(pins.get(k)) is int and pins[k]>0 for k in ('pid','pgid','start_ticks')) and isinstance(pins.get('argv'),list),'actual evaluated child identity')
 require(isinstance(pins.get('run_id'),str) and re.fullmatch('[0-9a-f]{64}',pins['run_id']),'actual new run id')
 require(all(Path(pins[k]).is_absolute() for k in ('run','source_root','split','work','snapshot_root','control_root','guard_path','runner_path','gate_path')),'explicit fresh native paths')
 binding_bytes=bounded_read(pins['metadata']['BINDING.json'],1024**2);require(sha(binding_bytes)==pins['immutable']['BINDING.json'],'pinned executed binding before writable setup')
 binding=json.loads(binding_bytes);require(all(binding[field]==pins[key] for field,key in [('source_root','source_root'),('split','split'),('work','work'),('out','run')]),'executed binding roots before writable setup')
 require(binding['source_experiment']=='V61' and binding['source_freeze_sha256']==pins['immutable']['source-freeze.json']==SOURCE,'exact V61 binding source before writable setup')
 PREPARATION=binding['preparation_sha256'];SERVICE=binding['service_sha256']
 require(all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in [PREPARATION,SERVICE]),'actual fresh preparation/service pins')
 protected=[Path(pins[k]).resolve() for k in ('run','source_root','split','work')]+[Path(MODEL_ROOT).resolve()]+[Path(p).resolve() for p in pins['metadata'].values()]
 writable=[Path(pins[k]).resolve() for k in ('snapshot_root','control_root')]
 require(all(not p.is_relative_to(q) and not q.is_relative_to(p) for p in writable for q in protected) and not writable[0].is_relative_to(writable[1]) and not writable[1].is_relative_to(writable[0]),'separate checkpoint output/control and protected inputs')
 require(pins['guard_path']==pins['metadata']['train_guard.py'] and pins['runner_path']==pins['metadata']['full_public.py'] and pins['gate_path']==pins['metadata']['entry.py'],'declared executable paths')
 require(pins['immutable']['candidate-config.json']==CONFIG and pins['immutable']['examples.jsonl']==CORPUS and pins['immutable']['questions.jsonl']==QUESTIONS and pins['immutable']['PREPARATION.json']==PREPARATION and pins['immutable']['SHARED_SERVICE.json']==SERVICE and pins['immutable']['train_guard.py']==GUARD,'unchanged public source inputs and current service')
 prefix=pins.get('private_prefix');require(isinstance(prefix,str) and prefix.startswith('experiments/goal096/') and '..' not in Path(prefix).parts and pins['run_id'] in prefix,'fresh private run-specific prefix')
 IDENTITY=pins;RUN_ID=pins['run_id'];RUNNER=pins['immutable']['full_public.py'];FREEZE=pins['immutable']['source-freeze.json'];BINDING=pins['immutable']['BINDING.json'];GATE=pins['immutable']['entry.py'];MANIFEST=pins['immutable']['records.run.json'];RUNTIME=pins['immutable']['runtime-before.json']

def immutable_pins():
 require(IDENTITY is not None,'checkpoint identity unbound');return IDENTITY['immutable']

def validate(payload,pins,questions,guards,terminal):
 require(IDENTITY==pins and pins['expected_questions']==len(questions)==1000,'bound public denominator')
 require(META|SAFE<=payload.keys() and set(payload)<=ALLOWED,'snapshot inventory')
 require(not TERMINAL&payload.keys() or terminal,'no early terminal artifacts')
 for name,expected in immutable_pins().items():require(sha(payload[name])==expected,'immutable '+name)
 launch,pf,pfr,run,before=(json.loads(payload[n]) for n in ['launch.json','preflight.json','preflight-result.json','records.run.json','frozen-artifacts.before.json'])
 require(all(launch[k]==pins[k] for k in ('pid','pgid','start_ticks','argv')),'actual launch identity')
 require(run['run_id']==RUN_ID==guards.digest({k:v for k,v in run.items() if k!='run_id'}),'actual manifest identity')
 model=run['model'];card=model['served'];contract=run['full_public'];binding=json.loads(payload['BINDING.json'])
 require(model['requested']==card['id']==MODEL and card['root']==MODEL_ROOT and card.get('parent') is None and model['revision']==model['tokenizer_revision']==REVISION,'base-only model identity')
 require(binding['status']=='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING' and binding['selected_model']==MODEL and binding['source_experiment']==pins['source_experiment']==contract['source_experiment'] and binding['source_freeze_sha256']==FREEZE,'actual source binding')
 require(all(binding[field]==pins[key] for field,key in [('source_root','source_root'),('split','split'),('work','work'),('out','run')]),'same source/raw/prepared/output roots')
 require(contract['runner_sha256']==RUNNER and contract['strict_guard_sha256']==GUARD and contract['infra_retry_passes']==2 and contract['inference_only'] is True and contract['sealed_binding_sha256']==BINDING and contract['server_max_num_seqs_declared']==48,'unchanged inference contract')
 require(pfr['status']=='passed' and type(pfr['returncode']) is int and pfr['returncode']==0 and pfr['stdout_sha256']==immutable_pins()['preflight.json']
  and pf['checked'] is True and pf['n']==1000 and pf['workers']==32 and pf['server_max_num_seqs_declared']==48 and pf['semantic_version']==38 and pf['source_freeze_sha256']==FREEZE and pf['preparation_sha256']==PREPARATION,'actual source-only preflight')
 runtime=json.loads(payload['runtime-before.json']);runtime_path=pins['run']+'/runtime-before.json';reduced={**before,'fixed':{k:v for k,v in before['fixed'].items() if k!=runtime_path}}
 require(reduced==pf['frozen_artifacts'] and before==contract['frozen_artifacts'] and before['fixed'][runtime_path]==RUNTIME and before['prepared_root']==pins['work'] and len(before['source'])==59 and len(before['prepared'])==56 and len(before['context_fingerprints'])==14,'actual frozen context metadata')
 require(runtime['stable']==contract['runtime'] and before['selected_model_alias']==MODEL and isinstance(before['entry_protected'],dict),'new entry snapshot and runtime')
 require(before['source']=={k:v for k,v in json.loads(payload['source-freeze.json']).items() if k.startswith('src/')} and run['config']==pf['config']==json.loads(payload['candidate-config.json']),'source/config binding')
 for name,item in binding['proofs'].items():require(pins['metadata'][name]==item['path'] and item['sha256']==sha(payload[name])==before['fixed'][item['path']],'same source proof bytes/paths')
 for name in ('questions.jsonl','examples.jsonl','full_public.py','entry.py','train_guard.py','runner_readiness.py','readonly_worker.py'):
  require(before['fixed'][pins['metadata'][name]]==sha(payload[name]),'same code/input bytes')
 check_model(json.loads(payload['MODEL_BEFORE_SERVICE.json']))
 prep=json.loads(payload['PREPARATION.json']);deps=json.loads(payload['PREPARATION_DEPENDENCIES.json']);full=json.loads(payload['FULL_GATE.json'])
 require(sha(payload['PREPARATION_DEPENDENCIES.json'])==DEPENDENCIES,'reviewed new27 dependency bytes')
 check_preparation(FREEZE,prep['preparation_dependencies'],prep,deps,sha(payload['FULL_GATE.json']))
 require(full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['source_freeze_sha256']==FREEZE and full['candidate_name']==pins['source_experiment'] and type(full['returncode']) is int and full['returncode']==0,'actual native full gate')
 require(before['prepared']==prep['prepared_files'] and before['source_inputs']=={str(Path(pins['split'])/n):pin for n,pin in prep['raw_inputs_sha256'].items() if n!='questions.jsonl'},'same raw/prepared inputs')
 require(run['questions']==[guards.digest(q) for q in questions],'original full question order')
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
 require(IDENTITY==pins,'unchanged checkpoint identity')
 path=Path(pins['gate_path']);require(sha(bounded_read(path,1024**2))==GATE,'reviewed public entry unchanged')
 spec=importlib.util.spec_from_file_location('checkpoint_public_entry',path);entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
 before=json.loads(bounded_read(Path(pins['run'])/'frozen-artifacts.before.json'));binding=json.loads(bounded_read(pins['metadata']['BINDING.json']))
 entry.BOUND=binding;entry.FIXED={Path(p):pin for p,pin in before['entry_protected'].items()}
 prep=json.loads(bounded_read(pins['metadata']['PREPARATION.json']));entry.check_runtime_inputs(SimpleNamespace(root=Path(pins['source_root']),split=Path(pins['split']),work=Path(pins['work'])),prep)
 guards.MODEL_ROOT=MODEL_ROOT;service=json.loads(bounded_read(pins['metadata']['SHARED_SERVICE.json']));observed=guards.process_observation(service)
 runtime=json.loads(bounded_read(Path(pins['run'])/'runtime-before.json'));require(observed==runtime['stable']['process'],'same live service only')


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

def stable_prefix(path):
 path=Path(path)
 if not path.exists():return b'',0
 before=path.stat(follow_symlinks=False)
 first=bounded_read(path,append_only=True);prefix,trimmed=complete_prefix(first)
 second=bounded_read(path,append_only=True);after=path.stat(follow_symlinks=False)
 require((before.st_dev,before.st_ino)==(after.st_dev,after.st_ino) and len(second)>=len(first)
         and second[:len(prefix)]==prefix,'journal_prefix_changed')
 return prefix,trimmed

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

def check_preparation(source,deps,preparation,dependency_proof,full_gate):
 require(source==SOURCE and len(deps)==27 and deps==preparation['preparation_dependencies']==dependency_proof,'all27 fresh actual preparation dependencies')
 require((preparation['source_freeze_sha256'],preparation['source_archive_sha256'],preparation['full_gate_sha256'],preparation['config_sha256'],preparation['cache_version'],preparation['semantic_version'])==(SOURCE,CAPSULE,full_gate,CONFIG,8,38),'same V61 native cold preparation identity')
 require(preparation['status']=='native_public_sources_prepared_no_inference' and preparation['cold'] is True and preparation['old_cache_adopted'] is False
  and preparation['source_before_after_unchanged'] is True and preparation['raw_before_after_unchanged'] is True
  and preparation['preparation_llm_calls']==preparation['model_calls']==preparation['question_payloads_decoded']==preparation['reference_files_opened']==0
  and preparation['metadata_cards_supplied'] is False,'fresh source-only preparation; no adoption or relabel')

def check_model(proof):
 require(proof['status']=='PINNED_BASE_VERIFIED_BEFORE_BASE_ONLY_SERVICE' and proof['revision']==REVISION and proof['model_root']==MODEL_ROOT and proof['selected_adapter'] is False,'actual pinned base-only model proof')
 require({n:v['sha256'] for n,v in proof['model_files'].items()}==MODEL_FILES and all(type(v['bytes']) is int and v['bytes']>0 for v in proof['model_files'].values()),'exact official seven base model filenames and hashes')
