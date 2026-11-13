"""Root-cleared offline V64 PUBLIC1000 grade; question wording stays opaque."""
import ast,hashlib,importlib.util,io,json,pathlib,sys,tarfile,types
from collections import Counter
ROOT=pathlib.Path('/home/pineapple/Desktop/projects/zaic26');TOOLS=ROOT/'research/goal096/runs/v64-public-terminal-tools'
HERE=pathlib.Path(__file__).resolve().parent;C=TOOLS/'outputs/terminal-v2';A=C/'actual';E=TOOLS/'actual-exit-v1'
REF=ROOT/'submissions/public_test_answers_double_checked/submission.jsonl'
CPIN='10a2fa7f13c931f2a487dd601887d47ea623ed411859366e6f87c70410d8a3e5';EPIN='a7da95b1eccfade65b9078913d66e2eeb7bec58c6eab0a1477b9539e5f3de787'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def load(name,p,pin):
 assert sha(p)==pin;m=types.ModuleType(name);m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m
assert sha(C/'ROOT_DOWNLOAD_VERIFICATION.json')==CPIN and sha(E/'ROOT_EXIT_CLEARANCE.json')==EPIN
t=load('held_terminal',TOOLS/'terminal.py','379e9f15244ee5b8de39128d51b0dbb11c1ffe2ed2a8adad192ada0e8d746c22')
closure=read(C/'ROOT_DOWNLOAD_VERIFICATION.json');exit=read(E/'ROOT_EXIT_CLEARANCE.json')
assert closure['completed']==closure['selected_denominator']==1000 and closure['regular_members']==33 and closure['excluded_ids']==[] and closure['partial_tail_bytes']==0
t.verify_exit(exit,closure,CPIN)
assert type(exit['outer_owned_Popen_poll']) is int and exit['outer_owned_Popen_poll']==0
assert type(exit['watcher_owned_Popen_poll']) is int and exit['watcher_owned_Popen_poll']==0
binding=read(E/'TERMINAL_BINDING.json');receipt=read(E/'HF_UPLOAD_RECEIPT.json');t.upload_contract(receipt,binding)
assert closure['terminal_binding_sha256']==sha(E/'TERMINAL_BINDING.json') and closure['HF_UPLOAD_RECEIPT_sha256']==sha(E/'HF_UPLOAD_RECEIPT.json')
assert closure['revision']==binding['revision']=='f53d831160e5d4043238087e3ce0592b725e4244'
assert sha(REF)=='39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
protected={C/'ROOT_DOWNLOAD_VERIFICATION.json',E/'ROOT_EXIT_CLEARANCE.json',E/'TERMINAL_BINDING.json',E/'HF_UPLOAD_RECEIPT.json',TOOLS/'terminal.py',ROOT/'scripts/score_public.py',ROOT/'src/evaluator.py',REF}
protected.update(pathlib.Path(v['path']) for v in exit['files'].values())
protected.update(C/n for n in closure['files']);protected.update(A/n for n in closure['member_pins'])
source=read(A/'source-freeze.json');assert len(source)==59
WT=ROOT/'outputs/worktrees/v64-modifier-ownership'
assert all(sha(WT/n)==p for n,p in source.items());protected.update(WT/n for n in source)
before={str(p):sha(p) for p in sorted(protected)}
for n,pin in closure['files'].items():assert (C/n).stat().st_size==pin['bytes'] and sha(C/n)==pin['sha256']
with tarfile.open(C/'checkpoint.tar.xz',mode='r:xz') as archive:
 members=archive.getmembers();assert len(members)==33 and len({m.name for m in members})==33 and {m.name for m in members}==set(closure['member_pins'])
 for m in members:
  assert m.isfile() and not pathlib.PurePosixPath(m.name).is_absolute() and '..' not in pathlib.PurePosixPath(m.name).parts
  b=archive.extractfile(m).read();pin=closure['member_pins'][m.name]
  assert len(b)==pin['bytes'] and hashlib.sha256(b).hexdigest()==pin['sha256'] and b==(A/m.name).read_bytes()
