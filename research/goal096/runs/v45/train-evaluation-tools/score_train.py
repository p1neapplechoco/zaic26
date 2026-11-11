"""Independent terminal TRAIN scorer. CPU only; no model clients or service calls.

Checks the original journal, canonical order, pinned source/runtime and predictions
before decoding official references. The score loop is separate from the runner.
"""
import argparse
from collections import Counter
import importlib.util
import json
from pathlib import Path
import re
import sys

spec = importlib.util.spec_from_file_location('v45_train_guards', Path(__file__).with_name('full_train.py'))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
FILES = {'records.run.json', 'records.jsonl', 'attempt-records.jsonl', 'metrics.json', 'scored.jsonl',
         'submission.jsonl', 'evaluation-oracle-freeze.json', 'frozen-artifacts.before.json',
         'frozen-artifacts.after.json', 'runtime-before.json', 'runtime-after.json'}


def rows(path):
    output = []
    for line in Path(path).read_bytes().splitlines(keepends=True):
        g.require(line.endswith(b'\n'), 'uncommitted JSONL tail')
        if line.strip():
            row = json.loads(line); g.require(isinstance(row, dict), 'invalid JSONL object'); output.append(row)
    return output


def transient(row):
    if row.get('prediction') is not None or row.get('status') not in {'solve_failed', 'llm_error', 'all_failed'}: return False
    if row.get('status') == 'all_failed':
        samples = row.get('samples', [])
        return bool(samples) and not any(s.get('answer') is not None for s in samples) and any(
            s.get('status') == 'llm_error' and transient({
                'status': 'llm_error', 'prediction': None, 'samples': [s]}) for s in samples)
    errors = [row.get('error', '')] + [e for sample in row.get('samples', []) if sample.get('status') == 'llm_error'
                                     for e in sample.get('errors', [])]
    return any(isinstance(e, str) and re.match(r'^(TimeoutError|ConnectionError|ConnectionResetError|APIConnectionError|'
        r'APITimeoutError|RateLimitError|InternalServerError|ServiceUnavailableError):', e) for e in errors)


def aggregate(values):
    values = list(values); n = len(values); c = values.count(1); w = values.count(-1); a = values.count(0)
    return {'n': n, 'correct': c, 'wrong': w, 'abstain': a,
            'PA': round((c-w)/n, 6) if n else None, 'coverage': round((c+w)/n, 6) if n else None}


