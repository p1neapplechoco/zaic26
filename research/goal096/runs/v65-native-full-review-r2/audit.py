"""Independent local reopen of V65 native full gate; no native/model/HF actions."""
import base64,hashlib,io,json,pathlib,re,subprocess,tarfile,xml.etree.ElementTree as ET
ROOT=pathlib.Path('/home/pineapple/Desktop/projects/zaic26');RUNS=ROOT/'research/goal096/runs'
PACK=RUNS/'v65-native-full-packet-v1';A=PACK/'actual-native-v1';OUT=pathlib.Path(__file__).resolve().parent
WT=ROOT/'outputs/worktrees/v65-workday-grouping';COMMIT='f38111a8dea3b70853bda7c033abf356ee832e42'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def safe(member):return member.isfile() and not pathlib.PurePosixPath(member.name).is_absolute() and '..' not in pathlib.PurePosixPath(member.name).parts
files={p.relative_to(A).as_posix():sha(p) for p in A.rglob('*') if p.is_file()};assert len(files)==19 and not any(p.is_symlink() for p in A.rglob('*'))
meta=read(PACK/'ACTUAL_MIRROR.json');assert meta['members']==19 and meta['FULL_GATE_sha256']=='1593d7efba3ac131380a393c664c5f93e2816eb67f33ca223046245a6ebf02a0'
lines=(PACK/'native-final-mirror.out').read_text().splitlines();assert [json.loads(l.split(' ',1)[1]) for l in lines if l.startswith('MIRROR_META ')]==[meta]
blob=base64.b64decode(''.join(l.split(' ',1)[1] for l in lines if l.startswith('MIRROR_CHUNK ')),validate=True)
assert len(blob)==meta['bytes']==283488 and hashlib.sha256(blob).hexdigest()==meta['sha256']=='a70789126d148e42d5324d5ce78a6eb82876fdb3148dd2f3853f8a21b3385996'
with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as archive:
 members=archive.getmembers();assert len(members)==19 and len({m.name for m in members})==19 and {m.name for m in members}==set(files)
 assert all(safe(m) and m.size<=16*1024**2 for m in members) and sum(m.size for m in members)<=64*1024**2
 assert all(archive.extractfile(m).read()==(A/m.name).read_bytes() for m in members)
gate=read(A/'out/FULL_GATE.json');assert sha(A/'out/FULL_GATE.json')==meta['FULL_GATE_sha256']
assert gate['status']=='PASS_NATIVE_FULL_CPU_GATE' and gate['candidate_name']=='V65' and gate['candidate_commit']==COMMIT
assert tuple(gate[k] for k in ['selected_cases','passed','skipped','deselected','failures','errors','returncode'])==(4407,4394,13,1,0,0,0) and type(gate['returncode']) is int
assert gate['worker_sha256']==sha(A/'run_full.py')=='b045518603af0d7aca6fb9f147d4fdb07e0a138f7e037bf85884cbb25ba8e5aa'
assert gate['new_skips_or_assertion_edits']==0 and gate['original_tests_and_support_unchanged'] is True
for name,spec in gate['evidence'].items():assert pathlib.PurePosixPath(spec['path']).name==name and sha(A/'out'/name)==spec['sha256']
assert len(gate['evidence'])==6
spec=read(A/'GATE_INPUTS.json');source=read(A/'SOURCE_FREEZE.json');package=read(A/'PACKAGE_MANIFEST.json')
assert sha(A/'GATE_INPUTS.json')==gate['capsule_inventory_sha256']=='810f01164668239f3bf429a40db3d3c2f1ac48330b4db539fe7e94286ed3008a'
assert len(source)==59 and sha(A/'SOURCE_FREEZE.json')==spec['source_freeze_sha256']==gate['source_freeze_sha256']=='9fba790810242d50abc1ecc88ee0e88a8a3b16278a706bf8508eaba933114732'
assert spec['candidate_commit']==COMMIT and spec['expected_selected_cases']==4407 and spec['parent_V64_selected_cases']==4354 and spec['parent_V64_case_ids_preserved'] is True and spec['preparation_dependency_changes']==0 and spec['dataset_QA_copied'] is False
assert len(package)==311 and len(spec['capsule_files'])==305
assert read(A/'out/SOURCE_BEFORE.json')==read(A/'out/SOURCE_AFTER.json')==spec['capsule_files']
assert all(spec['capsule_files'][n]==pin for n,pin in source.items())
assert sha(PACK/'capsule.tar.gz')=='0ca7772ab731ad13194e7c4aa48c194895baf6ad5f56d279a67119430bd47301'
with tarfile.open(PACK/'capsule.tar.gz',mode='r:gz') as archive:
 members=archive.getmembers();assert len(members)==312 and len({m.name for m in members})==312 and all(safe(m) for m in members)
 assert {m.name for m in members}==set(package)|{'PACKAGE_MANIFEST.json'}
 for m in members:
  data=archive.extractfile(m).read()
  if m.name=='PACKAGE_MANIFEST.json':assert data==(A/'PACKAGE_MANIFEST.json').read_bytes();continue
  p=package[m.name];assert len(data)==p['bytes'] and hashlib.sha256(data).hexdigest()==p['sha256']
  if m.name.startswith('candidate/'):
   name=m.name[len('candidate/'):];assert spec['capsule_files'][name]==p['sha256']
  else:assert data==(A/m.name).read_bytes()
for n,pin in source.items():
 assert sha(WT/n)==pin
 assert hashlib.sha256(subprocess.check_output(['git','-C',str(WT),'show',COMMIT+':'+n])).hexdigest()==pin
