"""Score a closed VAL394 journal offline with the unchanged evaluator and scoped TRAIN labels."""
import argparse,hashlib,json,types
from pathlib import Path
EVALUATOR='957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
SPANS='2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'
REFERENCE='0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def require(ok,msg):
 if not ok:raise ValueError(msg)
def load(p,pin,name):
 require(sha(p)==pin,'source pin');m=types.ModuleType(name);m.__file__=str(p);exec(compile(Path(p).read_bytes(),str(p),'exec'),m.__dict__);return m

def main(a):
 require(not a.output.exists(),'fresh scoring output')
 ev=load(a.evaluator,EVALUATOR,'frozen_eval');sp=load(a.spans,SPANS,'scoped_spans')
 require(sha(a.reference)==REFERENCE,'unchanged TRAIN reference')
 run=read(a.root/'out/inference/RUN.json');result=read(a.root/'out/inference/RESULT.json');terminal=read(a.root/'control/inference/terminal.json')
 require(terminal['status']=='PASS' and type(terminal['returncode']) is int and terminal['returncode']==0 and terminal['result_sha256']==sha(a.root/'out/inference/RESULT.json'),'actual controller/child rc0')
 require(result['status']=='TERMINAL_VAL394_BASE_INFERENCE' and result['completed']==394 and result['run_id']==run['run_id'] and result['protected_closure']['unchanged'] is True,'closed inference')
 journal=a.root/'out/inference/records.jsonl';require(sha(journal)==result['records_sha256'],'closed journal')
 rows=[json.loads(line) for line in journal.read_text().splitlines()];meta=read(a.root/'source/MANIFEST.json');wanted={r['id'] for r in meta['rows'] if r['fold']=='validation'}
 require(len(rows)==len({r['id'] for r in rows})==len(wanted)==394 and wanted=={r['id'] for r in rows},'complete fixed394')
 labels={};headers=0
 with a.reference.open() as f:
  for line in f:
   qid=sp.value(line,'id');headers+=1
   if qid in wanted:
    require(qid not in labels,'unique label');labels[qid]=json.loads(line)
 require(set(labels)==wanted and headers==3000,'only selected394 reference bodies')
 details=[dict(id=r['id'],business_id=r['business_id'],score=ev.score_single_prediction(r.get('prediction'),labels[r['id']]),status=r['status']) for r in rows]
 def metrics(items):
  scores=[r['score'] for r in items];return dict(n=len(scores),correct=scores.count(1),wrong=scores.count(-1),abstain=scores.count(0),PA=sum(scores)/len(scores))
 report=dict(status='FRESH_BASE_FULL_PIPELINE_VAL394_SCORED_AFTER_TERMINAL',all=metrics(details),by_business={b:metrics([r for r in details if r['business_id']==b]) for b in sorted({r['business_id'] for r in rows})},details=details,
  actual_child_returncode=0,protected522_unchanged=True,labels_scoped_to394_validation=True,label_bodies_outside_validation_decoded=0,reference_sha256=REFERENCE,
  run_id=run['run_id'],source_freeze_sha256=run['identity']['source_freeze_sha256'],config_sha256=run['identity']['config_sha256'],inference_result_sha256=sha(a.root/'out/inference/RESULT.json'),records_sha256=sha(journal),
  new_training_steps=0,public_or_full_TRAIN3000_accuracy=False,scoring_code_sha256=sha(__file__),evaluator_sha256=EVALUATOR)
 require(sha(a.reference)==REFERENCE and sha(journal)==result['records_sha256'],'immutable inputs')
 a.output.mkdir(parents=True);(a.output/'SCORING.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ['status','all','by_business','run_id']}))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__)
 for n in ['root','reference','evaluator','spans','output']:p.add_argument('--'+n,type=Path,required=True)
 main(p.parse_args())
