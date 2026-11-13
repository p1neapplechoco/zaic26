"""Posthoc descriptive comparison; decode selected values only, without root scores."""
from pathlib import Path
from collections import Counter
import hashlib
import importlib.util
import json
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
RUNS = ROOT / 'research/goal096/runs'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec); spec.loader.exec_module(result)
    return result


def main():
    assert not (OUT / 'HISTORICAL_V45_SAME_COHORT.json').exists()
    predictions = ROOT / 'submissions/evaluations/v45-train-5575ab8e/submission.jsonl'
    references = ROOT / 'data/train/answers.jsonl'
    cohort_path = RUNS / 'dev160-source-repair-pilot-v1/COHORT.json'
    scorer_path = ROOT / 'scripts/score_public.py'
    evaluator_path = ROOT / 'src/evaluator.py'
    protected = {p: sha(p) for p in [predictions, references, cohort_path, scorer_path, evaluator_path,
                                   OUT / 'INDEPENDENT_SCORE.json']}
    assert protected[predictions].startswith('3358543e')
    assert protected[references] == '0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d'
    assert protected[cohort_path] == '2fbaded0a820b74cb1e6a5c785669932279f704c94ae8ed792acd2bf2261f7c9'
    assert protected[scorer_path] == 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
    assert protected[evaluator_path] == '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
    cohort = json.loads(cohort_path.read_bytes())
    questions = [{k: row[k] for k in ['id', 'business_id']} for row in cohort['rows']]
    wanted = {q['id'] for q in questions}; assert len(wanted) == 160
    spans = load(RUNS / 'dev160-source-repair-tools-v1/json_spans.py', 'historical_spans')

    def selected(path):
        seen = set(); result = {}
        with path.open('rb') as stream:
            for line in stream:
                text = line.decode('utf-8').strip()
                if not text:
                    continue
                assert text.startswith('{') and spans.end(text, 0) == len(text)
                pairs = list(spans.members(text)); values = dict(pairs)
                assert len(pairs) == len(values) and 'id' in values
                qid = json.loads(values['id'])
                assert isinstance(qid, str) and qid and qid not in seen; seen.add(qid)
                if qid in wanted:
                    result[qid] = json.loads(text)
        assert len(seen) == 3000 and set(result) == wanted
        return result

    preds = selected(predictions); refs = selected(references)
    scorer = load(scorer_path, 'unchanged_historical_compare')
    compared = scorer.compare(list(preds.values()), list(refs.values()), questions, scope='all')
    assert compared['evaluated_n'] == 160 and compared['missing_predictions_scored_as_abstain'] == 0
    signed = {row['id']: row['score'] for row in compared['details']}
    actual = json.loads((OUT / 'INDEPENDENT_SCORE.json').read_bytes())
    paired = {}
    for arm, scores in actual['signed_scores'].items():
        delta = [scores[qid] - signed[qid] for qid in wanted]
        paired[arm] = dict(n=160, historical_to_arm_transitions=dict(sorted(Counter(
            f'{signed[qid]}->{scores[qid]}' for qid in wanted).items())), signed_delta_sum=sum(delta),
            PA_delta=round(sum(delta) / 160, 6), improved=sum(v > 0 for v in delta),
            worsened=sum(v < 0 for v in delta), unchanged=sum(v == 0 for v in delta))
    assert all(sha(p) == pin for p, pin in protected.items())
    result = dict(status='PASS_POSTHOC_DESCRIPTIVE_HISTORICAL_SAME160_COMPARISON',
        all=compared['all'], by_business=compared['by_business'], by_type=compared['by_type'],
        signed_scores=signed, historical_V45_to_current=paired,
        historical_prediction_headers_scanned=3000, historical_prediction_selected_values_decoded=160,
        historical_prediction_unselected_values_decoded=0, reference_selected_values_decoded=160,
        reference_unselected_values_decoded=0, question_body_values_decoded=0,
        root_primary_scores_or_historical_counts_read=False,
        limits='Posthoc same-cohort description under different source/config/serving conditions; no matched causal, full TRAIN, generalization or promotion claim.',
        protected_before_after={str(p.relative_to(ROOT)): pin for p, pin in protected.items()},
        protected_inputs_unchanged=True, native_model_HF_network_calls=0)
    with (OUT / 'HISTORICAL_V45_SAME_COHORT.json').open('x') as stream:
        json.dump(result, stream, indent=2, allow_nan=False); stream.write('\n')
    print(json.dumps({'historical_V45_same160': compared['all'], 'paired': paired,
                      'receipt_sha256': sha(OUT / 'HISTORICAL_V45_SAME_COHORT.json')}, indent=2))


if __name__ == '__main__':
    main()