fixtures=read(A/'TEST_FIXTURE_RESTORE.json');fb=read(A/'out/FIXTURES_BEFORE.json');fa=read(A/'out/FIXTURES_AFTER.json')
assert sha(A/'TEST_FIXTURE_RESTORE.json')==gate['test_fixture_restore_sha256']==spec['test_fixture_restore_sha256']
assert len(fixtures['files'])==len(fb)==14 and fb==fa=={n:p['sha256'] for n,p in fixtures['files'].items()}
assert fixtures['model_imports']==fixtures['selected_model_optimizer_steps']==0
baseline=read(A/'BASELINE_CASES.json');expected=read(A/'EXPECTED_CASES.json');assert sha(A/'BASELINE_CASES.json')==gate['baseline_cases_sha256']==spec['baseline_cases_sha256']=='5bf584f34cfa08acc2c598a33929d3e85a165e336a4acd4b60ba0e7bc9a97f3d'
assert sha(A/'EXPECTED_CASES.json')==gate['expected_cases_sha256']==spec['expected_cases_sha256']=='71116f6f11a893d0f996014796b3b10b4b41755f9448207fb0d724e61c0e7223'
cases=ET.parse(A/'out/full.xml').getroot().findall('.//testcase');ids=[(c.get('classname',''),c.get('name','')) for c in cases]
assert len(ids)==len(set(ids))==4407 and set(ids)=={tuple(x) for x in expected['cases']}
assert not any(c.find(kind) is not None for c in cases for kind in ['failure','error'])
skips={(c.get('classname',''),c.get('name','')):c.find('skipped').get('message','') for c in cases if c.find('skipped') is not None}
assert len(skips)==13 and skips=={tuple(x['id']):x['reason'] for x in baseline['skips']}
original={tuple(x) for x in baseline['original_4010_case_ids']};assert len(original)==4010 and original<=set(ids)
parent=read(RUNS/'v64-native-full-packet-v1/actual-native-v1/EXPECTED_CASES.json');parent_ids={tuple(x) for x in parent['cases']}
assert len(parent_ids)==4354 and parent_ids<=set(ids)
new=set(ids)-parent_ids;assert len(new)==53 and all(x[0]=='tests.test_plan_workday_grouping' for x in new)
assert sum(x[0]=='tests.test_plan_calendar_day_count' for x in ids)==49
tail=(A/'out/full.log').read_bytes()[-5000:];assert re.findall(rb'(\d+) deselected',tail)[-1]==b'1'
assert re.search(rb'4394 passed',tail) and re.search(rb'13 skipped',tail)
launch=read(A/'out/launch.json');result=read(A/'out/result.json');outer=read(A/'ROOT_LAUNCH.json');poll=read(A/'ROOT_POLL.json')
assert (launch['pid'],launch['pgid'],launch['proc_start_ticks'])==(47719,47719,1971891)
assert launch['supervisor']=={'pid':47718,'pgid':47718,'proc_start_ticks':1971857}
assert (result['pid'],result['proc_start_ticks'])==(launch['pid'],launch['proc_start_ticks']) and type(result['returncode']) is int and result['returncode']==0 and result['status']=='passed'
assert (outer['pid'],outer['pgid'],outer['start_ticks'])==(47718,47718,1971857) and outer['worker_sha256']==gate['worker_sha256']
assert poll['pid']==outer['pid'] and type(poll['returncode']) is int and poll['returncode']==0 and poll['root_launch_sha256']==sha(A/'ROOT_LAUNCH.json')
assert result['started_utc']==launch['started_utc'] and result['source_before_after_unchanged'] is True and result['test_fixtures_before_after_unchanged'] is True
assert files=={p.relative_to(A).as_posix():sha(p) for p in A.rglob('*') if p.is_file()}
summary={'status':'PASS_INDEPENDENT_V65_NATIVE_FULL_CLOSURE','FULL_GATE_sha256':sha(A/'out/FULL_GATE.json'),'mirror_safe_unique_regular_members':19,'capsule_regular_members':312,'manifest_entries_reopened':311,'source_payloads_before_after_verified':305,'fixture_before_after_hashes_verified':14,'Git_and_worktree_source_objects_verified':59,'original_baseline_case_ids_retained':4010,'V64_parent_case_ids_retained':4354,'new_owner_cases':53,'exact_XML_case_ids':4407,'passed':4394,'original_skips_and_reasons_exact':13,'original_deselected':1,'failures':0,'errors':0,'child':{'pid':47719,'start_ticks':1971891,'actual_integer_returncode':0},'outer':{'pid':47718,'start_ticks':1971857,'actual_owned_returncode':0},'finished_utc':result['finished_utc'],'source_commit':COMMIT,'source59_sha256':gate['source_freeze_sha256'],'local_evidence_before_after_unchanged':True,'model_quality_or_V65_preparation_claimed':False,'DEV_contract_changes':0,'actual_question_reference_bodies_read':0,'native_model_HF_network_calls':0,'production_edits':0,'limits':['Native unit-fixture hashes are verified through immutable before/after receipts; no native fixture files were downloaded or reread.','CPU gate and zero DEV contract change do not establish candidate quality gain.'],'evidence_file_pins':files}
assert not (OUT/'REVIEW.json').exists();(OUT/'REVIEW.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps({k:summary[k] for k in ['status','passed','original_skips_and_reasons_exact','original_deselected','V64_parent_case_ids_retained','new_owner_cases']}))
