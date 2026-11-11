"""Fresh V45, resumable public inference; user-reference scoring runs only after completion.

Uses already prepared CACHE8/SEM36 contexts. This runner never prepares or repairs caches.
"""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runner_readiness import artifact_snapshot, pin_manifest, validate_prepared

GUARD_PATH = Path(__file__).with_name('train_guard.py').resolve()
GUARD_SHA256 = '37771a8566bade4910d1964a6aebc624c37521c0bf41bc6e6e255f4525d4fc67'
if hashlib.sha256(GUARD_PATH.read_bytes()).hexdigest() != GUARD_SHA256:
    raise RuntimeError('sealed TRAIN execution ledger guard differs')
from train_guard import check_canonical, infrastructure_failure, is_transient, needs_attempt, strict_records
if Path(sys.modules['train_guard'].__file__).resolve() != GUARD_PATH:
    raise RuntimeError('wrong sealed TRAIN execution ledger guard imported')

REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
REFERENCE_SHA256 = '39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3'


def read(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + '\n')
    temporary.replace(path)


def write_rows(path, rows):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + '\n')
    temporary.replace(path)


retryable = is_transient


def latest_records(path, questions, run_id, infra_retries):
    return strict_records(read(path) if Path(path).exists() else [], questions, run_id, infra_retries)


