"""Fictional3000-case snapshots; metadata pins only, no actual label/model access."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import importlib.util,json,tarfile
import pytest
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[4]
spec=importlib.util.spec_from_file_location('train_backup_test_core',HERE/'core.py');c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
g=c.load_guards(HERE.parent/'train-evaluation-tools/full_train.py')
j=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True).encode()
jl=lambda xs:b''.join(j(x)+b'\n' for x in xs)

@pytest.fixture
def example(tmp_path):
 pf=json.loads((HERE.parent/'train-native-preparation/preflight.json').read_text())
 splits=json.loads((ROOT/'src/plan/splits.json').read_text())
 questions=[{'id':f'fictional_{n}','business_id':splits['dev'][n%20] if n<1897 else splits['holdout'][(n-1897)%10],'question':f'Fictional count {n}?','as_of_date':'2054-05-31'} for n in range(3000)]
 commands=json.loads((HERE.parent/'train-evaluation-tools/COMMANDS.json').read_text())['inference_argv']
 value=lambda k:commands[commands.index(k)+1]
 pins={'pid':12345,'pgid':12345,'start_ticks':999,'argv':commands,'source_freeze_sha256':c.FREEZE,'config_sha256':c.CONFIG,'raw_manifest_sha256':c.RAW,
 'source_root':value('--root'),'split':value('--split'),'work':value('--work'),'run':value('--out'),'reference':value('--reference'),'raw_manifest':value('--raw-manifest')}
 pins['metadata']={'launch.json':'/marimo/future/inference-launch.json','preflight.json':'/marimo/future/preflight.json',
 'source-freeze.json':pins['source_root']+'/research/v45-goal/source-freeze.json','candidate-config.json':pins['source_root']+'/research/v45-goal/candidate-config.json',
 'preparation.json':pins['work']+'/preparation.json','service-launch.json':value('--service-receipt'),'splits.json':pins['source_root']+'/src/plan/splits.json'}
 freeze=(ROOT/'research/v45-goal/source-freeze.json').read_bytes();config=(ROOT/'research/v45-goal/candidate-config.json').read_bytes();assert c.sha(freeze)==c.FREEZE and c.sha(config)==c.CONFIG
 service=(ROOT/'research/goal096/runs/v48/paired-root-verification/files/service-launch.json').read_bytes() if (ROOT/'research/goal096/runs/v48/paired-root-verification/files/service-launch.json').exists() else b'{}\n'
 prep={'source':c.FREEZE,'config':c.CONFIG,'raw_freeze':c.RAW,'failed':{},'prepared_files':pf['frozen_artifacts']['prepared'],'preparation_llm_calls':0,'metadata_cards_supplied':False}
 pf['preparation_receipt_sha256']=c.sha(j(prep));pf['frozen_artifacts']['fixed'][pins['metadata']['preparation.json']]=c.sha(j(prep))
 pf['frozen_artifacts']['fixed'][pins['metadata']['service-launch.json']]=c.sha(service)
 pins['preflight_sha256']=c.sha(j(pf));pins['preflight_frozen_artifacts']=deepcopy(pf['frozen_artifacts'])
 launch={k:pins[k] for k in ['pid','pgid','start_ticks','argv']};pins['launch_sha256']=c.sha(j(launch))
 card={'id':c.MODEL,'root':'google/gemma-4-12B-it','parent':None};runtime={'stable':{'served':card}}
 before=deepcopy(pf['frozen_artifacts']);before['fixed'][pins['run']+'/runtime-before.json']=c.sha(j(runtime))
 contract={'runner_sha256':c.RUNNER,'scorer_sha256':c.SCORER,'source_freeze_sha256':c.FREEZE,'raw_manifest_sha256':c.RAW,'questions_sha256':c.QUESTIONS,'reference_sha256':c.ANSWERS,
 'official_references_used_only_after_all_3000_records':True,'strict_journal_before_labels':True,'preparation_llm_calls':0,'optimizer_updates':0,'infra_retry_passes':2,
 'root_path':pins['source_root'],'split_path':pins['split'],'work_path':pins['work'],'reference_path':pins['reference'],'raw_manifest_path':pins['raw_manifest'],'frozen_artifacts':before,'runtime':runtime['stable']}
 manifest={'config':json.loads(config),'examples':c.CORPUS,'questions':[g.digest(q) for q in questions],'full_train':contract,'model':{'requested':c.MODEL,'served':card,'revision':c.REVISION,'tokenizer_revision':c.REVISION}}
 manifest['run_id']=g.digest(manifest);pins['run_id']=manifest['run_id'];pins['manifest_sha256']=c.sha(j(manifest))
 records=[{**q,'status':'agree','prediction':{'type':'number','answer':1},'samples':[],'data_version':'8:36','run_id':pins['run_id'],'question_hash':g.digest(q)} for q in questions]
 payload={'launch.json':j(launch),'preflight.json':j(pf),'source-freeze.json':freeze,'candidate-config.json':config,'preparation.json':j(prep),'service-launch.json':service,'splits.json':(ROOT/'src/plan/splits.json').read_bytes(),
 'records.run.json':j(manifest),'runtime-before.json':j(runtime),'frozen-artifacts.before.json':j(before),'attempt-records.jsonl':jl(records),'records.jsonl':jl(records)}
 def terminal(f):
  f.update({'scored.jsonl':jl([{'id':r['id'],'score':1} for r in records]),'submission.jsonl':jl([{'id':r['id'],**r['prediction']} for r in records]),'runtime-after.json':j(runtime),'frozen-artifacts.after.json':j({**before,'unchanged':True}),'evaluation-oracle-freeze.json':j({'unchanged':True,'before':{pins['reference']:c.ANSWERS},'after':{pins['reference']:c.ANSWERS}})})
  metrics={'run_id':pins['run_id'],'expected_questions':3000,'all':{'n':3000},'strict_terminal_journal_verified':True,'inference_reference_blind':True,'frozen_artifacts_unchanged':True,
  'manifest_sha256':pins['manifest_sha256'],'records_sha256':c.sha(f['records.jsonl']),'submission_sha256':c.sha(f['submission.jsonl']),'record_attempts':3000,'statuses':{'agree':3000},'historical_infrastructure_records':0}
  f['metrics.json']=j(metrics);f['terminal-pins.json']=j({n:c.sha(f[n]) for n in g.TERMINAL_FILES});return f
 def archive(f,done=False,extra=None):
  snap={'snapshot_id':'1'*32,'study_id':pins['run_id'],'completed_cases':len(c.rows(f['records.jsonl'])),'total_cases':3000,'terminal_complete':done,'process_exited':done,'pins_sha256':c.sha(c.canonical(pins)),
  'process':{'pid':pins['pid'],'pgid':pins['pgid'],'start_ticks':pins['start_ticks'],'exited':done},'reference_opened':False,'score_computed':False,
  'files':{n:{'bytes':len(b),'sha256':c.sha(b)} for n,b in f.items()}}
  path=tmp_path/'checkpoint.tar.xz'
  with tarfile.open(path,'w:xz') as tar:
   for name,b in {**f,'manifest.json':j(snap)}.items():
    member=tarfile.TarInfo(name);member.size=len(b);tar.addfile(member,BytesIO(b))
   if extra:tar.addfile(extra)
  receipt={k:snap[k] for k in ['snapshot_id','study_id','completed_cases','total_cases','terminal_complete','process_exited','pins_sha256']};receipt.update(bytes=path.stat().st_size,sha256=c.sha(path.read_bytes()))
  return path,receipt
 return pins,questions,records,payload,terminal,archive


def test_progress_and_terminal_validate_actual_train_pf_schema(example,tmp_path):
 pins,q,records,f,terminal,archive=example
 assert 'workers' not in json.loads(f['preflight.json']) and 'semantic_version' not in json.loads(f['preflight.json'])
 for done in [False,True]:
  payload=terminal(deepcopy(f)) if done else deepcopy(f)
  path,r=archive(payload,done);out=c.verify_archive(path,r,tmp_path/str(done),pins,q,g)
  assert out['completed_cases']==3000 and out['terminal_complete'] is done

@pytest.mark.parametrize('fault',['second_terminal','foreign_version','foreign_context','canonical_order','partial','early_labels','runtime_extra','launch_bytes','source','reference_name'])
def test_tamper_rejected_before_extraction(example,tmp_path,fault):
 pins,q,records,f,terminal,archive=example
 if fault=='second_terminal':f['attempt-records.jsonl']+=jl(records[:1])
 if fault=='foreign_version':x=deepcopy(records);x[0]['data_version']='8:37';f['records.jsonl']=f['attempt-records.jsonl']=jl(x)
 if fault=='foreign_context':x=deepcopy(records);x[0]['question']='Changed';f['records.jsonl']=f['attempt-records.jsonl']=jl(x)
 if fault=='canonical_order':f['records.jsonl']=jl(records[::-1])
 if fault=='partial':f['attempt-records.jsonl']=f['attempt-records.jsonl'][:-1]
 if fault=='early_labels':f['metrics.json']=b'{}'
 if fault=='runtime_extra':x=json.loads(f['frozen-artifacts.before.json']);x['fixed']['/unexpected']='a'*64;f['frozen-artifacts.before.json']=j(x)
 if fault=='launch_bytes':f['launch.json']+=b' '
 if fault=='source':f['source-freeze.json']+=b' '
 if fault=='reference_name':f['answers.jsonl']=b'{}\n'
 path,r=archive(f)
 with pytest.raises((ValueError,RuntimeError)):c.verify_archive(path,r,tmp_path/'bad',pins,q,g)
 assert not (tmp_path/'bad').exists()

@pytest.mark.parametrize('bound',['MAX_FILE','MAX_TOTAL','MAX_ARCHIVE'])
def test_bounds_checked_before_extract(example,tmp_path,monkeypatch,bound):
 pins,q,records,f,terminal,archive=example;path,r=archive(f);monkeypatch.setattr(c,bound,1)
 with pytest.raises(ValueError):c.verify_archive(path,r,tmp_path/'bad',pins,q,g)
 assert not (tmp_path/'bad').exists()

@pytest.mark.parametrize('data,expect,tail',[(b'{"x":1}\n{"x":2}',b'{"x":1}\n',7),(b'{"x":1}',b'',7),(b'',b'',0)])
def test_completed_prefix_only(data,expect,tail):assert c.complete_prefix(data)==(expect,tail)
