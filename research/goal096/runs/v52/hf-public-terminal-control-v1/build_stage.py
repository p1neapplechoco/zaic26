"""Seal V52 PUBLIC terminal essentials only after root supplies completed evidence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import shutil
import tarfile

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
GOAL = ROOT / 'research/goal096'
LIVE = GOAL / 'staging/hf-v52-public-live-v1'
STAGE = GOAL / 'staging/hf-v52-public-terminal-v1'
RUN_ID = '76df6424fa8a845d669a971abf727507de324e1b80527cca82a664b2345b9535'
FREEZE = '190732797ed6a6a6861dde4c443c23b11f61ad4e1e884f3ebbb4996795243df2'
CONFIG = '2878fa5953c482ba17ceb5abd0822c6db037b4a78a5eaf7739a65dfd39544290'
CHECKER = '54c94294463df4c220b9510c8e4927f6832679828f651382151490f4784141e2'
SCORER = 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR = '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
QUESTIONS = 'b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832'
REFERENCE = '39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'
REFERENCE_RECEIPT = 'a1da4ba3a83aa474da5cff7dbb6da819761f426743e31e22d82da24af6535c45'
TERMINAL_MEMBERS = {'launch.json', 'preflight.json', 'source-freeze.json', 'candidate-config.json',
    'questions.jsonl', 'records.run.json', 'attempt-records.jsonl', 'records.jsonl',
    'frozen-artifacts.before.json', 'frozen-artifacts.after.json', 'metrics.json', 'evaluation.json',
    'per-question-evaluation.jsonl', 'submission.jsonl', 'evaluation-oracle-freeze.json', 'manifest.json'}
SCORE_FIELDS = ('scope', 'reference_n', 'evaluated_n', 'missing_outside_scope_ignored',
                'missing_predictions_scored_as_abstain', 'all', 'by_business', 'by_type')


def need(value, reason):
    if not value:
        raise ValueError(reason)


def pin(path):
    path = Path(path)
    need(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)), 'regular_file_required')
    with path.open('rb') as stream:
        return dict(bytes=path.stat().st_size, sha256=hashlib.file_digest(stream, 'sha256').hexdigest())


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def copy_pinned(source, destination, expected):
    need(pin(source) == expected, 'validated_source_bytes_changed')
    shutil.copyfile(source, destination)
    need(pin(destination) == expected, 'copied_bytes_differ_from_validated_pin')


def metadata(path):
    # Actual journal, question, per-question result and full-score bodies stay opaque.
    need(Path(path).name not in {'records.jsonl', 'attempt-records.jsonl', 'questions.jsonl',
        'records.run.json', 'per-question-evaluation.jsonl', 'submission.jsonl'}, 'opaque_body_decode_forbidden')
    data = Path(path).read_bytes()
    need(len(data) <= 128 * 1024 and b'"details"' not in data, 'aggregate_metadata_only_no_details')
    result = json.loads(data)
    need(isinstance(result, dict) and 'details' not in result, 'metadata_object_without_details')
    return result


def terminal_gate(receipt, provenance):
    for document in (receipt, provenance):
        need(document.get('study_id') == RUN_ID and document.get('terminal_complete') is True
            and document.get('process_exited') is True
            and all(type(document.get(key)) is int and document[key] == 1000
                    for key in ('completed_cases', 'total_cases')), 'terminal_complete_1000_required')
    need(provenance.get('status') == 'PASS_terminal_provenance'
        and provenance.get('independent_generic_scoring_permitted') is True
        and provenance.get('checker_sha256') == CHECKER, 'exact_terminal_provenance_PASS_required')
    for key, expected in [('source_freeze_sha256', FREEZE), ('config_sha256', CONFIG),
                          ('scorer_sha256', SCORER), ('evaluator_sha256', EVALUATOR)]:
        need(provenance.get(key) == expected, 'provenance_identity:' + key)
    need(provenance.get('snapshot_id') == receipt.get('snapshot_id')
        and provenance.get('archive_sha256') == receipt.get('sha256')
        and provenance.get('archive_bytes') == receipt.get('bytes'), 'provenance_checkpoint_binding')
    need(type(provenance.get('journal_records')) is int and 1000 <= provenance['journal_records'] <= 3000
        and type(provenance.get('maximum_records_per_question')) is int
        and 1 <= provenance['maximum_records_per_question'] <= 3, 'strict_history_bounds')
    need(provenance.get('expected_questions') == 1000 and provenance.get('metric_scope') == 'all'
        and provenance.get('frozen_payload_files') == 223
        and provenance.get('native_raw_inventory_hash_set_agreement') is True
        and provenance.get('score_computed') is False, 'completed_checker_contract')
    need(provenance['terminal_file_pins'].get('source-freeze.json') == FREEZE
        and provenance['terminal_file_pins'].get('candidate-config.json') == CONFIG
        and provenance['terminal_file_pins'].get('questions.jsonl') == QUESTIONS, 'terminal_source_config_question_pins')


def count_gate(values, total=1000):
    need(type(values.get('n')) is int and values['n'] == total, 'score_denominator')
    need(all(type(values.get(key)) is int and values[key] >= 0 for key in ('correct', 'wrong', 'abstain'))
        and sum(values[key] for key in ('correct', 'wrong', 'abstain')) == total, 'score_counts')
    pa = values.get('PA')
    need(type(pa) in (int, float) and math.isfinite(pa)
        and abs(pa - round((values['correct'] - values['wrong']) / total, 6)) < 1e-12, 'PA_must_equal_C_minus_W_over_n')


def score_gate(score, file_pins):
    need('details' not in score and score.get('scope') == 'all'
        and all(type(score.get(key)) is int and score[key] == 1000 for key in ('reference_n', 'evaluated_n'))
        and all(type(score.get(key)) is int and score[key] == 0 for key in
                ('missing_outside_scope_ignored', 'missing_predictions_scored_as_abstain')), 'official_all1000_scope')
    count_gate(score['all'])
    for group in ('by_business', 'by_type'):
        buckets = score[group]
        need(isinstance(buckets, dict) and bool(buckets), 'score_partition')
        for values in buckets.values():
            need(type(values.get('n')) is int and values['n'] > 0, 'partition_nonempty')
            count_gate(values, values['n'])
        need(all(sum(values[key] for values in buckets.values()) == score['all'][key]
                 for key in ('n', 'correct', 'wrong', 'abstain')), 'partition_totals')
    need(len(score['by_business']) == 14, 'all14_businesses_required')
    info = score['metadata']
    for key, expected in [('prediction', file_pins['submission.jsonl']), ('questions', QUESTIONS), ('reference', REFERENCE)]:
        need(info.get(key, {}).get('sha256') == expected, 'scoring_input_hash:' + key)
    need(info.get('leaderboard_receipt', {}).get('sha256') == REFERENCE_RECEIPT
        and all(info.get(key) is True for key in ('reference_ids_exactly_match_all_1000_questions',
            'reference_answer_formats_valid', 'leaderboard_receipt_sha256_matches_reference')),
        'authorized_reference_receipt_binding')
    need(all(type(info.get(key)) is int and info[key] == 0 for key in
             ('llm_calls', 'network_calls', 'submission_attempts')), 'offline_scoring_only')


def validate_metadata(receipt, provenance, automatic, independent, metrics, root, observed):
    terminal_gate(receipt, provenance)
    need(root.get('schema') == 'v52-public-terminal-stage-v1'
        and root.get('status') == 'PASS_root_terminal_and_independent_official_score'
        and root.get('actual_terminal_audit_executed') is True
        and root.get('automatic_independent_aggregates_match') is True, 'root_completed_verification_required')
    need(root.get('run_id') == RUN_ID and root.get('snapshot_id') == receipt['snapshot_id']
        and root.get('source_freeze_sha256') == FREEZE and root.get('config_sha256') == CONFIG
        and root.get('checker_sha256') == CHECKER and root.get('scorer_sha256') == SCORER
        and root.get('evaluator_sha256') == EVALUATOR, 'root_identity_pins')
    need(root.get('inputs') == observed, 'root_input_bytes_and_hashes')
    need(provenance.get('receipt_sha256') == observed['checkpoint_receipt']['sha256'], 'receipt_hash_binding')
    need(provenance['archive_sha256'] == observed['checkpoint_archive']['sha256']
        and provenance['archive_bytes'] == observed['checkpoint_archive']['bytes'], 'archive_hash_binding')
    files = provenance['terminal_file_pins']
    score_gate(automatic, files)
    score_gate(independent, files)
    need(all(automatic[key] == independent[key] for key in SCORE_FIELDS), 'automatic_independent_score_disagreement')
    need(root.get('aggregate') == independent['all'], 'root_aggregate_disagreement')
    need(root.get('prior_best_public_PA') == .931 and root.get('candidate_promoted') is False,
         'root_prior_best_and_unpromoted_result_required')
    need(metrics.get('run_id') == RUN_ID and metrics.get('n') == metrics.get('expected_questions') == 1000
        and metrics.get('all_terminal_noninfra') is True and metrics.get('infrastructure_record_ids') == []
        and metrics.get('strict_terminal_journal_verified') is True
        and metrics.get('frozen_artifacts_unchanged') is True, 'automatic_terminal_metrics')
    need(metrics.get('manifest_sha256') == files['records.run.json']
        and metrics.get('records_sha256') == files['records.jsonl']
        and metrics.get('submission_sha256') == files['submission.jsonl']
        and metrics.get('record_attempts') == provenance['journal_records']
        and metrics.get('maximum_records_per_question') == provenance['maximum_records_per_question'], 'metrics_file_and_history_binding')
    need(all(metrics.get('evaluation', {}).get(key) == automatic[key] for key in SCORE_FIELDS), 'metrics_evaluation_binding')
    return independent['all']


def archive_metadata(path):
    files, manifest = {}, None
    with tarfile.open(path, 'r:*') as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            need(member.isfile() and not name.is_absolute() and '..' not in name.parts
                and str(name) == member.name and member.name not in files, 'safe_regular_unique_tar_member')
            need(not any(part in {'.git', '.env', 'credentials'} for part in name.parts), 'forbidden_tar_path')
            with archive.extractfile(member) as stream:
                files[member.name] = dict(bytes=member.size, sha256=hashlib.file_digest(stream, 'sha256').hexdigest())
            if member.name == 'manifest.json':
                need(member.size < 128 * 1024, 'bounded_snapshot_metadata')
                manifest = json.loads(archive.extractfile(member).read())
    return files, manifest


def main(args):
    need(not STAGE.exists(), 'fresh_immutable_terminal_stage_required')
    receipt_path = args.checkpoint / 'receipt.json'
    initial = {name: pin(path) for name, path in [('receipt', receipt_path), ('provenance', args.provenance),
        ('root_verification', args.root_verification), ('builder', Path(__file__).resolve())]}
    receipt, provenance, root = map(metadata, (receipt_path, args.provenance, args.root_verification))
    terminal_gate(receipt, provenance)  # Reject partial checkpoints before any archive-member read.
    need(root.get('status') == 'PASS_root_terminal_and_independent_official_score', 'root_actual_results_required')
    extracted = Path(provenance['verified_files'])
    automatic_path, metrics_path = extracted / 'evaluation.json', extracted / 'metrics.json'
    paths = dict(checkpoint_archive=args.checkpoint / 'checkpoint.tar.xz', checkpoint_receipt=receipt_path,
        terminal_provenance=args.provenance, automatic_evaluation=automatic_path, automatic_metrics=metrics_path,
        independent_summary=args.independent_summary, independent_full_score=args.independent_full_score)
    observed = {name: pin(path) for name, path in paths.items()}
    need(observed['checkpoint_receipt'] == initial['receipt']
        and observed['terminal_provenance'] == initial['provenance'], 'metadata_changed_during_validation')
    automatic, independent, metrics = map(metadata, (automatic_path, args.independent_summary, metrics_path))
    score = validate_metadata(receipt, provenance, automatic, independent, metrics, root, observed)
    archive_files, snapshot = archive_metadata(paths['checkpoint_archive'])
    need(set(archive_files) == TERMINAL_MEMBERS and len(archive_files) == 16, 'exact_terminal_archive16_required')
    need(snapshot.get('study_id') == RUN_ID and snapshot.get('terminal_complete') is True
        and snapshot.get('process_exited') is True
        and all(type(snapshot.get(key)) is int and snapshot[key] == 1000 for key in ('completed_cases', 'total_cases')),
        'terminal_snapshot_1000_required')
    need(snapshot['snapshot_id'] == receipt['snapshot_id'] and snapshot.get('trimmed_tail_bytes') == 0
        and snapshot.get('pins_sha256') == receipt.get('pins_sha256')
        and all(snapshot.get('process', {}).get(key) == expected for key, expected in
                [('pid', 46925), ('pgid', 46925), ('start_ticks', 3745098), ('exited', True)])
        and snapshot['process'].get('state') in {'absent', 'Z', 'X'},
         'snapshot_receipt_identity')
    need(set(snapshot['files']) == TERMINAL_MEMBERS - {'manifest.json'}
        and {name: value['sha256'] for name, value in snapshot['files'].items()} == provenance['terminal_file_pins']
        and all(archive_files[name] == value for name, value in snapshot['files'].items()), 'terminal_member_pin_binding')
    need(observed['automatic_evaluation'] == archive_files['evaluation.json']
        and observed['automatic_metrics'] == archive_files['metrics.json'], 'extracted_automatic_metadata_pins')
    with tarfile.open(paths['checkpoint_archive'], 'r:*') as archive:
        snapshot_bytes = archive.extractfile('manifest.json').read()
    live_receipt_path = GOAL / 'HF_V52_PUBLIC_LIVE_UPLOAD_RECEIPT.json'
    live_receipt_pin = pin(live_receipt_path)
    live_receipt = json.loads(live_receipt_path.read_bytes())
    need(live_receipt['status'] == 'uploaded_and_download_verified'
        and live_receipt['repo_id'] == 'pineapplechoco/zaic26-molab-outputs'
        and live_receipt['private'] is True and live_receipt['all_files_redownloaded_and_sha256_verified'] is True
        and live_receipt['revision'] == '0fc131c598685f4979833a4c02cd5c533f9b921b'
        and live_receipt['prefix'] == 'experiments/goal096/2026-11-11/v52-public-live-b969d77468c8', 'verified_private_live_lineage')
    static = ['native/PUBLIC_PREPARATION_REUSE_VERIFICATION.json', 'native/preflight.json', 'native/launch.json',
        'source/source-freeze.json', 'source/candidate-config.json', 'source/capsule-BUILD.json',
        'lineage/HF_V52_DEV88_UPLOAD_RECEIPT.json', 'lineage/SOURCE_CAPSULE_REFERENCE.json',
        'validation/V52_FULL_SUITE_VERIFICATION.json', 'validation/FINAL_CAPSULE_CODE_PARITY.json',
        'tools/public-tools-v1.tar.gz', 'tools/public-VERIFICATION.json', 'tools/public-REPORT.json',
        'validation/PUBLIC_TOOLS_REVIEW.json', 'validation/PUBLIC_FICTIONAL_ORCHESTRATION.json',
        'tools/public-backup-tools-v2.tar.gz', 'tools/backup-VERIFICATION.json',
        'validation/LIVE_TRANSPORT_VERIFICATION.json']
    static += ['tools/terminal-verifier-v2/' + name for name in
               ['verify_terminal.py', 'test_verify_terminal.py', 'HANDOFF.json', 'VERIFICATION.json', 'PINS.json', 'tests.xml']]
    selected = {name: LIVE / name for name in static}
    expected_sources = {name: live_receipt['files'][name] for name in static}
    need(all(pin(path) == live_receipt['files'][name] for name, path in selected.items()), 'static_private_lineage_bytes')
    need(metrics.get('config') == metadata(LIVE / 'source/candidate-config.json')
        and metrics.get('workers') == 32 and metrics.get('server_max_num_seqs_declared') == 48,
        'exact_automatic_source_config_and_serving_capacity')
    selected.update({'terminal/checkpoint.tar.xz': paths['checkpoint_archive'], 'terminal/receipt.json': receipt_path,
        'terminal/provenance.json': args.provenance, 'results/automatic-evaluation.json': automatic_path,
        'results/automatic-metrics.json': metrics_path, 'results/independent-official-summary.json': args.independent_summary,
        'results/ROOT_VERIFICATION.json': args.root_verification, 'lineage/HF_V52_PUBLIC_LIVE_UPLOAD_RECEIPT.json': live_receipt_path,
        'ops/build_stage.py': Path(__file__).resolve(), 'ops/self_check.py': HERE / 'self_check.py',
        'ops/hf_upload_essentials.py': GOAL / 'hf_upload_essentials.py'})
    expected_sources.update({'terminal/checkpoint.tar.xz': observed['checkpoint_archive'],
        'terminal/receipt.json': initial['receipt'], 'terminal/provenance.json': initial['provenance'],
        'results/automatic-evaluation.json': observed['automatic_evaluation'],
        'results/automatic-metrics.json': observed['automatic_metrics'],
        'results/independent-official-summary.json': observed['independent_summary'],
        'results/ROOT_VERIFICATION.json': initial['root_verification'],
        'lineage/HF_V52_PUBLIC_LIVE_UPLOAD_RECEIPT.json': live_receipt_pin,
        'ops/build_stage.py': initial['builder'], 'ops/self_check.py': pin(HERE / 'self_check.py'),
        'ops/hf_upload_essentials.py': live_receipt['files']['ops/hf_upload_essentials.py']})
    need(set(selected) == set(expected_sources), 'every_selected_source_requires_validated_pin')
    results = dict(public=score, prior_best_public_PA=.931, signed_PA_delta_vs_prior_best=round(score['PA'] - .931, 6),
        public_goal_PA=.96, measured_public_PA_at_least_goal=score['PA'] >= .96,
        measured_public_PA_exceeds_prior_best=score['PA'] > .931, V52_promoted=False,
        full_public_cases=1000, terminal_complete=True, automatic_independent_aggregates_match=True,
        R0_rows=238, new_QA_rows=0, optimizer_updates=0)
    report = f'''# V52 PUBLIC terminal result, unpromoted

Run `{RUN_ID}` completed all 1,000 cases. The independent unchanged official scorer and the automatic score agree: {score['correct']} correct, {score['wrong']} wrong, {score['abstain']} abstentions, PA **{score['PA']:.6f}** = (correct - wrong) / 1,000. The prior selected public result is 0.931; the measured delta is {results['signed_PA_delta_vs_prior_best']:+.6f}. Whether this evaluation reaches 0.96 is recorded from these actual counts. V52 remains unpromoted in this packet; selection is a separate root-owned decision. This local authorized-reference result is not a new leaderboard submission.

The exact checker `{CHECKER}` returned terminal-provenance PASS before independent scoring. Root supplied a separate combined verification binding all archive/receipt/provenance/score hashes. The immutable compressed terminal archive preserves the private 1,000-case details. All its 16 regular safe relative members are hash-verified; journal/question/reference-bearing detail bodies remain opaque to this builder. Aggregate automatic and independent reports are included. The expanded independent fullscore is hash-bound by the root receipt and deliberately omitted as a duplicate reference-bearing output; original reference/gold files, raw databases, weights and expanded journals are excluded.

Source freeze `{FREEZE}` and config `{CONFIG}` remain exact. The original 238-row R0 corpus, zero new QA rows and zero optimizer updates are unchanged. Source, native preparation, full-suite, strict-runner, backup and terminal-checker proofs are carried forward from the verified private live checkpoint. Exact source-capsule bytes remain referenced at private revision 20107d7c5f37d4b8fd5dbad6b0f1887573aff4de. Historical partial progress and preparation-only proofs retain their original scope.

This builder performs no inference, scoring, authentication, upload or production changes. The parent owns credential scanning, private upload and forced-download verification.
'''
    need(not any(key in selected for key in ['independent-full-score.json', 'reference.jsonl']), 'no_reference_duplicates')
    temp = STAGE.with_name('.' + STAGE.name + '.building')
    need(not temp.exists(), 'fresh_temporary_stage_required')
    temp.mkdir(parents=True)
    for name, path in selected.items():
        dest = temp / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        copy_pinned(path, dest, expected_sources[name])
    (temp / 'README.md').write_text(report)
    (temp / 'terminal/manifest.json').write_bytes(snapshot_bytes)
    need(pin(temp / 'terminal/manifest.json') == archive_files['manifest.json'], 'exact_snapshot_metadata_bytes')
    files = {path.relative_to(temp).as_posix(): pin(path) for path in sorted(temp.rglob('*')) if path.is_file()}
    manifest = dict(kind='V52_PUBLIC_terminal_independent_official_score_essentials', created_utc=datetime.now(timezone.utc).isoformat(),
        run_id=RUN_ID, source_freeze_sha256=FREEZE, config_sha256=CONFIG, candidate_fresh_accuracy_measured=True,
        verified_results=results, files=files)
    (temp / 'ARTIFACT_MANIFEST.json').write_bytes(encoded(manifest))
    manifest_pin = pin(temp / 'ARTIFACT_MANIFEST.json')['sha256']
    need(all(pin(temp / name) == value for name, value in files.items()), 'sealed_file_pin_mismatch')
    for name in files:
        if name.endswith(('.tar.gz', '.tar.xz')):
            archive_metadata(temp / name)
    need(all(pin(path) == observed[name] for name, path in paths.items()), 'input_changed_during_seal')
    need(all(pin(path) == expected_sources[name] for name, path in selected.items()), 'selected_evidence_changed_during_seal')
    total_bytes = sum(path.stat().st_size for path in temp.rglob('*') if path.is_file())
    temp.rename(STAGE)
    prefix = f'experiments/goal096/{datetime.now(timezone.utc).date()}/v52-public-terminal-' + manifest_pin[:12]
    uploader = dict(stage=str(STAGE), repo_id='pineapplechoco/zaic26-molab-outputs', prefix=prefix,
        manifest_sha256=manifest_pin, commit_message='Preserve V52 full PUBLIC terminal result and independent unchanged official score',
        candidate_fresh_accuracy_measured=True, evaluation_checkpoint_status='PUBLIC1000_terminal_independent_score_agrees_unpromoted',
        verified_results=results)
    (HERE / 'hf-upload-config.json').write_bytes(encoded(uploader))
    handoff = dict(status='sealed_terminal_stage_ready_for_root_scan_and_upload', stage=str(STAGE),
        manifest_sha256=manifest_pin, prefix=prefix, file_count=len(files) + 1, bytes=total_bytes,
        verified_results=results, input_pins=observed, auth_network_model_or_score_calls_by_builder=0)
    (HERE / 'HANDOFF.json').write_bytes(encoded(handoff))
    for path in sorted(STAGE.rglob('*'), reverse=True):
        path.chmod(0o444 if path.is_file() else 0o555)
    STAGE.chmod(0o555)
    print(json.dumps(handoff, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['checkpoint', 'provenance', 'independent-summary', 'independent-full-score', 'root-verification']:
        parser.add_argument('--' + name, type=Path, required=True)
    main(parser.parse_args())
