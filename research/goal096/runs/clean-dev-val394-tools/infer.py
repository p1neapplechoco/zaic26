"""Fresh VAL394 base arm; full production solve, no labels, references or scoring."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import types
import zlib

BASE=Path('/marimo/goal096-clean-dev-val394-base-v1')
HERE=Path(__file__).resolve().parent
SERIALIZER_SHA='c2e416d59966f19330ab6faf78844b62189241a4818da66bedaee7359cf2c62c'
VAL_BUSINESSES={'biz_112','biz_113','biz_127','biz_130'}
sys.dont_write_bytecode=True

def require(value,message):
 if not value:raise ValueError(message)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
def load(name,path,pin):
 require(sha(path)==pin,'source pin: '+str(path));m=types.ModuleType(name);m.__file__=str(path)
 exec(compile(Path(path).read_bytes(),str(path),'exec'),m.__dict__);return m

def serialize_solve(record):
 # The held serializer only converts date/datetime/Decimal inside a SQL trace.
 serializer=load('held_trace_serializer',HERE/'serialization.py',SERIALIZER_SHA)
 value=dict(record)
 if 'samples' in value:value['samples']=[json.loads(serializer.serialize_record(s)) for s in value['samples']]
 if isinstance(value.get('source_plan'),dict):value['source_plan']=json.loads(serializer.serialize_record(value['source_plan']))
 return serializer.serialize_record(value)

def validate_universe(questions,manifest_rows):
 rows=[r for r in manifest_rows if r['fold']=='validation']
 require(len(rows)==len(questions)==394 and len({r['id'] for r in rows})==394,'all original394 validation contexts')
 require({r['id'] for r in rows}=={q['id'] for q in questions},'complete validation identity set')
 require({r['business_id'] for r in rows}==VAL_BUSINESSES,'fixed4 validation businesses')
 require(all(q['business_id']==next(r['business_id'] for r in rows if r['id']==q['id']) for q in questions),'question business identity')
 protected=sum(bool(r.get('protected_ID')) for r in rows)
 require(protected==22,'all22 protected validation IDs remain in evaluation')
 return dict(selected=394,businesses=sorted(VAL_BUSINESSES),protected_IDs=protected,ids_sha256=digest([q['id'] for q in questions]))

def initial_parity(record,captured):
 samples=record.get('samples',[])
 if not samples:
  require(record.get('status') in ('source_plan','source_verified'),'no-sample route must be deterministic source path')
  return dict(route='source_path_no_generation',matched=None,model_samples=0,captured_initial_request_sha256=captured['request_sha256'])
 expected=captured['attempt'];out=[]
 for sample in samples:
  i=sample['i'];require(type(i) is int and 0<=i<3,'bounded production sample index')
  attempts=sample.get('attempts',[]);require(attempts,'model sample missing initial request')
  a=attempts[0]
  require(a.get('attempt_index')==0 and a.get('mode')=='initial' and a.get('sample_index')==i,'initial attempt identity')
  require(a.get('seed')==zlib.crc32(f"{record['id']}|{i}".encode()),'fixed production sample seed')
  keys=('message_hash','schema_hash','thinking','requested_max_tokens','temperature','output_mode')
  require(all(a.get(k)==expected[k] for k in keys),'frozen initial request parity')
  require(len(attempts)<=3,'production maximum2 repairs')
  out.append({k:a[k] for k in keys}|dict(sample_index=i,seed=a['seed']))
 return dict(route='production_model_samples',matched=True,model_samples=len(samples),initial_requests=out,captured_initial_request_sha256=captured['request_sha256'],captured_initial_request_file=captured['request_file'])

def run_context(ctx,q,run_id):
 try:
  with ctx.scope(q['business_id']):
   record=ctx.pipeline.solve(q,ctx.cfg,{},ctx.cfg.n_samples,ctx.cfg.temperature)
  require(record['id']==q['id'] and record['business_id']==q['business_id'],'solve record identity')
  record.update(run_id=run_id,arm='base',question_sha256=digest(q),data_version='8:36',resampled=False,
   initial_request_parity=initial_parity(record,ctx.initial_captures[q['id']]))
  serialize_solve(record)
  return record
 except Exception as error:
  return dict(id=q['id'],business_id=q['business_id'],as_of_date=q['as_of_date'],question=q['question'],question_sha256=digest(q),
   prediction=None,status='inference_error',samples=[],run_id=run_id,arm='base',data_version='8:36',resampled=False,
   error_type=type(error).__name__,error=str(error),semantic_certification=None,labels_or_reference_read=False)

def write_json(path,value):
 with Path(path).open('x') as stream:json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n')
def utc():return datetime.now(timezone.utc).isoformat()

def main(mode,runtime_pin):
 require(HERE==BASE and mode in ('preflight','inference'),'fixed fresh deployment/mode')
 runtime=load('val394_runtime',HERE/'runtime.py',runtime_pin)
 output=BASE/'out'/mode;require(not output.exists(),'fresh output; no resume or resampling');output.mkdir(parents=True)
 ctx=runtime.build_runtime(output,inference=mode=='inference')
 universe=validate_universe(ctx.questions,ctx.manifest_rows)
 require((ctx.cfg.n_samples,ctx.cfg.max_repairs,ctx.cfg.temperature,ctx.cfg.thinking,ctx.cfg.max_tokens)==(3,2,.6,True,4096),'unchanged production generation settings')
 identity=dict(source_freeze_sha256=ctx.source_freeze_sha256,config_sha256=ctx.config_sha256,view_sha256=ctx.view_sha256,
  manifest_sha256=ctx.manifest_sha256,capture_sha256=ctx.capture_sha256,questions_sha256=universe['ids_sha256'],arm='base',runtime_sha256=runtime_pin,driver_sha256=sha(__file__))
 run_id=digest(identity);write_json(output/'RUN.json',dict(run_id=run_id,identity=identity,mode=mode,universe=universe,started_utc=utc(),workers=16 if mode=='inference' else 0))
 rows={};terminal=dict(status='running',run_id=run_id,selected=394,targets=0,labels_or_references=False,training=False)
 try:
  if mode=='preflight':
   ready=[]
   for biz in sorted(VAL_BUSINESSES):
    with ctx.scope(biz):
     sem,names=ctx.pipeline._sem_names(biz);require(sem.status=='ok','validation semantic readiness')
     with sem.connect() as con:con.execute('SELECT count(*) FROM orders').fetchone()
     ready.append(dict(business_id=biz,semantic_status=sem.status,name_index_ready=names is not None))
   require(ctx.network_calls()==0,'preflight must make zero HTTP/generation calls')
   terminal.update(status='PREFLIGHT_SOURCE_ONLY_PASS',ready=ready,generation_calls=0)
  else:
   with (output/'records.jsonl').open('x') as journal:
    with ThreadPoolExecutor(max_workers=16) as pool:
     futures={pool.submit(run_context,ctx,q,run_id):q for q in ctx.questions}
     for future in as_completed(futures):
      q=futures[future];row=future.result();rows[q['id']]=row
      journal.write(serialize_solve(row).replace('\n','')+'\n');journal.flush()
      progress=output/'PROGRESS.tmp';progress.write_text(json.dumps(dict(selected=394,terminal=len(rows),failed=sum(r['status']=='inference_error' for r in rows.values()),updated_utc=utc()))+'\n');progress.replace(output/'PROGRESS.json')
   require(len(rows)==394 and set(rows)=={q['id'] for q in ctx.questions},'complete394 denominator')
   terminal.update(status='TERMINAL_VAL394_BASE_INFERENCE',completed=394,workers=16,status_counts=dict(Counter(r['status'] for r in rows.values())),
    inference_errors=sum(r['status']=='inference_error' for r in rows.values()),records_sha256=sha(output/'records.jsonl'),HTTP_attempts=ctx.network_calls(),resampling=False)
 except BaseException as error:
  terminal.update(status='FAILED_CLOSED',completed=len(rows),error_type=type(error).__name__,error=str(error));raise
 finally:
  ctx.close();terminal.update(protected_closure=ctx.verify(),finished_utc=utc())
  write_json(output/'RESULT.json',terminal)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=('preflight','inference'),required=True);p.add_argument('--runtime-sha256',required=True)
 a=p.parse_args();main(a.mode,a.runtime_sha256)
