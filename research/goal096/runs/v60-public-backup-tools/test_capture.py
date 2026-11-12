"""Inherited executed-prefix controls with a fresh fictional source identity."""
import copy,hashlib,importlib.util,json,tarfile
from pathlib import Path
import pytest
HERE=Path(__file__).parent
def load(name):
 s=importlib.util.spec_from_file_location('fictional_backup_'+name,HERE/(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def encoded(rows):return b''.join((json.dumps(r,ensure_ascii=False,default=str,allow_nan=False)+'\n').encode() for r in rows)
@pytest.fixture
def case(tmp_path,monkeypatch):
 c=load('core');g=c.load_guards(HERE.parent/'v59-public-native-tools/train_guard.py');base=tmp_path/'base';base.mkdir();run=base/'run';run.mkdir()
 q=[dict(id=f'fictional-{i}',business_id=f'shop_{i%14}',question=f'Invented request{i}',as_of_date='2042-05-14') for i in range(1000)]
 payload={n:b'{}\n' for n in c.META};payload['questions.jsonl']=encoded(q);payload['examples.jsonl']=b'[]\n';cfg={'fictional':True};payload['candidate-config.json']=c.canonical(cfg)+b'\n'
 source={f'src/fictional_{i}.py':'a'*64 for i in range(59)};payload['source-freeze.json']=c.canonical(source)+b'\n';metadata={n:str(base/n) for n in c.META}
 payload['full_public.py']=b'fictional runner';payload['entry.py']=b'fictional entry';payload['train_guard.py']=(HERE.parent/'v59-public-native-tools/train_guard.py').read_bytes()
 deps={f'src/dep_{i}':'c'*64 for i in range(27)};prep=dict(preparation_dependencies=deps,prepared_files={f'db/fictional_{i}':'b'*64 for i in range(56)},raw_inputs_sha256={f'data/raw_{i}':'c'*64 for i in range(96)})
 payload['PREPARATION.json']=c.canonical(prep)+b'\n';freeze=c.sha(payload['source-freeze.json']);prep_pin=c.sha(payload['PREPARATION.json'])
 payload['PREPARATION_COMPATIBILITY.json']=c.canonical(dict(status='EXACT_27_PREPARATION_DEPENDENCY_COMPATIBILITY',candidate_source_freeze_sha256=freeze,preparation_sha256=prep_pin,preparation_relabelled=False,dependencies=deps))+b'\n'
 payload['FULL_GATE.json']=c.canonical(dict(status='PASS_NATIVE_FULL_CPU_GATE',candidate_name='V60',source_freeze_sha256=freeze,returncode=0))+b'\n'
 proof_names=['source-freeze.json','candidate-config.json','raw-input-freeze.json','PREPARATION.json','PREPARATION_COMPATIBILITY.json','FULL_GATE.json','SHARED_SERVICE.json','MODEL_CARDS.json','MODEL_AND_ADAPTER_BEFORE_SERVICE.json','EVALUATION_RUNTIME.json']
 # Add the original raw manifest proof slot to this completely fabricated metadata.
 payload['BINDING.json']=c.canonical(dict(status='ACTUAL_PUBLIC_SOURCE_INFERENCE_ONLY_BINDING',source_experiment='V60',source_freeze_sha256=freeze,selected_model=c.MODEL,source_root=str(base/'source'),split=str(base/'split'),work=str(base/'work'),out=str(run),proofs={n:dict(path=metadata[n],sha256=c.sha(payload[n])) for n in proof_names}))+b'\n'
 process=dict(pid=123,pgid=123,start_ticks=456,state='S',exited=False);launch={k:process[k] for k in ('pid','pgid','start_ticks')};launch['argv']=['fictional'];payload['launch.json']=c.canonical(launch)+b'\n'
 runtime={'stable':{'process':{'pid':777,'start_ticks':888},'served':{'root':c.MODEL_ROOT}}};payload['runtime-before.json']=c.canonical(runtime)+b'\n'
 for attr,n in [('CONFIG','candidate-config.json'),('QUESTIONS','questions.jsonl'),('CORPUS','examples.jsonl'),('PREPARATION','PREPARATION.json'),('SERVICE','SHARED_SERVICE.json')]:monkeypatch.setattr(c,attr,c.sha(payload[n]))
 before=dict(source=source,prepared_root=str(base/'work'),prepared=prep['prepared_files'],context_fingerprints={f'shop_{i}':{} for i in range(14)},fixed={metadata[n]:c.sha(payload[n]) for n in proof_names+['questions.jsonl','examples.jsonl','full_public.py','entry.py','train_guard.py','runner_readiness.py','readonly_worker.py','BINDING.json']},source_inputs={str(base/'split'/n):pin for n,pin in prep['raw_inputs_sha256'].items()},entry_protected={'fictional_path':'d'*64},selected_model_alias=c.MODEL)
 before['fixed'][str(run/'runtime-before.json')]=c.sha(payload['runtime-before.json'])
 pf=dict(checked=True,n=1000,workers=32,server_max_num_seqs_declared=48,semantic_version=36,source_freeze_sha256=freeze,preparation_sha256=prep_pin,frozen_artifacts={**before,'fixed':{k:v for k,v in before['fixed'].items() if k!=str(run/'runtime-before.json')}},config=cfg)
 payload['preflight.json']=c.canonical(pf)+b'\n';payload['preflight-result.json']=c.canonical(dict(status='passed',returncode=0,stdout_sha256=c.sha(payload['preflight.json'])))+b'\n'
 contract=dict(runner_sha256=c.sha(payload['full_public.py']),strict_guard_sha256=c.GUARD,infra_retry_passes=2,inference_only=True,sealed_binding_sha256=c.sha(payload['BINDING.json']),server_max_num_seqs_declared=48,frozen_artifacts=before,runtime=runtime['stable'],source_experiment='V60')
 model=dict(requested=c.MODEL,served={'id':c.MODEL,'root':c.MODEL_ROOT,'parent':None},revision=c.REVISION,tokenizer_revision=c.REVISION)
 identity=dict(model=model,full_public=contract,config=cfg,questions=[g.digest(x) for x in q]);identity['run_id']=g.digest(identity);payload['records.run.json']=c.canonical(identity)+b'\n';payload['frozen-artifacts.before.json']=c.canonical(before)+b'\n'
 pins=dict(status='BOUND_PUBLIC1000_PROGRESS_IDENTITY',source_experiment='V60',selected_model=c.MODEL,**launch,run_id=identity['run_id'],expected_questions=1000,metadata=metadata,run=str(run),source_root=str(base/'source'),split=str(base/'split'),work=str(base/'work'),runner_path=metadata['full_public.py'],gate_path=metadata['entry.py'],guard_path=metadata['train_guard.py'],snapshot_root=str(base/'snapshots'),control_root=str(base/'control'),private_prefix='experiments/goal096/fictional/'+identity['run_id'],immutable={n:c.sha(payload[n]) for n in c.META|{'records.run.json','frozen-artifacts.before.json','runtime-before.json'}})
 for n,b in payload.items():
  path=run/n if n in c.SAFE else Path(metadata[n]);path.write_bytes(b)
 c.configure(pins)
 records=[{**x,'run_id':c.RUN_ID,'data_version':'8:36','question_hash':g.digest(x),'status':'semantic_abstention','prediction':None,'samples':[]} for x in q];(run/'attempt-records.jsonl').write_bytes(encoded(records[:3])+b'{"partial":')
 monkeypatch.setattr(c,'observe_process',lambda _pins:copy.deepcopy(process));checks=[]
 def inputs(*_args):checks.append(None)
 def finish():
  body=encoded(records);(run/'attempt-records.jsonl').write_bytes(body);(run/'records.jsonl').write_bytes(body);submission=encoded([{'id':x['id'],'type':'abstain'} for x in q]);(run/'submission.jsonl').write_bytes(submission)
  metrics=dict(run_id=c.RUN_ID,n=1000,expected_questions=1000,strict_terminal_journal_verified=True,inference_reference_blind=True,all_terminal_noninfra=True,frozen_artifacts_unchanged=True,manifest_sha256=c.MANIFEST,records_sha256=c.sha(body),submission_sha256=c.sha(submission),record_attempts=1000,statuses={'semantic_abstention':1000},historical_infrastructure_records=0)
  for n,b in [('metrics.json',c.canonical(metrics)),('frozen-artifacts.after.json',c.canonical({'unchanged':True,**before})),('runtime-after.json',c.canonical(runtime))]:(run/n).write_bytes(b+b'\n')
  process.update(state='absent',exited=True)
 return c,g,pins,q,run,records,finish,inputs,checks

def test_live_prefix_snapshot_and_offline_reopen(case,tmp_path):
 c,g,pins,q,run,records,finish,inputs,checks=case
 receipt,blob=c.capture(pins,g,check_inputs=inputs)
 assert receipt['completed_cases']==receipt['observed_cases']==3 and not receipt['terminal_complete'] and len(checks)==2
 result=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'verified',pins,q,g)
 assert result['status']=='checkpoint_verified' and not any((tmp_path/'verified'/n).exists() for n in c.TERMINAL)
 assert c.rows((tmp_path/'verified/attempt-records.jsonl').read_bytes())==records[:3]
 assert (run/'attempt-records.jsonl').read_bytes().endswith(b'{"partial":')

def test_terminal_snapshot_requires_no_scoring_artifacts(case,tmp_path):
 c,g,pins,q,run,records,finish,inputs,checks=case;finish()
 receipt,blob=c.capture(pins,g,check_inputs=inputs)
 assert receipt['completed_cases']==1000 and receipt['terminal_complete']
 result=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'verified',pins,q,g)
 assert result['status']=='terminal_backup_verified'
 assert not (tmp_path/'verified/evaluation.json').exists()

