"""Independent body-free audit of the completed V64/V65 DEV witness mirror."""
import ast,base64,hashlib,io,json,pathlib,tarfile
from collections import Counter
from datetime import datetime

ROOT=pathlib.Path('/home/pineapple/Desktop/projects/zaic26')
TOOLS=ROOT/'research/goal096/runs/v65-intent-witness-tools'
M=TOOLS/'actual-native-v1';OUT=pathlib.Path(__file__).resolve().parent
BIND='ac47cf66e7be945568e2814094e7a973b7f4298149eaa436c8d8e65afb48d33f'
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def hashed(x):return isinstance(x,str) and len(x)==64 and all(c in '0123456789abcdef' for c in x)

members={p.relative_to(M).as_posix():sha(p) for p in M.rglob('*') if p.is_file()}
assert len(members)==15 and not any(p.is_symlink() for p in M.rglob('*'))
metadata=load(TOOLS/'ACTUAL_MIRROR.json');assert metadata=={'bytes':896190,'sha256':'5c3faf89bf6df463f4e92d41efb30e5b63c4b7f70ed8c3c284eebe4ade513162','files':15,'controller_poll':0}
lines=(TOOLS/'actual-native-mirror.out').read_text().splitlines()
assert [json.loads(l.split(' ',1)[1]) for l in lines if l.startswith('MIRROR_META ')]==[metadata]
blob=base64.b64decode(''.join(l.split(' ',1)[1] for l in lines if l.startswith('MIRROR_CHUNK ')),validate=True)
assert len(blob)==metadata['bytes'] and hashlib.sha256(blob).hexdigest()==metadata['sha256']
with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as archive:
    entries=archive.getmembers();assert len(entries)==15 and len({e.name for e in entries})==15
    assert all(e.isfile() and not pathlib.PurePosixPath(e.name).is_absolute() and '..' not in pathlib.PurePosixPath(e.name).parts for e in entries)
    assert {e.name for e in entries}==set(members)
    assert all(archive.extractfile(e).read()==(M/e.name).read_bytes() for e in entries)

bound=TOOLS/'bound-v1';assert sha(bound/'BINDING.json')==BIND
pins=load(bound/'PINS.json');assert len(pins)==12
for n,p in pins.items():assert sha(bound/n)==p['sha256'] and (bound/n).stat().st_size==p['bytes']
binding=load(bound/'BINDING.json');base=pathlib.Path(binding['native_root'])
assert binding['status']=='BOUND_DIAGNOSTIC_ONLY' and binding['V65_preparation_or_full_gate_claimed'] is False
proof=bound/'proofs';maps={v:load(proof/(v+'_SOURCE59.json')) for v in ['V64','V65']}
deps=load(proof/'PREPARATION_DEPENDENCIES.json');prep=load(proof/'PREPARATION.json');full=load(proof/'FULL_GATE.json')
assert len(deps)==27 and len(prep['prepared_files'])==120
for v,folder in [('V64','v64-modifier-ownership'),('V65','v65-workday-grouping')]:
    assert len(maps[v])==59 and sha(proof/(v+'_SOURCE59.json'))==binding['sources'][v]['source_freeze_sha256']
    assert all(maps[v][n]==p for n,p in deps.items())
    assert all(sha(ROOT/'outputs/worktrees'/folder/n)==p for n,p in maps[v].items())
assert prep['preparation_dependencies']==deps and prep['source_freeze_sha256']==binding['sources']['V64']['source_freeze_sha256']
assert prep['full_gate_sha256']==sha(proof/'FULL_GATE.json') and prep['cold'] is True and prep['old_cache_adopted'] is False and not prep['failed']
assert (prep['cache_version'],prep['semantic_version'])==(8,38)
assert all(prep[k]==0 for k in ['model_calls','preparation_llm_calls','question_payloads_decoded','reference_files_opened'])
assert full['status']=='PASS_NATIVE_FULL_CPU_GATE' and full['source_freeze_sha256']==binding['sources']['V64']['source_freeze_sha256']
assert tuple(full[k] for k in ['selected_cases','passed','skipped','deselected','failures','errors','returncode'])==(4354,4341,13,1,0,0,0)

# Independently reconstruct the native protected snapshot from the held manifests.
expected={}
for v,spec in binding['sources'].items():
    root=pathlib.Path(spec['root']);expected.update({str(root/n):p for n,p in maps[v].items()})
    expected[str(root.parent/'SOURCE_FREEZE.json')]=spec['source_freeze_sha256']
    expected[spec['capsule_path']]=spec['capsule_sha256']
