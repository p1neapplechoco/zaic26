"""Offline fixed-cohort initial-sample diagnostic, never a teacher acceptance gate."""
import argparse
from collections import Counter,defaultdict
import hashlib,json,types,zlib
from pathlib import Path

BINDING='de824bff2479bf111e25b916442448135a47312cb267dd5315630d509bb870ba'
EVALUATOR='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
LABELS='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
REPLAY='47cf88e3cf5ae318bd29f528777b8a9c7ccf39fdd1e09bda6482eb08749d720e'
COHORT='7585a363780b0a31d0baf7bcd1ef7893b4fb6888f43e6c157c53f67ab3725655'

def require(ok,message):
 if not ok:raise ValueError(message)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def module(name,p):
 m=types.ModuleType(name);m.__file__=str(p);exec(compile(Path(p).read_bytes(),str(p),'exec'),m.__dict__);return m

def main(a):
 require(not a.output.exists(),'fresh diagnostic output')
 expected={a.root/'BINDING.json':BINDING,a.labels:LABELS,a.evaluator:EVALUATOR,a.replay:REPLAY,a.cohort:COHORT,a.spans:'2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'}
 require(all(sha(p)==pin for p,pin in expected.items()),'input identities')
 binding=read(a.root/'BINDING.json');batch=read(a.root/'out/BATCH_RESULT.json');cohort=read(a.cohort)
 require(batch['selected']==128 and batch['historical_skipped']==1 and batch['new_dispatches']==127 and batch['binding_sha256']==BINDING,'terminal fixed128 acquisition')
 require(len(batch['rows'])==len({r['id'] for r in batch['rows']})==128,'terminal identities')
 require(batch['service_before']==batch['service_after'] and batch['unchanged'] is True,'same model service')
 require([r['id'] for r in batch['rows']]==[r['id'] for r in binding['cases']]==[r['id'] for r in cohort['selected_rows']],'same fixed order')
 closure=a.root/'supervisor-result.json';require(read(closure)['returncode']==0 and read(closure)['batch_result_sha256']==sha(a.root/'out/BATCH_RESULT.json'),'actual supervisor exit0')
 scorer=module('frozen_offline_evaluator',a.evaluator);spans=module('scoped_json_spans',a.spans)
 require(sha(a.spans)=='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05','header scanner pin')
 selected={r['id'] for r in binding['cases']};labels={};headers=0
 with a.labels.open() as stream:
  for line in stream:
   identity=spans.value(line,'id');headers+=1
   if identity in selected:
    require(identity not in labels,'duplicate selected label');labels[identity]=json.loads(line)
 require(set(labels)==selected and headers==3000,'all128 scoped TRAIN labels; other bodies excluded')
 details=[];groups=defaultdict(list)
 for row,entry,meta in zip(batch['rows'],binding['cases'],cohort['selected_rows'],strict=True):
  qid=entry['id'];record=None
  if entry['already_run_historical_context']:
   require(row['historical'] is True and row['physical_forwarded']==0,'historical not regenerated');record=read(a.replay)
   require(record['replay_provenance']['new_generation_calls']==record['replay_provenance']['quorum_contribution']==0,'same historical observation')
  elif row['returncode']==0 and row['outcome']=='recorded':
   d=a.root/'out/cases'/str(entry['index']).zfill(3);r=read(d/'RESULT.json')
   require(r['id']==qid and r['index']==entry['index'] and sha(d/'RESULT.json')==row['result_sha256'] and r['unchanged'] is True and r['create_calls']==r['physical_forwarded']==1,'case provenance')
   require(sha(d/'sample-record.json')==r['sample_record_sha256'],'case record hash');record=read(d/'sample-record.json')
  if record is not None:
   require(record['i']==0 and record['seed']==zlib.crc32(f'{qid}|0'.encode()) and len(record['attempts'])==1 and record['attempts'][0]['mode']=='initial' and record['attempts'][0]['sample_index']==0,'one original seeded initial sample')
  prediction=record.get('answer') if record is not None and record.get('status')=='answered' else None
  score=scorer.score_single_prediction(prediction,labels[qid]);require(type(score) is int and score in {-1,0,1},'frozen scorer output')
  info=dict(id=qid,business_id=entry['business_id'],initial_sample_score=score,sample_status=record.get('status') if record else 'acquisition_failure',historical=entry['already_run_historical_context'],tags=meta['tags'],semantic_teacher_acceptance=False)
  details.append(info);groups['all'].append(score);groups['business:'+entry['business_id']].append(score)
  for tag in meta['tags']:groups['heuristic:'+tag].append(score)
 def metrics(scores):
  return dict(n=len(scores),correct=scores.count(1),wrong=scores.count(-1),abstain=scores.count(0),PA=sum(scores)/len(scores))
 result=dict(status='OFFLINE_TRAIN128_ONE_INITIAL_SAMPLE_DIAGNOSTIC_NOT_FULL_PIPELINE_OR_POPULATION_ACCURACY',all=metrics(groups['all']),by_group={k:metrics(v) for k,v in groups.items() if k!='all'},details=details,
  selected=128,historical_observation_count=1,max_new_generation_calls=127,TRAIN3000_performance_estimate=False,teacher_acceptance_established=False,model_feedback_or_new_targets=0,
  label_ID_headers_scanned=headers,label_bodies_decoded=128,label_bodies_outside_selected_decoded=0,input_pins={str(p):pin for p,pin in expected.items()})
 require(all(sha(p)==pin for p,pin in expected.items()),'immutable inputs after scoring')
 a.output.mkdir(parents=True);(a.output/'DIAGNOSTIC.json').write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps({k:result[k] for k in ['status','all','selected','teacher_acceptance_established']}))

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 for name in ['root','labels','evaluator','replay','cohort','spans','output']:p.add_argument('--'+name,type=Path,required=True)
 main(p.parse_args())