@pytest.mark.parametrize('change',['identity','question_hash','gold','terminal_replacement'])
def test_bad_prefix_rejected_before_archive(case,change):
 c,g,pins,q,run,records,finish,inputs,checks=case;r=copy.deepcopy(records[0])
 if change=='identity':r['run_id']='f'*64
 elif change=='question_hash':r['question_hash']='f'*64
 elif change=='gold':r['gold']={}
 data=encoded([r,r] if change=='terminal_replacement' else [r]);(run/'attempt-records.jsonl').write_bytes(data)
 with pytest.raises(RuntimeError):c.capture(pins,g,check_inputs=inputs)
 assert not Path(pins['snapshot_root']).exists()

def test_actual_input_drift_blocks_checkpoint(case):
 c,g,pins,q,run,records,finish,inputs,checks=case
 def drift(*_args):
  inputs()
  if len(checks)==2:raise ValueError('actual_input_changed')
 with pytest.raises(ValueError,match='actual_input_changed'):c.capture(pins,g,check_inputs=drift)
 assert not Path(pins['snapshot_root']).exists()

def test_missing_final_metrics_keeps_exited_snapshot_incomplete(case):
 c,g,pins,q,run,records,finish,inputs,checks=case;finish();(run/'metrics.json').unlink()
 receipt,_=c.capture(pins,g,check_inputs=inputs)
 assert receipt['completed_cases']==1000 and receipt['process_exited'] and not receipt['terminal_complete']