raw={n:v['sha256'] for n,v in load(proof/'TRAIN_RAW.json')['files'].items()}
raw['questions.jsonl']='b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1'
assert len(raw)==161 and raw==prep['raw_inputs_sha256']
train=pathlib.Path('/marimo/goal096-v53-recovery/train30-raw/data/train');work=pathlib.Path('/marimo/goal096-v64-train30-cold-v1')
expected.update({str(train/n):p for n,p in raw.items()});expected.update({str(work/n):p for n,p in prep['prepared_files'].items()})
assert all(n.split('/')[0] in {'db','sem','metadata'} for n in prep['prepared_files'])
for n,p in pins.items():expected[str(base/n)]=p['sha256']
stage=pathlib.Path(binding['sources']['V65']['root']).parent/'SOURCE_ONLY_STAGE.json'
expected[str(stage)]=sha(proof/'V65_SOURCE_ONLY_STAGE.json')
for spec in full['evidence'].values():expected[spec['path']]=spec['sha256']
assert len(expected)==422;expected_snapshot=digest(expected)
split=load(ROOT/'outputs/worktrees/v64-modifier-ownership/src/plan/splits.json')
dev={digest(v) for v in split['dev']};holdout={digest(v) for v in split['holdout']};assert len(dev)==20 and len(holdout)==10 and not dev&holdout
context=digest({'preparation':sha(proof/'PREPARATION.json'),'raw':raw,'dependencies':deps,'splits':split,'config':sha(proof/'candidate-config.json')})
methods=[]
for folder in ['v64-modifier-ownership','v65-workday-grouping']:
    tree=ast.parse((ROOT/'outputs/worktrees'/folder/'src/plan/pipeline.py').read_bytes());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='PlanPipeline')
    methods.append(ast.dump(next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_intent'),include_attributes=False))
assert methods[0]==methods[1];method_hash=digest(methods[0])

records={v:load(M/'out'/(v+'.json')) for v in ['V64','V65']};indices={};field_pairs=0
FIELDS={'measure','entities','period','unit','grouping','operation','output','predicates','comparison'}
for v,r in records.items():
    assert r['status']=='TRAIN_DEV_SOURCE_INTENT_DIAGNOSTIC_ONLY' and r['version']==v
    assert r['source']=={k:binding['sources'][v][k] for k in ['commit','source_freeze_sha256','capsule_sha256']}
    assert r['binding_sha256']==BIND and r['context_identity_sha256']==context and r['method_AST_sha256']==method_hash
    assert r['protected_snapshot']=={'before_sha256':expected_snapshot,'after_sha256':expected_snapshot,'files':422,'unchanged':True}
    assert r['blocked_calls']==[] and r['question_answer_or_evidence_literals'] is False
    assert all(r[k]==0 for k in ['model_calls','SQL_answer_evaluations','source_fact_certificates_evaluated','PUBLIC_HOLDOUT_or_reference_bodies_decoded'])
    assert r['V65_preparation_or_full_gate_claimed'] is False and r['accuracy_claimed'] is False and r['NameIndex_readonly_queries']==468
    assert len(r['rows'])==1897;idx={row['id_sha256']:row for row in r['rows']};assert len(idx)==1897;indices[v]=idx
    known=Counter();business=Counter()
    for row in r['rows']:
        assert set(row)=={'id_sha256','business_id_sha256','question_identity_sha256','fields'}
        assert all(hashed(row[k]) for k in ['id_sha256','business_id_sha256','question_identity_sha256']) and row['business_id_sha256'] in dev
        assert set(row['fields'])==FIELDS;business[row['business_id_sha256']]+=1
        for name,f in row['fields'].items():
            assert set(f)=={'state','value_type','value_sha256','entry_sha256','semantic_evidence_references'}
            assert f['state'] in {'known','unknown'} and hashed(f['value_sha256']) and hashed(f['entry_sha256'])
            assert type(f['semantic_evidence_references']) is int and f['semantic_evidence_references']>=0
            if f['state']=='known':known[name]+=1
            else:assert f['value_type']=='NoneType' and f['value_sha256']==digest(None)
    c=r['counts'];assert (c['all_headers'],c['DEV_bodies_decoded'],c['HOLDOUT_headers_only'],c['DEV_businesses'],c['intent_gate_none'])==(3000,1897,1103,20,0)
    assert c['known_fields']==dict(known) and set(c['per_business'])==dev|holdout and sum(c['per_business'].values())==3000
    assert dict(business)=={k:n for k,n in c['per_business'].items() if k in dev} and sum(n for k,n in c['per_business'].items() if k in holdout)==1103
assert set(indices['V64'])==set(indices['V65']);changes=[];deltas=Counter();business_delta=Counter()
for key,a in indices['V64'].items():
    b=indices['V65'][key];assert a['business_id_sha256']==b['business_id_sha256'] and a['question_identity_sha256']==b['question_identity_sha256']
    changed=[f for f in FIELDS if a['fields'][f]!=b['fields'][f]];field_pairs+=len(FIELDS)
    if changed:changes.append(key);deltas.update(changed);business_delta[a['business_id_sha256']]+=1
assert field_pairs==17073 and not changes and not deltas and not business_delta
paired=load(M/'out/PAIRED.json')
assert paired=={'status':'PAIRED_TRAIN_DEV_INTENT_DIAGNOSTIC_ONLY','rows_compared':1897,'changed_contracts':0,'changed_fields':{},'changed_business_counts':{},'changed':[],'binding_sha256':BIND,'context_identity_sha256':context,'question_answer_or_evidence_literals':False,'V65_preparation_or_full_gate_claimed':False,'accuracy_claimed':False}
assert [json.loads(l.split(' ',1)[1]) for l in lines if l.startswith('PAIRED_SUMMARY ')]==[paired]

launch=load(M/'control/ROOT_LAUNCH.json');exit=load(M/'control/ROOT_EXIT.json')
assert (launch['pid'],launch['pgid'],launch['start_ticks'])==(39836,39836,1695736) and launch['binding_sha256']==BIND and launch['model_calls_authorized']==0
assert exit['controller_pid']==launch['pid'] and type(exit['controller_returncode']) is int and exit['controller_returncode']==exit['comparison_returncode']==0
child_pids={'V64':39839,'V65':39840};children={}
for v,pid in child_pids.items():
    start=load(M/'control'/(v+'-launch.json'));end=load(M/'control'/(v+'-result.json'))
    assert all(end[k]==value for k,value in start.items()) and type(end['returncode']) is int and end['returncode']==0
    assert (start['version'],start['pid'],start['pgid'],start['start_ticks'],start['binding_sha256'])==(v,pid,pid,1695744,BIND)
    assert start['argv']==['/marimo/zaic26-evaluation-venv/bin/python','-B',str(base/'worker.py'),'--version',v,'--binding-sha256',BIND]
    assert datetime.fromisoformat(launch['started_utc'])<=datetime.fromisoformat(start['started_utc'])<=datetime.fromisoformat(end['observed_finished_utc'])<=datetime.fromisoformat(exit['observed_utc'])
    assert (M/'control'/(v+'.stderr')).read_bytes()==b''
    assert load(M/'control'/(v+'.stdout'))=={'status':'TRAIN_DEV_SOURCE_INTENT_DIAGNOSTIC_ONLY','version':v,'rows':1897,'changed_fields':'compare after both children'}
    children[v]={'pid':pid,'start_ticks':1695744,'returncode':0}
controller_log=[json.loads(line) for line in (M/'control/ROOT_CONTROLLER.log').read_text().splitlines()]
assert {x['version']:x for x in controller_log}=={v:load(M/'control'/(v+'-result.json')) for v in ['V64','V65']}

active_days=sum(row['fields']['measure']['state']=='known' and row['fields']['measure']['value_sha256']==digest('active_days') for row in records['V65']['rows'])
staff=sum(row['fields']['grouping']['state']=='known' and row['fields']['grouping']['value_sha256']==digest('staff') for row in records['V65']['rows'])
assert active_days==staff==0
assert members=={p.relative_to(M).as_posix():sha(p) for p in M.rglob('*') if p.is_file()}
audit={'status':'PASS_INDEPENDENT_COMPLETE_DEV_WITNESS_CLOSURE','archive_sha256':metadata['sha256'],'safe_unique_regular_members_reopened':15,
 'rows_joined':1897,'field_signatures_compared':field_pairs,'changed_contracts':0,'changed_fields':{},'cohort':{'headers':3000,'DEV':1897,'HOLDOUT_opaque':1103,'DEV_businesses':20},
 'source_files_verified_locally':118,'shared_preparation_dependencies':27,'original_V64_prepared_files':120,'raw_input_manifest_files':161,
 'recomputed_context_identity_sha256':context,'recomputed_method_AST_sha256':method_hash,'recomputed_protected_snapshot_sha256':expected_snapshot,'protected_files':422,
 'children':children,'controller':{'pid':39836,'start_ticks':1695736,'returncode':0},'comparison_returncode':0,
 'known_fields_per_mode':records['V65']['counts']['known_fields'],'body_free_observations':{'known_active_days_measure':active_days,'known_staff_grouping':staff},
 'interpretation':'No DEV contract coverage gain observed. The narrow helper requires an active_days workday-count proof; no final known active_days measure or staff grouping appears in this cohort. Per-guard activation/rejection reasons were not recorded, so wording, ownership, completeness and later-overwrite explanations cannot be separated without a separately authorized diagnostic.',
 'limits':['Underlying value/entry hashes cannot be regenerated from body-free signatures; their equality and schema were independently checked, tied to held worker and actual zero-exit protected closure.','Remote raw/prepared bytes were not reread; the expected422-file snapshot was independently reconstructed from held manifests and matched both actual child before/after hashes.','No full V65 preparation/native gate, planner/answer recovery or accuracy claim.'],
 'actual_question_reference_bodies_read':0,'native_model_HF_network_calls':0,'production_edits':0,'mirror_before_after_unchanged':True,
 'file_pins':members}
assert not (OUT/'AUDIT.json').exists();(OUT/'AUDIT.json').write_text(json.dumps(audit,indent=2)+'\n')
print(json.dumps({k:audit[k] for k in ['status','rows_joined','field_signatures_compared','changed_contracts','body_free_observations']}))
