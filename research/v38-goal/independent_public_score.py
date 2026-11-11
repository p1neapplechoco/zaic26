"""Verify and rescore a completed V38 public run. Refuses partial/foreign runs."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MAIN = HERE.parents[1]
SOURCE = Path('/home/pineapple/.codex/worktrees/6c9f/zaic26/outputs/v38-contingency')
REMOTE_ROOT = '/marimo/zaic26-v38'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
MODEL_ROOT = 'google/gemma-4-12B-it'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
BASELINE_SCORE_SHA = '8a147e9e4c4f3275f5e81a86dcb684b740fdaa404d988f274f4e64e90b2bc141'
RUNNER_SHA = 'b81c4e63c94d69e9e40d2a1b316a7e9c0beb840888e9776942c0909c0d90aa0d'
READINESS_SHA = '78b53a9623654933e8e342c1853e6f84c03777abd202d306b797198fab9a72aa'
TERMINAL_FILES = {
    'records.run.json', 'records.jsonl', 'attempt-records.jsonl',
    'frozen-artifacts.before.json', 'frozen-artifacts.after.json',
    'metrics.json', 'evaluation.json', 'evaluation-oracle-freeze.json', 'submission.jsonl',
}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def pinned(path, expected):
    require(sha(path) == expected, 'artifact digest differs: ' + str(path))
    return path


def is_sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def digest_pin(value):
    if not is_sha(value):
        raise argparse.ArgumentTypeError('expected a lowercase SHA256 digest')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--preflight', type=Path, required=True)
    parser.add_argument('--pins', type=Path, required=True)
    parser.add_argument('--pins-sha256', type=digest_pin, required=True)
    args = parser.parse_args()
    run = args.run.resolve()
    out = run / 'independent-score.json'
    require(not out.exists() and not out.is_symlink(), 'preserving existing independent score')
    pins = read(pinned(args.pins, args.pins_sha256))
    require(isinstance(pins, dict) and set(pins) == {'run_id', 'source_freeze_sha256', 'preflight_sha256', 'files'}
            and all(is_sha(pins[k]) for k in ('run_id', 'source_freeze_sha256', 'preflight_sha256'))
            and isinstance(pins['files'], dict) and set(pins['files']) == TERMINAL_FILES
            and all(is_sha(value) for value in pins['files'].values()), 'reviewed terminal pins are incomplete')
    run_id, freeze_sha, file_pins = pins['run_id'], pins['source_freeze_sha256'], pins['files']
    manifest_sha = file_pins['records.run.json']
    # Check completion before opening any prediction or reference contents.
    metrics = read(pinned(run / 'metrics.json', file_pins['metrics.json']))
    require(metrics.get('run_id') == run_id and metrics.get('manifest_sha256') == manifest_sha,
            'wrong terminal run identity')
    require(metrics.get('n') == metrics.get('expected_questions') == 1000
            and metrics.get('all_terminal_noninfra') is True
            and metrics.get('frozen_artifacts_unchanged') is True
            and metrics.get('infrastructure_record_ids') == []
            and metrics.get('inference_reference_blind') is True
            and 'evaluation' in metrics and 'submission_sha256' in metrics,
            'run is incomplete or failed terminal gates')
    for name in sorted(TERMINAL_FILES - {'metrics.json'}):
        pinned(run / name, file_pins[name])
    manifest_path = run / 'records.run.json'
    freeze = read(pinned(HERE / 'source-freeze.json', freeze_sha))
    for name, expected in freeze.items():
        require(sha(SOURCE / name) == expected, 'source differs: ' + name)
    sys.path.insert(0, str(SOURCE))
    import src
    from src.plan.run_identity import digest, question_digest
    from scripts import score_public
    require(Path(src.__file__).resolve().parent == SOURCE / 'src'
            and Path(score_public.__file__).resolve() == SOURCE / 'scripts/score_public.py',
            'wrong scoring source imported')
    manifest = read(manifest_path)
    unsigned = {k: v for k, v in manifest.items() if k != 'run_id'}
    require(manifest['run_id'] == digest(unsigned) == run_id, 'manifest identity digest mismatch')
    model = manifest.get('model') or {}
    served = model.get('served') or {}
    require(model.get('requested') == served.get('id') == MODEL
            and served.get('root') == MODEL_ROOT
            and model.get('revision') == model.get('tokenizer_revision') == REVISION,
            'model identity differs')
    require(manifest.get('full_public', {}).get('reference_used_only_after_all_terminal') is True,
            'manifest lacks the reference-blind inference contract')
    require(all(sha(SOURCE / 'src' / name) == expected for name, expected in manifest['implementation']),
            'implementation differs from actual runtime')
    config_path = MAIN / 'research/v34-goal/candidate-config.json'
    require(sha(config_path) == CONFIG_SHA and manifest['config'] == metrics['config'] == read(config_path),
            'configuration differs')
    before = read(run / 'frozen-artifacts.before.json')
    after = read(run / 'frozen-artifacts.after.json')
    require(after.pop('unchanged', None) is True and after == before,
            'before/after input snapshots differ')
    preflight = read(pinned(args.preflight, pins['preflight_sha256']))
    require(preflight.get('checked') is True and preflight.get('n') == 1000
            and preflight.get('semantic_version') == 34 and preflight.get('config') == manifest['config']
            and before == preflight.get('frozen_artifacts') == manifest['full_public']['frozen_artifacts'],
            'terminal snapshot differs from independently saved preflight')
    require(before.get('prepared_root') == f'{REMOTE_ROOT}/local/v38-goal/public',
            'wrong V38 public prepared root')
    split = MAIN / 'data/public_test'
    question_path = split / 'questions.jsonl'
    reference = MAIN / 'submissions/public_test_answers_double_checked/submission.jsonl'
    receipt = reference.with_name('leaderboard-result.json')
    fixed = before['fixed']
    remote_research = f'{REMOTE_ROOT}/research/v34-goal'
    require(fixed.get(f'{remote_research}/source-freeze.json') == freeze_sha,
            'preflight source freeze differs')
    require(fixed.get(f'{remote_research}/full_public.py') == manifest['full_public'].get('runner_sha256') == RUNNER_SHA
            and fixed.get(f'{remote_research}/runner_readiness.py') == READINESS_SHA,
            'frozen V38 public runner differs')
    require(sha(question_path) == fixed[f'{REMOTE_ROOT}/data/public_test/questions.jsonl'],
            'local question input differs')
    questions = score_public.read_jsonl(question_path)
    records = score_public.read_jsonl(run / 'records.jsonl')
    submission = score_public.read_jsonl(run / 'submission.jsonl')
    require(len(questions) == len(records) == len(submission) == 1000, 'incomplete canonical output')
    indexed = score_public.index(records)
    require(set(indexed) == {q['id'] for q in questions}, 'canonical question population differs')
    require([row.get('id') for row in submission] == [q['id'] for q in questions],
            'submission question population/order differs')
    require(manifest['questions'] == [question_digest(q) for q in questions], 'question identities differ')
    canonical = []
    for q in questions:
        record = indexed[q['id']]
        require(record.get('run_id') == run_id and record.get('data_version') == '8:34'
                and record.get('question_hash') == question_digest(record) == question_digest(q),
                'foreign question record: ' + q['id'])
        require(not record.get('retryable') and record.get('status') not in
                {'prepare_failed', 'solve_failed', 'llm_error'}
                and all(s.get('status') != 'llm_error' for s in record.get('samples', []))
                and 'gold' not in record and 'correct' not in record,
                'nonterminal/contaminated question record: ' + q['id'])
        require(record.get('prediction') is None or isinstance(record['prediction'], dict)
                and 'id' not in record['prediction'], 'invalid/overriding prediction identity')
        canonical.append({'id': q['id'], **record['prediction']} if record.get('prediction')
                         else {'id': q['id'], 'type': 'abstain'})
    require(submission == canonical, 'submission differs from canonical selected predictions')
    require(sha(run / 'submission.jsonl') == metrics['submission_sha256']
            and sha(run / 'records.jsonl') == metrics['records_sha256'], 'canonical output digest mismatch')
    # Canonical completion is now proved locally, independently of metrics.
    reference_paths = (reference, receipt)
    remote_references = {path: f'{REMOTE_ROOT}/{path.relative_to(MAIN).as_posix()}' for path in reference_paths}
    reference_pins = {remote: fixed[remote] for remote in remote_references.values()}
    oracle = read(run / 'evaluation-oracle-freeze.json')
    require(oracle.get('unchanged') is True and oracle.get('before') == oracle.get('after') == reference_pins,
            'evaluation reference receipt is incomplete or changed')
    for path, remote in remote_references.items():
        require(sha(path) == reference_pins[remote], 'local evaluation input differs: ' + path.name)
    result = score_public.score_files(run / 'submission.jsonl', reference, question_path, scope='all')
    remote = read(run / 'evaluation.json')
    require(all(result[key] == remote[key] == metrics['evaluation'][key]
                for key in ('all', 'by_business', 'by_type', 'evaluated_n', 'scope')),
            'independent scores differ from terminal runtime scores')
    baseline = MAIN / 'research/v26-goal/full-public-v26/independent-score.json'
    require(sha(baseline) == BASELINE_SCORE_SHA, 'baseline score bytes differ')
    old = read(baseline)
    require(old.get('all', {}).get('PA') == .875, 'baseline score differs')
    prior = {r['id']: r for r in old['details']}
    result['verification'] = {'passed': True, 'run_id': run_id, 'manifest_sha256': manifest_sha,
        'source_freeze_sha256': freeze_sha, 'config_sha256': CONFIG_SHA,
        'preflight_sha256': pins['preflight_sha256'], 'terminal_file_pins': file_pins,
        'reviewed_pins_sha256': args.pins_sha256,
        'model': MODEL, 'model_revision': REVISION, 'tokenizer_revision': REVISION,
        'source_payload_files_verified': len(freeze), 'baseline_score_sha256': BASELINE_SCORE_SHA,
        'canonical_predictions_match_submission': True,
        'frozen_inputs_unchanged': True, 'no_infra': True, 'baseline_V26': old['all'],
        'PA_delta_vs_V26': round(result['all']['PA'] - old['all']['PA'], 6),
        'changed_scores': [{'id': r['id'], 'old_score': prior[r['id']]['score'], 'score': r['score']}
                           for r in result['details'] if r['score'] != prior[r['id']]['score']]}
    for name, checksum in file_pins.items():
        pinned(run / name, checksum)
    report = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    with out.open('x', encoding='utf-8') as stream:
        stream.write(report)
    print(json.dumps({'all': result['all'], 'verification': result['verification']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
