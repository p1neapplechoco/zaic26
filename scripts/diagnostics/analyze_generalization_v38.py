#!/usr/bin/env python3
"""Local paired frozen-V38 pilot analysis; references open only after full validation."""
import argparse
from collections import Counter, defaultdict
import hashlib
import importlib
import importlib.util
import json
import math
from pathlib import Path
import random
import sys

CAUTION = ('Historical-holdout perturbation pilot: 100 questions in 10 business clusters; '
           '24 authored paraphrases. Percentile intervals are descriptive and unstable with few clusters. '
           'No arm selection, untouched-business claim, or fine-tuning conclusion follows from this pilot.')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cluster_bootstrap(groups, draws=5000, seed=20261111):
    """Sample businesses equally, then pool paired sums/counts in each resample."""
    require(bool(groups) and all(groups.values()), 'empty paired business cluster')
    names = sorted(groups)
    totals = {b: sum(groups[b]) for b in names}
    counts = {b: len(groups[b]) for b in names}
    rng, samples = random.Random(seed), []
    for _ in range(draws):
        chosen = rng.choices(names, k=len(names))
        samples.append(sum(totals[b] for b in chosen) / sum(counts[b] for b in chosen))
    samples.sort()
    def percentile(p):
        index = (len(samples) - 1) * p
        lo, hi = math.floor(index), math.ceil(index)
        return samples[lo] + (samples[hi] - samples[lo]) * (index - lo)
    return {'n': sum(counts.values()), 'delta_PA': sum(totals.values()) / sum(counts.values()),
            'ci95': [percentile(.025), percentile(.975)], 'counts_by_business': counts,
            'business_clusters': len(names), 'draws': draws, 'seed': seed,
            'method': 'equal-probability business resampling; pooled paired sums/counts; percentile 95%'}


def summarize(rows, scores):
    values = [scores[r['case_id']] for r in rows]
    counts, calls = Counter(values), [c for row in rows for c in row['calls']]
    telemetry = ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens')
    return {'n': len(rows), 'correct': counts[1], 'wrong': counts[-1], 'abstain': counts[0],
            'PA': sum(values) / len(rows), 'status': dict(Counter(r['status'] for r in rows)),
            'calls': len(calls), 'solve_failures': sum(r['status'] == 'solve_failed' for r in rows),
            'call_errors': sum(bool(c.get('call_error')) for c in calls),
            'errors': dict(Counter(r['error_type'] for r in rows if r.get('error_type'))),
            'cutoffs': sum(c.get('finish_reason') == 'length' for c in calls),
            'missing_call_telemetry_cases': sum(r['status'] == 'solve_failed' and not r['calls'] for r in rows),
            'missing_telemetry': {k: sum(c.get(k) is None for c in calls) for k in telemetry},
            **{k: sum(c.get(k) or 0 for c in calls) for k in telemetry[1:]}}


