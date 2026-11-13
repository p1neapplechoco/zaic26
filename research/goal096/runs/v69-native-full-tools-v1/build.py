"""Extend the verified V68 capsule with an optional thinking budget and24 fictional controls."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile


ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
PARENT = ROOT / 'research/goal096/runs/v68-native-full-packet-v1/capsule.tar.gz'
PARENT_SHA = '952bdf0bb60217b0edf07e867ecca755a866f8956949d5a11855816c86375ca3'
CHANGED = {'src/agent/llm.py', 'src/plan/pipeline.py'}
ADDED_SOURCE = set()
ADDED_TESTS = {'tests/test_plan_thinking_budget.py'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def git(work, *args):
    return subprocess.check_output(['git', '-C', str(work), *args])


def unpack(raw):
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
        members = archive.getmembers()
        assert len(members) == len({m.name for m in members})
        assert all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members)
        return {m.name: archive.extractfile(m).read() for m in members}


def build(work, commit, collection, output):
    work, output = Path(work).resolve(), Path(output).resolve()
    assert not output.exists() and output.is_relative_to(ROOT / 'research/goal096/runs')
    assert not git(work, 'status', '--porcelain') and git(work, 'rev-parse', 'HEAD').decode().strip() == commit
    assert len(commit) == 40 and sha(PARENT.read_bytes()) == PARENT_SHA
    old = unpack(PARENT.read_bytes()); manifest = json.loads(old['PACKAGE_MANIFEST.json'])
    assert len(old) == 317 and len(manifest) == 316
    assert set(manifest) == set(old) - {'PACKAGE_MANIFEST.json'}
    assert all(len(old[n]) == p['bytes'] and sha(old[n]) == p['sha256'] for n, p in manifest.items())
    payload = {n.removeprefix('candidate/'): b for n, b in old.items() if n.startswith('candidate/')}
    parent_payload = dict(payload); assert len(payload) == 310
    parent_source = json.loads(old['SOURCE_FREEZE.json']); assert len(parent_source) == 60
    source_names = {n for n in git(work, 'ls-files', '-z', 'src').decode().split('\0') if n}
    assert source_names == set(parent_source) | ADDED_SOURCE
    source = {n: sha(git(work, 'show', commit + ':' + n)) for n in sorted(source_names)}
    assert len(source) == 60 and {n for n in parent_source if source[n] != parent_source[n]} == CHANGED
    for n in source:
        raw = git(work, 'show', commit + ':' + n)
        assert (work / n).read_bytes() == raw
        payload[n] = raw
    parent_tests = {n for n in parent_payload if n.startswith('tests/') and n.endswith('.py')}
    tests = {n for n in git(work, 'ls-files', '-z', 'tests').decode().split('\0') if n.endswith('.py')}
    assert len(parent_tests) == 143 and tests == parent_tests | ADDED_TESTS
    assert sum(n.startswith('tests/') for n in parent_payload) == 144
    for n in tests:
        raw = git(work, 'show', commit + ':' + n)
        assert (work / n).read_bytes() == raw
        if n in parent_tests:
            assert raw == parent_payload[n]
        payload[n] = raw
    assert len(payload) == 311 and set(payload) == set(parent_payload) | ADDED_SOURCE | ADDED_TESTS
    assert all(payload[n] == b for n, b in parent_payload.items() if n not in CHANGED)
    dependencies = json.loads((ROOT / 'research/goal096/runs/v64-native-full-packet-v1/actual-cold-v1/proofs/PREPARATION_DEPENDENCIES.json').read_bytes())
    assert len(dependencies) == 27 and all(source[n] == pin for n, pin in dependencies.items())
    selected = json.loads(Path(collection).read_bytes()); cases = {tuple(c) for c in selected['cases']}
    parent_cases = {tuple(c) for c in json.loads(old['EXPECTED_CASES.json'])['cases']}
    assert selected['status'] == 'COLLECTED_FULL_CANDIDATE_CPU_SELECTION'
    assert len(cases) == len(selected['cases']) == 4521 and len(parent_cases) == 4497 and parent_cases < cases
    assert len(cases - parent_cases) == 24
    assert {c[0] for c in cases - parent_cases} <= {'tests.test_plan_thinking_budget'}
    worker = old['run_full.py']
    assert sha(worker) == 'ef3e9c63115c2d7dd163b849629567622076119c22ef33bc0ec6e6438ed91e81'
    source_bytes = encode(source); expected_bytes = encode(selected)
    spec = json.loads(old['GATE_INPUTS.json'])
    spec.update(candidate_name='V69-optional-thinking-token-budget', candidate_commit=commit,
        source_freeze_sha256=sha(source_bytes), expected_cases_sha256=sha(expected_bytes),
        expected_selected_cases=4521, capsule_files={n: sha(b) for n, b in sorted(payload.items())},
        new_test_paths=sorted(set(spec['new_test_paths']) | ADDED_TESTS),
        preparation_dependency_changes=[], parent_V68_case_ids_preserved=True,
        parent_V68_selected_cases=4497, parent_V68_source_freeze_sha256=sha(old['SOURCE_FREEZE.json']))
    files = {'candidate/' + n: b for n, b in payload.items()}
    files.update({'SOURCE_FREEZE.json': source_bytes, 'EXPECTED_CASES.json': expected_bytes,
        'BASELINE_CASES.json': old['BASELINE_CASES.json'], 'TEST_FIXTURE_RESTORE.json': old['TEST_FIXTURE_RESTORE.json'],
        'GATE_INPUTS.json': encode(spec), 'run_full.py': worker})
    files['PACKAGE_MANIFEST.json'] = encode({n: {'bytes': len(b), 'sha256': sha(b)} for n, b in sorted(files.items())})
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as archive:
        for n, raw in sorted(files.items()):
            member = tarfile.TarInfo(n); member.size = len(raw); member.mode = 0o644; member.mtime = 0
            archive.addfile(member, io.BytesIO(raw))
    packed = gzip.compress(buffer.getvalue(), mtime=0)
    assert len(files) == 318 and unpack(packed) == files
    output.mkdir()
    (output / 'capsule.tar.gz').write_bytes(packed)
    (output / 'BUILD.json').write_bytes(encode({'status': 'FROZEN_REVIEWED_SOURCE_NATIVE_NOT_RUN',
        'candidate_commit': commit, 'source_freeze_sha256': sha(source_bytes), 'source_files': 60,
        'archive_sha256': sha(packed), 'archive_bytes': len(packed), 'regular_members': len(files),
        'manifest_entries': 317, 'payload_files': 311, 'parent_payload_files_retained': 310,
        'source_changes': sorted(CHANGED), 'new_source': sorted(ADDED_SOURCE), 'new_tests': sorted(ADDED_TESTS),
        'selected_cases': 4521, 'expected_passed_if_native_passes': 4508, 'original_skips': 13,
        'original_deselected': 1, 'worker_sha256': sha(worker), 'spec': spec,
        'native_full_measured': False, 'model_quality_measured': False, 'dataset_QA_copied': False}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('worktree', 'commit', 'collection', 'output'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    build(args.worktree, args.commit, args.collection, args.output)
