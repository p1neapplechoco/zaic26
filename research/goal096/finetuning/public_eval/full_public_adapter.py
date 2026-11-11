#!/usr/bin/env python3
"""Fresh V48 final20 public inference; owner-reference content is never opened here."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import importlib.metadata
import os
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls as c


def prepare(args):
    directory = Path(__file__).resolve().parent
    c.require(Path(c.__file__).resolve() == directory/'controls.py', 'wrong_controller_import')
    package = c.check_package(directory, args.controller_manifest_sha256)
    root, parent, work = args.source_root.resolve(), args.parent.resolve(), args.work.resolve()
    ev = c.load_helper(args.validation_helper, c.HELPERS['evaluate.py'], 'public_validation_helpers')
    config = ev.frozen_config(root)
    ev.import_source(root)
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION
    c.require((CACHE_VERSION, SEM_VERSION) == (8, 36), 'frozen_V48_source_required')
    research = root / 'research/v48-goal'
    c.require(c.sha(research / 'runner_readiness.py') == c.HELPERS['runner_readiness.py'], 'readiness_helper_pin')
    full = c.load_helper(research / 'full_public.py', c.HELPERS['full_public.py'], 'frozen_public_helpers')
    c.require(Path(full.artifact_snapshot.__code__.co_filename).resolve() == research / 'runner_readiness.py',
              'wrong_readiness_import')
    c.require(c.sha(root / 'scripts/score_public.py') == c.HELPERS['score_public.py'], 'scorer_pin')
    split = parent / 'data/public_test'
    c.require(not (split / 'answers.jsonl').exists() and not (split / 'answers.jsonl').is_symlink(),
              'public_runtime_answer_file_forbidden')
    questions = c.blind_questions(c.read(split / 'questions.jsonl'))
    c.require(c.sha(split / 'questions.jsonl') == c.QUESTIONS, 'official_public_question_bytes')
    businesses = sorted({q['business_id'] for q in questions})
    databases = full.validate_prepared(split, work, businesses)
    pool = args.native_dataset.resolve() / 'retrieval.train.jsonl'
    c.check_pool(pool)
    native = c.pinned(args.native_receipt, c.NATIVE_RECEIPT)
    c.check_native(native)
    dataset = c.pinned(args.native_dataset / 'manifest.json', c.NATIVE_DATASET)
    c.require(dataset['retrieval_pool_sha256'] == c.POOL and dataset['train'] == 153
              and dataset['validation'] == 93 and dataset['pipeline_validation_denominator'] == 94,
              'native_dataset_counts_and_pool')
    control = c.pinned(args.serving_controls, args.serving_controls_sha256)
    c.require(control['base_alias'] == c.BASE and control['expected_base_root'] == c.BASE_ROOT
              and control['engine_common']['max_num_seqs'] == 48
              and args.model_alias == c.ADAPTER and 1 <= args.workers <= 48
              and 0 <= args.infra_retries <= 2, 'declared_candidate_or_budget')
    ev.server_process(control)
    ev.check_model_files(args.model_root.resolve())
    adapter_files = ev.check_adapter(control, dict(dataset_manifest_sha256=c.NATIVE_DATASET,
                                                 native_receipt_sha256=c.NATIVE_RECEIPT))
    c.require(control['adapter']['training_complete_sha256'] == c.COMPLETE
              and control['adapter']['files']['adapter_model.safetensors'] == c.ADAPTER_WEIGHTS,
              'exact_completed_final20_adapter')
    pair_files = c.gate_pair(args.paired_report, args.paired_report_sha256, ev,
                             args.serving_controls_sha256)
    reference = parent / 'submissions/public_test_answers_double_checked/submission.jsonl'
    reference_receipt = reference.with_name('leaderboard-result.json')
    # Hash only. Decoding/scoring belongs to the separate post-terminal command.
    c.require(c.sha(reference) == c.REFERENCE, 'authorized_owner_reference_hash')
    fixed_paths = [research / 'source-freeze.json', research / 'candidate-config.json',
                   split / 'questions.jsonl', pool, args.native_dataset / 'manifest.json',
                   args.native_receipt, args.serving_controls, args.validation_helper,
                   args.public_context_receipt,
                   reference, reference_receipt, root / 'scripts/score_public.py',
                   research / 'full_public.py', research / 'runner_readiness.py',
                   directory / 'PACKAGE_MANIFEST.json']
    fixed_paths += [directory / name for name in package['files']]
    fixed_paths += list(map(Path, adapter_files)) + list(map(Path, pair_files))
    fixed_paths += [args.model_root / name for name in ev.MODEL_FILES]
    freeze = c.pinned(research / 'source-freeze.json', c.FREEZE)
    before = full.artifact_snapshot(root, split, work, businesses, freeze, fixed_paths)
    c.check_public_context(before, c.pinned(args.public_context_receipt, c.PUBLIC_CONTEXT))
    ready = dict(checked=True, n=1000, semantic_version=36, workers=args.workers,
                 server_max_num_seqs_declared=48, config=config, config_sha256=c.CONFIG,
                 source_freeze_sha256=c.FREEZE, retrieval_pool_sha256=c.POOL,
                 dataset_manifest_sha256=c.NATIVE_DATASET, native_receipt_sha256=c.NATIVE_RECEIPT,
                 serving_controls_sha256=args.serving_controls_sha256,
                 paired_report_sha256=args.paired_report_sha256,
                 controller_manifest_sha256=args.controller_manifest_sha256,
                 public_context_receipt_sha256=c.PUBLIC_CONTEXT,
                 software={name:importlib.metadata.version(name) for name in
                           ('duckdb','pandas','openai','vllm','torch','transformers')},
                 requested_model=args.model_alias, model_root=str(args.model_root.resolve()),
                 adapter_files=adapter_files, frozen_artifacts=before,
                 owner_reference_contents_read=False, model_or_network_calls=0)
    return dict(ev=ev, full=full, root=root, split=split, work=work, questions=questions,
                businesses=businesses, databases=databases, pool=pool, control=control,
                before=before, freeze=freeze, fixed_paths=fixed_paths, ready=ready)


def run(args):
    state = prepare(args)
    if args.check_inputs:
        return state['ready']
    c.require(args.preflight is not None and args.preflight_sha256 is not None, 'reviewed_preflight_required')
    c.require(c.pinned(args.preflight, args.preflight_sha256) == state['ready'], 'public_preflight_changed')
    full, ev, control = state['full'], state['ev'], state['control']
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanConfig
    from src.plan.submit import make_pipeline, plan
    from src.plan.run_identity import build_run_identity
    base_card = LLMClient(args.base_url, c.BASE).check_model(c.BASE_ROOT)
    llm = LLMClient(args.base_url, args.model_alias)
    adapter_card = llm.check_model(str(Path(control['adapter']['root']).resolve()))
    c.check_cards(base_card, adapter_card, control, args.model_alias)
    ev.server_process(control)
    os.environ['MODEL_REVISION'] = os.environ['TOKENIZER_REVISION'] = c.REVISION
    cfg = PlanConfig(**state['ready']['config'])
    identity = build_run_identity(state['split'], state['questions'], cfg, args.model_alias,
                                  examples=state['pool'], base_url=args.base_url, model_info=adapter_card,
                                  workers=args.workers, business_ids=state['businesses'])
    identity.pop('run_id')
    identity['adapter_public'] = dict(preflight_sha256=args.preflight_sha256,
        source_freeze_sha256=c.FREEZE, controller_manifest_sha256=args.controller_manifest_sha256,
        runner_sha256=c.sha(Path(__file__)), base_card=base_card, adapter_card=adapter_card,
        serving_controls_sha256=args.serving_controls_sha256,
        paired_report_sha256=args.paired_report_sha256, native_dataset_sha256=c.NATIVE_DATASET,
        native_receipt_sha256=c.NATIVE_RECEIPT, retrieval_pool_sha256=c.POOL,
        controller_preflight=state['ready'], reference_contents_read=False,
        infra_retry_passes=args.infra_retries,
        seed_rule="crc32(f'{question_id}|{sample_index}')",
        comparison_scope='Fresh absolute public result. Original V48 R0-238 is not an adapter-only control.')
    identity['run_id'] = c.digest(identity)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    c.require(not (out / 'INFERENCE_COMPLETE.json').exists(), 'preserving_completed_public_run')
    records_path, journal = out / 'records.jsonl', out / 'attempt-records.jsonl'
    if full.pin_manifest(records_path, identity, journal=journal):
        full.write_json(out / 'frozen-artifacts.before.json', state['before'])
    ev.recover_tail(journal)
    pipe = make_pipeline(state['split'], state['databases'], state['work'], llm,
                         examples_path=state['pool'])
    started = time.monotonic()
    try:
        for _ in range(args.infra_retries + 1):
            current = ev.latest(journal, state['questions'], identity['run_id'])
            todo = [q for q in state['questions'] if q['id'] not in current or full.retryable(current[q['id']])]
            if not todo:
                break
            counts = Counter(r['id'] for r in c.read(journal)) if journal.exists() else Counter()
            c.require(all(counts[q['id']] < 3 for q in todo), 'global_infrastructure_retry_budget_exhausted')
            ev.server_process(control)
            plan(pipe, todo, cfg, journal, args.workers, gold=None, run_id=identity['run_id'])
        current = ev.latest(journal, state['questions'], identity['run_id'])
        records = [current[q['id']] for q in state['questions'] if q['id'] in current]
        full.write_rows(records_path, records)
    finally:
        after = full.artifact_snapshot(state['root'], state['split'], state['work'], state['businesses'],
                                      state['freeze'], state['fixed_paths'], validate=False)
        full.write_json(out / 'frozen-artifacts.after.json', {'unchanged': after == state['before'], **after})
        c.require(after == state['before'], 'public_inputs_changed_no_scoring')
        ev.server_process(control)
    submission = c.terminal_records(state['questions'], records, identity['run_id'])
    full.write_rows(out / 'submission.jsonl', submission)
    history = c.read(journal)
    calls = [a for r in history for s in r.get('samples', []) for a in s.get('attempts', [])]
    calls += [r['intent_extraction'] for r in history if isinstance(r.get('intent_extraction'), dict)]
    metrics = dict(n=1000, expected_questions=1000, all_terminal_noninfra=True,
        run_id=identity['run_id'], manifest_sha256=c.sha(out / 'records.run.json'),
        workers=args.workers, config=asdict(cfg), source_freeze_sha256=c.FREEZE,
        retrieval_pool_sha256=c.POOL, serving_controls_sha256=args.serving_controls_sha256,
        reference_contents_read=False, inference_reference_blind=True, frozen_artifacts_unchanged=True,
        statuses=dict(Counter(r['status'] for r in records)), historical_records=len(history),
        historical_infrastructure_records=sum(full.retryable(r) for r in history),
        calls=len(calls), prompt_tokens=sum(a.get('prompt_tokens') or 0 for a in calls),
        completion_tokens=sum(a.get('completion_tokens') or 0 for a in calls),
        reasoning_tokens_included_in_completion=sum(a.get('reasoning_tokens') or 0 for a in calls),
        missing_completion_token_counts=sum(a.get('completion_tokens') is None for a in calls),
        cutoffs=sum(a.get('finish_reason') == 'length' for a in calls),
        wall_s_this_invocation=round(time.monotonic()-started, 3),
        records_sha256=c.sha(records_path), submission_sha256=c.sha(out / 'submission.jsonl'))
    full.write_json(out / 'metrics.json', metrics)
    full.write_json(out / 'INFERENCE_COMPLETE.json', dict(run_id=identity['run_id'], n=1000,
                    all_terminal_noninfra=True, reference_contents_read=False,
                    files={n:c.sha(out/n) for n in ('records.run.json','records.jsonl','attempt-records.jsonl',
                           'frozen-artifacts.before.json','frozen-artifacts.after.json','metrics.json','submission.jsonl')}))
    return metrics


def parser():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ('source-root','parent','work','native-dataset','native-receipt','model-root',
                 'validation-helper','serving-controls','paired-report','public-context-receipt','output'):
        ap.add_argument('--'+name, type=Path, required=True)
    for name in ('controller-manifest-sha256','serving-controls-sha256','paired-report-sha256'):
        ap.add_argument('--'+name, required=True)
    ap.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    ap.add_argument('--model-alias', default=c.ADAPTER)
    ap.add_argument('--workers', type=int, default=32)
    ap.add_argument('--infra-retries', type=int, default=2)
    ap.add_argument('--check-inputs', action='store_true')
    ap.add_argument('--preflight', type=Path)
    ap.add_argument('--preflight-sha256')
    return ap


if __name__ == '__main__':
    print(json.dumps(run(parser().parse_args()), ensure_ascii=False, indent=2, allow_nan=False))
