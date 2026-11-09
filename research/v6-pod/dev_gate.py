"""Validate and compare the frozen, fresh V5/V6 full-DEV runs only."""
import argparse
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.agent.runner import read_jsonl
from src.plan.experiments import comparability, paired_report
from src.plan.run_identity import digest, file_digest, question_digest, require_dev_validation

ALLOWED = {f"src/plan/{name}.py" for name in
           ("names", "pipeline", "roles", "semantic", "semantic_relations", "staff_identity")}
SUFFIXES = {".py", ".md", ".json", ".jsonl"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def select_winner(before, after):
    """Rank net points, precision, then complete known completion-token cost.

    >>> a = {'correct': 9, 'wrong': 1, 'completion_tokens': 100}
    >>> select_winner(a, dict(a, correct=10))
    ('candidate', 'net_points')
    >>> select_winner(a, dict(a, correct=10, wrong=2))
    ('control', 'precision')
    >>> select_winner(a, dict(a, completion_tokens=99))
    ('candidate', 'completion_tokens')
    >>> select_winner(a, dict(a, completion_tokens=None))
    ('control', 'cost_unknown_or_tied')
    >>> select_winner(a, dict(a))
    ('control', 'cost_unknown_or_tied')
    """
    for metric in ('net_points', 'precision'):
        def value(row):
            c, w = row['correct'], row['wrong']
            return c - w if metric == 'net_points' else Fraction(c, c + w)
        first, second = value(before), value(after)
        if first != second:
            return ('candidate' if second > first else 'control'), metric
    first, second = before['completion_tokens'], after['completion_tokens']
    if first is not None and second is not None and first != second:
        return ('candidate' if second < first else 'control'), 'completion_tokens'
    return 'control', 'cost_unknown_or_tied'


def arm(folder, questions, businesses, frozen):
    folder = Path(folder)
    validation, identity = read(folder / 'dev_validation.json'), read(folder / 'dev.run.json')
    require_dev_validation(identity['run_id'], validation)
    require(validation['identity'] == identity, 'validation and record identities differ')
    require(validation['n'] == 1897 and len(businesses) == 20, 'full 1897-question / 20-business DEV required')
    require(identity['business_ids'] == businesses, 'business IDs differ from canonical DEV')
    require(identity['questions'] == [question_digest(q) for q in questions], 'question contents or order differ')
    implementation = {f'src/{name}': sha for name, sha in identity['implementation']}
    expected = {name: sha for name, sha in frozen.items() if Path(name).suffix in SUFFIXES}
    require(implementation == expected, 'implementation differs from frozen source hashes')
    expected_questions = {q['id']: q for q in questions}
    records = {}
    for record in read_jsonl(folder / 'dev.jsonl'):
        qid = record.get('id')
        require(record.get('run_id') == identity['run_id'], 'record has a different run ID')
        require(qid in expected_questions, 'record contains an ID outside canonical DEV')
        require(record.get('question_hash') == question_digest(expected_questions[qid]), 'record question hash differs')
        require(record.get('business_id') == expected_questions[qid]['business_id'], 'record business differs')
        records[qid] = record
    require(set(records) == set(expected_questions), 'missing DEV records')
    require(not any(r.get('retryable') for r in records.values()), 'unresolved retryable DEV records')
    return validation, identity, records


def concordant(measured, validation):
    for key, actual in measured.items():
        saved = validation.get(key)
        if type(actual) is float:
            require(type(saved) in (int, float) and math.isfinite(saved)
                    and math.isclose(actual, saved, rel_tol=1e-9, abs_tol=1e-12), f'metric mismatch: {key}')
        else:
            require(type(actual) is type(saved) and actual == saved, f'metric mismatch: {key}')


def known_cost(runtime):
    usage = runtime['usage']['completion_tokens']
    total = usage['sum_known']
    complete = (usage['unknown_attempts'] == 0 and runtime['records_without_attempt_telemetry'] == 0
                and usage['known_attempts'] == runtime['planner_calls'] + runtime['intent_calls']
                and type(total) in (int, float) and math.isfinite(total) and total >= 0)
    return total if complete else None


def collect(control_dir, candidate_dir, train_dir, freeze):
    frozen = read(freeze)
    require(set(frozen['allowed_source_changes']) == ALLOWED, 'freeze has an unexpected source-change scope')
    before, after = frozen['baseline_source'], frozen['candidate_source']
    require(set(before) == set(after), 'frozen source file lists differ')
    changes = {name for name in before if before[name] != after[name]}
    require(changes == ALLOWED, 'frozen implementation changes differ from the six reviewed source files')
    businesses = sorted(read(ROOT / 'src/plan/splits.json')['dev'])
    questions = [q for q in read_jsonl(Path(train_dir) / 'questions.jsonl') if q['business_id'] in businesses]
    require(len(questions) == 1897 and len({q['id'] for q in questions}) == 1897, 'canonical DEV questions missing or duplicated')
    ids = {q['id'] for q in questions}
    gold = {a['id']: a for a in read_jsonl(Path(train_dir) / 'answers.jsonl') if a['id'] in ids}
    control = arm(control_dir, questions, businesses, before)
    candidate = arm(candidate_dir, questions, businesses, after)
    comparison = comparability(control[1], candidate[1])
    require(comparison['same_inputs_and_runtime'], f'fixed input/runtime differences: {comparison["differences"]}')
    require(control[1]['config'] == candidate[1]['config'], 'arm configurations differ')
    actual_changes = {f'src/{name}' for name in dict(control[1]['implementation'])
                      if dict(control[1]['implementation'])[name] != dict(candidate[1]['implementation']).get(name)}
    require(actual_changes == ALLOWED, 'run source differences differ from reviewed scope')
    paired = paired_report(questions, gold, control[2], candidate[2])
    ranking = {}
    for name, side, bundle in [('control', 'before', control), ('candidate', 'after', candidate)]:
        measured, validation = paired[side], bundle[0]
        concordant(measured['all'], validation)
        for business, metrics in measured['per_business'].items():
            concordant(metrics, validation['per_business'][business])
        ranking[name] = {**{key: measured['all'][key] for key in ('correct', 'wrong')},
                         'completion_tokens': known_cost(measured['runtime'])}
    winner, metric = select_winner(ranking['control'], ranking['candidate'])
    return {'status': 'complete', 'selected_arm': winner, 'selection_metric': metric,
            'selection_policy': frozen['selection_policy'], 'ranking': ranking,
            'run_ids': {'control': control[1]['run_id'], 'candidate': candidate[1]['run_id']},
            'freeze_sha256': file_digest(Path(freeze)), 'base_commit': frozen['base_commit'],
            'comparability': comparison, 'source_changes': sorted(actual_changes), 'paired': paired,
            'public_authorized': False,
            'interpretation': 'Fresh stochastic comparison of the catalog and early-exit bundle; not a causal ablation. '
                              'A candidate DEV winner still requires frozen confirmation before public generation.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('control-dir', 'candidate-dir', 'train-dir', 'freeze', 'output'):
        parser.add_argument(f'--{name}', required=True, type=Path)
    args = parser.parse_args()
    report = collect(args.control_dir, args.candidate_dir, args.train_dir, args.freeze)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(args.output.name + '.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(args.output)
    print(json.dumps({key: report[key] for key in ('status', 'selected_arm', 'selection_metric', 'ranking')}, indent=2))


if __name__ == '__main__':
    main()
