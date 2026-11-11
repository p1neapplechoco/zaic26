"""Build an isolated V45 descendant from exact committed, reviewed overlays."""
import argparse
from io import BytesIO
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[4]
V45 = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
ARCHIVE = '0fb6c08be765a5be060af95b05a742a348c399390553687e1b8dcb0fc9f26447'
HOUR_PATCH = 'e20615cd47373e979946d292fe61c42c95cb96921c0b420f82e2e997e184d7e7'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+'\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intent-commit', required=True)
    parser.add_argument('--intent-worktree', type=Path, default=ROOT/'outputs/worktrees/v51-intent-model')
    parser.add_argument('--release', choices=('v51', 'v52'), default='v51')
    parser.add_argument('--test-fixture-fix', action='store_true')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    destination = args.output.resolve()
    assert destination.is_relative_to(ROOT/'research/goal096') and not destination.exists()
    original = ROOT/'research/v45-goal/v45-source-1313961b8c12.tar.gz'
    assert sha(original.read_bytes()) == ARCHIVE
    payload = {}
    with tarfile.open(original, 'r:gz') as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            assert member.isreg() and not path.is_absolute() and '..' not in path.parts
            assert member.name not in payload
            payload[member.name] = archive.extractfile(member).read()
    manifest_name = 'research/v45-goal/source-freeze.json'
    assert sha(payload[manifest_name]) == V45
    old = json.loads(payload[manifest_name])
    assert len(old) == 216 and set(payload) == set(old)|{manifest_name}
    assert all(sha(payload[name]) == pin for name, pin in old.items())
    worktree = args.intent_worktree.resolve()
    assert worktree.is_relative_to(ROOT/'outputs/worktrees') and worktree.is_dir()
    commit = subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', args.intent_commit], text=True).strip()
    assert len(commit) == 40
    # Only reviewed model-mode wiring/helper/tests come from the newer source tree.
    overlays = ['src/plan/pipeline.py', 'src/plan/model_intent.py',
                'tests/test_plan_pipeline.py', 'tests/test_plan_model_intent.py']
    if args.release == 'v52':
        overlays.append('tests/test_plan_intent_protocol.py')
    if args.test_fixture_fix:
        assert args.release == 'v52'
        overlays.extend(['tests/conftest.py', 'tests/test_plan_fact_pipeline.py', 'tests/test_plan_prompt.py'])
    overlay_pins = {}
    for name in overlays:
        data = subprocess.check_output(['git', '-C', str(worktree), 'show', commit+':'+name])
        assert (worktree/name).read_bytes() == data, 'uncommitted overlay differs: '+name
        payload[name] = data
        overlay_pins[name] = sha(data)
    patch_path = ROOT/'research/goal096/runs/v51/output-types-source.patch'
    assert sha(patch_path.read_bytes()) == HOUR_PATCH
    destination.mkdir(parents=True)
    for name, data in payload.items():
        path = destination/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    subprocess.run(['patch', '--batch', '--forward', '--no-backup-if-mismatch', '-p1', '--input', str(patch_path)],
                   cwd=destination, check=True)
    schema = destination/'src/plan/schema.py'
    assert sha(schema.read_bytes()) == '4bc25983e61e4e29ecf0f52bcc4cc2732455e0e7168df648bd901124b2ee63b5'
    payload['src/plan/schema.py'] = schema.read_bytes()
    hour_test = 'tests/test_plan_hour_key_type.py'
    payload[hour_test] = subprocess.check_output(['git', '-C', str(ROOT/'outputs/worktrees/v51-output-types'),
        'show', '697bb066fcade8d91801d9152d753c9f32c1ae3e:'+hour_test])
    (destination/hour_test).write_bytes(payload[hour_test])
    cfg = json.loads(payload['research/v45-goal/candidate-config.json'])
    assert cfg['intent_source'] == 'deterministic'
    cfg['intent_source'] = 'model'
    release_dir = 'research/'+args.release+'-goal'
    payload[release_dir+'/candidate-config.json'] = encoded(cfg)
    changed = sorted(name for name in payload if name.startswith('src/') and old.get(name) != sha(payload[name]))
    assert changed == ['src/plan/model_intent.py', 'src/plan/pipeline.py', 'src/plan/schema.py']
    payload[release_dir+'/DERIVATION.json'] = encoded(dict(
        candidate=args.release.upper()+'_V45_hour_key_and_'+('constrained_' if args.release == 'v52' else '')+'advisory_model_intent', selected_best='V45',
        parent_source_freeze_sha256=V45, parent_archive_sha256=ARCHIVE,
        intent_commit=commit, overlay_pins=overlay_pins, hour_patch_sha256=HOUR_PATCH,
        production_changes=changed, config_changes={'intent_source': ['deterministic', 'model']},
        corpus_unchanged=True, schema_decoder_unchanged=True, semantic_version=36,
        public_accuracy_measured=False, selected_as_best=False, optimizer_updates=0))
    for name, data in payload.items():
        path = destination/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    frozen = encoded({name: sha(data) for name, data in sorted(payload.items())})
    payload[release_dir+'/source-freeze.json'] = frozen
    (destination/release_dir/'source-freeze.json').write_bytes(frozen)
    packed = destination.with_suffix('.tar.xz')
    assert not packed.exists()
    with tarfile.open(packed, 'w:xz', preset=3) as archive:
        for name, data in sorted(payload.items()):
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(data), 0o644
            archive.addfile(member, BytesIO(data))
    receipt = dict(status='frozen_unpromoted_candidate_no_model_calls', root=str(destination),
        source_freeze_sha256=sha(frozen), config_sha256=sha(payload[release_dir+'/candidate-config.json']),
        archive=str(packed.relative_to(ROOT)), archive_sha256=sha(packed.read_bytes()),
        archive_bytes=packed.stat().st_size, payload_files=len(payload)-1, production_changes=changed,
        intent_commit=commit, parent_source_freeze_sha256=V45, model_calls=0, public_accuracy_measured=False)
    destination.with_suffix('.BUILD.json').write_bytes(encoded(receipt))
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
