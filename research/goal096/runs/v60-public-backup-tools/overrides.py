"""Identity-only replacement functions; assembled with the executed prefix core."""

def configure(pins):
 global IDENTITY,RUN_ID,RUNNER,FREEZE,BINDING,GATE,MANIFEST,RUNTIME
 require(pins.get('status')=='BOUND_PUBLIC1000_PROGRESS_IDENTITY' and pins.get('source_experiment') in {'V59','V60'},'actual fresh public identity required')
 require(pins.get('expected_questions')==1000 and pins.get('selected_model')==MODEL,'fixed full public base-only scope')
 require(set(pins.get('metadata',{}))==META and set(pins.get('immutable',{}))==META|{'records.run.json','frozen-artifacts.before.json','runtime-before.json'},'exact immutable metadata inventory')
 require(all(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) for v in pins['immutable'].values()),'actual immutable file pins')
 require(all(type(pins.get(k)) is int and pins[k]>0 for k in ('pid','pgid','start_ticks')) and isinstance(pins.get('argv'),list),'actual evaluated child identity')
 require(isinstance(pins.get('run_id'),str) and re.fullmatch('[0-9a-f]{64}',pins['run_id']),'actual new run id')
 require(all(Path(pins[k]).is_absolute() for k in ('run','source_root','split','work','snapshot_root','control_root','guard_path','runner_path','gate_path')),'explicit fresh native paths')
 binding_bytes=bounded_read(pins['metadata']['BINDING.json'],1024**2);require(sha(binding_bytes)==pins['immutable']['BINDING.json'],'pinned executed binding before writable setup')
 binding=json.loads(binding_bytes);require(all(binding[field]==pins[key] for field,key in [('source_root','source_root'),('split','split'),('work','work'),('out','run')]),'executed binding roots before writable setup')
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
  and pf['checked'] is True and pf['n']==1000 and pf['workers']==32 and pf['server_max_num_seqs_declared']==48 and pf['semantic_version']==36 and pf['source_freeze_sha256']==FREEZE and pf['preparation_sha256']==PREPARATION,'actual source-only preflight')
 runtime=json.loads(payload['runtime-before.json']);runtime_path=pins['run']+'/runtime-before.json';reduced={**before,'fixed':{k:v for k,v in before['fixed'].items() if k!=runtime_path}}
 require(reduced==pf['frozen_artifacts'] and before==contract['frozen_artifacts'] and before['fixed'][runtime_path]==RUNTIME and before['prepared_root']==pins['work'] and len(before['source'])==59 and len(before['prepared'])==56 and len(before['context_fingerprints'])==14,'actual frozen context metadata')
 require(runtime['stable']==contract['runtime'] and before['selected_model_alias']==MODEL and isinstance(before['entry_protected'],dict),'new entry snapshot and runtime')
 require(before['source']=={k:v for k,v in json.loads(payload['source-freeze.json']).items() if k.startswith('src/')} and run['config']==pf['config']==json.loads(payload['candidate-config.json']),'source/config binding')
 for name,item in binding['proofs'].items():require(pins['metadata'][name]==item['path'] and item['sha256']==sha(payload[name])==before['fixed'][item['path']],'same source proof bytes/paths')
 for name in ('questions.jsonl','examples.jsonl','full_public.py','entry.py','train_guard.py','runner_readiness.py','readonly_worker.py'):
  require(before['fixed'][pins['metadata'][name]]==sha(payload[name]),'same code/input bytes')
 prep=json.loads(payload['PREPARATION.json']);compat=json.loads(payload['PREPARATION_COMPATIBILITY.json']);full=json.loads(payload['FULL_GATE.json'])
 require(compat['status']=='EXACT_27_PREPARATION_DEPENDENCY_COMPATIBILITY' and compat['candidate_source_freeze_sha256']==FREEZE and compat['preparation_sha256']==PREPARATION and compat['preparation_relabelled'] is False and compat['dependencies']==prep['preparation_dependencies'],'honest existing-context compatibility')
 require(full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['source_freeze_sha256']==FREEZE and full['candidate_name']==pins['source_experiment'] and type(full['returncode']) is int and full['returncode']==0,'actual native full gate')
 require(before['prepared']==prep['prepared_files'] and before['source_inputs']=={str(Path(pins['split'])/n):pin for n,pin in prep['raw_inputs_sha256'].items() if n!='questions.jsonl'},'same raw/prepared inputs')
 require(run['questions']==[guards.digest(q) for q in questions],'original full question order')
 # EXECUTED_JOURNAL_AND_TERMINAL_TAIL

def actual_inputs(pins,guards):
 require(IDENTITY==pins,'unchanged checkpoint identity')
 path=Path(pins['gate_path']);require(sha(bounded_read(path,1024**2))==GATE,'reviewed public entry unchanged')
 spec=importlib.util.spec_from_file_location('checkpoint_public_entry',path);entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
 before=json.loads(bounded_read(Path(pins['run'])/'frozen-artifacts.before.json'));binding=json.loads(bounded_read(pins['metadata']['BINDING.json']))
 entry.BOUND=binding;entry.FIXED={Path(p):pin for p,pin in before['entry_protected'].items()}
 prep=json.loads(bounded_read(pins['metadata']['PREPARATION.json']));entry.check_runtime_inputs(SimpleNamespace(root=Path(pins['source_root']),split=Path(pins['split']),work=Path(pins['work'])),prep)
 guards.MODEL_ROOT=MODEL_ROOT;service=json.loads(bounded_read(pins['metadata']['SHARED_SERVICE.json']));observed=guards.process_observation(service)
 runtime=json.loads(bounded_read(Path(pins['run'])/'runtime-before.json'));require(observed==runtime['stable']['process'],'same live service only')
