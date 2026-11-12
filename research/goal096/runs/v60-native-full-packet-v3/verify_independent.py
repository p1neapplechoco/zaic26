"""Independent byte/ID/process closure of the actual native full proof; no QA decode."""
from pathlib import Path
import hashlib,json,tarfile,xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent;RUNS=HERE.parent;DOWN=HERE/'independent-hf-download';ACT=DOWN/'actual';V3=ACT/'v3'
CAP=RUNS/'v60-native-full-packet-v2/capsule.tar.gz';SOURCE_RECEIPT=RUNS/'v60-frozen-source-hf-v1/HF_UPLOAD_RECEIPT.json'
COLLECTION=RUNS/'v60-native-collection-v1/COLLECTION.json';WORKER=RUNS/'candidate-native-full-tools/run_full.py';FIXTURE_INPUT=RUNS/'candidate-native-full-tools/FIXTURE_INPUTS.json'
COMMIT='74bc840da5c8b2b2ac90db4514aa46337e834352';FREEZE='5b568c5e7e58eda9967fe81dc203772821072a5795f18174f81f335303fb72f5';CAPSHA='986d2cba95e9bc6cd8768c46c2f494552e8f9be0ee0ba8f630d816778afae913';WORKSHA='b045518603af0d7aca6fb9f147d4fdb07e0a138f7e037bf85884cbb25ba8e5aa'
def sha(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def bh(data):return hashlib.sha256(data).hexdigest()
def read(p):return json.loads(Path(p).read_bytes())
def safe_members(tar):
 members=tar.getmembers();assert len({m.name for m in members})==len(members)
 assert all(m.isfile() and m.name and m.name==Path(m.name).as_posix() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members)
 return members
assert not (HERE/'B_FULL_CLOSURE.json').exists()
receipt=read(HERE/'HF_UPLOAD_RECEIPT.json');download=read(DOWN/'DOWNLOAD.json');assert download['repo_private'] is True and download['owner_verified'] is True and download['revision']==receipt['revision']=='5deeb76f8e18a7853a6f1f2c6ca46e8a4eecdc0c' and sha(HERE/'HF_UPLOAD_RECEIPT.json')==download['receipt_sha256']
for n,pin in receipt['files'].items():assert (DOWN/n).stat().st_size==pin['bytes'] and sha(DOWN/n)==pin['sha256']
manifest=read(DOWN/'ARTIFACT_MANIFEST.json');assert manifest['files']=={n:p for n,p in receipt['files'].items() if n!='ARTIFACT_MANIFEST.json'}
memberpins=read(DOWN/'MEMBERS.json')
with tarfile.open(DOWN/'native-full-gate-proofs.tar.gz') as tar:
 members=safe_members(tar);assert len(members)==len(memberpins)==34 and {m.name for m in members}==set(memberpins)
 for m in members:
  pin=memberpins[m.name]
  with tar.extractfile(m) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==pin['sha256']
  assert m.size==pin['bytes']==(ACT/m.name).stat().st_size and sha(ACT/m.name)==pin['sha256']
assert sha(CAP)==CAPSHA and CAP.stat().st_size==1137376
source_receipt=read(SOURCE_RECEIPT);assert source_receipt['private'] is True and source_receipt['status']=='uploaded_and_download_verified' and source_receipt['all_files_redownloaded_and_sha256_verified'] is True and source_receipt['revision']=='4a8124bc10d1e15b26a529e55f4013a044e7cea7'
assert source_receipt['files']['runs/v60-native-full-packet-v2/capsule.tar.gz']=={'bytes':1137376,'sha256':CAPSHA} and source_receipt['verified_results']['native_full_gate']=='RUNNING_FRESH_V3_EXPECTED4167_NOT_YET_PASS'
stage=SOURCE_RECEIPT.parent/'stage'
for n,pin in source_receipt['files'].items():assert (stage/n).stat().st_size==pin['bytes'] and sha(stage/n)==pin['sha256']
assert len(source_receipt['files'])==19
with tarfile.open(CAP) as tar:
 capmembers=safe_members(tar);assert len(capmembers)==307
 package=json.load(tar.extractfile('PACKAGE_MANIFEST.json'));assert len(package)==306 and set(package)=={m.name for m in capmembers}-{'PACKAGE_MANIFEST.json'}
 for m in capmembers:
  if m.name=='PACKAGE_MANIFEST.json':continue
  pin=package[m.name]
  with tar.extractfile(m) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==pin['sha256']
  assert m.size==pin['bytes']
 for n in ['GATE_INPUTS.json','BASELINE_CASES.json','EXPECTED_CASES.json','SOURCE_FREEZE.json','TEST_FIXTURE_RESTORE.json','PACKAGE_MANIFEST.json']:
  with tar.extractfile(n) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==sha(V3/n)
 inputs=read(V3/'GATE_INPUTS.json');before=read(V3/'out/SOURCE_BEFORE.json');after=read(V3/'out/SOURCE_AFTER.json')
 assert before==after==inputs['capsule_files'] and len(before)==300 and inputs['dataset_QA_copied'] is False and inputs['candidate_commit']==COMMIT
 assert set(before)=={m.name.removeprefix('candidate/') for m in capmembers if m.name.startswith('candidate/')}
 for name,pin in before.items():
  with tar.extractfile('candidate/'+name) as f:assert hashlib.file_digest(f,'sha256').hexdigest()==pin
 freeze=read(V3/'SOURCE_FREEZE.json');assert len(freeze)==59 and sha(V3/'SOURCE_FREEZE.json')==FREEZE and all(before[n]==pin for n,pin in freeze.items())
 with tar.extractfile('run_full.py') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==WORKSHA
assert sha(WORKER)==sha(V3/'run_full.py')==WORKSHA
baseline=read(V3/'BASELINE_CASES.json');expected=read(V3/'EXPECTED_CASES.json');collection=read(COLLECTION)
want={tuple(x) for x in collection['cases']};assert len(collection['cases'])==len(want)==4167 and want=={tuple(x) for x in expected['cases']}
xml=ET.parse(V3/'out/full.xml').getroot();cases=list(xml.iter('testcase'));actual=[(c.get('classname'),c.get('name')) for c in cases]
assert len(cases)==len(set(actual))==4167 and set(actual)==want and not list(xml.iter('failure')) and not list(xml.iter('error'))
old={tuple(x) for x in baseline['original_4010_case_ids']};assert len(old)==4010 and old<=set(actual)
skips={(c.get('classname'),c.get('name')):s.get('message') for c in cases for s in c.findall('skipped')}
assert len(skips)==13 and skips=={tuple(s['id']):s['reason'] for s in baseline['skips']}
assert len(cases)-len(skips)==4154 and '4154 passed, 13 skipped, 1 deselected' in (V3/'out/full.log').read_text()
gate=read(DOWN/'FULL_GATE.json');assert gate==read(V3/'out/FULL_GATE.json')
launch=read(V3/'out/launch.json');result=read(V3/'out/result.json');env=read(V3/'out/environment.json')
assert gate['status']=='PASS_NATIVE_FULL_CPU_GATE' and gate['candidate_name']=='V60' and gate['candidate_commit']==COMMIT and gate['worker_sha256']==WORKSHA
for obj in [gate,result]:
 assert type(obj['returncode']) is int and obj['returncode']==0 and obj['selected_cases']==4167 and obj['passed']==4154 and obj['skipped']==13 and obj['failures']==obj['errors']==0 and obj['deselected']==1 and obj['source_freeze_sha256']==FREEZE
 for key in ['source_before_after_unchanged','original_4010_case_ids_preserved','exact_13_skip_ids_and_reasons_preserved','exact_candidate_case_ids_preserved','test_fixtures_before_after_unchanged']:assert obj[key] is True
assert launch['pid']==result['pid']==1398 and launch['pgid']==1398 and launch['proc_start_ticks']==result['proc_start_ticks']==984152
assert launch['source_freeze_sha256']==FREEZE and result['status']=='passed' and not result['failed_cases'] and not result['error_cases']
assert launch['capsule_inventory_sha256']==gate['capsule_inventory_sha256']==sha(V3/'GATE_INPUTS.json')
assert launch['argv'][0]==env['executable']=='/marimo/zaic26-evaluation-venv/bin/python' and launch['argv'][1:5]==['-B','-m','pytest','-q'] and env['packages']['duckdb']==gate['native_duckdb_version']=='1.5.4'
assert launch['cwd']=='/marimo/goal096-v60-native-full-gate-v3/candidate' and result['started_utc']==launch['started_utc']
assert gate['baseline_cases_sha256']==sha(V3/'BASELINE_CASES.json') and gate['expected_cases_sha256']==sha(V3/'EXPECTED_CASES.json') and gate['test_fixture_restore_sha256']==sha(V3/'TEST_FIXTURE_RESTORE.json')
for n,pin in gate['evidence'].items():assert Path(pin['path']).name==n and sha(V3/'out'/n)==pin['sha256']
outer=read(ACT/'process-and-environment/native-full-v60-retry2-launch.json');outer_end=read(ACT/'process-and-environment/native-full-v60-retry2-terminal.json')
assert outer['pid']==outer['pgid']==outer_end['actual_child_pid']==1396 and outer['start_ticks']==984127 and type(outer_end['returncode']) is int and outer_end['returncode']==0
assert launch['supervisor']=={'pid':1397,'pgid':1396,'proc_start_ticks':984130} and outer['start_ticks']<launch['supervisor']['proc_start_ticks']<launch['proc_start_ticks']
restore=read(V3/'TEST_FIXTURE_RESTORE.json');fix_before=read(V3/'out/FIXTURES_BEFORE.json');fix_after=read(V3/'out/FIXTURES_AFTER.json')
assert restore['status']=='PINNED_UNIT_TEST_FIXTURES_RESTORED_NO_MODEL_IMPORT' and len(restore['files'])==len(fix_before)==14 and fix_before==fix_after=={n:p['sha256'] for n,p in restore['files'].items()}
assert restore['fixture_inputs_sha256']==sha(FIXTURE_INPUT) and restore['selected_model_optimizer_steps']==restore['model_imports']==0
fixtures=read(FIXTURE_INPUT)['repos'];declared={}
for repo,info in fixtures.items():
 for name,pin in info['files'].items():declared[f"{restore['cache_root']}/models--{repo.replace('/','--')}/snapshots/{info['revision']}/{name}"]=pin
assert declared==restore['files'] and not any('gemma' in n and n.endswith('.safetensors') for n in declared)
assert sha(V3/'TEST_FIXTURE_RESTORE.json')=='3e5365e55ba6d546a773ebdfc5c2535b35166c84ae478c9e5d38323e94f6ca78'
source_hf_state=source_receipt['verified_results']['native_full_gate']
report={'status':'PASS_INDEPENDENT_PRIVATE_NATIVE_V60_FULL_CLOSURE','candidate_commit':COMMIT,'source_freeze_sha256':FREEZE,'actual_full':{'selected_cases':4167,'passed':4154,'skipped':13,'deselected':1,'failures':0,'errors':0,'actual_returncode':0,'pid':1398,'pgid':1398,'proc_start_ticks':984152,'supervisor':launch['supervisor'],'outer_child':outer,'outer_returncode':outer_end['returncode'],'exact_local_collection_ID_set':True,'baseline4010_IDs_preserved':True,'exact_original13_skip_ID_reason_parity':True},'byte_closure':{'private_owner_revision_force_download_files':4,'proof_archive_regular_members':34,'all_MEMBERS_sizes_hashes_verified':True,'local_capsule_regular_members':307,'local_capsule_payload_pins_verified':306,'native_source_test_support_files_before_after_and_capsule_bytes':300,'production_source_freeze_files':59,'fixture_files_before_after_restore_expected_pins':14,'source_receipt_local_stage_files_verified':19,'worker_sha256':WORKSHA},'native_environment':env,'input_pins':{'full_HF_receipt':sha(HERE/'HF_UPLOAD_RECEIPT.json'),'DOWNLOAD.json':sha(DOWN/'DOWNLOAD.json'),'proof_archive':sha(DOWN/'native-full-gate-proofs.tar.gz'),'MEMBERS.json':sha(DOWN/'MEMBERS.json'),'FULL_GATE.json':sha(DOWN/'FULL_GATE.json'),'source_HF_receipt':sha(SOURCE_RECEIPT),'capsule':CAPSHA,'local_COLLECTION.json':sha(COLLECTION),'SOURCE_BEFORE.json':sha(V3/'out/SOURCE_BEFORE.json'),'SOURCE_AFTER.json':sha(V3/'out/SOURCE_AFTER.json'),'FIXTURES_BEFORE.json':sha(V3/'out/FIXTURES_BEFORE.json'),'FIXTURES_AFTER.json':sha(V3/'out/FIXTURES_AFTER.json'),'fixture_inputs':sha(FIXTURE_INPUT),'worker':sha(WORKER),'validator':sha(Path(__file__))},'historical_state_bounds':{'prior_failed_attempts_and_environment_repair_members_preserved':True,'source_19file_HF_snapshot_state_retained':source_hf_state,'later_native_PASS_is_bound_only_to_this_new4file_receipt':True},'scope':{'live_pod_rehash_or_native_calls':0,'model_generation_training_scoring_calls':0,'source_QA_reference_or_public_question_bodies_decoded':0,'notebook_template_members_opaque_hashed_only':2,'live_notebook_or_credentials_read':0},'limits':['Native source/fixture parity is independently joined to archived before/after receipts and local capsule bytes; no live pod/filesystem rehash claimed.','Only four native proof files were independently HF force-downloaded here; the earlier19-file source publication is bound through its existing verified receipt and all local stage bytes.','Unit fixture Tiny weights/tokenizers are distinct from selected Gemma training/evaluation; Gemma fixture files contain no weights.','This establishes source/test/process closure, not public model quality, benchmark answers, training benefit or promotion.']}
(HERE/'B_FULL_CLOSURE.json').write_text(json.dumps(report,indent=2)+'\n');(HERE/'B_FULL_CLOSURE.md').write_text('Independent native V60 closure PASS. Four private HF files were force-downloaded after owner/private/revision verification; all34 safe regular proof members match MEMBERS hashes/sizes. Reopened local capsule986d…:307regular members/306payload pins verified. All300 native source/test/support before/after hashes equal the reviewed capsule bytes, including59 production source files;14 restored test fixtures match before/after and original restore/input pins. Notebook-template members were opaque hashes only; no live notebook or QA bodies were read.\n\nActualJUnit:4167 unique IDs exactly equal local COLLECTION and frozen expected IDs; all4010 baseline IDs retained, exact13original skip IDs/reasons,4154passed,0failures/errors,1deselected. Actualpytest1398/birth984152 and outer1396/birth984127 receipts both report integer exit0; source5b/commit74bc/workerb045/evidence joins match.\n\nThe earlier19-file source-publication receipt remains its historical running-V3 state and is not relabelled. NativePASS is established by the later separate4-file receipt. No live-pod/native/model/training/scoring calls or sourceQA/reference/PUBLIC bodies. This is a full source gate, not a public quality result.\n');print(json.dumps({'status':report['status'],'receipt_sha256':sha(HERE/'B_FULL_CLOSURE.json'),'passed':4154,'skipped':13,'cases':4167,'members':34}))
