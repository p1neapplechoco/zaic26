"""Score public submissions or saved pipeline records against the user's reference.

Evaluation only: no model prompts, network calls, or leaderboard submission.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.evaluator import is_number, score_single_prediction

DEFAULT_REFERENCE = ROOT / 'submissions/public_test_answers_double_checked/submission.jsonl'
DEFAULT_QUESTIONS = ROOT / 'data/public_test/questions.jsonl'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def finite_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('nonfinite JSON number')
    if isinstance(value, dict):
        for child in value.values():
            finite_json(child)
    elif isinstance(value, list):
        for child in value:
            finite_json(child)


def read_jsonl(path):
    def reject(value):
        raise ValueError('nonfinite JSON number: ' + value)
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line, parse_constant=reject)
        finite_json(row)  # Also rejects overflowing finite-looking literals such as 1e999.
        if not isinstance(row, dict):
            raise ValueError(f'{path}:{number}: expected a JSON object')
        rows.append(row)
    return rows


def index(rows):
    result = {}
    for row in rows:
        finite_json(row)
        qid = row.get('id')
        if not isinstance(qid, str) or not qid or qid in result:
            raise ValueError('IDs must be unique nonempty strings')
        result[qid] = row
    return result


def answer_format_valid(row):
    kind, answer = row.get('type'), row.get('answer')
    scalar = lambda v: is_number(v) or isinstance(v, str) and bool(v.strip())
    if kind == 'unanswerable':
        return 'reason' not in row or isinstance(row['reason'], str)
    if kind in {'number', 'percent'}:
        return is_number(answer)
    if kind == 'boolean':
        return isinstance(answer, bool)
    if kind in {'date', 'string'}:
        return isinstance(answer, str) and bool(answer.strip()) and score_single_prediction(row, row) == 1
    if kind == 'list':
        return isinstance(answer, list) and bool(answer) and all(scalar(v) for v in answer)
    if kind == 'table':
        return (isinstance(answer, dict) and isinstance(answer.get('columns'), list)
                and bool(answer['columns']) and all(isinstance(c, str) and c.strip() for c in answer['columns'])
                and isinstance(answer.get('rows'), list) and bool(answer['rows'])
                and all(isinstance(r, list) and len(r) == len(answer['columns']) and all(scalar(v) for v in r)
                        for r in answer['rows']))
    return False


def metrics(scores):
    counts = Counter(scores)
    return {'n': len(scores), 'correct': counts[1], 'wrong': counts[-1], 'abstain': counts[0],
            'PA': round(sum(scores) / len(scores), 6) if scores else None}


def compare(predictions, references, questions, scope='all'):
    predictions, references, questions = index(predictions), index(references), index(questions)
    if set(references) != set(questions):
        raise ValueError('reference IDs must match question IDs exactly')
    if set(predictions) - set(references):
        raise ValueError('prediction contains unknown question IDs')
    if any(not answer_format_valid(r) for r in references.values()):
        raise ValueError('reference contains invalid answer formats')
    if scope not in {'all', 'recorded'}:
        raise ValueError('scope must be all or recorded')
    selected = references if scope == 'all' else {qid: r for qid, r in references.items() if qid in predictions}
    details, by_business, by_type = [], defaultdict(list), defaultdict(list)
    for qid, ref in selected.items():
        record = predictions.get(qid)
        pred = record.get('prediction') if record is not None and 'prediction' in record else record
        if pred is not None and not isinstance(pred, dict):
            raise ValueError(f'{qid}: prediction must be an object or null')
        score = score_single_prediction(pred, ref)
        biz = questions[qid]['business_id']
        details.append({'id': qid, 'business_id': biz, 'reference_type': ref['type'],
                        'prediction_type': pred.get('type') if pred else 'abstain', 'score': score,
                        'missing_prediction': record is None, 'prediction': pred, 'reference': ref})
        by_business[biz].append(score)
        by_type[ref['type']].append(score)
    return {'scope': scope, 'reference_n': len(references), 'evaluated_n': len(selected),
            'missing_outside_scope_ignored': len(references) - len(selected),
            'missing_predictions_scored_as_abstain': sum(r['missing_prediction'] for r in details),
            'all': metrics([r['score'] for r in details]),
            'by_business': {k: metrics(v) for k, v in sorted(by_business.items())},
            'by_type': {k: metrics(v) for k, v in sorted(by_type.items())}, 'details': details}


def score_files(pred, reference=DEFAULT_REFERENCE, questions=DEFAULT_QUESTIONS, scope='all'):
    refs, qs = read_jsonl(reference), read_jsonl(questions)
    if len(qs) != 1000:
        raise ValueError('public question file must contain exactly 1000 questions')
    result = compare(read_jsonl(pred), refs, qs, scope)
    receipt_path = Path(reference).with_name('leaderboard-result.json')
    receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else None
    result['metadata'] = {
        'metric': 'repository Penalized Accuracy against user-authorized public reference',
        'scorer': 'src.evaluator.score_single_prediction',
        'prediction': {'path': str(pred), 'sha256': sha256(pred)},
        'reference': {'path': str(reference), 'sha256': sha256(reference)},
        'questions': {'path': str(questions), 'sha256': sha256(questions)},
        'reference_ids_exactly_match_all_1000_questions': True,
        'reference_answer_formats_valid': True,
        'official_answer_key_released': False, 'official_alias_sets_available': False,
        'alias_limit': 'The successful submission lacks official accepted alias/code sets; valid alternative names may score differently locally.',
        'leaderboard_receipt_sha256_matches_reference': receipt.get('sha256') == sha256(reference) if receipt else None,
        'owner_reported_leaderboard': receipt.get('leaderboard') if receipt else None,
        'leaderboard_receipt': {'path': str(receipt_path), 'sha256': sha256(receipt_path)} if receipt else None,
        'llm_calls': 0, 'network_calls': 0, 'submission_attempts': 0,
    }
    if Path(reference).resolve() == DEFAULT_REFERENCE.resolve() and result['metadata']['leaderboard_receipt_sha256_matches_reference'] is not True:
        raise ValueError('default user reference hash does not match its adjacent leaderboard receipt')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pred', required=True, type=Path)
    parser.add_argument('--reference', type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument('--questions', type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument('--scope', choices=('all', 'recorded'), default='all')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    result = score_files(args.pred, args.reference, args.questions, args.scope)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'details'}, ensure_ascii=False, indent=2))
    return result


if __name__ == '__main__':
    main()
