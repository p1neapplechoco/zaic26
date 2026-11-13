"""TRAIN DEV deterministic intent only; two fresh children, diagnostic context reuse."""
import argparse,ast,hashlib,json,os,sys,types
from collections import Counter
from pathlib import Path

BASE=Path('/marimo/goal096-v65-intent-witness-v1')
TRAIN=Path('/marimo/goal096-v53-recovery/train30-raw/data/train')
WORK=Path('/marimo/goal096-v64-train30-cold-v1')
SOURCES={
 'V64':{'commit':'9d2cfbc747afb46c9a9b4091a46ce0e87af4a854','source_freeze_sha256':'a9e4e7058f84a7966fd220a884fc7e6f11573eec2046754e3abd49cd6ee81ec5','capsule_sha256':'ed0cbf2a3a05f41a4627dde2c9a6283b680b6621ae077b02b55d70f34b608bea'},
 'V65':{'commit':'f38111a8dea3b70853bda7c033abf356ee832e42','source_freeze_sha256':'9fba790810242d50abc1ecc88ee0e88a8a3b16278a706bf8508eaba933114732','capsule_sha256':'0ca7772ab731ad13194e7c4aa48c194895baf6ad5f56d279a67119430bd47301'}}
HELPERS={'guards.py':'217311d65b25fc6e3c64c9fffede9035ebf2e2778ea40744818937abee089f40','json_spans.py':'2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05'}
PROOFS={
 'candidate-config.json':'29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8',
 'TRAIN_RAW.json':'a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7',
 'PREPARATION_DEPENDENCIES.json':'4e722d6c47f88a720ad067c2b88b79cc04d749cdfbad5438cd47225d778f4893',
 'PREPARATION.json':'d6cbd82954ea1906e27822eed87b60e216bf04ebbe056ee283cccbb3dc1833c9',
 'FULL_GATE.json':'4e3e46dd2c22738e4832cfaa8c53d6cfa7ffd78394fd1d9ca3435d7818c016a2',
 'V65_SOURCE_ONLY_STAGE.json':'06d11d1b9949f2a45054e9044a6f335f7328c12d5d205647dfd23b247ed8d4b6',
 'V64_SOURCE59.json':SOURCES['V64']['source_freeze_sha256'],
 'V65_SOURCE59.json':SOURCES['V65']['source_freeze_sha256']}
QUESTION_FILE='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
STATUS='TRAIN_DEV_SOURCE_INTENT_DIAGNOSTIC_ONLY'
FIELDS={'measure','entities','period','unit','grouping','operation','output','predicates','comparison'}
sys.dont_write_bytecode=True

def require(value,message):
 if not value:raise RuntimeError(message)

def digest(value):
 return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def sha(path):
 p=Path(path);require(p.is_file() and not any(v.is_symlink() for v in (p,*p.parents)),'regular pinned file')
 with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def load(name,path,pin):
 require(sha(path)==pin,'held helper pin');m=types.ModuleType(name);m.__file__=str(path)
 exec(compile(path.read_bytes(),str(path),'exec'),m.__dict__);return m

def select_dev(lines,dev,holdout,spans):
 require(dev and holdout and not dev&holdout,'disjoint frozen split')
 selected=[];seen=set();businesses=Counter();skipped=0
 for line in lines:
  text=line.strip();require(text.startswith('{') and spans.end(text,0)==len(text),'one whole object root')
  pairs=list(spans.members(text));require(len(pairs)==len({k for k,v in pairs}) and {k for k,v in pairs}=={'id','business_id','question','as_of_date'},'unique question-only root members')
  values=dict(pairs);qid=json.loads(values['id']);biz=json.loads(values['business_id'])
  require(isinstance(qid,str) and qid and qid not in seen and isinstance(biz,str) and biz in dev|holdout,'unique known question header')
  seen.add(qid);businesses[biz]+=1
  if biz in holdout:skipped+=1;continue  # No question or as_of value decoding.
  q=json.loads(text);require(set(q)==set(values) and all(isinstance(q[k],str) and q[k] for k in q),'selected DEV question shape')
  require(q['id']==qid and q['business_id']==biz,'selected header parity');selected.append(q)
 require(selected,'nonempty complete DEV cohort')
 return selected,{'total_headers':len(seen),'DEV_bodies_decoded':len(selected),'holdout_headers':skipped,'business_headers':dict(businesses)}

