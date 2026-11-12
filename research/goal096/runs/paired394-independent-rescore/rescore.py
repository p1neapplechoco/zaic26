"""Independent stock-metric rescore; only394 selected reference bodies are decoded."""
from pathlib import Path
from collections import Counter
import hashlib,json,types
HERE=Path(__file__).resolve().parent;RUNS=HERE.parent;REPO=RUNS.parents[2]
EVAL=REPO/'src/evaluator.py';REF=REPO/'data/train/answers.jsonl'
SPANS=RUNS/'clean-dev-teacher-recovery/json_spans.py'
MANIFEST=RUNS/'paired394-terminal/base/actual/source/MANIFEST.json'
ROOT_SCORE=RUNS/'paired394-score-root-v1/SCORING.json'
EXPECTED={EVAL:'957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77',REF:'0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d',SPANS:'2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05',MANIFEST:'ade3ea066a6c7f2473d477bdb90d40a2e6eae4d617c84919617c18858d56477c'}
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_bytes())
def module(path,name):
 m=types.ModuleType(name);exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m
assert not (HERE/'INDEPENDENT_RESCORE.json').exists()
for p,pin in EXPECTED.items():assert sha(p)==pin
protected=dict(EXPECTED);protected[ROOT_SCORE]=sha(ROOT_SCORE)
metadata={r['id']:r for r in read(MANIFEST)['rows'] if r['fold']=='validation'}
assert len(metadata)==394 and sum(bool(r['protected_ID']) for r in metadata.values())==22
assert {r['business_id'] for r in metadata.values()}=={'biz_112','biz_113','biz_127','biz_130'}
sp=module(SPANS,'independent_span_reader');ev=module(EVAL,'independent_official_metric')
for arm,pin in [('base','d331ad4b50a538fb05bb0cd884a2024f1f94e7361caf98e68b4060d48c11f9ab'),('adapter','b7863c111d235eec4016e4252244688a89ef77366fb808335a347379ecc52d05')]:
 root=RUNS/'paired394-terminal'/arm;marker=root/'ROOT_DOWNLOAD_VERIFICATION.json';assert sha(marker)==pin;protected[marker]=pin
 proof=read(marker);assert proof['status']=='PASS_PRIVATE_FORCE_DOWNLOAD_AND_SAFE_REGULAR_MEMBER_CLOSURE' and proof['repo_private'] is True and proof['completed']==proof['selected_denominator']==394 and proof['partial_tail_bytes']==0
 result=read(root/'actual/out/inference/RESULT.json');journal=root/'actual/out/inference/records.jsonl'
 assert sha(journal)==result['records_sha256'];protected[journal]=sha(journal)
labels={};headers=0
with REF.open() as f:
 for line in f:
  headers+=1;qid=sp.value(line,'id')
  if qid in metadata:
   assert qid not in labels;labels[qid]=json.loads(line)
assert headers==3000 and set(labels)==set(metadata)
grades={};counts={}
for arm in ['base','adapter']:
 journal=RUNS/'paired394-terminal'/arm/'actual/out/inference/records.jsonl';g={}
 with journal.open() as f:
  for line in f:
   assert line.endswith('\n');qid=sp.value(line,'id');assert qid in metadata and qid not in g
   assert sp.value(line,'business_id')==metadata[qid]['business_id'] and sp.value(line,'question_sha256')==metadata[qid]['question_sha256'] and sp.value(line,'arm')==arm
   prediction=sp.value(line,'prediction')
   g[qid]=ev.score_single_prediction(prediction,labels[qid]);assert type(g[qid]) is int and g[qid] in [-1,0,1]
 assert len(g)==394 and set(g)==set(metadata);grades[arm]=g;c=Counter(g.values())
 counts[arm]={'n':394,'correct':c[1],'wrong':c[-1],'abstain':c[0],'PA':sum(g.values())/394}
name={1:'C',-1:'W',0:'A'};transitions={a+'->'+b:0 for a in 'CWA' for b in 'CWA'}
for qid in metadata:transitions[name[grades['base'][qid]]+'->'+name[grades['adapter'][qid]]]+=1
assert sum(transitions.values())==394
signed_delta=sum(grades['adapter'].values())-sum(grades['base'].values());root=read(ROOT_SCORE)
assert counts['base']==root['base'] and counts['adapter']==root['adapter'] and transitions==root['transitions']
assert counts['adapter']['PA']-counts['base']['PA']==root['delta_PA']
assert all(sha(p)==pin for p,pin in protected.items())
report={'status':'PASS_INDEPENDENT_OFFICIAL_METRIC_RESCORE_MATCHES_ROOT','base':counts['base'],'adapter':counts['adapter'],'delta_signed':signed_delta,'delta_PA':counts['adapter']['PA']-counts['base']['PA'],'transitions':transitions,'selected_denominator':394,'protected_validation_IDs':22,'excluded_contexts':0,'reference_scope':{'headers_examined':headers,'selected_bodies_decoded':len(labels),'outside_validation_bodies_decoded':0},'method':'Independent direct957c score_single_prediction for each unchanged saved prediction; no scorer implementation imported/read/reused in this step. No prediction rewriting or normalization beyond official evaluator.','root_result_sha256':protected[ROOT_SCORE],'inputs':{str(p):pin for p,pin in protected.items()},'script_sha256':sha(__file__),'bounds':{'answer_bodies_exported':0,'question_plan_reasoning_bodies_decoded':0,'model_native_SQL_training_calls':0,'new_rules_or_training_examples':0},'limits':['One frozen25-example four-update adapter and one paired394 experiment; not an estimate of all fine-tuning approaches.','Official answer match is a scoring result, not source-semantic teacher certification.']}
(HERE/'INDEPENDENT_RESCORE.json').write_text(json.dumps(report,indent=2)+'\n')
(HERE/'INDEPENDENT_RESCORE.md').write_text('Independent rescore matches the root result exactly. The pinned official957c evaluator was applied directly to all394 unchanged saved predictions per arm using a header-first projection of exactly394 authorized references from3000 headers. All22 protected validation cases remain; no exclusions.\n\nBase:373 correct,2 wrong,19 abstain; PA371/394=0.9416243654822335. Adapter:370 correct,3 wrong,21 abstain; PA367/394=0.9314720812182741. Signed delta:-4; PA delta:-0.010152284263959421.\n\nTransitions: C→C370, C→W2, C→A1, W→C0, W→W1, W→A1, A→C0, A→W0, A→A19.\n\nNo scorer implementation was imported/read/reused for this rescore. No answer bodies were exported, and question/plan/reasoning bodies stayed opaque. No model/native/SQL/training calls, examples or new rules. This negative result applies to this frozen25-example four-update experiment; it does not establish a general limit on fine-tuning.\n')
print(json.dumps({k:report[k] for k in ['status','base','adapter','delta_signed','delta_PA','transitions']}));print(sha(HERE/'INDEPENDENT_RESCORE.json'))
