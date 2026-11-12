"""Independent opaque-byte/source-metadata capsule review; no test/model/native calls."""
from pathlib import Path,PurePosixPath
import ast,hashlib,json,subprocess,tarfile
ROOT=Path(__file__).resolve().parents[4];HERE=Path(__file__).resolve().parent
PACK=HERE.parent/'v61-native-full-packet-v1';OLD=HERE.parent/'v60-native-full-packet-v2'
sha=lambda b:hashlib.sha256(b).hexdigest()
read=lambda p:json.loads(p.read_bytes())
def archive(path):
 with tarfile.open(path,'r:gz') as t:
  members=t.getmembers();names=[x.name for x in members]
  assert len(names)==len(set(names)) and all(x.isreg() and not PurePosixPath(x.name).is_absolute() and '..' not in PurePosixPath(x.name).parts and 0<=x.size<=32*1024**2 for x in members)
  out={x.name:t.extractfile(x).read() for x in members}
  assert all(len(out[x.name])==x.size for x in members)
 return out
def main():
 expected=read(HERE/'SOURCE_EXPECTATIONS.json');assert sha((HERE/'SOURCE_EXPECTATIONS.json').read_bytes())=='775749a7ed71ca50353be8900068fd51003fdd89ff8adde4985d102d009710e2'
 blob=(PACK/'capsule.tar.gz').read_bytes();assert len(blob)==1140322 and sha(blob)=='5dddd672fe9d3f5718e7591864b87d0499dec882ff8fa14d54e3a62b3ffe5be5'
 files=archive(PACK/'capsule.tar.gz');old=archive(OLD/'capsule.tar.gz');assert len(files)==308
 manifest=json.loads(files['PACKAGE_MANIFEST.json']);assert len(manifest)==307 and set(manifest)==set(files)-{'PACKAGE_MANIFEST.json'}
 assert all(p==dict(bytes=len(files[n]),sha256=sha(files[n])) for n,p in manifest.items())
 spec=json.loads(files['GATE_INPUTS.json']);source=json.loads(files['SOURCE_FREEZE.json']);payload={n[10:]:b for n,b in files.items() if n.startswith('candidate/')}
 assert len(payload)==301 and spec['capsule_files']=={n:sha(b) for n,b in payload.items()}
 assert len(source)==59 and source==expected['source_files']=={n:sha(b) for n,b in payload.items() if n.startswith('src/')}
 assert spec['source_freeze_sha256']==sha(files['SOURCE_FREEZE.json'])=='348a56667a97d727a4df4a409350aa5e21ac2c1f8d3b338e8c5df10ebf2bce7d'
 commit=expected['candidate_commit'];assert spec['candidate_commit']==commit=='f2f12c2914129ff405a73e59c1b349904aa7429e'
 # Git object bytes only, including the frozen R0 file; never decode its rows.
 for n,p in source.items():assert sha(subprocess.check_output(['git','show',commit+':'+n],cwd=ROOT))==p
 original=read(ROOT/'research/goal096/candidate-v56-grounding/research/v56-goal/source-freeze.json')
 parent=json.loads(old['GATE_INPUTS.json'])['capsule_files'];assert len(original)==232 and len(parent)==300 and set(original)<=set(parent)<set(payload)
 for n,p in original.items():
  if not n.startswith('src/'):assert sha(payload[n])==p
 for n,p in parent.items():
  if not n.startswith('src/'):assert sha(payload[n])==p
 changes=sorted(n for n in source if source[n]!=parent[n]);assert changes==expected['allowed_source_changes_from_V60']==['src/plan/delivery_quantity.py','src/plan/semantic.py']
 assert sorted(n for n in source if source[n]!=original[n])==expected['allowed_source_changes_from_original']
 assert {n:sha(payload[n]) for n in set(payload)-set(parent)}==expected['additional_tests_from_V60']=={'tests/test_plan_delivery_catalog_identity.py':'8516471aafcacab580297317aeb96989044f6c5cc24479cc59a7fdc0fa435327'}
 support=read(HERE.parent/'v58-local-full-suite/TEST_SUPPORT.json')['files'];assert len(support)==63
 assert all(sha(payload[n])==p['sha256'] and len(payload[n])==p['bytes'] for n,p in support.items())
 assert files['run_full.py']==old['run_full.py']==(HERE/'run_full.py').read_bytes() and sha(files['run_full.py'])=='b045518603af0d7aca6fb9f147d4fdb07e0a138f7e037bf85884cbb25ba8e5aa'
 assert files['BASELINE_CASES.json']==old['BASELINE_CASES.json'] and files['TEST_FIXTURE_RESTORE.json']==old['TEST_FIXTURE_RESTORE.json']==(HERE/'TEST_FIXTURE_RESTORE.json').read_bytes()
 fixture=json.loads(files['TEST_FIXTURE_RESTORE.json']);assert len(fixture['files'])==14
 collection=json.loads(files['EXPECTED_CASES.json']);assert collection==read(HERE.parent/'v61-native-collection-v1/COLLECTION.json')
 ids={tuple(x) for x in collection['cases']};prior={tuple(x) for x in json.loads(old['EXPECTED_CASES.json'])['cases']}
 baseline=json.loads(files['BASELINE_CASES.json']);base={tuple(x) for x in baseline['original_4010_case_ids']};skips=baseline['skips']
 assert len(ids)==len(collection['cases'])==4190 and len(prior)==4167 and prior<ids and len(ids-prior)==23
 assert len(base)==4010 and base<ids and len(skips)==13 and all(tuple(x['id']) in ids for x in skips)
 assert all(x[0]=='tests.test_plan_delivery_catalog_identity' for x in ids-prior) and sum(x[0]=='tests.test_plan_calendar_day_count' for x in ids)==49
 deps=read(HERE.parent/'v56-native-preparation-tools/proofs/PREPARATION_DEPENDENCIES.json');assert len(deps)==27
 changed_deps=sorted(n for n,p in deps.items() if source[n]!=p);assert changed_deps==changes
 assignments={n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(payload['src/plan/semantic.py']).body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='SEM_VERSION'}
 assert assignments=={'SEM_VERSION':38}
 tools=read(HERE/'TOOLS_PINS.json');assert all(dict(bytes=(HERE/n).stat().st_size,sha256=sha((HERE/n).read_bytes()))==p for n,p in tools.items())
 stage=read(PACK/'STAGE_VERIFICATION.json');assert stage['selected_collection_IDs']==4190 and stage['gate_status']=='NOT_RUN_WAIT_V60_BENCHMARK_TERMINAL_AND_ROOT_REVIEW'
 report=dict(status='PASS_INDEPENDENT_V61_SEALER_AND_CAPSULE_SOURCE_REVIEW_ONLY',blocking_findings=[],candidate_commit=commit,source_freeze_sha256=spec['source_freeze_sha256'],archive_sha256=sha(blob),archive_bytes=len(blob),safe_regular_members=len(files),manifest_entries_rehashed=len(manifest),payload_pins_rehashed=len(payload),source59_git_object_pins_rehashed=True,original232_and_parent300_payloads_retained=True,all_original_and_parent_nonSRC_bytes_unchanged=True,changed_source_from_V60=changes,additional_test_sha256=expected['additional_tests_from_V60'],support63_opaque_pins_verified=True,external_native_fixtures14_pins_unchanged=True,collected_IDs=4190,parent4167_IDs_retained=True,baseline4010_IDs_retained=True,parent13_skip_IDs_and_reasons_byte_unchanged_not_executed=True,day_cases=49,new_delivery_cases=23,worker_b045_byte_identical=True,SEM_VERSION=38,preparation_dependency_changes=len(changed_deps),cold_preparation_required=True,native_full_gate='NOT_RUN',model_native_SQL_scoring_or_test_calls=0,actual_QA_or_reference_bodies_decoded=0,provenance={n:sha((HERE/n).read_bytes()) for n in ['seal.py','SOURCE_EXPECTATIONS.json','run_full.py','TOOLS_PINS.json','VERIFICATION.json','HANDOFF.md']},review_helper_sha256=sha(Path(__file__).read_bytes()),limits=['Review and collection establish source/package boundaries only; no native full-suite pass, skip outcomes, preparation readiness or benchmark gain.','The unchanged full worker requires restored offline fixtures/runtime and fresh output, exact4190 IDs/original13 skips/1 deselection/source-fixture parity after a future root-owned launch.','SEM38 changes2/27 preparation dependencies. Existing SEM36/37 receipts cannot be relabeled or reused as readiness.'])
 with (HERE/'B_SEAL_SOURCE_REVIEW.json').open('x') as f:json.dump(report,f,indent=2);f.write('\n')
 print(json.dumps({'status':report['status'],'sha256':sha((HERE/'B_SEAL_SOURCE_REVIEW.json').read_bytes()),'members':len(files),'collected':len(ids)}))
if __name__=='__main__':main()
