"""Stage saved V45 executions and provenance locally; never read references or use network."""
import collections
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def file_sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load_records(version):
    path = ROOT / f'research/goal096/runs/{version}/full-public-{version}/records.jsonl'
    rows = []
    profiles = {}
    profile_hashes = collections.defaultdict(set)
    samples = {}
    with path.open('rb') as stream:
        for line_number, raw in enumerate(stream, 1):
            record = json.loads(raw)
            assert not {'gold', 'correct', 'score'} & record.keys()
            rows.append((line_number, hashlib.sha256(raw).hexdigest(), record))
            for sample in record['samples']:
                if sample.get('answer'):
                    key = (record['business_id'], record['as_of_date'], digest(sample['plans'][-1]))
                    samples.setdefault(key, set()).add(digest(sample['answer']))
                for message in sample.get('messages', []):
                    if message['role'] == 'user' and message['content'].startswith('## Business profile\n'):
                        profile = json.JSONDecoder().raw_decode(message['content'].split('\n', 1)[1])[0]
                        business = record['business_id']
                        profiles[business] = profile
                        profile_hashes[business].add(digest(profile))
    assert len(rows) == 1000 and all(len(v) == 1 for v in profile_hashes.values())
    return path, rows, profiles, samples


def main():
    destination = HERE / 'payload'
    destination.mkdir(exist_ok=False)
    old_path, old_rows, old_profiles, old_samples = load_records('v45')
    new_path, _, new_profiles, new_samples = load_records('v46')
    snapshots = {}
    for version in ('v45', 'v46'):
        directory = ROOT / f'research/goal096/runs/{version}/full-public-{version}'
        snapshot = json.loads((directory / 'frozen-artifacts.before.json').read_text())
        manifest = json.loads((directory / 'records.run.json').read_text())
        assert snapshot == manifest['full_public']['frozen_artifacts']
        snapshots[version] = snapshot
        (destination / f'{version}-snapshot.json').write_text(encoded(snapshot) + '\n')
    payload = []
    for line_number, record_sha, record in old_rows:
        shared = {'id': record['id'], 'business_id': record['business_id'], 'as_of_date': record['as_of_date'],
                  'record_line': line_number, 'record_line_sha256': record_sha,
                  'question_hash': record['question_hash'], 'run_id': record['run_id']}
        for sample in record['samples']:
            if not sample.get('answer'):
                continue
            assert sample['status'] == 'answered' and isinstance(sample['plans'][-1], dict)
            payload.append({**shared, 'case_id': f"{record['id']}/sample/{sample['i']}", 'origin': 'sample',
                'sample_index': sample['i'], 'final_plan_index': len(sample['plans']) - 1,
                'plan': sample['plans'][-1], 'expected': sample['answer'],
                'plan_sha256': digest(sample['plans'][-1]), 'expected_sha256': digest(sample['answer']),
                'saved_sql_sha256': digest(sample.get('sql', []))})
        direct = record.get('source_plan') or {}
        if direct.get('answer'):
            payload.append({**shared, 'case_id': f"{record['id']}/source_plan", 'origin': 'source_plan',
                'plan': direct['plan'], 'expected': direct['answer'], 'plan_sha256': digest(direct['plan']),
                'expected_sha256': digest(direct['answer']), 'saved_sql_sha256': digest(direct.get('sql', []))})
    (destination / 'plans.jsonl').write_text(''.join(encoded(row) + '\n' for row in payload))
    (destination / 'v45-rendered-profiles.json').write_text(encoded(old_profiles) + '\n')
    changed = [key for key in snapshots['v45']['prepared'] if snapshots['v45']['prepared'][key] != snapshots['v46']['prepared'][key]]
    common = set(old_samples) & set(new_samples)
    receipt = {
        'format': 1, 'purpose': 'Reference-blind context parity, never inference overrides or training data.',
        'baseline_records': {'path': str(old_path.relative_to(ROOT)), 'sha256': file_sha(old_path)},
        'target_records': {'path': str(new_path.relative_to(ROOT)), 'sha256': file_sha(new_path)},
        'cases': len(payload), 'by_origin': dict(collections.Counter(x['origin'] for x in payload)),
        'by_type': dict(collections.Counter(x['expected']['type'] for x in payload)),
        'unique_executions': len({(x['business_id'], x['as_of_date'], x['plan_sha256']) for x in payload}),
        'saved_profiles_equal_by_business': {b: old_profiles[b] == new_profiles[b] for b in old_profiles},
        'shared_answered_sample_plans': len(common),
        'shared_saved_answer_mismatches': sum(old_samples[k] != new_samples[k] for k in common),
        'prepared_byte_equal': len(snapshots['v45']['prepared']) - len(changed),
        'prepared_byte_changed': changed,
        'context_fingerprints_equal': snapshots['v45']['context_fingerprints'] == snapshots['v46']['context_fingerprints'],
        'changed_source_files': [k for k in snapshots['v45']['source'] if snapshots['v45']['source'][k] != snapshots['v46']['source'][k]],
        'files': {path.name: file_sha(path) for path in destination.iterdir() if path.is_file()},
        'model_calls': 0, 'network_calls': 0, 'reference_answers_read': False,
    }
    (destination / 'manifest.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: v for k, v in receipt.items() if k != 'files'}, ensure_ascii=False, indent=2))
    print('MANIFEST_SHA256=' + file_sha(destination / 'manifest.json'))


if __name__ == '__main__':
    main()
