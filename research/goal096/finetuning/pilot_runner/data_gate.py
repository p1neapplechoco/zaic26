#!/usr/bin/env python3
"""Build a filtered plan-demonstration view, never invented tokenized targets."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DEV_SUMMARY_SHA = 'da129683283090b5159f2513e32f5bae65dc4cb1e7b3cbd1d91c9c5c0174dd6c'
SYNTHETIC_MANIFEST_SHA = '8b68b85a41d2a58877605ee6788fe490380c4dbdca8331f9c475884339b3fc8c'


def require(value, reason):
    if not value: raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def context(row):
    return tuple(row[k] for k in ('business_id', 'question', 'as_of_date'))


def project(row):
    return {k: row[k] for k in ('business_id', 'question', 'as_of_date', 'plan')}


def check_isolation(train, validation_candidates, pool):
    forbidden = {context(row) for row in validation_candidates}
    require(not forbidden & {context(row) for row in train}, 'validation_in_training')
    require(not forbidden & {context(row) for row in pool}, 'validation_in_demonstrations')


def prepare(output, dev=ROOT / 'research/goal096/dev-certification', synthetic=ROOT / 'research/goal096/teaching'):
    require(not output.exists(), 'fresh_readiness_output')
    require(sha(dev / 'summary.json') == DEV_SUMMARY_SHA, 'DEV_summary_pin')
    summary = json.loads((dev / 'summary.json').read_text())
    for name, pin in summary['artifact_sha256'].items():
        require(Path(name).name == name and sha(dev / name) == pin, 'DEV_artifact_pin:' + name)
    require(sha(synthetic / 'manifest.json') == SYNTHETIC_MANIFEST_SHA, 'synthetic_manifest_pin')
    manifest = json.loads((synthetic / 'manifest.json').read_text())
    for name, pin in manifest['files'].items():
        require(Path(name).name == name and sha(synthetic / name) == pin, 'synthetic_artifact_pin:' + name)
    train = rows(dev / 'accepted-train.jsonl'); val = rows(dev / 'accepted-validation.jsonl')
    candidates = rows(dev / 'partitioned-candidates.jsonl')
    reserved = [row for row in candidates if row['partition'] != 'training']
    base = rows(dev / 'serving-retrieval-pool.jsonl')
    require(len(train) == len(base) == 135 and len(val) == 88 and base == train, 'DEV_counts_and_pool')
    check_isolation(train, reserved, base)
    synth_train = rows(synthetic / 'teachers.jsonl'); synth_val = rows(synthetic / 'validation.jsonl')
    require(len(synth_train) == 18 and len(synth_val) == 6, 'synthetic_counts')
    require({r['business_id'] for r in synth_train} == set(manifest['fictional_business_allowlist']['train'])
            and {r['business_id'] for r in synth_val} == set(manifest['fictional_business_allowlist']['validation']), 'synthetic_allowlist')
    combined = [project(row) for row in base + synth_train]
    check_isolation(train + synth_train, reserved + synth_val, combined)
    require(len(combined) == len({context(r) for r in combined}) == 153, 'filtered_pool_count')
    output.mkdir(parents=True)
    pool_path = output / 'retrieval.train.jsonl'
    pool_path.write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in combined))
    result = {'status': 'filtered_plan_pool_ready_token_export_pending', 'DEV_train': 135,
        'DEV_template_validation': 34, 'DEV_business_validation': 54, 'synthetic_train': 18,
        'synthetic_validation': 6, 'prospective_train_targets': 153, 'prospective_validation_targets': 94,
        'retrieval_pool_rows': 153, 'retrieval_pool_sha256': sha(pool_path),
        'all_reserved_DEV_contexts_excluded': len(reserved), 'pretokenized_current_source_targets': 0,
        'DEV_summary_sha256': DEV_SUMMARY_SHA, 'synthetic_manifest_sha256': SYNTHETIC_MANIFEST_SHA,
        'certification_source': 'V45_SEM36', 'current_source_replay_required': True,
        'old_R1_256_allowed': False, 'old_V45_synthetic_tokens_allowed_for_current_pilot': False,
        'remaining': ['Freeze V47 or the chosen source/config and replay accepted targets under it.',
            'Rebuild native initial source contexts using this filtered153 pool, for both model arms.',
            'Include explicit retrieved teacher IDs; exclude all reserved validation candidates.',
            'Retokenize thinking=True JSON/EOT with native prefix checks; hash every split/control.',
            'Only then create the dataset manifest accepted by runner.load_dataset.'],
        'model_calls': 0, 'optimizer_steps': 0}
    (output / 'readiness.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output', required=True, type=Path)
    print(json.dumps(prepare(parser.parse_args().output), indent=2))
