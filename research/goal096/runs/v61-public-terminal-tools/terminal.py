"""V61 PUBLIC byte closure, then separately root-authorized unchanged offline scoring.

No native process/model calls. Native archived JSON is never rewritten. HF downloads
occur only in close; references open only after durable closure AND actual exit gates.
"""
from pathlib import Path
from io import BytesIO
import argparse, hashlib, json, re, sys, tarfile, types
HERE=Path(__file__).resolve().parent;REPO_ROOT=HERE.parents[3];RUNS=HERE.parent
CORE=RUNS/'v61-public-backup-tools/core.py';CORE_PIN='5e46b25e260f53e7d603a3842fb5e8d21267157cbbcaca6cc27439a6e15f16c2'
SCORER=REPO_ROOT/'scripts/score_public.py';SCORER_PIN='dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR=REPO_ROOT/'src/evaluator.py';EVALUATOR_PIN='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
REFERENCE_PIN='39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
SUPERVISOR='d488a13fe306cb05447ea6d9bf7adb05fa2922af1621c67be7e5cf5250bc1f5e'
RUN_ID='ccde226cde769cab0cc0e178da335c0167c48e02401f4cfd2bb5b8325b3b753e'
SOURCE='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
EXPERIMENT='V61'
NATIVE_ROOT='/marimo/goal096-v61-public-v1';NATIVE_RUN=NATIVE_ROOT+'/run-v1';REPO='pineapplechoco/zaic26-molab-outputs'
NAMES={'checkpoint.tar.xz','receipt.json','identity.json','archive-verification.json','ARTIFACT_MANIFEST.json'}
def require(ok,why):
 if not ok:raise ValueError(why)
def sha(path):return hashlib.sha256(read_bytes(path)).hexdigest()
def read_bytes(path,maximum=1024**3):
 p=Path(path);require(p.is_file() and not any(x.is_symlink() for x in (p,*p.parents)) and p.stat().st_size<=maximum,'bounded regular nonsymlink input')
 return p.read_bytes()
def read(path):return json.loads(read_bytes(path))
def pin(path):return dict(bytes=Path(path).stat().st_size,sha256=sha(path))
def write(path,obj):
 Path(path).parent.mkdir(parents=True,exist_ok=True)
 require(not any(p.is_symlink() for p in (Path(path),*Path(path).parents)),'nonsymlink output')
 with Path(path).open('x') as f:json.dump(obj,f,indent=2,allow_nan=False);f.write('\n')
def load(path,expected,name):
 require(sha(path)==expected,'reviewed source pin '+str(path));m=types.ModuleType(name);m.__file__=str(path)
 exec(compile(read_bytes(path),str(path),'exec'),m.__dict__);return m
def upload_contract(receipt,binding):
 require(binding.get('status')=='BOUND_'+EXPERIMENT+'_PUBLIC_TERMINAL' and binding.get('run_id')==RUN_ID,'actual bound experiment terminal required')
 require(binding.get('excluded_ids',[])==[] and binding.get('partial_tail_bytes',0)==0,'no exclusions or partial tail')
 require(re.fullmatch('[0-9a-f]{40}',binding.get('revision','')) and receipt['revision']==binding['revision'],'exact bound revision')
 require(receipt['prefix']==binding['prefix'] and receipt['prefix'].startswith('experiments/goal096/') and '..' not in receipt['prefix'].split('/'),'exact safe private prefix')
 require(receipt['repo_id']==REPO and receipt['repo_type']=='model' and receipt['status']=='uploaded_and_download_verified' and receipt['private'] is True and receipt['all_files_redownloaded_and_sha256_verified'] is True,'verified private uploader receipt')
 require(set(receipt['files'])==NAMES and receipt['file_count']==5 and receipt['bytes']==sum(p['bytes'] for p in receipt['files'].values()),'exact five-file upload')
 for p in receipt['files'].values():require(type(p['bytes']) is int and 0<p['bytes']<=64*1024**2 and re.fullmatch('[0-9a-f]{64}',p['sha256']),'bounded upload pin')