identity=read(C/'identity.json');assert sha(C/'identity.json')==binding['identity_sha256']==closure['identity_sha256']
for n,pin in identity['immutable'].items():assert sha(A/n)==pin
manifest=read(A/'manifest.json');archive_receipt=read(C/'receipt.json')
assert all(manifest[k] is True for k in ['terminal_complete','process_exited','source_cache_raw_before_after_verified']) and manifest['trimmed_tail_bytes']==0
assert archive_receipt['completed_cases']==archive_receipt['observed_cases']==archive_receipt['total_cases']==1000 and archive_receipt['terminal_complete'] is True and archive_receipt['process_exited'] is True
frozen=read(A/'frozen-artifacts.before.json');after=read(A/'frozen-artifacts.after.json');assert after.pop('unchanged') is True and after==frozen
assert read(A/'runtime-before.json')['stable']==read(A/'runtime-after.json')['stable']
deps=read(A/'PREPARATION_DEPENDENCIES.json');prep=read(A/'PREPARATION.json');assert len(deps)==27 and len(prep['prepared_files'])==56 and all(source[n]==p for n,p in deps.items())
assert prep['source_freeze_sha256']==closure['source_freeze_sha256'] and prep['cold'] is True and prep['old_cache_adopted'] is False and not prep['failed']
sp=load('held_spans',ROOT/'research/goal096/runs/v65-intent-witness-tools/json_spans.py','2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05')
questions=[];raw_questions={};question_hashes=[]
for line in (A/'questions.jsonl').read_text().splitlines():
 pairs=list(sp.members(line));assert len(pairs)==4 and {k for k,v in pairs}=={'id','business_id','question','as_of_date'};values=dict(pairs)
 header={k:json.loads(values[k]) for k in ['id','business_id']};assert header['id'] not in raw_questions
 questions.append(header);raw_questions[header['id']]=values
 canonical='{'+','.join(json.dumps(k)+':'+values[k] for k in sorted(values))+'}'
 question_hashes.append(hashlib.sha256(canonical.encode()).hexdigest())
assert len(questions)==1000 and len({q['business_id'] for q in questions})==14
run=read(A/'records.run.json');assert run['run_id']==closure['run_id']==digest({k:v for k,v in run.items() if k!='run_id'}) and run['questions']==question_hashes
latest={};history_count=0
for line in (A/'attempt-records.jsonl').read_text().splitlines():
 values=dict(sp.members(line));qid=json.loads(values['id']);assert qid in raw_questions
 assert json.loads(values['run_id'])==closure['run_id'] and json.loads(values['question_hash'])==question_hashes[[q['id'] for q in questions].index(qid)]
 assert all(values[k]==raw_questions[qid][k] for k in ['id','business_id','question','as_of_date'])
 latest[qid]=line;history_count+=1
record_ids=[];submission=[];statuses=Counter()
for line in (A/'records.jsonl').read_text().splitlines():
 values=dict(sp.members(line));qid=json.loads(values['id']);record_ids.append(qid);assert qid in latest and line==latest[qid]
 pred=json.loads(values['prediction']);statuses[json.loads(values['status'])]+=1
 submission.append({'id':qid,**pred} if pred else {'id':qid,'type':'abstain'})
assert record_ids==[q['id'] for q in questions] and len(set(record_ids))==1000
metrics=read(A/'metrics.json');assert metrics['n']==metrics['expected_questions']==1000 and metrics['record_attempts']==history_count and metrics['statuses']==dict(statuses)
assert metrics['records_sha256']==sha(A/'records.jsonl') and metrics['submission_sha256']==sha(A/'submission.jsonl') and metrics['manifest_sha256']==sha(A/'records.run.json')
evaluator=load('src.evaluator',ROOT/'src/evaluator.py','957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77')
saved={n:sys.modules.get(n) for n in ['src','src.evaluator']};pkg=types.ModuleType('src');pkg.__path__=[];sys.modules['src']=pkg;sys.modules['src.evaluator']=evaluator
try:scorer=load('unchanged_score_public',ROOT/'scripts/score_public.py','dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3')
finally:
 for name,mod in saved.items():
  if mod is None:sys.modules.pop(name,None)
  else:sys.modules[name]=mod
predictions=scorer.read_jsonl(A/'submission.jsonl');assert predictions==submission
result=scorer.compare(predictions,scorer.read_jsonl(REF),questions,scope='all')
assert result['evaluated_n']==result['reference_n']==1000 and result['missing_predictions_scored_as_abstain']==0 and len(result['by_business'])==14
after={str(p):sha(p) for p in sorted(protected)};assert after==before
summary={k:v for k,v in result.items() if k!='details'}
summary.update(status='PASS_INDEPENDENT_ROOT_CLEARED_UNCHANGED_PUBLIC1000_GRADE',run_id=closure['run_id'],source_freeze_sha256=closure['source_freeze_sha256'],revision=closure['revision'],closure_sha256=CPIN,exit_clearance_sha256=EPIN,
 scorer_sha256=sha(ROOT/'scripts/score_public.py'),evaluator_sha256=sha(ROOT/'src/evaluator.py'),reference_sha256=sha(REF),protected_before=before,protected_after=after,protected_files=len(before),
 archive_regular_members_reopened=33,upload_file_pins_reopened=5,header_only_question_rows=1000,original_question_raw_spans_and_hashes_verified=1000,history_records=history_count,question_wording_JSON_decodes=0,
 root_score_read_before_own_grade=False,reference_limit='Owner-checked reference; official accepted alias sets unavailable.',native_model_HF_network_calls=0,production_or_grader_changes=0)
assert not (HERE/'INDEPENDENT_SCORE.json').exists();(HERE/'INDEPENDENT_SCORE.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps({'status':summary['status'],'all':summary['all'],'protected_files':len(before),'33_members':True,'1000_original_question_hash_joins':True}))