def recover_tail(path):
    """An interrupted append may leave one partial final record, never skip interior corruption."""
    if not path.exists() or not path.stat().st_size:
        return
    with path.open('rb+') as stream:
        content = stream.read()
        lines = content.splitlines(keepends=True)
        try:
            json.loads(lines[-1])
        except (ValueError, UnicodeDecodeError):
            if lines[-1].endswith(b'\n'):
                raise RuntimeError('invalid complete journal row; refusing to skip it')
            with path.with_name('truncated-tails.log').open('ab') as backup:
                backup.write(lines[-1] + b'\n')
            stream.truncate(len(content) - len(lines[-1]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--parent', type=Path)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--freeze', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--base-url', default='http://localhost:8000/v1')
    parser.add_argument('--workers', type=int, default=48)
    parser.add_argument('--server-max-num-seqs', type=int, default=48)
    parser.add_argument('--infra-retries', type=int, default=2, help='additional whole-question infrastructure retry passes')
    parser.add_argument('--check-inputs', action='store_true', help='hash/validate inputs only; no model or network calls')
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= args.server_max_num_seqs or not 0 <= args.infra_retries <= 2:
        parser.error('workers must be positive and <= declared server capacity; retries must be between 0 and 2')
    root = args.root.resolve()
    parent = (args.parent or root).resolve()
    sys.path.insert(0, str(root))
    import src
    if Path(src.__file__).resolve().parent != root / 'src':
        raise RuntimeError('wrong production source tree imported')
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanConfig
    from src.plan.semantic import SEM_VERSION
    from src.plan.submit import EXAMPLES, DATA_VERSION, make_pipeline, plan
    from src.plan.run_identity import build_run_identity, file_digest, digest

    research = root / 'research/v45-goal'
    split = parent / 'data/public_test'
    public_answers = split / 'answers.jsonl'
    if public_answers.exists() or public_answers.is_symlink():
        raise RuntimeError('public runtime split must not contain answers.jsonl; keep evaluation labels outside runtime inputs')
    work = (args.work or parent / 'local/v45-goal/public').resolve()
    out = (args.out or parent / 'outputs/v45-goal/full-public-v45').resolve()
    freeze_path = (args.freeze or research / 'source-freeze.json').resolve()
    config_path = (args.config or research / 'candidate-config.json').resolve()
    freeze = json.loads(freeze_path.read_text())
    raw_questions = read(split / 'questions.jsonl')
    keys = ('id', 'business_id', 'question', 'as_of_date')
    questions = [{key: row[key] for key in keys} for row in raw_questions]
    ids = [q['id'] for q in questions]
    businesses = sorted({q['business_id'] for q in questions})
    if len(ids) != 1000 or len(set(ids)) != 1000 or len(businesses) != 14:
        raise RuntimeError('expected exactly 1000 unique public questions over all 14 businesses')
    if SEM_VERSION != 36:
        raise RuntimeError(f'expected final SEM36 source, got SEM{SEM_VERSION}')
    cfg = PlanConfig(**json.loads(config_path.read_text()))
    if not (cfg.extended_tools and cfg.intent_checks and cfg.source_fact_checks and cfg.n_samples == 3 and cfg.max_repairs == 2):
        raise RuntimeError('candidate configuration differs from requested full-public configuration')
    databases = validate_prepared(split, work, businesses)
    reference = parent / 'submissions/public_test_answers_double_checked/submission.jsonl'
    reference_receipt = reference.with_name('leaderboard-result.json')
    # Hash only: reference contents are first parsed by score_files after inference.
    if file_digest(reference) != REFERENCE_SHA256:
        raise RuntimeError('user reference does not match the pinned authorized SHA256')
    scorer_path = root / 'scripts/score_public.py'
    fixed_paths = (
        freeze_path, config_path, split / 'questions.jsonl',
        split / 'rulebook.md', split / 'calendar.csv', EXAMPLES, Path(__file__).resolve(), scorer_path,
        Path(__file__).with_name('runner_readiness.py').resolve(), GUARD_PATH, reference, reference_receipt)
    before = artifact_snapshot(root, split, work, businesses, freeze, fixed_paths)
    fixed = before['fixed']
    if args.check_inputs:
        print(json.dumps({'checked': True, 'n': 1000, 'businesses': businesses, 'config': asdict(cfg),
                          'workers': args.workers, 'server_max_num_seqs_declared': args.server_max_num_seqs,
                          'semantic_version': SEM_VERSION, 'frozen_artifacts': before}, indent=2))
        return 0

    os.environ['MODEL_REVISION'] = os.environ['TOKENIZER_REVISION'] = REVISION
    llm = LLMClient(args.base_url, MODEL)
    served = llm.check_model('google/gemma-4-12B-it')
    identity = build_run_identity(split, questions, cfg, MODEL, examples=EXAMPLES,
                                  base_url=args.base_url, model_info=served, workers=args.workers, business_ids=businesses)
    identity.pop('run_id')
    identity['full_public'] = {'runner_sha256': fixed[str(Path(__file__).resolve())],
        'strict_guard_sha256': fixed[str(GUARD_PATH)],
        'frozen_artifacts': before, 'infra_retry_passes': args.infra_retries,
        'server_max_num_seqs_declared': args.server_max_num_seqs,
        'seed_rule': "crc32(f'{question_id}|{sample_index}')", 'reference_used_only_after_all_terminal': True,
        'comparability_limits': f'{args.workers}-worker public serving load differs from current 24-worker DEV/config pilots; older probes used varied worker counts. Timing and batching are not controlled comparisons. Server capacity is a launch declaration, not a scheduler measurement.'}
    identity['run_id'] = digest(identity)
    out.mkdir(parents=True, exist_ok=True)
    records_path = out / 'records.jsonl'
    journal = out / 'attempt-records.jsonl'
    manifest_path = records_path.with_suffix('.run.json')
    if pin_manifest(records_path, identity, journal=journal):
        write_json(out / 'frozen-artifacts.before.json', before)
    recover_tail(journal)

    def log(message):
        line = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' ' + message
        print(line, flush=True)
        with (out / 'progress.log').open('a') as stream:
            stream.write(line + '\n')

    started = time.monotonic()
    records, question_attempts = latest_records(journal, questions, identity['run_id'], args.infra_retries)
    pipe = make_pipeline(split, databases, work, llm)
    try:
        for retry in range(args.infra_retries + 1):
            todo = [q for q in questions if needs_attempt(records.get(q['id']), question_attempts[q['id']], args.infra_retries)]
            if not todo:
                break
            log(f'pass={retry + 1} pending={len(todo)} workers={args.workers} run_id={identity["run_id"]}')
            # Explicitly blind: reference answers never enter solve, retrieval, prompts or repairs.
            plan(pipe, todo, cfg, journal, args.workers, gold=None, log=log, run_id=identity['run_id'])
            records, question_attempts = latest_records(journal, questions, identity['run_id'], args.infra_retries)
            write_rows(records_path, [records[qid] for qid in ids if qid in records])
        write_rows(records_path, [records[qid] for qid in ids if qid in records])
    finally:
        after = artifact_snapshot(root, split, work, businesses, freeze, fixed_paths, validate=False)
        unchanged = before == after
        write_json(out / 'frozen-artifacts.after.json', {'unchanged': unchanged, **after})
        if not unchanged:
            raise RuntimeError('frozen artifacts changed during inference; refusing evaluation')

    history = read(journal) if journal.exists() else []
    records, question_attempts = strict_records(history, questions, identity['run_id'], args.infra_retries)
    attempts = [attempt for record in history for sample in record.get('samples', []) for attempt in sample.get('attempts', [])]
    attempts += [record['intent_extraction'] for record in history if isinstance(record.get('intent_extraction'), dict)]
    infra = [qid for qid, record in records.items() if infrastructure_failure(record)]
    metrics = {'n': len(records), 'expected_questions': 1000, 'run_id': identity['run_id'],
        'config': asdict(cfg), 'workers': args.workers, 'server_max_num_seqs_declared': args.server_max_num_seqs,
        'inference_reference_blind': True, 'all_terminal_noninfra': set(records) == set(ids) and not infra,
        'infrastructure_record_ids': infra, 'historical_infrastructure_records': sum(retryable(r) for r in history),
        'record_attempts': len(history), 'maximum_records_per_question': max(question_attempts.values(), default=0),
        'statuses': dict(Counter(r['status'] for r in records.values())),
        'calls': len(attempts), 'cutoffs': sum(t.get('finish_reason') == 'length' for t in attempts),
        'prompt_tokens': sum(t.get('prompt_tokens') or 0 for t in attempts),
        'completion_tokens': sum(t.get('completion_tokens') or 0 for t in attempts),
        'reasoning_tokens_included_in_completion': sum(t.get('reasoning_tokens') or 0 for t in attempts),
        'missing_completion_token_counts': sum(t.get('completion_tokens') is None for t in attempts),
        'intent_rejections': sum(any(f.get('state') == 'contradiction' and (f.get('origin') != 'model' or f.get('field') == 'entities')
                                     for f in t.get('intent_findings', [])) for t in attempts),
        'scope_rejections': sum(bool(t.get('scope_findings')) for t in attempts),
        'wall_s_this_invocation': round(time.monotonic() - started, 3),
        'frozen_artifacts_unchanged': True, 'manifest_sha256': file_digest(manifest_path),
        'comparability_limits': identity['full_public']['comparability_limits']}
    write_json(out / 'metrics.json', metrics)
    if not metrics['all_terminal_noninfra']:
        raise RuntimeError('inference incomplete or infrastructure failures remain; rerun unchanged command to resume; no scoring performed')
    check_canonical(read(records_path), questions, records)
    metrics['strict_terminal_journal_verified'] = True
    submission = [{"id": qid, **records[qid]['prediction']} if records[qid].get('prediction')
                  else {"id": qid, "type": "abstain"} for qid in ids]
    write_rows(out / 'submission.jsonl', submission)
    # The first reference-content read and scoring call occur only here.
    from scripts.score_public import score_files
    oracle_before = {str(p): file_digest(p) for p in (reference, reference_receipt)}
    evaluation = score_files(out / 'submission.jsonl', reference, split / 'questions.jsonl', scope='all')
    oracle_after = {str(p): file_digest(p) for p in (reference, reference_receipt)}
    if oracle_before != oracle_after or any(checksum != fixed[name] for name, checksum in oracle_after.items()):
        raise RuntimeError('reference or adjacent leaderboard receipt changed during evaluation')
    write_json(out / 'evaluation-oracle-freeze.json', {'unchanged': True, 'before': oracle_before, 'after': oracle_after})
    write_rows(out / 'per-question-evaluation.jsonl', evaluation.pop('details'))
    write_json(out / 'evaluation.json', evaluation)
    metrics['evaluation'] = evaluation
    metrics['submission_sha256'] = file_digest(out / 'submission.jsonl')
    metrics['records_sha256'] = file_digest(records_path)
    write_json(out / 'metrics.json', metrics)
    log('FULL_PUBLIC_COMPLETE ' + json.dumps({'run_id': identity['run_id'], **evaluation['all']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
