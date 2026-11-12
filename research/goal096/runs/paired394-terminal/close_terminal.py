"""Authorized local private-HF byte closure; record answer/question bodies stay opaque."""
from pathlib import Path
from collections import Counter
import argparse, ast, hashlib, json, tarfile, types, zlib
from huggingface_hub import HfApi, hf_hub_download, get_token
HERE=Path(__file__).resolve().parent
RUNS=HERE.parent
SCORE=RUNS/'clean-dev-val394-paired-score-tools/score_pair.py'
SCORE_PIN='33f7d4bb38f296ed621f4b6c4deae1754cc462b99bad5776a628a8d8372ff38d'
SPANS=RUNS/'clean-dev-teacher-recovery/json_spans.py'
SPANS_PIN='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'
CAPTURE=RUNS/'clean-dev-full-input-hf/actual-input-full/out/full/CAPTURE.json'
CAPTURE_PIN='14b818f28a0c33e874f80a8980cb4f3c12ca826dc42ff1531df2ee7269179f7d'
DRIVER=RUNS/'clean-dev-val394-tools/infer.py'
DRIVER_PIN='9a0ac5d0fb09b41786236bad40fe02af2cde66d8acaf2ddccecef613da30df9b'
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def load(p,pin,name):
 assert sha(p)==pin;m=types.ModuleType(name);m.__file__=str(p);exec(compile(p.read_bytes(),str(p),'exec'),m.__dict__);return m

