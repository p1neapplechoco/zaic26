"""Fictional metadata checks only: never invoke the builder, verifier, scorer or live run."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('terminal_stage_contract', HERE / 'build_stage.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fixture():
    totals = dict(n=1000, correct=900, wrong=50, abstain=50, PA=.85)
    score = dict(scope='all', reference_n=1000, evaluated_n=1000, missing_outside_scope_ignored=0,
        missing_predictions_scored_as_abstain=0, all=totals,
        by_business={str(i): dict(n=50, correct=45, wrong=5, abstain=0, PA=.8) for i in range(13)},
        by_type={'fictional': totals}, metadata=dict(prediction={'sha256': 'a' * 64}, questions={'sha256': m.QUESTIONS},
            reference={'sha256': m.REFERENCE}, leaderboard_receipt={'sha256': m.REFERENCE_RECEIPT},
            reference_ids_exactly_match_all_1000_questions=True, reference_answer_formats_valid=True,
            leaderboard_receipt_sha256_matches_reference=True, llm_calls=0, network_calls=0, submission_attempts=0))
    # Thirteen fictional buckets plus the remainder cover every count without real question rows.
    score['by_business']['13'] = dict(n=350, correct=315, wrong=0, abstain=35, PA=.9)
    score['by_business']['0'] = dict(n=50, correct=45, wrong=0, abstain=5, PA=.9)
    score['by_business']['1'] = dict(n=50, correct=45, wrong=0, abstain=5, PA=.9)
    score['by_business']['2'] = dict(n=50, correct=45, wrong=0, abstain=5, PA=.9)
    files = dict.fromkeys(m.TERMINAL_MEMBERS - {'manifest.json'}, 'a' * 64)
    files.update({'source-freeze.json': m.FREEZE, 'candidate-config.json': m.CONFIG, 'questions.jsonl': m.QUESTIONS})
    receipt = dict(study_id=m.RUN_ID, snapshot_id='b' * 32, terminal_complete=True, process_exited=True,
                   completed_cases=1000, total_cases=1000, sha256='c' * 64, bytes=1234)
    provenance = dict(receipt, status='PASS_terminal_provenance', independent_generic_scoring_permitted=True,
        checker_sha256=m.CHECKER, source_freeze_sha256=m.FREEZE, config_sha256=m.CONFIG,
        scorer_sha256=m.SCORER, evaluator_sha256=m.EVALUATOR, archive_sha256='c' * 64, archive_bytes=1234,
        receipt_sha256='d' * 64, journal_records=1000, maximum_records_per_question=1,
        terminal_file_pins=files, expected_questions=1000, metric_scope='all', frozen_payload_files=223,
        native_raw_inventory_hash_set_agreement=True, score_computed=False)
    observed = {name: dict(bytes=1, sha256='e' * 64) for name in ['checkpoint_archive', 'checkpoint_receipt',
        'terminal_provenance', 'automatic_evaluation', 'automatic_metrics', 'independent_summary', 'independent_full_score']}
    observed['checkpoint_archive'] = dict(bytes=1234, sha256='c' * 64)
    observed['checkpoint_receipt']['sha256'] = 'd' * 64
    root = dict(schema='v52-public-terminal-stage-v1', status='PASS_root_terminal_and_independent_official_score',
        actual_terminal_audit_executed=True, automatic_independent_aggregates_match=True,
        run_id=m.RUN_ID, snapshot_id=receipt['snapshot_id'], source_freeze_sha256=m.FREEZE,
        config_sha256=m.CONFIG, checker_sha256=m.CHECKER, scorer_sha256=m.SCORER, evaluator_sha256=m.EVALUATOR,
        inputs=observed, aggregate=totals, prior_best_public_PA=.931, candidate_promoted=False)
    metrics = dict(run_id=m.RUN_ID, n=1000, expected_questions=1000, all_terminal_noninfra=True,
        infrastructure_record_ids=[], strict_terminal_journal_verified=True, frozen_artifacts_unchanged=True,
        manifest_sha256=files['records.run.json'], records_sha256=files['records.jsonl'],
        submission_sha256=files['submission.jsonl'], record_attempts=1000, maximum_records_per_question=1,
        evaluation=score)
    return [receipt, provenance, score, deepcopy(score), metrics, root, observed]


valid = fixture()
assert m.validate_metadata(*valid)['n'] == 1000
mutations = [
    (0, 'terminal_complete', False), (0, 'process_exited', False), (0, 'completed_cases', 999),
    (0, 'total_cases', True), (0, 'study_id', 'foreign'), (1, 'checker_sha256', 'foreign'),
    (1, 'source_freeze_sha256', 'foreign'), (1, 'config_sha256', 'foreign'),
    (1, 'journal_records', 999), (1, 'maximum_records_per_question', 4),
    (1, 'archive_sha256', 'foreign'), (1, 'score_computed', True),
    (3, 'scope', 'recorded'), (3, 'evaluated_n', 999), (3, 'missing_predictions_scored_as_abstain', 1),
    (5, 'status', 'pending'), (5, 'candidate_promoted', True), (5, 'prior_best_public_PA', .5),
]
checks = 1
for index, key, value in mutations:
    values = fixture(); values[index][key] = value
    try:
        m.validate_metadata(*values)
    except ValueError:
        checks += 1
    else:
        raise AssertionError(f'accepted corruption {index}:{key}')
for corrupt in ['wrong_PA', 'wrong_counts', 'score_disagreement', 'prediction_hash', 'reference_hash', 'root_input_hash']:
    values = fixture()
    if corrupt == 'wrong_PA': values[3]['all']['PA'] = .9
    if corrupt == 'wrong_counts': values[3]['all']['correct'] = 901
    if corrupt == 'score_disagreement': values[3]['by_type'] = {'different': values[3]['all']}
    if corrupt == 'prediction_hash': values[3]['metadata']['prediction']['sha256'] = 'foreign'
    if corrupt == 'reference_hash': values[3]['metadata']['reference']['sha256'] = 'foreign'
    if corrupt == 'root_input_hash': values[5]['inputs'] = {}
    try:
        m.validate_metadata(*values)
    except ValueError:
        checks += 1
    else:
        raise AssertionError('accepted ' + corrupt)
with tempfile.TemporaryDirectory() as temporary:
    path = Path(temporary) / 'aggregate.json'
    path.write_text('{"details":[{"reference":"fictional"}]}')
    try:
        m.metadata(path)
    except ValueError:
        checks += 1
    else:
        raise AssertionError('decoded details-bearing fullscore')
    source, destination = Path(temporary) / 'source.json', Path(temporary) / 'copied.json'
    source.write_text('{"fictional":1}')
    expected = m.pin(source)
    m.copy_pinned(source, destination, expected)
    assert m.pin(destination) == expected
    checks += 1
    source.write_text('{"fictional":2}')
    try:
        m.copy_pinned(source, destination, expected)
    except ValueError:
        checks += 1
    else:
        raise AssertionError('copied replaced evidence against a moving source pin')
print(f'PASS: {checks} fictional metadata controls; no stage/verifier/scorer/live data invoked')
