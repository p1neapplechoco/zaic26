"""Publish the finished public cache receipt without rebuilding source data."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import sys

ROOT = Path('/marimo/zaic26-v45')
BASE = Path('/marimo/goal096-v53-recovery')
SPLIT = Path('/marimo/zaic26-v6/data/public_test')
WORK = Path('/marimo/goal096-public-semantic-v45-v1')
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot():
    return {p.relative_to(WORK).as_posix(): sha(p)
            for folder in ('db', 'sem', 'metadata')
            for p in sorted((WORK / folder).rglob('*')) if p.is_file()}


def main():
    receipt_path = WORK / 'PREPARATION.json'
    assert not receipt_path.exists(), 'never replace a preparation receipt'
    status = BASE / 'public-preparation-status.json'
    failed = json.loads(status.read_text())
    assert failed['phase'] == 'failed' and failed['error_type'] == 'TypeError'
    preserved = BASE / 'public-preparation-status-v1-failed.json'
    with preserved.open('xb') as stream:
        stream.write(status.read_bytes())
    parent = {name: sha(BASE / name) for name in (
        'prepare-public-sources-v1.py', 'public-preparation-v1.log',
        'public-preparation-status-v1-failed.json')}
    freeze_path = ROOT / 'research/v45-goal/source-freeze.json'
    assert sha(freeze_path) == '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
    source = json.loads(freeze_path.read_text())
    assert len(source) == 216 and all(sha(ROOT / n) == h for n, h in source.items())
    raw_freeze = BASE / 'raw-input-freeze.json'
    raw_freeze_sha = sha(raw_freeze)
    expected = json.loads(raw_freeze.read_text())['public_test']
    assert len(expected) == 97 and not (SPLIT / 'answers.jsonl').exists()
    assert expected['questions.jsonl'] == 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
    assert {p.relative_to(SPLIT).as_posix() for p in SPLIT.rglob('*') if p.is_file()} == set(expected)
    assert all(sha(SPLIT / n) == h for n, h in expected.items())
    prepared = snapshot()
    assert len(prepared) == 56 and not any((WORK / 'metadata').rglob('*.json'))
    businesses = sorted(p.name for p in (SPLIT / 'data').iterdir() if p.is_dir())
    assert len(businesses) == 14
    from importlib.metadata import version
    assert version('duckdb') == '1.5.4'
    spec = importlib.util.spec_from_file_location('receipt_source_readiness', ROOT / 'research/v45-goal/runner_readiness.py')
    ready = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ready)
    databases = ready.validate_prepared(SPLIT, WORK, businesses)
    assert set(databases) == set(businesses)
    assert snapshot() == prepared, 'readiness must leave artifacts unchanged'
    assert sha(raw_freeze) == raw_freeze_sha
    assert {p.relative_to(SPLIT).as_posix() for p in SPLIT.rglob('*') if p.is_file()} == set(expected)
    assert not (SPLIT / 'answers.jsonl').exists() and not (SPLIT / 'answers.jsonl').is_symlink()
    assert all(sha(SPLIT / n) == h for n, h in expected.items())
    assert all(sha(ROOT / n) == h for n, h in source.items())
    assert all(sha(BASE / n) == h for n, h in parent.items())
    receipt = {
        'status': 'native_public14_sources_prepared_no_inference',
        'publication_revision': 2, 'data_rebuilt': False,
        'source_freeze_sha256': sha(freeze_path),
        'config_sha256': '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8',
        'raw_inputs_sha256': expected, 'raw_freeze_sha256': raw_freeze_sha,
        'businesses': businesses,
        'databases': {b: str(p) for b, p in databases.items()},
        'failed': {}, 'prepared_files': prepared,
        'readiness': {b: str(p) for b, p in databases.items()},
        'source_files': 96, 'question_payloads_decoded': 0,
        'reference_files_opened': 0, 'model_calls': 0,
        'cache_version': 8, 'semantic_version': 36,
        'duckdb_version': version('duckdb'),
        'original_worker_sha256': parent['prepare-public-sources-v1.py'],
        'failed_publisher_evidence': parent, 'publisher_sha256': sha(__file__),
        'published_utc': datetime.now(timezone.utc).isoformat(),
    }
    encoded = json.dumps(receipt, indent=2, allow_nan=False).encode()
    with receipt_path.open('xb') as stream:
        stream.write(encoded)
    updated = {'phase': 'complete', 'businesses': 14, 'source_files': 96,
               'prepared_artifacts': 56, 'model_calls': 0, 'data_rebuilt': False,
               'preparation_receipt_sha256': sha(receipt_path),
               'updated_utc': datetime.now(timezone.utc).isoformat()}
    temporary = status.with_suffix('.v2.tmp')
    temporary.write_text(json.dumps(updated, indent=2))
    temporary.replace(status)
    print(json.dumps(updated))


if __name__ == '__main__':
    main()
