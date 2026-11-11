"""Restore only pinned external test fixtures; never edit candidate frozen files."""
import argparse
import hashlib
from pathlib import Path, PurePosixPath
import json
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
CANDIDATE_FREEZE = '0c085b5bce12bfb4c3faa3f49d52677188750a8184adaaa67c6afaa36e795e5e'
HISTORICAL_ARCHIVE = '0d39edc81d674a396c9a257426a3ab05585ff1d3f7624c82a36b1fe012cf3399'
HISTORICAL_FREEZE = 'e83c2f9c67ce09a1c0061efadde0c1cf4c5506dae215357437334ce1cfb157dc'
GIT_REF = '345a8a558b1b4c1d5b9d526e578668df72f876f9'
NOTEBOOKS = {
    'notebooks/molab_plan.py': '32a69363aab4d130ad5f61192d8fa6dd1b18a86161021f3b7356b16645423163',
    'notebooks/molab_setup.py': '9c5709d92dd72e9422625e9d2ce8d1215b4f9b70530992482352a91d90ea439d',
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True)
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    assert candidate == ROOT/'research/goal096/candidate-v51-advisory'
    manifest_path = candidate/'research/v51-goal/source-freeze.json'
    manifest_bytes = manifest_path.read_bytes()
    assert sha(manifest_bytes) == CANDIDATE_FREEZE
    frozen = json.loads(manifest_bytes)
    assert len(frozen) == 222
    def verify_frozen():
        for name, pin in frozen.items():
            assert sha((candidate/name).read_bytes()) == pin, name
        assert manifest_path.read_bytes() == manifest_bytes
    verify_frozen()
    archive_path = ROOT/'research/v38-goal/v38-source-e83c2f9c67ce.tar.gz'
    assert sha(archive_path.read_bytes()) == HISTORICAL_ARCHIVE
    historical = {}
    with tarfile.open(archive_path, 'r:gz') as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            assert member.isfile() and not path.is_absolute() and '..' not in path.parts
            assert member.name not in historical
            historical[member.name] = archive.extractfile(member).read()
    old_manifest = historical['research/v34-goal/source-freeze.json']
    assert sha(old_manifest) == HISTORICAL_FREEZE
    old = json.loads(old_manifest)
    assert len(old) == 169 and set(historical) == set(old)|{'research/v34-goal/source-freeze.json'}
    assert all(sha(historical[name]) == pin for name, pin in old.items())
    prefix = 'research/v38-goal/evaluations/20261111T0355/frozen-source/'
    payload = {prefix+name: data for name, data in historical.items()
               if name.startswith('src/') and name != 'src/plan/examples.jsonl'}
    assert len(payload) == 57
    for name, pin in NOTEBOOKS.items():
        data = subprocess.check_output(['git', '-C', str(ROOT), 'show', GIT_REF+':'+name])
        assert sha(data) == pin
        payload[name] = data
    assert len(payload) == 59 and not set(payload)&set(frozen)
    # Resolve and validate every destination before any writes. No overwrite or links.
    for name in payload:
        target = candidate/name
        assert not target.exists() and not target.is_symlink(), name
        for parent in target.parents:
            if parent == candidate:
                break
            assert not parent.is_symlink(), str(parent)
    for name, data in payload.items():
        target = candidate/name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(data)
    verify_frozen()
    assert all((candidate/name).read_bytes() == data for name, data in payload.items())
    assert not (candidate/prefix/'src/plan/examples.jsonl').exists()
    receipt = dict(status='external_test_fixtures_restored_original_frozen_bytes_unchanged',
        candidate=str(candidate), candidate_source_freeze_sha256=CANDIDATE_FREEZE,
        candidate_frozen_files_verified_before_after=len(frozen), added_nonmanifest_files=len(payload),
        notebook_git_ref=GIT_REF, historical_archive=str(archive_path.relative_to(ROOT)),
        historical_archive_sha256=HISTORICAL_ARCHIVE, historical_manifest_sha256=HISTORICAL_FREEZE,
        historical_archive_all169_payload_pins_verified=True,
        files={name:dict(bytes=len(data), sha256=sha(data)) for name, data in sorted(payload.items())},
        excluded_historical_examples_jsonl=True, raw_data_answers_model_weights_included=False,
        production_test_freeze_changes=False, symlinks_added=False, new_skips=False,
        model_network_GPU_calls=0, helper_sha256=sha(Path(__file__).read_bytes()))
    (HERE/'SUPPLEMENT_RECEIPT.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k!='files'}, indent=2))


if __name__ == '__main__':
    main()
