"""Reopen a local source capsule and metadata only. Never runs pytest/model/engine."""
import hashlib,json,tarfile
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[4];HERE=Path(__file__).resolve().parent
PACKET=ROOT/'research/goal096/runs/v61-native-full-packet-v1'
sha=lambda raw:hashlib.sha256(raw).hexdigest()
def main():
    build=json.loads((PACKET/'BUILD.json').read_bytes());raw=(PACKET/'capsule.tar.gz').read_bytes()
    assert sha(raw)==build['archive_sha256'] and len(raw)==build['archive_bytes']
    with tarfile.open(PACKET/'capsule.tar.gz','r:gz') as archive:
        entries=archive.getmembers();names=[m.name for m in entries]
        assert len(names)==len(set(names))==308 and all(m.isfile() for m in entries)
        assert all(not PurePosixPath(n).is_absolute() and '..' not in PurePosixPath(n).parts for n in names)
        bodies={m.name:archive.extractfile(m).read() for m in entries}
    manifest=json.loads(bodies['PACKAGE_MANIFEST.json']);assert set(manifest)==set(bodies)-{'PACKAGE_MANIFEST.json'}
    assert all(len(bodies[n])==p['bytes'] and sha(bodies[n])==p['sha256'] for n,p in manifest.items())
    spec=json.loads(bodies['GATE_INPUTS.json']);source=json.loads(bodies['SOURCE_FREEZE.json'])
    reviewed=json.loads((HERE/'SOURCE_EXPECTATIONS.json').read_bytes());assert sha((HERE/'SOURCE_EXPECTATIONS.json').read_bytes())==spec['source_expectations_sha256']
    assert spec['candidate_commit']==reviewed['candidate_commit']=='f2f12c2914129ff405a73e59c1b349904aa7429e'
    assert len(source)==59 and source==reviewed['source_files'] and sha(bodies['SOURCE_FREEZE.json'])==spec['source_freeze_sha256']
    payload={n.removeprefix('candidate/'):b for n,b in bodies.items() if n.startswith('candidate/')}
    assert len(payload)==301 and {n:sha(b) for n,b in payload.items()}==spec['capsule_files']
    assert {n:sha(b) for n,b in payload.items() if n.startswith('src/')}==source
    original=json.loads((ROOT/'research/goal096/candidate-v56-grounding/research/v56-goal/source-freeze.json').read_bytes());assert len(original)==232 and set(original)<=set(payload)
    assert all(sha(payload[n])==p for n,p in original.items() if not n.startswith('src/'))
    assert sorted(n for n,p in original.items() if n.startswith('src/') and sha(payload[n])!=p)==reviewed['allowed_source_changes_from_original']
    parent=json.loads((ROOT/'research/goal096/runs/v60-native-full-packet-v2/BUILD.json').read_bytes())['spec']['capsule_files'];assert len(parent)==300 and set(parent)<set(payload)
    assert all(sha(payload[n])==p for n,p in parent.items() if not n.startswith('src/'))
    assert sorted(n for n,p in parent.items() if n.startswith('src/') and sha(payload[n])!=p)==reviewed['allowed_source_changes_from_V60']
    assert {n:sha(payload[n]) for n in set(payload)-set(parent)}==reviewed['additional_tests_from_V60']
    support=json.loads((ROOT/'research/goal096/runs/v58-local-full-suite/TEST_SUPPORT.json').read_bytes())['files'];assert len(support)==63 and all(sha(payload[n])==p['sha256'] and len(payload[n])==p['bytes'] for n,p in support.items())
    collection=json.loads((ROOT/'research/goal096/runs/v61-native-collection-v1/COLLECTION.json').read_bytes());expected=json.loads(bodies['EXPECTED_CASES.json']);assert expected==collection
    ids={tuple(x) for x in expected['cases']};assert len(ids)==len(expected['cases'])==4190
    old={tuple(x) for x in json.loads((ROOT/'research/goal096/runs/v60-native-collection-v1/COLLECTION.json').read_bytes())['cases']};assert len(old)==4167 and old<ids
    baseline=json.loads(bodies['BASELINE_CASES.json']);base={tuple(x) for x in baseline['original_4010_case_ids']};skips={tuple(x['id']):x['reason'] for x in baseline['skips']};assert len(base)==4010 and base<ids and len(skips)==13 and set(skips)<=ids
    assert len(ids-old)==23 and all(x[0]=='tests.test_plan_delivery_catalog_identity' for x in ids-old)
    assert sum(x[0]=='tests.test_plan_calendar_day_count' for x in ids)==49
    assert sha(bodies['run_full.py'])=='b045518603af0d7aca6fb9f147d4fdb07e0a138f7e037bf85884cbb25ba8e5aa'
    assert bodies['TEST_FIXTURE_RESTORE.json']==(HERE/'TEST_FIXTURE_RESTORE.json').read_bytes()
    fixture=json.loads(bodies['TEST_FIXTURE_RESTORE.json']);assert len(fixture['files'])==14
    old_helpers=ROOT/'research/goal096/runs/candidate-native-full-tools'
    assert sha((old_helpers/'seal.py').read_bytes())=='f6ae01a0ccdcf9ea8285b076e3da25a7c2bf3407164f0cf791e38da293a4808e'
    assert sha((old_helpers/'run_full.py').read_bytes())==sha(bodies['run_full.py'])
    assert sha((ROOT/'research/goal096/runs/v60-native-full-packet-v2/capsule.tar.gz').read_bytes())=='986d2cba95e9bc6cd8768c46c2f494552e8f9be0ee0ba8f630d816778afae913'
    result={'status':'PASS_LOCAL_SEALED_V61_SOURCE_CAPSULE_NOT_NATIVE_FULL_GATE','candidate_commit':spec['candidate_commit'],'source_freeze_sha256':spec['source_freeze_sha256'],'archive_sha256':sha(raw),'archive_bytes':len(raw),'regular_unique_safe_members':len(entries),'manifest_entries_verified':len(manifest),'candidate_payload_files':len(payload),'all_original232_paths_retained':True,'original_nonSRC_payload_bytes_unchanged':True,'all_parent300_paths_retained':True,'parent_nonSRC_payload_bytes_unchanged':True,'changed_source_files_from_V60':reviewed['allowed_source_changes_from_V60'],'source59_commit_pins_verified':True,'support_files_unchanged':63,'fixed_fixture_file_pins':14,'selected_collection_IDs':len(ids),'all_parent4167_IDs_preserved':True,'all_baseline4010_IDs_preserved':True,'inherited_day_IDs':49,'additional_IDs':23,'parent13_skip_IDs_present_not_executed':True,'full_worker_byte_identical_b045':True,'historical_V60_helper_and_capsule_hashes_unchanged':True,'planned_native_root':'/marimo/goal096-v61-native-full-gate-v1','native_deployment_full_suite_model_or_source_evaluation_calls':0,'gate_status':'NOT_RUN_WAIT_V60_BENCHMARK_TERMINAL_AND_ROOT_REVIEW','validator_sha256':sha(Path(__file__).read_bytes())}
    (PACKET/'STAGE_VERIFICATION.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
