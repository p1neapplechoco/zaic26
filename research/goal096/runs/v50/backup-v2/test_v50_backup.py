"""CPU-only fictional V50 full-public snapshots and untrusted framing controls."""
import copy,hashlib,importlib.util,io,json,tarfile
from pathlib import Path
import pytest
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('v50watch',HERE/'watch_v50.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
sha=lambda b:hashlib.sha256(b).hexdigest()
j=lambda x:json.dumps(x,sort_keys=True,separators=(',',':')).encode()
jl=lambda xs:b''.join(j(x)+b'\n' for x in xs)
FREEZE='064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0'
CONFIG='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
QUESTIONS='b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
MODEL='gemma-43c9d014b231-43c9d014b231';REV='43c9d014b231474fa7212dbb48a762566c2b255d'

@pytest.fixture
def fixture(tmp_path):
 package=Path.cwd()/'local/goal096-base-candidate/final-v50/research/v50-goal'
 config_data=(package/'candidate-config.json').read_bytes();freeze_data=(package/'source-freeze.json').read_bytes()
 config=json.loads(config_data);freeze=json.loads(freeze_data)
 rows=[dict(id=f'fictional-{n}',business_id='fictional',question=f'Count on fictional day {n}',as_of_date='2055-03-04',status='agree',prediction={'type':'number','answer':n},data_version='8:37') for n in range(1000)]
 fixed={'/marimo/zaic26-v50/research/v50-goal/source-freeze.json':FREEZE,'/marimo/zaic26-v50/research/v50-goal/candidate-config.json':CONFIG,'/marimo/zaic26-v48/data/public_test/questions.jsonl':QUESTIONS}
 before={'prepared_root':'/marimo/zaic26-v50/local/v50-goal/public','fixed':fixed,'source':{k:v for k,v in freeze.items() if k.startswith('src/')}}
 manifest={'questions':[w.digest({k:r[k] for k in ('id','business_id','question','as_of_date')}) for r in rows],'config':config,'implementation':[[k.removeprefix('src/'),v] for k,v in freeze.items() if k.startswith('src/')],'full_public':{'frozen_artifacts':before,'reference_used_only_after_all_terminal':True,'infra_retry_passes':2},'model':{'requested':MODEL,'served':{'id':MODEL,'root':'google/gemma-4-12B-it','parent':None},'revision':REV,'tokenizer_revision':REV}}
 manifest['run_id']=w.digest(manifest)
 for r,qh in zip(rows,manifest['questions']):r.update(run_id=manifest['run_id'],question_hash=qh)
 launch={'pid':123,'pgid':123,'start_ticks':456,'argv':['python','/marimo/zaic26-v50/research/v50-goal/full_public.py'],'expected_questions':1000,'workers':32,'source_freeze_sha256':FREEZE,'control_config_sha256':CONFIG,'data_version':'8:37'}
 preflight={'checked':True,'n':1000,'semantic_version':37,'workers':32,'config':config,'frozen_artifacts':before}
 launch['preflight_sha256']=sha(j(preflight))
 identity={**launch,'run_id':manifest['run_id'],'manifest_sha256':sha(j(manifest)),'preflight_sha256':sha(j(preflight)),'source_root':'/marimo/zaic26-v50','run':'/marimo/output/full-public-v50','launch_path':'/marimo/output/full-public-v50-start.json','preflight_path':'/marimo/output/public-preflight.json','questions_sha256':QUESTIONS,'base_alias':MODEL,'launch_sha256':sha(j(launch)),'question_hashes':manifest['questions']}
 files={'source-freeze.json':freeze_data,'candidate-config.json':config_data,'records.run.json':j(manifest),'records.jsonl':jl(rows),'attempt-records.jsonl':jl(rows),'launch.json':j(launch),'preflight.json':j(preflight),'frozen-artifacts.before.json':j(before),'frozen-artifacts.after.json':j({**before,'unchanged':True}),'evaluation.json':j({}),'evaluation-oracle-freeze.json':j({'unchanged':True,'before':{},'after':{}}),'submission.jsonl':jl([{'id':r['id'],**r['prediction']} for r in rows])}
 files['metrics.json']=j({'run_id':identity['run_id'],'manifest_sha256':identity['manifest_sha256'],'n':1000,'expected_questions':1000,'all_terminal_noninfra':True,'frozen_artifacts_unchanged':True,'inference_reference_blind':True,'infrastructure_record_ids':[],'submission_sha256':sha(files['submission.jsonl']),'records_sha256':sha(files['records.jsonl']),'evaluation':{}})
 def archive(payload=None,terminal=True,extra=None):
  f=copy.deepcopy(files if payload is None else payload)
  receipt={'snapshot_id':'1'*32,'study_id':identity['run_id'],'completed_cases':1000,'total_cases':1000,'phase':'exited' if terminal else 'running','process_exited':terminal,'terminal_complete':terminal}
  m={**receipt,'run_id':identity['run_id'],'manifest_sha256':identity['manifest_sha256'],'process':{'process_state':'absent' if terminal else 'S','process_exited':terminal,'pid':123,'pgid':123,'start_ticks':456},'reference_opened':False,'score_computed':False,'files':{n:{'bytes':len(b),'sha256':sha(b)} for n,b in f.items()}}
  f['manifest.json']=j(m);path=tmp_path/'archive.tar.xz'
  with tarfile.open(path,'w:xz') as tar:
   for n,b in f.items():
    member=tarfile.TarInfo(n);member.size=len(b);tar.addfile(member,io.BytesIO(b))
   if extra:tar.addfile(extra)
  receipt.update(bytes=path.stat().st_size,sha256=sha(path.read_bytes()))
  return path,receipt
 return identity,rows,files,archive


def test_valid_terminal(fixture,tmp_path):
 identity,rows,files,archive=fixture
 path,r=archive();assert w.verify_archive(path,r,tmp_path/'files',identity)==1000
 assert w.terminal(tmp_path/'files',1000,identity)

@pytest.mark.parametrize('fault',['data_version','terminal_retry','canonical_swap','partial_journal','partial_canonical','reference_field','question_alias','source_freeze','config','questions','model','launch_pid','before','terminal_submission','early_scores'])
def test_v50_tamper_rejected_before_extract(fixture,tmp_path,fault):
 identity,rows,f,archive=fixture
 if fault in {'data_version','reference_field','question_alias'}:
  x=copy.deepcopy(rows)
  if fault=='data_version':x[0]['data_version']='8:36'
  if fault=='reference_field':x[0]['reference']={'answer':'forbidden'}
  if fault=='question_alias':x[1]['id']=x[0]['id'];x[1]['question_hash']=w.digest({k:x[1][k] for k in ('id','business_id','question','as_of_date')})
  f['attempt-records.jsonl']=f['records.jsonl']=jl(x)
 if fault=='terminal_retry':f['attempt-records.jsonl']+=jl(rows[:1])
 if fault=='canonical_swap':f['records.jsonl']=jl([{**rows[0],'prediction':{'type':'number','answer':-1}}]+rows[1:])
 if fault=='partial_journal':f['attempt-records.jsonl']=f['attempt-records.jsonl'][:-1]
 if fault=='partial_canonical':f['records.jsonl']=f['records.jsonl'][:-1]
 if fault in {'source_freeze','config','questions','model'}:
  m=json.loads(f['records.run.json'])
  if fault=='model':m['model']['served']['parent']='a-lora-adapter'
  else:
   key={'source_freeze':'/marimo/zaic26-v50/research/v50-goal/source-freeze.json','config':'/marimo/zaic26-v50/research/v50-goal/candidate-config.json','questions':'/marimo/zaic26-v48/data/public_test/questions.jsonl'}[fault]
   m['full_public']['frozen_artifacts']['fixed'][key]='0'*64
  unsigned={k:v for k,v in m.items() if k!='run_id'};m['run_id']=w.digest(unsigned)
  old=identity['run_id'];identity['run_id']=m['run_id'];identity['manifest_sha256']=sha(j(m));f['records.run.json']=j(m)
  f['attempt-records.jsonl']=f['attempt-records.jsonl'].replace(old.encode(),m['run_id'].encode());f['records.jsonl']=f['records.jsonl'].replace(old.encode(),m['run_id'].encode())
 if fault=='launch_pid':x=json.loads(f['launch.json']);x['pid']=124;f['launch.json']=j(x)
 if fault=='before':f['frozen-artifacts.before.json']=j({'changed':True})
 if fault=='terminal_submission':f['submission.jsonl']=jl([{'id':r['id'],'type':'abstain'} for r in rows])
 if fault=='early_scores':
  path,r=archive(terminal=False)
 else:path,r=archive()
 with pytest.raises((ValueError,RuntimeError,KeyError)):w.verify_archive(path,r,tmp_path/'rejected',identity)
 assert not (tmp_path/'rejected').exists()

@pytest.mark.parametrize('text',['','GENERALIZATION_CHECKPOINT={}\nGENERALIZATION_CHECKPOINT={}\n','noise GENERALIZATION_CHECKPOINT={}'])
def test_frame_is_exactly_one_line(text):
 with pytest.raises((ValueError,KeyError)):w.parse_frame(text,{'run_id':'a'*64,'expected_questions':1000})

@pytest.mark.parametrize('data,want,tail',[(b'',b'',0),(b'{"n":1}\n{"n":2}',b'{"n":1}\n',7),(b'{"n":1}',b'',7),(b'{"n":1}\n',b'{"n":1}\n',0)])
def test_only_complete_newline_prefix(data,want,tail):
 assert w.complete_prefix(data)==(want,tail)


def test_running_snapshot_excludes_scored_files(fixture,tmp_path):
 identity,rows,f,archive=fixture
 for n in w.SCORED:f.pop(n,None)
 path,r=archive(f,terminal=False)
 assert w.verify_archive(path,r,tmp_path/'running',identity)==1000
 assert not w.terminal(tmp_path/'running',1000,identity)


def test_valid_framing_is_bounded(fixture):
 identity,*_=fixture
 receipt={'snapshot_id':'1'*32,'sha256':'a'*64,'study_id':identity['run_id'],'total_cases':1000,'completed_cases':23,'bytes':123,'component':'not opened by framing'}
 assert w.parse_frame('GENERALIZATION_CHECKPOINT='+json.dumps(receipt),identity)==receipt
 for key,value in [('bytes',w.MAX_ARCHIVE+1),('bytes',True),('study_id','f'*64),('completed_cases',True)]:
  with pytest.raises(ValueError):w.parse_frame('GENERALIZATION_CHECKPOINT='+json.dumps({**receipt,key:value}),identity)


def test_generator_embeds_current_shared_guards_and_actual_pins(fixture):
 identity,*_=fixture
 spec=importlib.util.spec_from_file_location('v50build',HERE/'build_checkpoint.py')
 builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
 source=builder.render(identity)
 import ast
 ast.parse(source)
 assert FREEZE in source and '8:36' not in source and "semantic_version') == 37" in source
 assert 'validate_v50_payload(files, IDENTITY,' in source
 assert "files['source-freeze.json'] = bounded_read(" in source
 assert 'complete_prefix(journal)' in source
 assert 'reference_opened' in source and 'score_computed' in source

@pytest.mark.parametrize('fault',['order','run_id','too_many_retries','gold','score','expected_answer'])
def test_strict_journal_and_official_order(fixture,tmp_path,fault):
 identity,rows,f,archive=fixture;x=copy.deepcopy(rows)
 if fault=='order':f['records.jsonl']=jl(x[::-1])
 elif fault=='too_many_retries':f['attempt-records.jsonl']=jl([{**x[0],'status':'llm_error'}]*3+x)
 else:
  if fault=='run_id':x[0]['run_id']='0'*64
  else:x[0][fault]='forbidden'
  f['attempt-records.jsonl']=f['records.jsonl']=jl(x)
 path,r=archive()
 with pytest.raises(ValueError):w.verify_archive(path,r,tmp_path/'rejected',identity)
 assert not (tmp_path/'rejected').exists()


def test_only_infra_retries_before_terminal_are_preserved(fixture,tmp_path):
 identity,rows,f,archive=fixture
 f['attempt-records.jsonl']=jl([{**rows[0],'status':'llm_error'},{**rows[0],'retryable':True}]+rows)
 path,r=archive();assert w.verify_archive(path,r,tmp_path/'files',identity)==1000

@pytest.mark.parametrize('kind',['symlink','traversal','duplicate'])
def test_unsafe_archive_does_not_extract(fixture,tmp_path,kind):
 identity,_,_,archive=fixture;extra=tarfile.TarInfo('../escaped' if kind=='traversal' else 'records.run.json')
 if kind=='symlink':extra.type=tarfile.SYMTYPE;extra.linkname='/tmp/escape'
 path,r=archive(extra=extra)
 with pytest.raises(ValueError):w.verify_archive(path,r,tmp_path/'rejected',identity)
 assert not (tmp_path/'rejected').exists()

@pytest.mark.parametrize('bound',['MAX_FILE','MAX_TOTAL','MAX_ARCHIVE'])
def test_archive_bounds_fail_before_extract(fixture,tmp_path,monkeypatch,bound):
 identity,_,_,archive=fixture;path,r=archive();monkeypatch.setattr(w,bound,1)
 with pytest.raises(ValueError):w.verify_archive(path,r,tmp_path/'rejected',identity)
 assert not (tmp_path/'rejected').exists()


def actual_producer_prefix(changes=None):
 """Execute the generated metadata code itself, substituting only remote file I/O."""
 import ast
 spec=importlib.util.spec_from_file_location('v50buildactual',HERE/'build_checkpoint.py')
 builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
 start=HERE.parent/'public-start'
 identity=json.loads((HERE.parent/'backup/pinned-launch/identity.json').read_bytes())
 metadata={identity['launch_path']:(start/'public-launch.json').read_bytes(),identity['preflight_path']:(start/'public-preflight.json').read_bytes(),identity['run']+'/records.run.json':(start/'records.run.json').read_bytes()}
 if changes:changes(identity,metadata)
 source=builder.render(identity)
 tree=ast.parse(source[:source.index('\ninitial_process = observe_process()')])
 tree.body=[n for n in tree.body if not isinstance(n,ast.FunctionDef) or n.name!='bounded_read']
 def read_remote(path,*args,**kwargs):return metadata[str(path)]
 namespace={'bounded_read':read_remote}
 exec(compile(tree,'generated-actual-v50-metadata-prefix','exec'),namespace)
 return namespace


def test_generated_producer_executes_exact_actual_metadata_missing_legacy_fields():
 namespace=actual_producer_prefix()
 assert 'workers' not in namespace['launch'] and 'expected_questions' not in namespace['launch']
 assert namespace['preflight']['workers']==32 and namespace['preflight']['n']==1000
 assert namespace['run_manifest']['run_id']=='4b0a71db252e7306117b97339bd5e76017d63f12642561251abafdebf4edfeb9'

@pytest.mark.parametrize('fault',['raw_launch_bytes','argv_workers','pf_workers','pf_count'])
def test_actual_generated_producer_rejects_metadata_control_drift(fault):
 def change(identity,metadata):
  launch_path,pf_path=identity['launch_path'],identity['preflight_path']
  launch=json.loads(metadata[launch_path]);pf=json.loads(metadata[pf_path])
  if fault=='raw_launch_bytes':metadata[launch_path]+=b' ';return
  if fault=='argv_workers':
   index=identity['argv'].index('--workers')+1;identity['argv'][index]='64';launch['argv']=identity['argv']
  else:
   pf['workers' if fault=='pf_workers' else 'n']=64 if fault=='pf_workers' else 999
   metadata[pf_path]=j(pf);identity['preflight_sha256']=sha(metadata[pf_path]);launch['preflight_sha256']=identity['preflight_sha256']
  metadata[launch_path]=j(launch);identity['launch_sha256']=sha(metadata[launch_path])
 with pytest.raises(RuntimeError):actual_producer_prefix(change)
