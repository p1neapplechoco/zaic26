"""Hash only reviewed DEV raw sources and their policy/calendar; no QA reads."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
PROVENANCE = ROOT / 'research/goal096/dev-certification/source-provenance.json'
PROVENANCE_SHA256 = '5796ba23ba21ab9ccedf0dba137e8942c16533e3304ea8f6e57afbb0cf850846'
V48_FREEZE_SHA256 = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def build():
    assert sha(PROVENANCE) == PROVENANCE_SHA256
    provenance = json.loads(PROVENANCE.read_text())
    split = json.loads((ROOT / 'research/goal096/frozen-v48/src/plan/splits.json').read_text())
    assert set(provenance['businesses']) == set(split['dev'])
    assert len(provenance['businesses']) == 20
    assert not set(provenance['businesses']) & set(split['holdout'])
    files = {}
    for biz, record in sorted(provenance['businesses'].items()):
        base = ROOT / record['physical_source_path']
        assert base == ROOT / 'data/train/data' / biz
        assert {p.name for p in base.iterdir() if p.is_file()} == set(record['physical_file_sha256'])
        for name, pin in sorted(record['physical_file_sha256'].items()):
            p = base / name
            assert p.is_file() and not p.is_symlink() and sha(p) == pin
            files['data/' + biz + '/' + name] = {'bytes': p.stat().st_size, 'sha256': pin}
    assert len(files) == 91
    for label in ['policy', 'calendar']:
        p = ROOT / provenance[label + '_path']
        pin = provenance[label + '_sha256']
        assert p.parent == ROOT / 'data/train' and sha(p) == pin
        files[p.name] = {'bytes': p.stat().st_size, 'sha256': pin}
    assert len(files) == 93
    return {'format': 1, 'kind': 'DEV20_raw_sources_only_for_native_context_rebuild',
            'split': 'train', 'businesses': sorted(provenance['businesses']),
            'source_provenance_sha256': PROVENANCE_SHA256,
            'candidate_source_freeze_sha256': V48_FREEZE_SHA256,
            'business_source_files': 91, 'policy_and_calendar_files': 2,
            'total_bytes': sum(pin['bytes'] for pin in files.values()),
            'QA_files_read_or_included': 0, 'HOLDOUT_business_sources_included': 0,
            'cache_files_included': 0, 'files': files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = build()
    with args.output.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2); stream.write('\n')
    print(json.dumps({'files': len(result['files']), 'businesses': len(result['businesses']),
                      'bytes': result['total_bytes'], 'manifest_sha256': sha(args.output)}))


if __name__ == '__main__': main()