def intent_method(path):
 tree=ast.parse(path.read_bytes());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='PlanPipeline')
 return next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_intent')

def compile_intent(method,path,namespace):
 exec(compile(ast.Module(body=[method],type_ignores=[]),str(path),'exec'),namespace);return namespace['_intent']

class NoModel:
 def __init__(self):self.attempts=0
 def chat(self,*a,**k):self.attempts+=1;raise RuntimeError('model forbidden')

def field_signatures(contract):
 fields=(contract or {}).get('fields',{});require(set(fields)<=FIELDS,'known contract field names')
 return {f:{'state':v.get('state'),'value_type':type(v.get('value')).__name__,'value_sha256':digest(v.get('value')),
  'entry_sha256':digest(v),'semantic_evidence_references':sum(e.get('source')=='semantic' for e in v.get('evidence',[]))} for f,v in fields.items()}

def check_binding(b):
 require(b.get('status')=='BOUND_DIAGNOSTIC_ONLY' and b.get('native_root')==str(BASE),'actual root binding pending')
 require(set(b.get('sources',{}))==set(SOURCES),'both source bindings')
 for version,spec in b['sources'].items():
  require(all(spec.get(k)==v for k,v in SOURCES[version].items()),'source identity mismatch')
  for key in ['root','capsule_path']:
   p=Path(spec.get(key,''));require(p.is_absolute() and p.is_relative_to('/marimo') and '..' not in p.parts,'owned absolute source path')
  require(len(spec.get('capsule_sha256',''))==64,'actual source capsule pending')
 require(b.get('native_model_calls')==0 and b.get('V65_preparation_or_full_gate_claimed') is False,'diagnostic-only binding')

def check_stage(stage):
 require(stage.get('status')=='EXACT_V65_SOURCE_STAGED_ONLY_NOT_NATIVE_FULL_GATE' and stage.get('source_commit')==SOURCES['V65']['commit']
  and stage.get('source59_sha256')==SOURCES['V65']['source_freeze_sha256'] and stage.get('archive_sha256')==SOURCES['V65']['capsule_sha256'],'actual source-only V65 stage identity')
 require(tuple(stage.get(k) for k in ['regular_members','manifest_entries_verified','source_files_verified'])==(312,311,59)
  and stage.get('native_full_gate_started') is False and stage.get('model_calls')==stage.get('question_or_reference_bodies_read')==0
  and stage.get('source_only_compatibility_diagnostic_may_bind_separately') is True,'source-only stage is not a full or preparation gate')

