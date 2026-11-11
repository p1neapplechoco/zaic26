"""Fast agreement checks against a provisional reference; these are not gold scores.

python scripts/evaluate_reference.py --pred submission.jsonl --reference candidate.jsonl \
    --provenance candidate.provenance.jsonl --out comparison.json
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.evaluator import score_single_prediction


def _index(rows):
    indexed = {}
    for row in rows:
        qid = row.get('id')
        if not isinstance(qid, str) or not qid or qid in indexed:
            raise ValueError('reference/prediction IDs must be unique nonempty strings')
        indexed[qid] = row
    return indexed


def compare(predictions, reference, provenance=None):
    predictions, reference = _index(predictions), _index(reference)
    if set(predictions) - set(reference):
        raise ValueError('prediction contains unknown question IDs')
    evidence = _index(provenance) if provenance is not None else {}
    if provenance is not None and (set(evidence) != set(reference) or any(
            evidence[qid].get('answer') != ref for qid, ref in reference.items())):
        raise ValueError('provenance does not match this reference')
    groups = defaultdict(list)
    details = []
    for qid, ref in reference.items():
        if ref.get('type') == 'abstain':
            continue
        prediction = predictions.get(qid, {'id': qid, 'type': 'abstain'})
        score = score_single_prediction(prediction, ref)
        group = evidence.get(qid, {}).get('evidence_class', 'unclassified_provisional')
        groups[group].append(score)
        details.append({'id': qid, 'evidence_class': group, 'agreement_score': score})

    def metrics(scores):
        return {'n': len(scores), 'matching': scores.count(1), 'differing': scores.count(-1),
                'abstained': scores.count(0), 'PA_vs_reference': sum(scores)/len(scores) if scores else None}

    return {'reference_is_gold': False, 'all': metrics([r['agreement_score'] for r in details]),
            'by_evidence': {key: metrics(values) for key, values in sorted(groups.items())},
            'reference_abstentions_excluded': sum(r.get('type') == 'abstain' for r in reference.values()),
            'details': details}


def _read(path):
    def reject(value):
        raise ValueError('nonfinite JSON number: '+value)
    return [json.loads(line, parse_constant=reject) for line in Path(path).read_text().splitlines() if line.strip()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pred', required=True, type=Path)
    p.add_argument('--reference', required=True, type=Path)
    p.add_argument('--provenance', type=Path)
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    result = compare(_read(a.pred), _read(a.reference), _read(a.provenance) if a.provenance else None)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps({key: value for key, value in result.items() if key != 'details'}, indent=2))


if __name__ == '__main__':
    main()
