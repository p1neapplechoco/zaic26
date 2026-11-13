"""Fictional terminal/archive/exit gates only; no public data or network."""
import copy, importlib.util, json
from pathlib import Path
import pytest
HERE=Path(__file__).parent
def load(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
parent=load(HERE.parent/'v60-public-backup-tools/test_capture.py','fictional_parent_terminal')
case=parent.case
@pytest.fixture
def terminal(case,tmp_path,monkeypatch):
 t=load(HERE/'terminal.py','terminal_under_test');c,g,pins,q,run,records,finish,inputs,checks=case;finish()
 receipt,blob=c.capture(pins,g,check_inputs=inputs);d=tmp_path/'download';d.mkdir()
 files={'checkpoint.tar.xz':blob,'receipt.json':c.canonical(receipt),'identity.json':c.canonical(pins)}
 verification=c.verify_archive(Path(receipt['archive']),receipt,tmp_path/'native-reopen',pins,q,g)
 files['archive-verification.json']=c.canonical(verification)
 manifest=dict(status='strict_inference_only_public_journal_prefix',files={n:dict(bytes=len(b),sha256=c.sha(b)) for n,b in files.items()},run_id=pins['run_id'],prefix_id=receipt['prefix_id'],official_or_owner_reference_answers_included=False,existing_frozen_R0_included=True,new_QA_rows=0,accuracy_measured=False,resume_policy='same_live_service_only_no_run_id_or_runtime_rewrite')
 files['ARTIFACT_MANIFEST.json']=c.canonical(manifest)
 for n,b in files.items():(d/n).write_bytes(b)
 upload=dict(status='uploaded_and_download_verified',private=True,all_files_redownloaded_and_sha256_verified=True,repo_id=t.REPO,repo_type='model',revision='a'*40,prefix='experiments/goal096/fictional/'+pins['run_id'],file_count=5,bytes=sum(map(len,files.values())),files={n:dict(bytes=len(b),sha256=c.sha(b)) for n,b in files.items()})
 b=dict(status='BOUND_V60_PUBLIC_TERMINAL',run_id=pins['run_id'],revision=upload['revision'],prefix=upload['prefix'],identity_sha256=c.sha(files['identity.json']))
 # Keep the inherited complete V60 fictional archive as the unchanged tail oracle.
 monkeypatch.setattr(t,'EXPERIMENT','V60')
 monkeypatch.setattr(t,'RUN_ID',pins['run_id']);monkeypatch.setattr(t,'SOURCE',pins['immutable']['source-freeze.json'])
 monkeypatch.setattr(t,'NATIVE_ROOT',str(run.parent));monkeypatch.setattr(t,'NATIVE_RUN',str(run))
 return t,c,d,upload,b,pins
def test_real_reviewed_archive_validator_and_unchanged_native_paths(terminal,tmp_path):
 t,c,d,u,b,p=terminal;before=(d/'identity.json').read_bytes();r=t.verify_downloaded(d,u,b,tmp_path/'actual',core=c)
 assert r['status']=='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE'
 assert (r['completed'],r['regular_members'],r['partial_tail_bytes'])==(1000,33,0)
 assert r['native_paths_rewritten'] is False and (d/'identity.json').read_bytes()==before
 assert r['reference_files_opened']==0 and r['scoring_authorized'] is False
@pytest.mark.parametrize('kind',['revision','tamper','missing_terminal','partial_tail','foreign_run','exclusions'])
def test_fail_closed_before_extract_or_scoring(terminal,tmp_path,kind):
 t,c,d,u,b,p=terminal
 if kind=='revision':u['revision']='b'*40
 if kind=='tamper':(d/'checkpoint.tar.xz').write_bytes(b'tampered')
 if kind=='missing_terminal':
  receipt=json.loads((d/'receipt.json').read_bytes());receipt['terminal_complete']=False
  data=c.canonical(receipt);(d/'receipt.json').write_bytes(data);u['files']['receipt.json']=dict(bytes=len(data),sha256=c.sha(data));u['bytes']=sum(v['bytes'] for v in u['files'].values())
 if kind in {'partial_tail','exclusions'}:b['excluded_ids']=['fictional-0'] if kind=='exclusions' else [];b['partial_tail_bytes']=1 if kind=='partial_tail' else 0
 if kind=='foreign_run':b['run_id']='c'*64
 with pytest.raises((ValueError,RuntimeError)):t.verify_downloaded(d,u,b,tmp_path/'actual',core=c)
 assert not (tmp_path/'actual').exists()
def exit_case(t,tmp_path):
 p=dict(pid=123,pgid=120,start_ticks=456,argv=['/eval/python','runner'],mode='inference',supervisor_sha256=t.SUPERVISOR,commands_sha256='d'*64,started_utc='fictional')
 paths={n:tmp_path/n for n in ['inference-process.json','inference-result.json','inference.stdout','inference.stderr','supervise.py','DEPLOY_COMMANDS.json']}
 paths['inference.stdout'].write_bytes(b'finished\n');paths['inference.stderr'].write_bytes(b'');paths['supervise.py'].write_bytes(b'fictional supervisor');paths['DEPLOY_COMMANDS.json'].write_bytes(b'fictional commands')
 p['supervisor_sha256']=t.sha(paths['supervise.py']);p['commands_sha256']=t.sha(paths['DEPLOY_COMMANDS.json'])
 paths['inference-process.json'].write_text(json.dumps(p));paths['inference-result.json'].write_text(json.dumps({**p,'returncode':0,'status':'passed','finished_utc':'later','stdout_sha256':t.sha(paths['inference.stdout']),'stderr_sha256':t.sha(paths['inference.stderr'])}))
 proof=dict(status='PASS_ROOT_NATIVE_PUBLIC_EXIT_AUDIT',run_id=t.RUN_ID,identity_sha256='e'*64,closure_sha256='f'*64,files={n:dict(path=str(path),bytes=path.stat().st_size,sha256=t.sha(path)) for n,path in paths.items()})
 closure=dict(run_id=t.RUN_ID,identity_sha256='e'*64,process=copy.deepcopy(p))
 return proof,closure,paths
@pytest.mark.parametrize('kind',['ok','null_rc','bool_rc','wrong_pid','log_tamper','wrong_supervisor','archived_commands'])
def test_actual_exit_and_log_join_required(tmp_path,monkeypatch,kind):
 t=load(HERE/'terminal.py','exit_under_test');proof,closure,paths=exit_case(t,tmp_path);monkeypatch.setattr(t,'SUPERVISOR',proof['files']['supervise.py']['sha256'])
 if kind in {'null_rc','bool_rc','wrong_pid'}:
  r=json.loads(paths['inference-result.json'].read_bytes());r['returncode']=None if kind=='null_rc' else False if kind=='bool_rc' else 0
  if kind=='wrong_pid':r['pid']+=1
  paths['inference-result.json'].write_text(json.dumps(r));proof['files']['inference-result.json'].update(bytes=paths['inference-result.json'].stat().st_size,sha256=t.sha(paths['inference-result.json']))
 if kind=='log_tamper':paths['inference.stdout'].write_bytes(b'changed')
 if kind=='wrong_supervisor':monkeypatch.setattr(t,'SUPERVISOR','0'*64)
 if kind=='archived_commands':closure['process']['commands_sha256']='0'*64
 if kind=='ok':assert t.verify_exit(proof,closure,'f'*64)['returncode']==0
 else:
  with pytest.raises(ValueError):t.verify_exit(proof,closure,'f'*64)
def test_scoring_stays_closed_without_explicit_clearance(tmp_path):
 t=load(HERE/'terminal.py','score_under_test')
 with pytest.raises(ValueError,match='explicit'):
  t.score(tmp_path,'0'*64,tmp_path/'missing-exit','1'*64,tmp_path/'never-open-reference',tmp_path/'score.json',False)
def test_authorization_flag_cannot_replace_exit_proof(tmp_path,monkeypatch):
 t=load(HERE/'terminal.py','missing_exit_under_test');monkeypatch.setattr(t,'HERE',tmp_path)
 directory=tmp_path/'outputs/closed';directory.mkdir(parents=True);p=directory/'ROOT_DOWNLOAD_VERIFICATION.json';p.write_text('{}')
 with pytest.raises(ValueError,match='bounded regular'):
  t.score(directory,t.sha(p),tmp_path/'missing-exit','1'*64,tmp_path/'never-open-reference',tmp_path/'outputs/score.json',True)
 assert not (tmp_path/'outputs/score.json').exists()
def test_stock_official_compare_unchanged_on_fictional_values(monkeypatch):
 import sys,types
 t=load(HERE/'terminal.py','stock_scorer_under_test');e=t.load(t.EVALUATOR,t.EVALUATOR_PIN,'src.evaluator')
 package=types.ModuleType('src');package.__path__=[];monkeypatch.setitem(sys.modules,'src',package);monkeypatch.setitem(sys.modules,'src.evaluator',e)
 s=t.load(t.SCORER,t.SCORER_PIN,'official_fictional_scorer');q=[dict(id=str(i),business_id='invented') for i in range(3)]
 refs=[dict(id=str(i),type='boolean',answer=True) for i in range(3)]
 preds=[dict(id='0',type='boolean',answer=True),dict(id='1',type='boolean',answer=False),dict(id='2',type='abstain')]
 r=s.compare(preds,refs,q,scope='all')
 assert s.score_single_prediction is e.score_single_prediction and r['all']==dict(n=3,correct=1,wrong=1,abstain=1,PA=0.0)