def compare(left,right):
 require((left.get('version'),right.get('version'))==('V64','V65'),'paired source versions')
 for result in [left,right]:
  require(result.get('status')==STATUS and result.get('source')==SOURCES[result['version']],'completed held source output')
  snapshot=result.get('protected_snapshot',{})
  require(snapshot.get('unchanged') is True and snapshot.get('before_sha256') and snapshot['before_sha256']==snapshot.get('after_sha256'),'closed protected snapshot')
  require(result.get('blocked_calls')==[] and type(result.get('model_calls')) is int and result['model_calls']==0
   and result.get('PUBLIC_HOLDOUT_or_reference_bodies_decoded')==0 and result.get('V65_preparation_or_full_gate_claimed') is False and result.get('accuracy_claimed') is False,'source-only completed output')
  require(result.get('counts',{}).get('DEV_bodies_decoded')==len(result['rows']),'complete recorded DEV count')
  for row in result['rows']:
   require(set(row)=={'id_sha256','business_id_sha256','question_identity_sha256','fields'} and set(row['fields'])<=FIELDS,'body-free row schema')
   require(all(isinstance(row[k],str) and len(row[k])==64 for k in ['id_sha256','business_id_sha256','question_identity_sha256']),'hashed row identity')
   for value in row['fields'].values():
    require(set(value)=={'state','value_type','value_sha256','entry_sha256','semantic_evidence_references'} and value['state'] in {'known','unknown'} and value['value_type'] in {'str','int','float','bool','dict','list','NoneType'},'body-free field schema')
    require(all(isinstance(value[k],str) and len(value[k])==64 for k in ['value_sha256','entry_sha256']) and type(value['semantic_evidence_references']) is int and value['semantic_evidence_references']>=0,'hashed field identity')
 for key in ['binding_sha256','context_identity_sha256','method_AST_sha256']:
  require(left.get(key) and left[key]==right.get(key),'paired context mismatch')
 a={r['id_sha256']:r for r in left['rows']};b={r['id_sha256']:r for r in right['rows']}
 require(len(a)==len(left['rows']) and len(b)==len(right['rows']) and set(a)==set(b),'complete unique DEV join')
 changes=[];counts=Counter();biz=Counter()
 for key,old in a.items():
  new=b[key];require(all(old[k]==new[k] for k in ['business_id_sha256','question_identity_sha256']),'original DEV row identity')
  delta=sorted(f for f in set(old['fields'])|set(new['fields']) if old['fields'].get(f)!=new['fields'].get(f))
  require(set(delta)<=FIELDS,'known changed fields')
  if delta:
   changes.append({'id_sha256':key,'business_id_sha256':old['business_id_sha256'],'fields':delta,
    'before':{f:old['fields'].get(f) for f in delta},'after':{f:new['fields'].get(f) for f in delta}})
   counts.update(delta);biz[old['business_id_sha256']]+=1
 return {'status':'PAIRED_TRAIN_DEV_INTENT_DIAGNOSTIC_ONLY','rows_compared':len(a),'changed_contracts':len(changes),
  'changed_fields':dict(counts),'changed_business_counts':dict(biz),'changed':changes,
  'binding_sha256':left['binding_sha256'],'context_identity_sha256':left['context_identity_sha256'],
  'question_answer_or_evidence_literals':False,'V65_preparation_or_full_gate_claimed':False,'accuracy_claimed':False}

