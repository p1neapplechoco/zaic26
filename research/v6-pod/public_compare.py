"""Compare completed public evaluations and saved trace behavior, without inference."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def trace_summary(path, outcomes):
    statuses, sample_statuses, finish = Counter(), Counter(), Counter()
    calls = repairs = call_errors = cutoff = cutoff_abstentions = 0
    completion = known = unknown = 0
    hashes = {}
    with Path(path).open() as stream:
        latest = {r['id']: r for line in stream if (r := json.loads(line))}
    assert set(latest) == set(outcomes)
    for r in latest.values():
        qid = r['id']
        statuses[r['status']] += 1
        cut = False
        for sample in r.get('samples', []):
            sample_statuses[sample['status']] += 1
            for attempt in sample.get('attempts', []):
                calls += 1
                repairs += attempt.get('mode') == 'repair'
                call_errors += bool(attempt.get('call_error'))
                finish[str(attempt.get('finish_reason'))] += 1
                cut |= attempt.get('finish_reason') == 'length'
                v = attempt.get('completion_tokens')
                if type(v) in (int, float) and math.isfinite(v):
                    completion += v
                    known += 1
                else:
                    unknown += 1
        first = r.get('samples', [{}])[0].get('attempts', [])
        if first:
            hashes[qid] = first[0].get('message_hash')
        cutoff += cut
        cutoff_abstentions += cut and outcomes[qid] == 0
    return {'records_sha256': sha(path), 'terminal_statuses': dict(statuses),
            'sample_statuses': dict(sample_statuses), 'planner_calls': calls,
            'repair_calls': repairs, 'call_errors': call_errors, 'finish_reasons': dict(finish),
            'completion_tokens': {'sum_known': completion, 'known_calls': known, 'unknown_calls': unknown},
            'questions_with_cutoff': cutoff, 'abstentions_with_cutoff': cutoff_abstentions}, hashes


def run(out):
    index = read(out / 'performance-index.json')
    entries = {r['label']: r for r in index['results']}
    reports, scores, prompts = {}, {}, {}
    for label, item in entries.items():
        assert sha(item['prediction']) == item['prediction_sha256']
        wrapper = read(item['report'])
        report = wrapper['evaluation']
        assert report['hashes']['prediction'] == item['prediction_sha256']
        scores[label] = {d['id']: d.get('alias_score', d['strict_score']) for d in report['details']}
        assert len(scores[label]) == 1000 and report['completeness']['complete']
        if label == 'V5 baseline':
            records = out / 'reference-diagnostic/records.jsonl'
        else:
            info = read(Path(item['prediction']).with_name('info.json'))
            paths = list((out / 'cache').glob(f"*/studies/*/*/*/public/{info['run_id']}/records.jsonl"))
            assert len(paths) == 1
            records = paths[0]
            assert read(records.with_suffix('.run.json')) == info['identity']
        telemetry, prompts[label] = trace_summary(records, scores[label])
        reports[label] = {'prediction_sha256': item['prediction_sha256'],
                          'strict': report['strict'], 'source_alias_aware': report.get('source_alias_aware'),
                          'telemetry': telemetry}
    pairs = {}
    for before, after in [('V5 baseline', 'candidate public'), ('candidate public', 'extras public'), ('V5 baseline', 'extras public')]:
        if before not in scores or after not in scores:
            continue
        a, b = scores[before], scores[after]
        assert set(a) == set(b)
        transitions = Counter(f'{a[k]}->{b[k]}' for k in a)
        comparable = set(prompts[before]) & set(prompts[after])
        pairs[f'{before} -> {after}'] = {'transitions': dict(transitions),
            'improved': sum(b[k] > a[k] for k in a), 'worsened': sum(b[k] < a[k] for k in a),
            'net_points': sum(b[k] - a[k] for k in a),
            'first_prompt_hashes_comparable': len(comparable),
            'first_prompt_hashes_changed': sum(prompts[before][k] != prompts[after][k] for k in comparable)}
    result = {'reference_sha256': index['reference_sha256'], 'arms': reports, 'paired': pairs,
              'script_sha256': sha(__file__), 'official_leaderboard_score': None,
              'limits': 'Owner reference agreement with source-backed aliases; one fresh decoding run per variant. '
                        'Public labels guided the extras diagnosis, so this is a benchmark and not unseen validation. '
                        'Cutoff counts are associations. No per-feature causal accuracy claim.'}
    target = out / 'public-comparison.json'
    target.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('/marimo/zaic26/outputs/v6-newpod'))
    args = parser.parse_args()
    print(json.dumps(run(args.out)['paired'], indent=2))