def test_progress_trigger_counts_terminal_ids_not_infrastructure(case):
 c,g,pins,q,run,records,finish,inputs,checks=case;w=load('watch');r=copy.deepcopy(records[-1]);r.update(status='llm_error',error='TimeoutError: fictional',prediction=None)
 (run/'attempt-records.jsonl').write_bytes(encoded(records[:3]+[r]))
 assert w.progress(c,pins,g)==(3,False)
 receipt,_=c.capture(pins,g,check_inputs=inputs)
 assert receipt['completed_cases']==3 and receipt['observed_cases']==4

@pytest.mark.parametrize('completed,previous,exited,expected',[(0,-1,False,False),(19,-1,False,False),(20,-1,False,True),(69,20,False,False),(70,20,False,True),(122,122,True,True)])
def test_every100_and_exit_trigger(completed,previous,exited,expected):assert load('watch').due(completed,previous,exited) is expected

@pytest.mark.parametrize('kind',['verified','private_false','first_upload_failed'])
def test_private_upload_protocol_without_any_network(case,tmp_path,monkeypatch,kind):
 from types import SimpleNamespace
 c,g,pins,q,run_dir,records,finish,inputs,checks=case;w=load('watch');receipt,blob=c.capture(pins,g,check_inputs=inputs)
 monkeypatch.setenv('HF_TOKEN','unit-test-secret-value');calls=[]
 def runner(argv,**kw):
  config=Path(argv[-1]);cfg=json.loads(config.read_bytes());calls.append(cfg['prefix'])
  assert 'unit-test-secret-value' not in config.read_text() and 'unit-test-secret-value' not in repr(argv)
  assert kw['env']['HF_TOKEN']=='unit-test-secret-value' and kw['env']['HF_HUB_OFFLINE']=='0'
  if kind=='first_upload_failed' and len(calls)==1:return SimpleNamespace(returncode=1)
  stage=Path(cfg['stage']);files=json.loads((stage/'ARTIFACT_MANIFEST.json').read_bytes())['files']
  result=dict(status='uploaded_and_download_verified',private=kind!='private_false',all_files_redownloaded_and_sha256_verified=True,prefix=cfg['prefix'],files=files,revision='fictional_revision')
  (config.parent/'HF_UPLOAD_RECEIPT.json').write_text(json.dumps(result));return SimpleNamespace(returncode=0)
 control=tmp_path/'control'
 if kind=='private_false':
  with pytest.raises(ValueError,match='private_checkpoint_receipt_differs'):w.verified_upload(c,receipt,blob,pins,g,control,'experiments/goal096/fictional',uploader=lambda *a,**kw:w.upload(*a,**kw,run=runner))
 else:
  result=w.verified_upload(c,receipt,blob,pins,g,control,'experiments/goal096/fictional',uploader=lambda *a,**kw:w.upload(*a,**kw,run=runner))
  assert result['archive_sha256']==receipt['sha256'] and len(calls)==(2 if kind=='first_upload_failed' else 1) and len(set(calls))==len(calls)
 for path in control.rglob('*'):
  if path.is_file():assert b'unit-test-secret-value' not in path.read_bytes()