def independent_result(questions, splits, canonical, history, manifest, examples, preparation,
                       submission, read_labels, score_one):
    g.check_cohort(questions, splits)
    expected = {q['id']: q for q in questions}; ids = list(expected)
    g.require(manifest.get('questions') == [g.digest(q) for q in questions], 'manifest question identity/order')
    cap = manifest['full_train']['infra_retry_passes'] + 1
    g.require(type(cap) is int and 1 <= cap <= 3, 'retry budget differs')
    latest, counts = {}, Counter()
    for row in history:
        qid = row.get('id')
        g.require(qid in expected and all(row.get(k) == expected[qid][k] for k in g.QUESTION_KEYS), 'foreign journal context')
        g.require(row.get('run_id') == manifest['run_id'] and row.get('data_version') == '8:36'
                  and row.get('question_hash') == g.digest(expected[qid]), 'foreign journal identity')
        g.require(not g.FORBIDDEN & row.keys(), 'labeled inference history')
        g.require(qid not in latest or transient(latest[qid]), 'terminal record replaced')
        counts[qid] += 1; g.require(counts[qid] <= cap, 'retry cap exceeded'); latest[qid] = row
    g.require(set(latest) == set(expected) and len(canonical) == 3000, 'incomplete terminal3000')
    predictions, exposures = [], {}
    for q, row in zip(questions, canonical):
        qid = q['id']; g.require(g.digest(row) == g.digest(latest[qid]), 'canonical differs from ordered journal')
        g.require(not transient(row) or counts[qid] == cap, 'unspent infrastructure retry remains')
        prediction = row.get('prediction')
        g.require(prediction is None or isinstance(prediction, dict) and 'id' not in prediction, 'ID-overriding/invalid prediction')
        g.require(isinstance(row.get('status'), str) and bool(row['status']), 'terminal status missing')
        g.require(row['status'] not in {'prepare_failed', 'solve_failed', 'llm_error'} or prediction is None,
                  'failure must abstain visibly')
        failure = preparation['failed'].get(q['business_id'])
        g.require((row['status'] == 'prepare_failed') == (failure is not None), 'preparation failure contract differs')
        if failure is not None:
            g.require(row.get('error') == failure and counts[qid] == 1 and not row.get('retryable'), 'preparation failure retried/altered')
        predictions.append({'id': qid, **prediction} if prediction else {'id': qid, 'type': 'abstain'})
        exposures[qid] = g.selected_exposure(q, row, examples)
    if submission is not None: g.require(submission == predictions, 'submission differs from canonical predictions')
    # The independent scorer's first reference-content callback is below all record gates.
    labels = read_labels(); g.require(set(labels) == set(expected), 'official reference population differs')
    context = lambda row: tuple(row[k] for k in ('business_id', 'question', 'as_of_date'))
    pool_context = {context(row) for row in examples}; pool_text = {row['question'] for row in examples}
    details = []
    for q, row in zip(questions, canonical):
        label = labels[q['id']]
        details.append({'id': q['id'], 'business_id': q['business_id'], 'status': row['status'],
            'reference_type': label['type'], 'prediction_type': (row.get('prediction') or {}).get('type', 'abstain'),
            'score': score_one(row.get('prediction'), label), 'exact_example_context': context(q) in pool_context,
            'exact_example_text': q['question'] in pool_text, **exposures[q['id']]})
    group = lambda selected: aggregate(r['score'] for r in selected)
    ua = [r for r in details if r['reference_type'] == 'unanswerable']
    return {'scope': 'full_official_TRAIN', 'all': group(details),
        'partitions': {key: group(r for r in details if r['business_id'] in splits[key]) for key in ('dev', 'holdout')},
        'by_business': {b: group(r for r in details if r['business_id'] == b) for b in sorted({q['business_id'] for q in questions})},
        'by_type': {kind: group(r for r in details if r['reference_type'] == kind) for kind in sorted({r['reference_type'] for r in details})},
        'overlap': {(key if flag else 'not_'+key): group(r for r in details if r[key] == flag)
                    for key in ('exact_example_context', 'exact_example_text', 'selected_exact_text') for flag in (True, False)},
        'actual_retrieval': {'selected_demo_occurrences': sum(r['selected_demo_occurrences'] for r in details),
            'questions_with_selected_demos': sum(bool(r['selected_demo_occurrences']) for r in details),
            'questions_with_selected_exact_text': sum(r['selected_exact_text'] for r in details)},
        'unanswerable': {'official': group(ua), 'predicted_count': sum(r['prediction_type'] == 'unanswerable' for r in details),
            'type_detection_recall': sum(r['prediction_type'] == 'unanswerable' for r in ua)/len(ua) if ua else None},
        'preparation_failure_questions': sum(r['status'] == 'prepare_failed' for r in details),
        'infrastructure_failure_questions': sum(r['status'] in {'solve_failed', 'llm_error'} or
            r.get('prediction') is None and r['status'] == 'all_failed' and (bool(transient(r)) or bool(r.get('samples')) and
            all(s.get('status') == 'llm_error' for s in r['samples'])) for r in canonical),
        'details': details}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'run', 'pins', 'output'): parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--pins-sha256', required=True); parser.add_argument('--runner-sha256', required=True)
    args = parser.parse_args(argv); root, run = args.root.resolve(), args.run.resolve()
    g.require(not args.output.exists() and not args.output.is_symlink(), 'preserving existing independent score')
    g.require(g.sha(Path(__file__).with_name('full_train.py')) == args.runner_sha256, 'reviewed runner pin differs')
    g.require(g.sha(args.pins) == args.pins_sha256, 'terminal pins differ')
    pins = json.loads(args.pins.read_bytes()); g.require(set(pins) == FILES, 'terminal file inventory differs')
    for name, pin in pins.items(): g.require(g.sha(run/name) == pin, 'terminal file changed: '+name)
    freeze = g.verify_source(root); manifest = json.loads((run/'records.run.json').read_bytes())
    contract = manifest['full_train']; metrics = json.loads((run/'metrics.json').read_bytes())
    g.require(manifest['run_id'] == g.digest({k:v for k,v in manifest.items() if k != 'run_id'}) == metrics['run_id'], 'manifest digest differs')
    g.require(contract.get('runner_sha256') == args.runner_sha256 and contract.get('scorer_sha256') == g.sha(__file__)
        and contract.get('source_freeze_sha256') == g.FREEZE_SHA and contract.get('raw_manifest_sha256') == g.RAW_MANIFEST_SHA
        and contract.get('official_references_used_only_after_all_3000_records') is True
        and contract.get('strict_journal_before_labels') is True and contract.get('preparation_llm_calls') == 0
        and contract.get('optimizer_updates') == 0, 'selected source/runner/blinding contract differs')
    model = manifest['model']; g.check_base_card(model['served'])
    g.require(model.get('requested') == g.MODEL and model.get('revision') == model.get('tokenizer_revision') == g.REVISION,
              'selected base revisions differ')
    before = json.loads((run/'frozen-artifacts.before.json').read_bytes())
    after = json.loads((run/'frozen-artifacts.after.json').read_bytes())
    g.require(after.pop('unchanged', None) is True and before == after == contract['frozen_artifacts']
        and before['source'] == {n:p for n,p in freeze.items() if n.startswith('src/')}, 'frozen source/prepared snapshots differ')
    for path, pin in before['fixed'].items(): g.require(g.sha(path) == pin, 'fixed input changed: '+path)
    split, work, reference, raw_manifest = map(Path, (contract['split_path'], contract['work_path'],
        contract['reference_path'], contract['raw_manifest_path']))
    g.require(contract['root_path'] == str(root), 'independent source root differs')
    g.verify_raw(split, raw_manifest, reference)
    questions = g.project_questions(rows(split/'questions.jsonl'))
    splits = json.loads((root/'src/plan/splits.json').read_bytes())
    prep = json.loads((work/'preparation.json').read_bytes())
    g.require(prep['source'] == g.FREEZE_SHA and prep['config'] == g.CONFIG_SHA and prep['raw_freeze'] == g.RAW_MANIFEST_SHA
        and prep['preparation_llm_calls'] == 0 and prep['metadata_cards_supplied'] is False
        and prep['prepared_files'] == before['prepared'] == g.prepared_files(work)
        and sorted(set(prep['databases']) | set(prep['failed'])) == sorted({q['business_id'] for q in questions})
        and not set(prep['databases']) & set(prep['failed']), 'prepared source receipt differs')
    runtime_before = json.loads((run/'runtime-before.json').read_bytes())
    runtime_after = json.loads((run/'runtime-after.json').read_bytes())
    g.require(runtime_before['stable'] == runtime_after['stable'] == contract['runtime']
        and runtime_before['stable']['served'] == model['served'], 'serving runtime changed')
    config = json.loads((root/'research/v45-goal/candidate-config.json').read_bytes())
    g.require(manifest['config'] == metrics['config'] == config and manifest['examples'] == g.CORPUS_SHA,
              'config/R0-238 differs')
    g.require(metrics.get('expected_questions') == metrics.get('all', {}).get('n') == 3000
        and metrics.get('inference_reference_blind') is True and metrics.get('frozen_artifacts_unchanged') is True
        and metrics.get('strict_terminal_journal_verified') is True
        and metrics.get('manifest_sha256') == pins['records.run.json'] and metrics.get('records_sha256') == pins['records.jsonl']
        and metrics.get('submission_sha256') == pins['submission.jsonl'], 'terminal metrics/pins differ')
    sys.path.insert(0, str(root))
    import src.evaluator as evaluator
    g.require(Path(evaluator.__file__).resolve() == root/'src/evaluator.py', 'wrong frozen evaluator imported')
    history, canonical = rows(run/'attempt-records.jsonl'), rows(run/'records.jsonl')
    examples = rows(root/'src/plan/examples.jsonl')
    oracle_before = g.sha(reference)
    result = independent_result(questions, splits, canonical, history, manifest, examples, prep,
        rows(run/'submission.jsonl'), lambda: g.read_labels(reference, {q['id'] for q in questions}), evaluator.score_single_prediction)
    g.require(g.sha(reference) == oracle_before == g.ANSWERS_SHA, 'official references changed during score')
    g.require(rows(run/'scored.jsonl') == result['details'], 'per-question scores/exposure differ')
    for key in result:
        if key != 'details': g.require(result[key] == metrics[key], 'independent score differs: '+key)
    g.require(metrics['record_attempts'] == len(history) and metrics['statuses'] == dict(Counter(r['status'] for r in canonical))
        and metrics['maximum_records_per_question'] == max(Counter(r['id'] for r in history).values())
        and metrics['historical_infrastructure_records'] == sum(bool(transient(r)) for r in history)
        and metrics['all_terminal_noninfra'] == (result['preparation_failure_questions'] == result['infrastructure_failure_questions'] == 0),
        'terminal failure/attempt telemetry differs')
    for name, pin in pins.items(): g.require(g.sha(run/name) == pin, 'terminal changed during scoring')
    g.verify_source(root); g.verify_raw(split, raw_manifest, reference)
    result['verification'] = {'status': 'independent_TRAIN3000_verified', 'run_id': manifest['run_id'],
        'source_freeze_sha256': g.FREEZE_SHA, 'terminal_pins_sha256': args.pins_sha256,
        'runner_sha256': args.runner_sha256, 'scorer_sha256': g.sha(__file__),
        'references_decoded_after_terminal3000': True, 'model_calls': 0, 'network_calls': 0, 'optimizer_updates': 0}
    with args.output.open('x') as stream: stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    print(json.dumps({'all': result['all'], 'verification': result['verification']}))
    return 0


if __name__ == '__main__': raise SystemExit(main())