def payload_bytes(path,core):
 payload={};total=0
 with tarfile.open(fileobj=BytesIO(read_bytes(path,core.MAX_ARCHIVE)),mode='r:xz') as tar:
  for m in tar:
   require(m.name in core.ALLOWED and m.name not in payload and m.isreg() and 0<=m.size<=core.MAX_FILE,'unique safe regular archive member')
   total+=m.size;require(total<=core.MAX_TOTAL,'bounded archive expansion');data=tar.extractfile(m).read(m.size+1);require(len(data)==m.size,'member bytes');payload[m.name]=data
 require(len(payload)==33 and set(payload)==core.ALLOWED,'exact terminal member inventory')
 return payload
def verify_downloaded(directory,receipt,binding,destination,*,core=None):
 upload_contract(receipt,binding);directory=Path(directory);destination=Path(destination)
 require(not destination.exists() and not destination.is_symlink(),'fresh extraction destination')
 for n,p in receipt['files'].items():require(pin(directory/n)==p,'downloaded file tamper '+n)
 c=core or load(CORE,CORE_PIN,'reviewed_public_terminal_core');payload=payload_bytes(directory/'checkpoint.tar.xz',c)
 pins=read(directory/'identity.json');require(sha(directory/'identity.json')==binding['identity_sha256'],'bound identity bytes')
 require(pins['run_id']==RUN_ID and pins['source_experiment']==EXPERIMENT and pins['run']==NATIVE_RUN and pins['immutable']['source-freeze.json']==SOURCE,'run/source/native output identity')
 manifest=json.loads(payload['manifest.json']);r=read(directory/'receipt.json');verification=read(directory/'archive-verification.json');artifact=read(directory/'ARTIFACT_MANIFEST.json')
 require(r['terminal_complete'] is True and r['process_exited'] is True and r['completed_cases']==r['observed_cases']==r['total_cases']==1000,'complete stopped terminal required')
 require(manifest['trimmed_tail_bytes']==0 and manifest['terminal_complete'] is True and manifest['process_exited'] is True,'no terminal partial tail')
 require(artifact['files']=={n:p for n,p in receipt['files'].items() if n!='ARTIFACT_MANIFEST.json'} and artifact['run_id']==RUN_ID and artifact['prefix_id']==r['prefix_id'],'upload artifact joins')
 require(artifact['official_or_owner_reference_answers_included'] is False and artifact['new_QA_rows']==0 and artifact['accuracy_measured'] is False,'inference-only artifact')
 # Resolve only explicitly archived native reads; preserve every original JSON byte/path.
 mapping={p:payload[n] for n,p in pins['metadata'].items()}
 mapping.update({pins['run']+'/'+n:payload[n] for n in c.SAFE|c.TERMINAL})
 original_read=c.bounded_read;archive_path=(directory/'checkpoint.tar.xz').resolve()
 def mapped_read(path,maximum=c.MAX_FILE,**kwargs):
  name=str(path)
  if name in mapping:require(len(mapping[name])<=maximum,'mapped input bound');return mapping[name]
  require(Path(path).resolve()==archive_path,'undeclared offline native read');return original_read(path,maximum,**kwargs)
 c.bounded_read=mapped_read
 try:
  c.configure(pins)
  guard=types.ModuleType('sealed_public_terminal_guard');guard.__file__=pins['guard_path']
  require(c.sha(payload['train_guard.py'])==c.GUARD,'sealed guard pin');exec(compile(payload['train_guard.py'],guard.__file__,'exec'),guard.__dict__)
  questions=guard.project_questions(c.rows(payload['questions.jsonl']))
  require(c.sha(payload['questions.jsonl'])==c.QUESTIONS and len(questions)==len({q['id'] for q in questions})==1000 and len({q['business_id'] for q in questions})==14,'full public population')
  result=c.verify_archive(directory/'checkpoint.tar.xz',r,destination,pins,questions,guard)
 finally:c.bounded_read=original_read
 require(result==verification and result['status']=='terminal_backup_verified','independent archive verification joins')
 return dict(status='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE',repo_private=True,owner_verified=True,run_id=RUN_ID,source_freeze_sha256=SOURCE,revision=receipt['revision'],prefix=receipt['prefix'],completed=1000,selected_denominator=1000,businesses=14,excluded_ids=[],partial_tail_bytes=0,regular_members=len(payload),files=receipt['files'],member_pins={n:dict(bytes=len(v),sha256=c.sha(v)) for n,v in payload.items()},identity_sha256=sha(directory/'identity.json'),process=json.loads(payload['launch.json']),native_to_local={p:str(destination/n) for n,p in pins['metadata'].items()},native_paths_rewritten=False,reference_files_opened=0,score_computed=False,scoring_authorized=False,core_sha256=CORE_PIN,guard_sha256=c.GUARD,helper_sha256=sha(__file__),limits=['Archived native before/after closure is verified; no live filesystem is rehashed.','Process absence is not integer exit status; separate actual supervisor/log audit remains mandatory.'])