def validate(study_path, journal, runner_path):
    spec = importlib.util.spec_from_file_location('_v38_analysis_runner', runner_path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    study = runner.read_study(study_path)
    require(sha(runner_path) == study['identity']['files']['runner'], 'runner fingerprint changed')
    payload = Path(journal).read_bytes()
    require(payload.endswith(b'\n') and all(line.strip() for line in payload.splitlines()),
            'partial or blank journal line')
    records = runner.read_records(journal, study)
    require(len(records) == len(study['cases']) and set(records) == {c['case_id'] for c in study['cases']},
            'all matrix cases must be complete before labels open')
    require(sha(journal) == hashlib.sha256(payload).hexdigest(), 'journal changed during validation')
    return study, records


def frozen_evaluator(source, pins):
    source = Path(source).resolve()
    for name, module in list(sys.modules.items()):
        if name == 'src' or name.startswith('src.'):
            location = getattr(module, '__file__', None)
            require(location is not None and Path(location).resolve().is_relative_to(source / 'src'),
                    'foreign src already imported; run this helper in a fresh process')
    for name in ('src/evaluator.py', 'src/plan/splits.json'):
        require(name in pins and sha(source / name) == pins[name], 'frozen source fingerprint changed: ' + name)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    evaluator = importlib.import_module('src.evaluator')
    require(Path(evaluator.__file__).resolve() == source / 'src/evaluator.py', 'wrong frozen evaluator import')
    return evaluator.score_single_prediction


def analyze(study_path, journal, reference, frozen_source, runner=None):
    runner = Path(runner) if runner else Path(__file__).with_name('generalization_v38.py')
    study, records = validate(study_path, journal, runner)
    source = Path(frozen_source).resolve()
    pins = study['identity']['files']['source']
    score_one = frozen_evaluator(source, pins)
    splits = json.loads((source / 'src/plan/splits.json').read_text())
    require(len(splits['dev']) == 20 and not set(splits['dev']) & set(study['businesses'])
            and set(study['businesses']) == set(splits['holdout']), 'DEV overlap or changed holdout cohort')
    # The first reference read is below the complete matrix, identity and source barriers.
    label_bytes = Path(reference).read_bytes()
    require(hashlib.sha256(label_bytes).hexdigest() == study['identity']['files']['reference_bytes_sha256'],
            'official reference fingerprint changed')
    labels = {}
    for line in label_bytes.decode('utf-8').splitlines():
        if line.strip():
            row = json.loads(line)
            require(row['id'] not in labels, 'duplicate reference ID')
            labels[row['id']] = row
    require({q['id'] for q in study['questions']} <= labels.keys(), 'missing reference ID')
    scores = {key: score_one(row['prediction'], labels[row['original_id']]) for key, row in records.items()}
    by_condition = defaultdict(list)
    for row in records.values():
        by_condition[row['condition']].append(row)
    conditions, paired, sensitivity = {}, {}, {}
    for condition, rows in sorted(by_condition.items()):
        conditions[condition] = summarize(rows, scores)
        conditions[condition]['by_business'] = {
            b: summarize([r for r in rows if r['question']['business_id'] == b], scores)
            for b in sorted({r['question']['business_id'] for r in rows})}
        if condition == 'original/baseline':
            continue
        variant, arm = condition.split('/')
        ref = 'original/' + ('neither' if variant != 'original' and arm == 'neither' else 'baseline')
        ids = sorted(r['original_id'] for r in rows)
        refs = [records[ref + '/' + qid] for qid in ids]
        require(len(ids) == len(set(ids)) and all(r['original_id'] == q for r, q in zip(refs, ids)),
                'unpaired comparison identity')
        changes, transitions = defaultdict(list), Counter()
        for row in rows:
            before, after = scores[ref + '/' + row['original_id']], scores[row['case_id']]
            changes[row['question']['business_id']].append(after - before)
            transitions[f'{before}->{after}'] += 1
        paired[condition] = {**cluster_bootstrap(changes), 'reference_condition': ref,
            'original_ids': ids, 'reference': summarize(refs, scores), 'intervention': summarize(rows, scores),
            'transitions': dict(sorted(transitions.items())),
            'delta_by_business': {b: sum(ds) / len(ds) for b, ds in sorted(changes.items())}}
    for variant in ('polite_prefix', 'paraphrase'):
        baseline, neither = [variant + '/' + arm for arm in ('baseline', 'neither')]
        require(set(paired[baseline]['original_ids']) == set(paired[neither]['original_ids']),
                'sensitivity requires identical paired IDs')
        changes = defaultdict(list)
        for qid in paired[baseline]['original_ids']:
            delta = ((scores[neither + '/' + qid] - scores['original/neither/' + qid]) -
                     (scores[baseline + '/' + qid] - scores['original/baseline/' + qid]))
            changes[records[baseline + '/' + qid]['question']['business_id']].append(delta)
        sensitivity[variant] = {**cluster_bootstrap(changes),
            'definition': '(variant/neither - original/neither) - (variant/baseline - original/baseline)',
            'original_ids': paired[baseline]['original_ids']}
    input_paths = {'study': study_path, 'journal': journal, 'runner': runner,
                   'frozen_evaluator': source / 'src/evaluator.py', 'splits': source / 'src/plan/splits.json',
                   'analysis': __file__}
    return {'study_id': study['study_id'], 'cases': len(records), 'questions': len(study['questions']),
            'businesses': study['businesses'], 'excluded_dev_businesses': splits['dev'],
            'conditions': conditions, 'paired': paired, 'difference_in_sensitivity': sensitivity, 'scores': scores,
            'input_sha256': {**{k: sha(p) for k, p in input_paths.items()},
                             'reference': hashlib.sha256(label_bytes).hexdigest()},
            'identity': study['identity'], 'interpretation': study['interpretation'], 'caution': CAUTION}


def markdown(report):
    lines = ['# Frozen V38 paired pilot', '', report['caution'], '',
             f"Study `{report['study_id']}`; {report['cases']} terminal cases. All failures retain denominators.", '',
             '| Condition | n | C | W | A | PA | Calls | Prompt/completion tokens | Cutoffs | Call errors |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for condition, r in report['conditions'].items():
        lines.append(f"| {condition} | {r['n']} | {r['correct']} | {r['wrong']} | {r['abstain']} | "
                     f"{r['PA']:.4f} | {r['calls']} | {r['prompt_tokens']}/{r['completion_tokens']} | "
                     f"{r['cutoffs']} | {r['call_errors']} |")
    lines += ['', '| Intervention | Reference on same IDs | n | Delta PA | Cluster percentile 95% CI |',
              '|---|---|---:|---:|---|']
    for condition, r in report['paired'].items():
        lines.append(f"| {condition} | {r['reference_condition']} | {r['n']} | {r['delta_PA']:.4f} | "
                     f"[{r['ci95'][0]:.4f}, {r['ci95'][1]:.4f}] |")
    lines += ['', 'Paraphrase comparisons use only the same 24 original IDs. Polite prefix measures wrapper sensitivity.',
              'Bootstrap: 5000 draws, seed 20261111; businesses sampled equally and paired sums/counts pooled.',
              'Per-business counts, transitions, statuses, missing telemetry and sensitivity contrasts are in result.json.',
              '', 'Excluded DEV businesses: ' + ', '.join(report['excluded_dev_businesses']) + '.', '',
              '| Input | SHA256 |', '|---|---|']
    lines += [f'| {name} | `{pin}` |' for name, pin in report['input_sha256'].items()]
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('study', 'journal', 'reference', 'frozen-source', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--runner', type=Path)
    args = parser.parse_args(argv)
    report = analyze(args.study, args.journal, args.reference, args.frozen_source, args.runner)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    (args.out / 'report.md').write_text(markdown(report))
    print(json.dumps({'study_id': report['study_id'], 'cases': report['cases'], 'out': str(args.out)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