def main(arm,receipt_pin):
 root=HERE/arm;receipt_path=root/'HF_UPLOAD_RECEIPT.json'
 assert root.is_dir() and all(not p.is_symlink() for p in [root,*root.parents]) and sha(receipt_path)==receipt_pin
 receipt=read(receipt_path);assert receipt['status']=='uploaded_and_download_verified' and receipt['private'] is True and receipt['all_files_redownloaded_and_sha256_verified'] is True
 assert receipt['verified_results']['arm']==arm and receipt['verified_results']['complete_journal_records']==receipt['verified_results']['selected_denominator']==394
 names={'CHECKPOINT.json','ARTIFACT_MANIFEST.json','val394-complete-prefix.tar.gz'}
 assert set(receipt['files'])==names and receipt['file_count']==3 and all(not (root/n).exists() for n in names|{'actual','ROOT_DOWNLOAD_VERIFICATION.json','B_TERMINAL_CLOSURE.json'})
 token=get_token();assert token
 api=HfApi(token=token);assert api.whoami()['name']==receipt['repo_id'].split('/')[0]
 info=api.repo_info(receipt['repo_id'],repo_type=receipt['repo_type'],revision=receipt['revision']);assert info.private is True and info.sha==receipt['revision']
 for name in sorted(names):
  cached=Path(hf_hub_download(repo_id=receipt['repo_id'],repo_type=receipt['repo_type'],filename=receipt['prefix']+'/'+name,revision=receipt['revision'],token=token,force_download=True))
  pin=receipt['files'][name];assert cached.stat().st_size==pin['bytes'] and sha(cached)==pin['sha256']
  with (root/name).open('xb') as f:f.write(cached.read_bytes())
 manifest=read(root/'ARTIFACT_MANIFEST.json');checkpoint=read(root/'CHECKPOINT.json')
 assert manifest['files']=={n:receipt['files'][n] for n in names-{'ARTIFACT_MANIFEST.json'}} and manifest['completed']==394 and manifest['final'] is True
 assert all(checkpoint[k] is True for k in ['final_processes_ended','final_journal_complete','inference_controller_PASS'])
 assert checkpoint['completed']==checkpoint['selected_denominator']==394 and checkpoint['pending']==checkpoint['unfinished_tail_bytes_excluded']==0
 expected=checkpoint['member_pins'];actual=root/'actual';actual.mkdir()
 with tarfile.open(root/'val394-complete-prefix.tar.gz') as tar:
  members=tar.getmembers();assert len(members)==len(expected)==len({m.name for m in members})
  for m in members:
   assert m.isfile() and m.name and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts and m.name in expected
   pin=expected[m.name];assert m.size==pin['bytes']
   with tar.extractfile(m) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==pin['sha256']
  for m in members:
   target=actual/m.name;target.parent.mkdir(parents=True,exist_ok=True)
   with tar.extractfile(m) as src,target.open('xb') as dst:dst.write(src.read())
 score=load(SCORE,SCORE_PIN,'reviewed_metadata_only');meta=score.arm_metadata(actual,arm,checkpoint)
 run=meta['run'];result=meta['result'];wanted=meta['metadata'];assert score.digest(run['identity'])==run['run_id']
 assert checkpoint['run_id']==receipt['verified_results']['run_id'] and run['identity']['model_alias']==receipt['verified_results']['model_alias']
 assert sha(CAPTURE)==CAPTURE_PIN;captures={r['id']:r for r in read(CAPTURE)['rows'] if r['fold']=='validation'};assert set(captures)==set(wanted)
 sp=load(SPANS,SPANS_PIN,'opaque_json_spans');value,select,elements=sp.value,sp.select,sp.elements
 assert sha(DRIVER)==DRIVER_PIN
 tree=ast.parse(DRIVER.read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='initial_parity')
 ns={'require':score.require,'zlib':zlib};exec(compile(ast.Module(body=[fn],type_ignores=[]),str(DRIVER),'exec'),ns);parity_fn=ns['initial_parity']
 counts=Counter();seen=[];request_ids=set();signatures=[]
 fields=('attempt_index','mode','sample_index','seed','message_hash','schema_hash','thinking','requested_max_tokens','temperature','output_mode')
 with (actual/'out/inference/records.jsonl').open() as stream:
  for line in stream:
   assert line.endswith('\n');qid=value(line,'id');assert qid in wanted and qid not in seen;seen.append(qid)
   assert value(line,'business_id')==wanted[qid]['business_id'] and value(line,'question_sha256')==wanted[qid]['question_sha256']==captures[qid]['question_sha256']
   assert value(line,'run_id')==run['run_id'] and value(line,'arm')==arm and value(line,'data_version')=='8:36' and value(line,'resampled') is False
   status=value(line,'status');counts['status:'+status]+=1
   raw_samples=list(elements(select(line,'samples')));samples=[]
   if status=='inference_error':
    assert not raw_samples and select(line,'prediction')=='null' and select(line,'initial_request_parity') is None;counts['inference_errors_without_saved_initials']+=1;continue
   for raw in raw_samples:
    i=value(raw,'i');assert type(i) is int and 0<=i<3 and value(raw,'seed')==zlib.crc32(f'{qid}|{i}'.encode())
    counts['sample_status:'+value(raw,'status')]+=1;counts['model_samples']+=1
    attempts=[]
    for j,a in enumerate(elements(select(raw,'attempts'))):
     projection={k:value(a,k) for k in fields};attempts.append(projection)
     assert projection['attempt_index']==j and projection['sample_index']==i and projection['mode']==('initial' if j==0 else 'repair') and projection['seed']==zlib.crc32(f'{qid}|{i}'.encode())
     assert (projection['thinking'],projection['requested_max_tokens'],projection['temperature'],projection['output_mode'])==(True,4096,.6,'json_schema')
     counts['logical_chat_calls']+=1;counts['mode:'+projection['mode']]+=1;counts['finish:'+str(value(a,'finish_reason'))]+=1
     for key in ['prompt_tokens','completion_tokens','reasoning_tokens']:
      n=value(a,key)
      if n is not None:assert type(n) is int and n>=0;counts[key]+=n
     rid=value(a,'request_id')
     if rid is not None:assert rid not in request_ids;request_ids.add(rid)
     if value(a,'call_error') is not None:counts['call_errors']+=1
    assert 1<=len(attempts)<=3;samples.append({'i':i,'attempts':attempts})
    signatures.append({'id':qid,'sample_index':i,**attempts[0]})
   assert len(samples)==len({s['i'] for s in samples})<=3
   projected={'id':qid,'status':status,'samples':samples};assert parity_fn(projected,captures[qid])==value(line,'initial_request_parity')
   counts['model_contexts' if samples else 'source_paths_no_generation']+=1
 assert len(seen)==394 and seen==checkpoint['ids'] and set(seen)==set(wanted)
 assert {k.removeprefix('status:'):v for k,v in counts.items() if k.startswith('status:')}==result['status_counts']
 assert counts['inference_errors_without_saved_initials']==result['inference_errors']
 for name,pin in expected.items():assert (actual/name).stat().st_size==pin['bytes'] and sha(actual/name)==pin['sha256']
 files={n:dict(bytes=(root/n).stat().st_size,sha256=sha(root/n)) for n in sorted(names)}
 marker=dict(status='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE',revision=receipt['revision'],prefix=receipt['prefix'],repo_private=True,owner_verified=True,completed=394,selected_denominator=394,partial_tail_bytes=0,regular_members=len(expected),files=files,arm=arm,run_id=run['run_id'],HF_UPLOAD_RECEIPT_sha256=receipt_pin,question_plan_answer_reasoning_semantic_decodes=0)
 score.download_metadata(marker)
 report=dict(status='PASS_INDEPENDENT_REFERENCE_BLIND_PAIRED_VAL394_TERMINAL_CLOSURE',arm=arm,selected=394,protected_validation_IDs=22,run_id=run['run_id'],regular_members_rehashed=len(expected),counts=dict(counts),common_inputs=score.COMMON,processes={mode:read(actual/f'control/{mode}/launch.json') for mode in ['preflight','inference']},result_sha256=sha(actual/'out/inference/RESULT.json'),pins_sha256=sha(actual/'PINS.json'),protected_closure=result['protected_closure'],initial_request_signatures_sha256=score.digest(signatures),provenance={**files,'receipt':receipt_pin,'helper':sha(__file__),'reviewed_metadata_source':SCORE_PIN,'span_source':SPANS_PIN,'initial_parity_source':DRIVER_PIN},label_files_opened=0,question_plan_answer_reasoning_semantic_decodes=0,model_SQL_SDK_calls=0,teacher_acceptance=False,limits=['Initial request parity uses saved message/schema/settings/seed metadata; no question or response bodies decoded.','Source522 closure is the archived native before/after receipt; this local audit does not rehash a live native filesystem.','SDK token telemetry is preserved; no independent raw token-ID capture or answer correctness is assessed.','No labels/reference/scoring API opened or called.'])
 for name,obj in [('B_TERMINAL_CLOSURE.json',report),('ROOT_DOWNLOAD_VERIFICATION.json',marker)]:
  with (root/name).open('x') as f:json.dump(obj,f,indent=2);f.write('\n')
 print(json.dumps({'status':marker['status'],'arm':arm,'completed':394,'regular_members':len(expected),'marker_sha256':sha(root/'ROOT_DOWNLOAD_VERIFICATION.json'),'closure_sha256':sha(root/'B_TERMINAL_CLOSURE.json'),'counts':dict(counts)}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--arm',choices=['base','adapter'],required=True);p.add_argument('--receipt-sha256',required=True);a=p.parse_args();main(a.arm,a.receipt_sha256)