def close(receipt_path,receipt_sha,binding_path,binding_sha,output):
 require(sha(receipt_path)==receipt_sha and sha(binding_path)==binding_sha,'root-bound receipt/binding hashes')
 receipt,binding=read(receipt_path),read(binding_path);upload_contract(receipt,binding);output=Path(output).resolve()
 require(output.is_relative_to(HERE/'outputs') and not output.exists() and not output.is_symlink(),'fresh bounded closure root under tools/outputs')
 protected=[Path(receipt_path).resolve(),Path(binding_path).resolve(),REPO_ROOT/'src',REPO_ROOT/'data']
 require(all(not output.is_relative_to(p) and not p.is_relative_to(output) for p in protected),'closure output disjoint from protected inputs')
 from huggingface_hub import HfApi,hf_hub_download,get_token
 token=get_token();require(bool(token),'local HF token required');api=HfApi(token=token)
 require(api.whoami()['name']==REPO.split('/')[0],'owner identity');info=api.repo_info(REPO,repo_type='model',revision=receipt['revision']);require(info.private is True and info.sha==receipt['revision'],'private exact revision')
 output.parent.mkdir(parents=True,exist_ok=True);require(not any(p.is_symlink() for p in output.parents),'nonsymlink closure ancestors');output.mkdir(mode=0o700)
 for n,p in receipt['files'].items():
  cached=Path(hf_hub_download(repo_id=REPO,repo_type='model',filename=receipt['prefix']+'/'+n,revision=receipt['revision'],token=token,force_download=True))
  # HF cache paths may be symlinks; verify downloaded target bytes before fresh copy.
  data=cached.read_bytes();require(len(data)==p['bytes'] and hashlib.sha256(data).hexdigest()==p['sha256'],'force-downloaded bytes')
  with (output/n).open('xb') as f:f.write(data)
 result=verify_downloaded(output,receipt,binding,output/'actual');result.update(HF_UPLOAD_RECEIPT_sha256=receipt_sha,terminal_binding_sha256=binding_sha)
 write(output/'ROOT_DOWNLOAD_VERIFICATION.json',result);return result
def verify_exit(proof,closure,closure_sha):
 require(proof['status']=='PASS_ROOT_NATIVE_PUBLIC_EXIT_AUDIT' and proof['run_id']==closure['run_id']==RUN_ID and proof['identity_sha256']==closure['identity_sha256'] and proof['closure_sha256']==closure_sha,'separate root exit clearance joins')
 names={'inference-process.json','inference-result.json','inference.stdout','inference.stderr','supervise.py','DEPLOY_COMMANDS.json'}
 require(set(proof['files'])==names,'complete native exit/log evidence')
 for n,p in proof['files'].items():require(pin(p['path'])=={k:p[k] for k in ['bytes','sha256']},'exit evidence bytes '+n)
 require(proof['files']['supervise.py']['sha256']==SUPERVISOR,'actual reviewed supervisor')
 p=read(proof['files']['inference-process.json']['path']);r=read(proof['files']['inference-result.json']['path'])
 require(type(r['returncode']) is int and r['returncode']==0 and r['status']=='passed' and r['mode']=='inference','actual integer successful exit')
 require({'pid','pgid','start_ticks','argv','mode','started_utc','supervisor_sha256','commands_sha256'}<=p.keys() and p==closure['process'] and all(p[k]==r[k] for k in p),'same complete original child observation')
 require(p['supervisor_sha256']==SUPERVISOR and p['commands_sha256']==proof['files']['DEPLOY_COMMANDS.json']['sha256'],'actual supervisor/commands')
 require(r['stdout_sha256']==proof['files']['inference.stdout']['sha256'] and r['stderr_sha256']==proof['files']['inference.stderr']['sha256'],'actual complete stdout/stderr hashes')
 return r