def run(version,binding_pin):
 require(Path(__file__).resolve()==BASE/'worker.py' and sha(BASE/'BINDING.json')==binding_pin,'fixed bound worker location')
 binding=json.loads((BASE/'BINDING.json').read_bytes());check_binding(binding)
 require(sha(BASE/'worker.py')==binding['worker_sha256'],'bound worker pin')
 output=BASE/'out'/(version+'.json');require(not output.exists() and not output.is_symlink(),'fresh output')
 guards=load('held_guards',BASE/'guards.py',HELPERS['guards.py']);spans=load('held_spans',BASE/'json_spans.py',HELPERS['json_spans.py'])
 fixed={BASE/'worker.py':binding['worker_sha256'],BASE/'BINDING.json':binding_pin,**{BASE/n:p for n,p in HELPERS.items()},**{BASE/'proofs'/n:p for n,p in PROOFS.items()}}
 require(all(sha(p)==pin for p,pin in fixed.items()),'tool/proof pins')
 maps={v:json.loads((BASE/'proofs'/(v+'_SOURCE59.json')).read_bytes()) for v in SOURCES}
 for v,spec in binding['sources'].items():
  fp=Path(spec['root']).parent/'SOURCE_FREEZE.json';fixed[fp]=spec['source_freeze_sha256'];fixed[Path(spec['capsule_path'])]=spec['capsule_sha256']
  require(len(maps[v])==59 and sha(fp)==spec['source_freeze_sha256'],'actual source freeze')
 stage_path=Path(binding['sources']['V65']['root']).parent/'SOURCE_ONLY_STAGE.json'
 fixed[stage_path]=PROOFS['V65_SOURCE_ONLY_STAGE.json'];require(sha(stage_path)==PROOFS['V65_SOURCE_ONLY_STAGE.json'],'actual stage receipt pin')
 check_stage(json.loads((BASE/'proofs/V65_SOURCE_ONLY_STAGE.json').read_bytes()))
 proof=BASE/'proofs';deps=json.loads((proof/'PREPARATION_DEPENDENCIES.json').read_bytes())
 require(len(deps)==27 and all(all(m[n]==pin for n,pin in deps.items()) for m in maps.values()),'same27 preparation dependencies')
 prep=json.loads((proof/'PREPARATION.json').read_bytes());full=json.loads((proof/'FULL_GATE.json').read_bytes())
 require(prep['source_freeze_sha256']==SOURCES['V64']['source_freeze_sha256'] and prep['full_gate_sha256']==PROOFS['FULL_GATE.json'] and prep['cold'] is True and prep['old_cache_adopted'] is False and not prep['failed'],'actual V64 cold preparation')
 require(prep['preparation_dependencies']==deps and (prep['cache_version'],prep['semantic_version'])==(8,38) and all(prep[k]==0 for k in ['model_calls','preparation_llm_calls','question_payloads_decoded','reference_files_opened']),'source-only preparation provenance')
 require(full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['candidate_name']=='V64' and full['source_freeze_sha256']==SOURCES['V64']['source_freeze_sha256'] and tuple(full[k] for k in ['selected_cases','passed','skipped','deselected','failures','errors','returncode'])==(4354,4341,13,1,0,0,0),'actual V64 full proof')
 for value in full['evidence'].values():fixed[Path(value['path'])]=value['sha256']
 raw=json.loads((proof/'TRAIN_RAW.json').read_bytes());raw_files={n:v['sha256'] for n,v in raw['files'].items()};raw_files['questions.jsonl']=QUESTION_FILE
 require(len(raw_files)==161 and raw_files==prep['raw_inputs_sha256'] and len(prep['prepared_files'])==120,'original raw/cache inventories')
 split_maps=[json.loads((Path(binding['sources'][v]['root'])/'src/plan/splits.json').read_bytes()) for v in SOURCES]
 require(split_maps[0]==split_maps[1],'same frozen split');split=split_maps[0];dev=set(split['dev']);holdout=set(split['holdout'])
 require(len(dev)==20 and len(holdout)==10 and not dev&holdout,'frozen20 DEV/10 HOLDOUT')
 hits=[];io=guards.IOFence(output.parent,TRAIN/'questions.jsonl',hits);guards.ACTIVE_IO=io;sys.addaudithook(io)
 trees=[(Path(binding['sources'][v]['root'])/'src',{n[4:]:pin for n,pin in maps[v].items()}) for v in SOURCES]
 trees += [(TRAIN,raw_files)]+[(WORK/f,{n[len(f)+1:]:pin for n,pin in prep['prepared_files'].items() if n.startswith(f+'/')}) for f in ['db','sem','metadata']]
 before,count=guards.snapshot_trees(trees,fixed)
 io.hashing=(TRAIN/'questions.jsonl').resolve()
 try:
  with (TRAIN/'questions.jsonl').open() as stream:questions,selection=select_dev(stream,dev,holdout,spans)
 finally:io.hashing=None
 require(set(selection['business_headers'])==dev|holdout and {q['business_id'] for q in questions}==dev,'all original split businesses')
 root=Path(binding['sources'][version]['root']);source=maps[version]
 guards.require_clean_source_imports();guards.fresh_bytecode_namespace(output);sys.meta_path.insert(0,guards.ImportFence(hits));sys.path.insert(0,str(root))
 evaluator=__import__('src.evaluator',fromlist=['*']);guards.fence_evaluator(evaluator,hits)
 import duckdb
 from importlib.metadata import version as package_version
 require(package_version('duckdb')=='1.5.4','native DuckDB version')
 gate=guards.IndexFence(duckdb.connect,{WORK/'sem'/(b+'.sem.duckdb') for b in dev},hits);duckdb.connect=gate.connect
 for name in ['sql','query','execute']:setattr(duckdb,name,lambda *a,_name=name,**k:guards.trip(hits,'duckdb.'+_name))
 from src.plan import intent,periods
 from src.plan.names import NameIndex
 from src.plan.semantic import load_semantic,SEM_VERSION
 from src.plan.rules import enabled_measures,enabled_comparisons,approved_ranking_criteria
 from src.plan.json_schema import surface_measures
 from src.agent.data_layer import CACHE_VERSION
 require((CACHE_VERSION,SEM_VERSION)==(8,38),'CACHE8 SEM38')
 cfg=types.SimpleNamespace(**json.loads((proof/'candidate-config.json').read_bytes()))
 require(cfg.intent_source=='deterministic' and cfg.intent_checks and cfg.extended_tools,'exact deterministic candidate options')
 rulebook=(TRAIN/'rulebook.md').read_text();calendar=periods.load_calendar(str(TRAIN/'calendar.csv'))
 method=intent_method(root/'src/plan/pipeline.py');other=intent_method(Path(binding['sources']['V65' if version=='V64' else 'V64']['root'])/'src/plan/pipeline.py')
 require(ast.dump(method,include_attributes=False)==ast.dump(other,include_attributes=False),'same exact intent method')
 f=compile_intent(method,root/'src/plan/pipeline.py',dict(question_evidence=intent.question_evidence,enabled_measures=enabled_measures,surface_measures=surface_measures,approved_ranking_criteria=approved_ranking_criteria))
 contexts={};rows=[];known=Counter();none=0
 for q in questions:
  biz=q['business_id']
  if biz not in contexts:
   sem=load_semantic(WORK/'sem',biz);gate.active=True
   try:names=NameIndex.from_semantic(sem)
   finally:gate.active=False
   contexts[biz]=sem,names
  fake=types.SimpleNamespace(_sem_names=lambda b:contexts[b],rulebook=rulebook,cal=calendar,comparisons=enabled_comparisons(rulebook),llm=NoModel())
  contract,extraction=f(fake,q,cfg);require(extraction is None and fake.llm.attempts==0,'no extraction/model')
  fields=field_signatures(contract);known.update(k for k,v in fields.items() if v['state']=='known');none+=contract is None
  rows.append({'id_sha256':digest(q['id']),'business_id_sha256':digest(biz),'question_identity_sha256':digest(q),'fields':fields})
 after,after_count=guards.snapshot_trees(trees,fixed);require(before==after and count==after_count and not hits,'protected closure unchanged')
 require(all(Path(m.__file__).resolve().is_relative_to(root) and sha(m.__file__)==source[Path(m.__file__).relative_to(root).as_posix()] for n,m in sys.modules.items() if n=='src' or n.startswith('src.')),'all imported source files pinned')
 result={'status':STATUS,'version':version,'source':SOURCES[version],'binding_sha256':binding_pin,
  'context_identity_sha256':digest({'preparation':PROOFS['PREPARATION.json'],'raw':raw_files,'dependencies':deps,'splits':split,'config':PROOFS['candidate-config.json']}),
  'method_AST_sha256':digest(ast.dump(method,include_attributes=False)),'rows':rows,
  'counts':{'all_headers':selection['total_headers'],'DEV_bodies_decoded':len(rows),'HOLDOUT_headers_only':selection['holdout_headers'],'DEV_businesses':len(contexts),'known_fields':dict(known),'intent_gate_none':none,'per_business':{digest(k):v for k,v in selection['business_headers'].items()}},
  'protected_snapshot':{'before_sha256':before,'after_sha256':after,'files':count,'unchanged':True},'NameIndex_readonly_queries':gate.queries,
  'model_calls':0,'SQL_answer_evaluations':0,'source_fact_certificates_evaluated':0,'blocked_calls':hits,
  'PUBLIC_HOLDOUT_or_reference_bodies_decoded':0,'question_answer_or_evidence_literals':False,
  'V65_preparation_or_full_gate_claimed':False,'accuracy_claimed':False}
 output.parent.mkdir(parents=True,exist_ok=True)
 with output.open('x') as stream:json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
 print(json.dumps({'status':STATUS,'version':version,'rows':len(rows),'changed_fields':'compare after both children'}))

def main():
 p=argparse.ArgumentParser();p.add_argument('--version',choices=list(SOURCES));p.add_argument('--binding-sha256');p.add_argument('--compare',nargs=2,type=Path);p.add_argument('--output',type=Path);a=p.parse_args()
 require(bool(a.version)!=bool(a.compare),'choose run or comparison')
 if a.version:require(a.binding_sha256 and not a.output,'bound run arguments');run(a.version,a.binding_sha256)
 else:
  require(a.output and not a.output.exists() and not a.output.is_symlink(),'fresh comparison output')
  value=compare(*[json.loads(v.read_bytes()) for v in a.compare])
  with a.output.open('x') as stream:json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n')
  print(json.dumps({k:v for k,v in value.items() if k in ['status','rows_compared','changed_contracts','changed_fields']}))

if __name__=='__main__':
 try:main()
 except BaseException as e:
  print(json.dumps({'status':'FAILED_CLOSED','error_type':type(e).__name__,'error_sha256':digest(str(e))}),file=sys.stderr);raise SystemExit(2)
