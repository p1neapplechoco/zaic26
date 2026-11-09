"""Score submissions against an owner-confirmed reference, without leaderboard uploads."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.agent.answers import ANSWER_TYPES, coerce_answer
from src.evaluator import DATE_RE, is_number, score_single_prediction


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strict_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f'duplicate JSON key: {key}')
            result[key] = value
        return result
    def reject(value):
        raise ValueError(f'nonfinite JSON number: {value}')
    value = json.loads(text, object_pairs_hook=unique, parse_constant=reject)
    json.dumps(value, allow_nan=False)
    return value


def read_rows(path):
    rows = [strict_json(line) for line in Path(path).read_text().splitlines() if line.strip()]
    indexed = {}
    for row in rows:
        require(isinstance(row, dict), 'JSONL rows must be objects')
        qid = row.get('id')
        require(isinstance(qid, str) and qid.strip() and qid not in indexed,
                'IDs must be unique nonempty strings')
        indexed[qid] = row
    return rows, indexed


def valid_answer(row, *, reference=False):
    t = row.get('type')
    if t == 'abstain':
        require(not reference and set(row) == {'id', 'type'}, 'invalid abstention format')
        return
    require(t in ANSWER_TYPES, 'invalid answer type format')
    if t == 'unanswerable':
        value = row.get('reason', '')
        require(set(row) <= {'id', 'type', 'reason'} and isinstance(value, str),
                'invalid unanswerable format')
    else:
        value = row.get('answer')
        require(set(row) == {'id', 'type', 'answer'}, 'invalid answer fields format')
        if t in {'number', 'percent'}:
            require(is_number(value), 'invalid number format')
        elif t == 'boolean':
            require(type(value) is bool, 'invalid boolean format')
        elif t in {'string', 'date'}:
            require(isinstance(value, str), 'invalid string/date format')
            if t == 'date':
                require(DATE_RE.fullmatch(value.strip()), 'invalid date format')
        elif t == 'table':
            require(isinstance(value, dict) and set(value) == {'columns', 'rows'}
                    and isinstance(value['columns'], list) and value['columns']
                    and all(isinstance(c, str) and c.strip() for c in value['columns']),
                    'invalid table format')
    # Model coercion checks shape/date validity; scoring keeps the original precision and strings.
    raw = json.dumps(value, ensure_ascii=False) if t in {'string', 'date'} else value
    _, error = coerce_answer(t, raw)
    require(error is None, f'invalid {t} format: {error}')


def verified_aliases(path, refs, reference_hash, questions_hash, source_root):
    registry = strict_json(Path(path).read_text())
    require(isinstance(registry, dict) and type(registry.get('schema')) is int
            and registry['schema'] == 1 and registry.get('kind') == 'source_verified_aliases'
            and registry.get('prediction_independent') is True
            and registry.get('reference_sha256') == reference_hash
            and registry.get('questions_sha256') == questions_hash, 'alias registry identity mismatch')
    aliases, sources = registry.get('aliases'), registry.get('source_files')
    require(isinstance(aliases, dict) and not set(aliases) - refs.keys()
            and isinstance(sources, list) and (sources or not aliases), 'invalid alias registry')
    seen = set()
    for entry in sources:
        require(isinstance(entry, list) and len(entry) == 2 and all(isinstance(s, str) for s in entry),
                'invalid alias source entry')
        name, expected = entry
        p = (source_root / name).resolve()
        require(not Path(name).is_absolute() and '..' not in Path(name).parts
                and p.is_relative_to(source_root.resolve()) and p not in seen
                and p.is_file() and sha(p) == expected, 'alias source changed, missing or outside source root')
        seen.add(p)
    def strings(value):
        return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)
    for qid, value in aliases.items():
        ref = refs[qid]
        if ref['type'] == 'string':
            valid = strings(value)
        elif ref['type'] in {'list', 'table'}:
            elements = ref['answer'] if ref['type'] == 'list' else ref['answer']['rows']
            valid = (isinstance(value, list) and len(value) == len(elements)
                     and all(strings(v) for v in value))
            if valid:
                valid = all(not v or (isinstance(e, str) if ref['type'] == 'list'
                                     else any(isinstance(c, str) for c in e))
                            for e, v in zip(elements, value))
        else:
            valid = False
        require(valid, f'invalid alias format for {qid}')
    return aliases


def metrics(scores):
    n, c, w = len(scores), scores.count(1), scores.count(-1)
    return {'n': n, 'correct': c, 'wrong': w, 'abstained': scores.count(0),
            'PA_vs_reference': (c - w) / n if n else None,
            'precision': c / (c + w) if c + w else None, 'coverage': (c + w) / n if n else None}


def evaluate(pred, reference, questions, receipt, aliases=None):
    reference_hash, questions_hash = sha(reference), sha(questions)
    meta = strict_json(Path(receipt).read_text())
    hashes = [meta[k] for k in ('reference_sha256', 'sha256') if k in meta]
    require(hashes and all(h == reference_hash for h in hashes), 'reference hash differs from frozen receipt')
    require(meta.get('reference_provenance') == 'owner_confirmed_max_submission', 'unknown reference provenance')
    require(meta.get('questions_sha256', questions_hash) == questions_hash, 'question hash differs from receipt')
    reference_rows, refs = read_rows(reference)
    question_rows, qs = read_rows(questions)
    require(type(meta.get('questions')) is int and len(refs) == len(qs) == meta['questions']
            and list(refs) == list(qs) and refs, 'reference must match complete question IDs and order')
    require(all(isinstance(q.get('business_id'), str) and q['business_id'].strip() for q in question_rows),
            'questions require business IDs')
    prediction_rows, preds = read_rows(pred)
    require(not preds.keys() - refs.keys(), 'prediction contains unknown IDs')
    for row in reference_rows:
        valid_answer(row, reference=True)
    alias_values = verified_aliases(aliases, refs, reference_hash, questions_hash, Path(questions).parent) if aliases else {}
    modes = ['strict', 'source_alias_aware'] if aliases else ['strict']
    groups = {mode: {'all': [], 'per_business': defaultdict(list), 'per_type': defaultdict(list)} for mode in modes}
    details = []
    for qid, ref in refs.items():
        detail = {'id': qid, 'reference_type': ref['type'], 'missing': qid not in preds}
        for mode in modes:
            effective = {**ref, 'alias': alias_values.get(qid, [])} if mode != 'strict' else ref
            score = score_single_prediction(preds.get(qid), effective)
            detail['strict_score' if mode == 'strict' else 'alias_score'] = score
            groups[mode]['all'].append(score)
            groups[mode]['per_business'][qs[qid]['business_id']].append(score)
            groups[mode]['per_type'][ref['type']].append(score)
        details.append(detail)
    result = {'reference_provenance': meta['reference_provenance'], 'official_leaderboard_score': None,
              'interpretation': 'Agreement with the frozen owner-confirmed maximum-score submission. '
                                'Source-verified aliases are an additional local metric; official accepted aliases may differ.',
              'hashes': {'reference': reference_hash, 'prediction': sha(pred), 'questions': questions_hash,
                         'receipt': sha(receipt), 'evaluator': sha(ROOT / 'src/evaluator.py')},
              'completeness': {'expected': len(refs), 'recorded': len(preds), 'missing': len(refs) - len(preds),
                               'complete': len(refs) == len(preds)}, 'details': details}
    if aliases:
        result['hashes']['aliases'] = sha(aliases)
    for mode, values in groups.items():
        result[mode] = {'all': metrics(values['all']), **{
            key: {name: metrics(scores) for name, scores in sorted(values[key].items())}
            for key in ('per_business', 'per_type')}}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('pred', 'reference', 'questions', 'receipt', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--aliases', type=Path)
    args = parser.parse_args()
    report = evaluate(args.pred, args.reference, args.questions, args.receipt, args.aliases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.out.with_name(args.out.name + '.tmp')
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    temporary.replace(args.out)
    print(json.dumps({key: report[key] for key in ('strict', 'source_alias_aware', 'completeness') if key in report}, indent=2))


if __name__ == '__main__':
    main()