def score(directory,closure_sha,exit_path,exit_sha,reference,output,authorized):
 require(authorized is True,'explicit root terminal/durability/exit clearance required before scoring')
 output=Path(output).resolve();require(output.is_relative_to(HERE/'outputs') and not output.exists(),'fresh bounded score output under tools/outputs')
 directory=Path(directory);closure_path=directory/'ROOT_DOWNLOAD_VERIFICATION.json';require(sha(closure_path)==closure_sha and sha(exit_path)==exit_sha,'sealed closure/exit evidence')
 closure=read(closure_path);require(closure['status']=='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE' and closure['completed']==closure['selected_denominator']==1000 and closure['partial_tail_bytes']==0 and closure['excluded_ids']==[],'complete unfiltered scoring denominator')
 verify_exit(read(exit_path),closure,closure_sha)
 for n,p in closure['files'].items():require(pin(directory/n)==p,'durable upload bytes unchanged')
 actual=directory/'actual'
 for n,p in closure['member_pins'].items():require(pin(actual/n)==p,'durable terminal member unchanged')
 require(not output.is_relative_to(directory.resolve()) and not directory.resolve().is_relative_to(output) and sha(reference)==REFERENCE_PIN,'score output disjoint from closure and owner reference pin')
 # Both unchanged source modules are compiled from verified source, never cached pyc.
 evaluator=load(EVALUATOR,EVALUATOR_PIN,'src.evaluator');saved={n:sys.modules.get(n) for n in ['src','src.evaluator']}
 package=types.ModuleType('src');package.__path__=[];sys.modules['src']=package;sys.modules['src.evaluator']=evaluator
 try:scorer=load(SCORER,SCORER_PIN,'unchanged_public_scorer')
 finally:
  for n,m in saved.items():
   if m is None:sys.modules.pop(n,None)
   else:sys.modules[n]=m
 paths=[Path(reference),actual/'questions.jsonl',actual/'submission.jsonl',closure_path,Path(exit_path)];before={str(p):sha(p) for p in paths}
 require(before[str(actual/'questions.jsonl')]==load(CORE,CORE_PIN,'public_constants').QUESTIONS,'official question bytes')
 result=scorer.compare(scorer.read_jsonl(actual/'submission.jsonl'),scorer.read_jsonl(reference),scorer.read_jsonl(actual/'questions.jsonl'),scope='all')
 require(result['reference_n']==result['evaluated_n']==1000 and result['missing_predictions_scored_as_abstain']==0 and len(result['by_business'])==14,'unchanged full public scorer denominator')
 require(before=={str(p):sha(p) for p in paths},'score inputs unchanged')
 summary={k:v for k,v in result.items() if k!='details'};summary.update(status='PASS_ROOT_CLEARED_UNCHANGED_OFFLINE_PUBLIC_SCORING',run_id=RUN_ID,source_freeze_sha256=SOURCE,closure_sha256=closure_sha,exit_clearance_sha256=exit_sha,inputs=before,scorer_sha256=SCORER_PIN,evaluator_sha256=EVALUATOR_PIN,reference_sha256=REFERENCE_PIN,reference_limit='Owner checked public reference; official alias sets are unavailable.',model_calls=0,network_calls=0,optimizer_updates=0,new_QA_rows=0,leaderboard_submission=False)
 write(output,summary);return summary
def main():
 p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
 c=s.add_parser('close');c.add_argument('--receipt',type=Path,required=True);c.add_argument('--receipt-sha256',required=True);c.add_argument('--binding',type=Path,required=True);c.add_argument('--binding-sha256',required=True);c.add_argument('--output',type=Path,required=True)
 a=s.add_parser('score');a.add_argument('--directory',type=Path,required=True);a.add_argument('--closure-sha256',required=True);a.add_argument('--exit-clearance',type=Path,required=True);a.add_argument('--exit-sha256',required=True);a.add_argument('--reference',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--authorized-after-root-clearance',action='store_true')
 a=p.parse_args()
 result=close(a.receipt,a.receipt_sha256,a.binding,a.binding_sha256,a.output) if a.command=='close' else score(a.directory,a.closure_sha256,a.exit_clearance,a.exit_sha256,a.reference,a.output,a.authorized_after_root_clearance)
 print(json.dumps({k:result[k] for k in ('status','run_id')}))
if __name__=='__main__':main()
