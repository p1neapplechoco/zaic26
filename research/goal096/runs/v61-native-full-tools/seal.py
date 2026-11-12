"""Seal reviewed source/tests and the held CPU-test support, without dataset QA."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
HELD = ROOT / 'research/goal096/runs/v58-local-full-suite'
PARENT_BUILD = ROOT / 'research/goal096/runs/v60-native-full-packet-v2/BUILD.json'
PARENT_COLLECTION = ROOT / 'research/goal096/runs/v60-native-collection-v1/COLLECTION.json'
SOURCE_EXPECTATIONS_SHA256 = '775749a7ed71ca50353be8900068fd51003fdd89ff8adde4985d102d009710e2'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + '\n').encode()


def protect_output(output, protected):
    output = Path(output).resolve()
    assert not output.exists()
    for path in protected:
        path = Path(path).resolve()
        assert not output.is_relative_to(path) and not path.is_relative_to(output)
    return output


def load_source_expectations(path):
    raw = Path(path).read_bytes()
    assert digest(raw) == SOURCE_EXPECTATIONS_SHA256
    expected = json.loads(raw)
    assert expected['status'] == 'REVIEWED_COMMIT_SOURCE59_AND_ADDITIONAL_TEST_EXPECTATIONS'
    assert len(expected['source_files']) == 59 and all(n.startswith('src/') for n in expected['source_files'])
    return expected


def check_payload_pin(relative, raw, original_pin, source):
    if relative.startswith('src/'):
        assert relative in source and digest(raw) == source[relative], relative
    else:
        assert digest(raw) == original_pin, relative


def main(work, name, output, collection, fixtures, source_expectations):
    work = Path(work).resolve()
    output = protect_output(output, (work, HELD, ROOT / 'outputs/worktrees/v58-calendar-day-count', HERE,
        ROOT / 'research/goal096/candidate-v56-grounding',
        ROOT / 'research/goal096/runs/candidate-native-full-tools',
        PARENT_BUILD.parent, PARENT_COLLECTION.parent, Path(fixtures).parent, Path(source_expectations).parent))
    reviewed = load_source_expectations(source_expectations)
    reviewed_source = reviewed['source_files']
    assert not subprocess.check_output(['git', 'status', '--porcelain'], cwd=work)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=work, text=True).strip()
    assert commit == reviewed['candidate_commit']
    prior = json.loads((HELD / 'corrected-full-v2/SOURCE_BEFORE.json').read_bytes())
    support = json.loads((HELD / 'TEST_SUPPORT.json').read_bytes())['files']
    assert len(prior) == 191 and len(support) == 63
    payload = {}
    for relative, pin in prior.items():
        raw = (work / relative).read_bytes()
        check_payload_pin(relative, raw, pin, reviewed_source)
        payload[relative] = raw
    original = json.loads((ROOT / 'research/goal096/candidate-v56-grounding/research/v56-goal/source-freeze.json').read_bytes())
    assert len(original) == 232
    for relative, pin in original.items():
        if relative not in payload:
            raw = (work / relative).read_bytes()
            payload[relative] = raw
        check_payload_pin(relative, payload[relative], pin, reviewed_source)
    assert set(original) <= set(payload)
    for relative, item in support.items():
        raw = (ROOT / 'outputs/worktrees/v58-calendar-day-count' / relative).read_bytes()
        assert digest(raw) == item['sha256'] and len(raw) == item['bytes'], relative
        assert relative not in payload
        payload[relative] = raw
    tracked = subprocess.check_output(['git', 'ls-files', '-z', 'tests'], cwd=work).decode().split('\0')
    added = [n for n in tracked if n and n not in prior]
    assert added and all(n.endswith('.py') for n in added)
    for relative in added:
        payload[relative] = (work / relative).read_bytes()
    source = {n: digest(b) for n, b in payload.items() if n.startswith('src/')}
    assert source == reviewed_source
    assert sorted(n for n in source if source[n] != original[n]) == reviewed['allowed_source_changes_from_original']
    assert digest(PARENT_BUILD.read_bytes()) == reviewed['parent_V60_BUILD_sha256']
    parent = json.loads(PARENT_BUILD.read_bytes())['spec']['capsule_files']
    assert set(parent) <= set(payload)
    for relative, pin in parent.items():
        check_payload_pin(relative, payload[relative], pin, reviewed_source)
    assert sorted(n for n in source if source[n] != parent[n]) == reviewed['allowed_source_changes_from_V60']
    assert {n: digest(payload[n]) for n in set(payload) - set(parent)} == reviewed['additional_tests_from_V60']
    current = {p.relative_to(work).as_posix(): digest(p.read_bytes()) for p in (work / 'src').rglob('*')
               if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
    assert source == current
    xml = HELD / 'corrected-full-v2/full.xml'
    cases = ET.parse(xml).findall('.//testcase')
    cases = [c for c in cases if c.get('classname') != 'tests.test_plan_calendar_day_count']
    ids = [[c.get('classname', ''), c.get('name', '')] for c in cases]
    skips = [dict(id=[c.get('classname', ''), c.get('name', '')],
                  reason=c.find('skipped').get('message', '')) for c in cases if c.find('skipped') is not None]
    assert len(ids) == len({tuple(x) for x in ids}) == 4010 and len(skips) == 13
    baseline = encoded(dict(original_4010_case_ids=ids, skips=skips, parent_full_xml_sha256=digest(xml.read_bytes())))
    expected = json.loads(Path(collection).read_bytes())
    assert expected['status'] == 'COLLECTED_FULL_CANDIDATE_CPU_SELECTION'
    expected_ids = {tuple(x) for x in expected['cases']}
    assert len(expected_ids) == len(expected['cases']) and {tuple(x) for x in ids} < expected_ids
    assert sum(x[0] == 'tests.test_plan_calendar_day_count' for x in expected_ids) == 49
    assert digest(PARENT_COLLECTION.read_bytes()) == reviewed['parent_V60_collection_sha256']
    parent_ids = {tuple(x) for x in json.loads(PARENT_COLLECTION.read_bytes())['cases']}
    assert len(parent_ids) == 4167 and parent_ids < expected_ids
    assert len(expected_ids - parent_ids) == 23
    assert all(x[0] == 'tests.test_plan_delivery_catalog_identity' for x in expected_ids - parent_ids)
    expected_bytes = encoded(expected)
    fixture_bytes = Path(fixtures).read_bytes()
    fixture = json.loads(fixture_bytes)
    assert fixture['status'] == 'PINNED_UNIT_TEST_FIXTURES_RESTORED_NO_MODEL_IMPORT'
    assert len(fixture['files']) == 14 and fixture['cache_root'] == '/marimo/goal096-native-cpu-fixtures-v1/hub'
    source_bytes = encoded(source)
    spec = dict(candidate_name=name, candidate_commit=commit, source_freeze_sha256=digest(source_bytes),
                baseline_cases_sha256=digest(baseline), original_tests_and_support_unchanged=True,
                expected_cases_sha256=digest(expected_bytes), expected_selected_cases=len(expected_ids),
                test_fixture_restore_sha256=digest(fixture_bytes),
                capsule_files={n: digest(b) for n, b in sorted(payload.items())},
                new_test_paths=added, inherited_day_count_case_count=49,
                preparation_dependency_changes=reviewed['preparation_dependency_changes'], dataset_QA_copied=False,
                source_expectations_sha256=SOURCE_EXPECTATIONS_SHA256,
                parent_V60_case_ids_preserved=True, parent_V60_selected_cases=4167,
                parent_V60_source_freeze_sha256=reviewed['parent_V60_source_freeze_sha256'])
    spec['all_original_232_payload_paths_retained'] = True
    files = {'candidate/' + n: b for n, b in payload.items()}
    files.update({'SOURCE_FREEZE.json': source_bytes, 'BASELINE_CASES.json': baseline,
                  'EXPECTED_CASES.json': expected_bytes,
                  'TEST_FIXTURE_RESTORE.json': fixture_bytes,
                  'GATE_INPUTS.json': encoded(spec), 'run_full.py': (HERE / 'run_full.py').read_bytes()})
    files['PACKAGE_MANIFEST.json'] = encoded({n: dict(bytes=len(b), sha256=digest(b)) for n, b in sorted(files.items())})
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as tar:
        for n, b in sorted(files.items()):
            member = tarfile.TarInfo(n)
            member.size, member.mode, member.mtime = len(b), 0o644, 0
            tar.addfile(member, io.BytesIO(b))
    raw = gzip.compress(buffer.getvalue(), mtime=0)
    output.mkdir()
    (output / 'capsule.tar.gz').write_bytes(raw)
    (output / 'BUILD.json').write_bytes(encoded(dict(candidate_name=name, candidate_commit=commit,
        archive_sha256=digest(raw), archive_bytes=len(raw), members=len(files),
        source_freeze_sha256=digest(source_bytes), spec=spec,
        package_manifest_sha256=digest(files['PACKAGE_MANIFEST.json']),
        native_execution=False, quality_measured=False)))
    print(json.dumps(dict(output=str(output), members=len(files), archive_bytes=len(raw), archive_sha256=digest(raw))))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worktree', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--collection', required=True)
    parser.add_argument('--fixtures', required=True)
    parser.add_argument('--source-expectations', default=str(HERE / 'SOURCE_EXPECTATIONS.json'))
    args = parser.parse_args()
    main(args.worktree, args.name, args.output, args.collection, args.fixtures, args.source_expectations)
