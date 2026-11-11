#!/usr/bin/env python3
"""Seal terminal pins, then independently score all1000 using the owner reference."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls as c

TERMINAL = {'records.run.json','records.jsonl','attempt-records.jsonl','metrics.json',
            'submission.jsonl','INFERENCE_COMPLETE.json',
            'frozen-artifacts.before.json','frozen-artifacts.after.json'}


def validate_terminal(run):
    """Only inference artifacts are read; no reference path is opened."""
    load = lambda name: json.loads((run / name).read_text())
    stamp, metrics, manifest = (load(n) for n in ('INFERENCE_COMPLETE.json','metrics.json','records.run.json'))
    run_id = manifest['run_id']
    c.require(c.digest({k:v for k,v in manifest.items() if k!='run_id'}) == run_id
              and stamp['run_id'] == metrics['run_id'] == run_id, 'terminal_run_identity')
    c.require(stamp['n'] == metrics['n'] == metrics['expected_questions'] == 1000
              and stamp['all_terminal_noninfra'] is metrics['all_terminal_noninfra'] is True
              and stamp['reference_contents_read'] is metrics['reference_contents_read'] is False
              and metrics['inference_reference_blind'] is metrics['frozen_artifacts_unchanged'] is True,
              'terminal_blinding_and_denominator')
    c.require(set(stamp['files']) == TERMINAL - {'INFERENCE_COMPLETE.json'}, 'complete_terminal_inventory')
    for name, pin in stamp['files'].items():
        c.require(c.sha(run/name) == pin, 'terminal_file_pin:' + name)
    c.require(metrics['manifest_sha256'] == c.sha(run/'records.run.json')
              and metrics['records_sha256'] == c.sha(run/'records.jsonl')
              and metrics['submission_sha256'] == c.sha(run/'submission.jsonl'), 'canonical_file_pins')
    ready = manifest['adapter_public']['controller_preflight']
    c.require(ready['source_freeze_sha256'] == c.FREEZE and ready['config_sha256'] == c.CONFIG
              and ready['retrieval_pool_sha256'] == manifest['examples'] == c.POOL
              and ready['dataset_manifest_sha256'] == c.NATIVE_DATASET
              and ready['native_receipt_sha256'] == c.NATIVE_RECEIPT
              and ready['requested_model'] == manifest['model']['requested'] == c.ADAPTER,
              'terminal_adapter_candidate_pins')
    c.require(manifest['model']['revision'] == manifest['model']['tokenizer_revision'] == c.REVISION
              and metrics['config'] == manifest['config'] == ready['config'], 'terminal_model_config')
    card = manifest['model']['served']
    base = manifest['adapter_public']['base_card']
    c.check_cards(base, card, dict(base_alias=c.BASE, expected_base_root=c.BASE_ROOT,
                                 adapter={'root':manifest['adapter_public']['adapter_card']['root']}), c.ADAPTER)
    c.require(card == manifest['adapter_public']['adapter_card'], 'terminal_adapter_card')
    before, after = load('frozen-artifacts.before.json'), load('frozen-artifacts.after.json')
    c.require(after.pop('unchanged', None) is True and before == after == ready['frozen_artifacts'],
              'terminal_source_inputs_changed')
    records = c.read(run/'records.jsonl')
    questions = c.blind_questions(records)
    predictions = c.terminal_records(questions, records, run_id)
    c.require(manifest['questions'] == [c.question_digest(q) for q in questions], 'terminal_question_hashes')
    # Reconstruct the canonical journal independently of metrics/completion stamps.
    latest = {}
    attempts = {}
    expected = {q['id']: c.question_digest(q) for q in questions}
    for row in c.read(run/'attempt-records.jsonl'):
        qid = row['id']
        c.require(qid in expected and row.get('question_hash') == expected[qid] == c.question_digest(row),
                  'journal_question_identity')
        c.require(qid not in latest or latest[qid].get('retryable')
                  or latest[qid].get('status') in {'prepare_failed','solve_failed','llm_error'}
                  or any(s.get('status') == 'llm_error' for s in latest[qid].get('samples', [])),
                  'terminal_question_retried')
        attempts[qid] = attempts.get(qid, 0) + 1
        c.require(attempts[qid] <= 3 and row.get('run_id') == run_id
                  and row.get('data_version') == '8:36' and not c.FORBIDDEN & row.keys(), 'foreign_journal')
        latest[qid] = row
    c.require(set(latest) == {q['id'] for q in questions}
              and [latest[q['id']] for q in questions] == records, 'canonical_journal_drift')
    c.require(predictions == c.read(run/'submission.jsonl'), 'submission_not_selected_predictions')
    return manifest, questions, records


def pin(run, output):
    manifest, _, _ = validate_terminal(run)
    result = dict(run_id=manifest['run_id'], source_freeze_sha256=c.FREEZE,
                  controller_manifest_sha256=manifest['adapter_public']['controller_manifest_sha256'],
                  files={name:c.sha(run/name) for name in sorted(TERMINAL)})
    with output.open('x') as stream:
        stream.write(json.dumps(result, indent=2)+'\n')
    return result


def score(args):
    pins = c.pinned(args.pins, args.pins_sha256)
    c.check_package(Path(__file__).resolve().parent, pins['controller_manifest_sha256'])
    c.require(set(pins['files']) == TERMINAL and pins['source_freeze_sha256'] == c.FREEZE, 'terminal_pin_inventory')
    for name, checksum in pins['files'].items():
        c.require(c.sha(args.run/name) == checksum, 'reviewed_terminal_pin')
    manifest, derived_questions, records = validate_terminal(args.run)
    c.require(manifest['run_id'] == pins['run_id']
              and manifest['adapter_public']['controller_manifest_sha256'] == pins['controller_manifest_sha256'],
              'reviewed_terminal_identity')
    freeze = c.pinned(args.source_root/'research/v48-goal/source-freeze.json', c.FREEZE)
    for name, expected in freeze.items():
        c.require(c.sha(args.source_root/name) == expected, 'independent_frozen_source_pin')
    sys.path.insert(0, str(args.source_root.resolve()))
    import src
    c.require(Path(src.__file__).resolve().parent == args.source_root.resolve()/'src', 'independent_source_import')
    scorer = c.load_helper(args.source_root/'scripts/score_public.py', c.HELPERS['score_public.py'], 'independent_owner_scorer')
    c.require(c.sha(args.questions) == c.QUESTIONS and c.blind_questions(c.read(args.questions)) == derived_questions,
              'independent_official_questions')
    c.check_public_context(manifest['adapter_public']['controller_preflight']['frozen_artifacts'],
                           c.pinned(args.public_context_receipt, c.PUBLIC_CONTEXT))
    fixed = manifest['adapter_public']['controller_preflight']['frozen_artifacts']['fixed']
    remote_references = {name:pin for name,pin in fixed.items()
                         if name.endswith('/submissions/public_test_answers_double_checked/submission.jsonl')}
    c.require(list(remote_references.values()) == [c.REFERENCE]
              and c.sha(args.reference) == c.REFERENCE, 'independent_owner_reference_pin')
    receipt_path = args.reference.with_name('leaderboard-result.json')
    receipt_pins = [pin for name,pin in fixed.items() if name.endswith('/submissions/public_test_answers_double_checked/leaderboard-result.json')]
    c.require(receipt_pins == [c.sha(receipt_path)], 'independent_owner_receipt_pin')
    # First owner-reference content read, after all canonical terminal gates above.
    result = c.score_after_terminal(derived_questions, records, manifest['run_id'],
                                    lambda:c.read(args.reference), scorer.compare)
    result['verification'] = dict(passed=True, run_id=manifest['run_id'], reviewed_terminal_pins_sha256=args.pins_sha256,
        source_freeze_sha256=c.FREEZE, model_revision=c.REVISION, adapter_alias=c.ADAPTER,
        retrieval_pool_sha256=c.POOL, pipeline_questions=1000, reference_opened_only_after_all_terminal=True,
        canonical_predictions_match_submission=True, original_public_context_receipt_sha256=c.PUBLIC_CONTEXT,
        owner_reference_sha256=c.REFERENCE, owner_receipt_sha256=c.sha(receipt_path),
        metric='Repository Penalized Accuracy against user-authorized maximum-scoring public reference',
        official_alias_sets_available=False, official_submission_attempts=0, model_calls=0,
        comparison_limit='Original V48 uses R0-238 and is not an adapter-only control; public result is an absolute candidate result.')
    # Preserve independently reviewed artifacts and any prior report.
    for name, checksum in pins['files'].items():
        c.require(c.sha(args.run/name) == checksum, 'terminal_changed_during_independent_scoring')
    c.require(c.sha(args.reference) == c.REFERENCE and c.sha(receipt_path) == receipt_pins[0], 'reference_changed_during_scoring')
    with args.output.open('x') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    return result['all']


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    subs = ap.add_subparsers(dest='mode', required=True)
    seal = subs.add_parser('pin')
    seal.add_argument('--run', type=Path, required=True)
    seal.add_argument('--output', type=Path, required=True)
    evaluate = subs.add_parser('score')
    for name in ('run','pins','source-root','questions','reference','public-context-receipt','output'):
        evaluate.add_argument('--'+name, type=Path, required=True)
    evaluate.add_argument('--pins-sha256', required=True)
    args = ap.parse_args()
    print(json.dumps(pin(args.run,args.output) if args.mode == 'pin' else score(args), indent=2))
