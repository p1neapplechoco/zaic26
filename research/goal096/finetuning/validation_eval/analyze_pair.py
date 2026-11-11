#!/usr/bin/env python3
"""Read-only breakdown of an already terminal, pinned paired94 evaluation."""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path


HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('paired94_verifier', HERE / 'evaluate.py')
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
PARTITIONS = {'business_validation': 54, 'template_validation': 34, 'synthetic_validation': 6}


def telemetry(records):
    samples = [s for r in records for s in r.get('samples', [])]
    attempts = [a for s in samples for a in s.get('attempts', [])]
    return dict(records=len(records), samples=len(samples), planner_calls=len(attempts),
        repair_calls=sum(a.get('mode') == 'repair' for a in attempts),
        cutoff_fresh_calls=sum(a.get('mode') == 'cutoff_fresh' for a in attempts),
        post_initial_calls=sum((a.get('attempt_index') or 0) > 0 for a in attempts),
        cutoff_calls=sum(a.get('finish_reason') == 'length' for a in attempts),
        call_errors=sum(bool(a.get('call_error')) for a in attempts),
        modes=dict(Counter(a.get('mode', 'unknown') for a in attempts)),
        tokens={key: dict(known_sum=sum(a.get(key) or 0 for a in attempts),
                         missing_calls=sum(a.get(key) is None for a in attempts))
                for key in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens')})


def analyze(root, *, pair_sha256, base_metrics_sha256, adapter_metrics_sha256,
            meta_path, meta_sha256, questions_path):
    root, meta_path, questions_path = map(Path, (root, meta_path, questions_path))
    report = ev.pinned(root / 'paired-evaluation.json', pair_sha256)
    metrics = {arm: ev.pinned(root / arm / 'metrics.json', pin)
               for arm, pin in [('base', base_metrics_sha256), ('adapter', adapter_metrics_sha256)]}
    ev.require(report.get('status') == 'both94_arms_independently_source_scored', 'successful_terminal_pair_required')
    ev.require_pair(metrics['base'], metrics['adapter'])
    # Gate BOTH arms before parsing a journal, prediction or reference asset.
    for m in metrics.values():
        ev.require(m.get('n') == 94 and len(m.get('question_ids', [])) == 94
            and m.get('reference_first_opened_after_both_arms_terminal') is True
            and m.get('shared_context_cache_one_process') is True, 'both_paired94_arms_terminal_required')
    meta = ev.pinned(meta_path, meta_sha256)
    ev.require(ev.sha(questions_path) == meta['questions_sha256'], 'frozen_questions_pin')
    questions = ev.read(questions_path)
    ids = [q['id'] for q in questions]
    ev.require(len(ids) == len(set(ids)) == 94 and ids == meta['question_ids']
        == metrics['base']['question_ids'] == metrics['adapter']['question_ids'], 'frozen94_question_order')
    ev.require(set(meta['partitions']) == set(ids) and Counter(meta['partitions'].values()) == PARTITIONS
        and (meta['n'], meta['DEV'], meta['fictional']) == (94, 88, 6), 'frozen_partition_denominators')
    records, histories, manifests = {}, {}, {}
    required = {'records.jsonl', 'attempt-records.jsonl', 'references.jsonl', 'evaluation.json',
                'INFERENCE_COMPLETE.json', 'submission.jsonl', 'inference-metrics.json',
                'frozen-inputs.before.json', 'frozen-inputs.after.json'}
    for arm, m in metrics.items():
        directory = root / arm
        ev.require(required <= m['files'].keys()
            and all(Path(name).name == name for name in m['files']), 'complete_terminal_file_pins')
        manifests[arm] = ev.pinned(directory / 'records.run.json', m['manifest_sha256'])
        common = manifests[arm]['common']
        ev.require(common['questions_sha256'] == meta['questions_sha256']
            and common['source_freeze_sha256'] == ev.FREEZE and common['config_sha256'] == ev.CONFIG
            and common['retrieval_pool_sha256'] == ev.POOL, 'frozen_experiment_controls')
        stamp = ev.pinned(directory / 'INFERENCE_COMPLETE.json', m['files']['INFERENCE_COMPLETE.json'])
        ev.require(stamp.get('run_id') == m['run_id'] and stamp.get('n') == 94
            and stamp.get('all_terminal_noninfra') is True and stamp.get('reference_contents_read') is False
            and stamp['records_sha256'] == ev.sha(directory / 'records.jsonl')
            and stamp['journal_sha256'] == ev.sha(directory / 'attempt-records.jsonl'), 'terminal_inference_stamp')
    for arm, m in metrics.items():
        directory = root / arm
        records[arm] = ev.read(directory / 'records.jsonl')
        contexts = [{k:r[k] for k in ('id', 'business_id', 'question', 'as_of_date')} for r in records[arm]]
        ev.require(contexts == questions, 'canonical_frozen_question_contexts')
        current = ev.latest(directory / 'attempt-records.jsonl', questions, m['run_id'])
        ev.require(len(current) == 94 and not any(ev.retryable(r) for r in current.values())
            and [current[qid] for qid in ids] == records[arm], 'both_complete_canonical_journals_required')
        histories[arm] = ev.read(directory / 'attempt-records.jsonl')
    # All 188 cases are now established terminal. Existing verifier checks each
    # saved hash, journal identity, blinding receipt and score against references.
    verified = {arm: ev.verify_terminal(root / arm) for arm in ('base', 'adapter')}
    ev.require(verified['base'][2] == verified['adapter'][2], 'paired_references_differ')
    snapshots = [json.loads((root / arm / name).read_text()) for arm in ('base', 'adapter')
                 for name in ('frozen-inputs.before.json', 'frozen-inputs.after.json')]
    ev.require(all(s == snapshots[0] for s in snapshots), 'paired_frozen_snapshot_identity')
    first = ev.compare_initial_requests(records['base'], records['adapter'])
    ev.require(first['matched'] and first == report['actual_initial_request_controls'], 'paired_actual_request_controls')
    scores = {arm: {r['id']:r['score'] for r in value[1]['details']} for arm, value in verified.items()}

    def outcome(selected):
        counts = {arm: Counter(scores[arm][qid] for qid in selected) for arm in scores}
        summary = {arm: dict(n=len(selected), correct=c[1], wrong=c[-1], abstain=c[0],
                            PA=(c[1]-c[-1])/len(selected)) for arm, c in counts.items()}
        gain = sum(scores['adapter'][q]-scores['base'][q] for q in selected)
        transitions = Counter((scores['base'][q], scores['adapter'][q]) for q in selected)
        return dict(n=len(selected), **summary, signed_points_gain=gain, PA_delta=gain/len(selected),
            transitions=[dict(base_score=b, adapter_score=a, n=n) for (b,a),n in sorted(transitions.items())])

    overall = outcome(ids)
    ev.require(report['pipeline_validation_denominator'] == 94
        and report['common_id'] == metrics['base']['common_id']
        and all(report[arm+'_run_id'] == metrics[arm]['run_id'] for arm in metrics)
        and all(report[key] == overall[key] for key in
                ('base', 'adapter', 'signed_points_gain', 'PA_delta', 'transitions')), 'paired_report_recomputation')
    usage = {arm: dict(canonical=telemetry(records[arm]), journal=telemetry(histories[arm])) for arm in metrics}
    for arm, m in metrics.items():
        canonical, journal = usage[arm]['canonical'], usage[arm]['journal']
        expected = dict(planner_calls=journal['planner_calls'], canonical_planner_calls=canonical['planner_calls'],
            record_attempts=journal['records'], historical_infrastructure_records=sum(ev.retryable(r) for r in histories[arm]),
            cutoff_calls=journal['cutoff_calls'], prompt_tokens=journal['tokens']['prompt_tokens']['known_sum'],
            completion_tokens=journal['tokens']['completion_tokens']['known_sum'],
            completion_token_counts_missing=journal['tokens']['completion_tokens']['missing_calls'])
        ev.require(all(m[key] == value for key, value in expected.items()), 'terminal_usage_recomputation')
    pins = {'paired-evaluation.json':pair_sha256, 'questions.jsonl':ev.sha(questions_path),
            'questions.meta.json':meta_sha256, 'evaluate.py':ev.sha(HERE/'evaluate.py'),
            'analyze_pair.py':ev.sha(Path(__file__))}
    for arm, m in metrics.items():
        pins.update({arm+'/'+name:pin for name, pin in m['files'].items()})
        pins[arm+'/metrics.json'] = ev.sha(root/arm/'metrics.json')
        pins[arm+'/records.run.json'] = m['manifest_sha256']
    businesses = sorted({q['business_id'] for q in questions})
    return dict(status='pinned_terminal_pair_breakdown', all=overall,
        partitions={key:outcome([q for q in ids if meta['partitions'][q] == key]) for key in PARTITIONS},
        DEV=outcome([q for q in ids if meta['partitions'][q] != 'synthetic_validation']),
        by_business={biz:outcome([q['id'] for q in questions if q['business_id'] == biz]) for biz in businesses},
        telemetry=usage, pins=pins, model_calls=0, source_reference_reexecutions=0,
        limits=['Source certification is inherited from the pinned successful paired report; references are rescored, not reexecuted.',
                'Recorded client-call attempts exclude hidden SDK retries; missing usage is unknown, not zero cost.',
                'Reasoning tokens belong to completion tokens and are not added again.',
                'This 94-case validation is not full TRAIN/public PA or a baseline selection.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    for name in ('pair', 'base-metrics', 'adapter-metrics'):
        parser.add_argument('--'+name+'-sha256', required=True)
    parser.add_argument('--meta-path', type=Path, default=HERE/'questions.meta.json')
    parser.add_argument('--meta-sha256', required=True)
    parser.add_argument('--questions-path', type=Path, default=HERE/'questions.jsonl')
    print(json.dumps(analyze(**vars(parser.parse_args())), indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