def test_archive_path_traversal_rejected_before_extraction(tmp_path):
 from io import BytesIO
 c=load('core');p=tmp_path/'bad.tar.xz'
 with tarfile.open(p,'w:xz') as t:
  m=tarfile.TarInfo('../escape');m.size=1;t.addfile(m,BytesIO(b'x'))
 receipt={'bytes':p.stat().st_size,'sha256':c.sha(p.read_bytes())}
 with pytest.raises(ValueError,match='safe_archive_member'):c.verify_archive(p,receipt,tmp_path/'out',{},[],None)
 assert not (tmp_path/'out').exists()

def test_corrupted_capture_archive_fails_before_private_upload(case,tmp_path):
 c,g,pins,q,run,records,finish,inputs,checks=case;w=load('watch');receipt,blob=c.capture(pins,g,check_inputs=inputs)
 Path(receipt['archive']).write_bytes(blob[:-1]+b'x');calls=[]
 with pytest.raises(ValueError,match='archive_digest'):
  w.verified_upload(c,receipt,blob,pins,g,tmp_path/'control','experiments/goal096/fictional',uploader=lambda *a,**kw:calls.append(None))
 assert not calls


@pytest.mark.parametrize('field,root_field',[('snapshot_root','source_root'),('control_root','split'),('snapshot_root','work'),('control_root','run')])
def test_writable_checkpoint_roots_cannot_overlap_protected_inputs(case,field,root_field):
 c,g,pins,*_=case;bad=copy.deepcopy(pins);bad[field]=pins[root_field]+'/forbidden-checkpoint'
 with pytest.raises(ValueError):c.configure(bad)

def test_descriptive_source_root_must_equal_original_executed_binding(case):
 c,g,pins,q,run,records,*_=case;bad=copy.deepcopy(pins);bad['source_root']=str(Path(pins['source_root']).with_name('other-source'))
 # Independently exercise the capture guard even for an already configured caller.
 c.IDENTITY=bad
 payload={n:Path(p).read_bytes() for n,p in bad['metadata'].items()}
 for n in ['records.run.json','frozen-artifacts.before.json','runtime-before.json']:payload[n]=(run/n).read_bytes()
 payload['attempt-records.jsonl']=payload['records.jsonl']=encoded(records[:3])
 with pytest.raises(ValueError,match='same source/raw/prepared/output roots'):c.validate(payload,bad,q,g,False)

def test_executed_binding_roots_are_joined_before_any_control_directory_write(case):
 c,g,pins,*_=case;bad=copy.deepcopy(pins);real_source=Path(pins['source_root']);bad['source_root']=str(real_source.with_name('wrong-source'));control=real_source/'src/agent/forbidden-control';bad['control_root']=str(control)
 assert not control.exists()
 with pytest.raises(ValueError,match='executed binding roots before writable setup'):
  c.configure(bad)
  control.mkdir(parents=True)
 assert not control.exists()

