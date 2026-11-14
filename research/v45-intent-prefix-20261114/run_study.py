"""Blind, matched native V45 protocol inference. Scoring inputs are never opened."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time

FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
FIELDS = {'id', 'business_id', 'question', 'as_of_date'}
ARMS = ('base', 'declaration')
TERMINAL = {'agree', 'all_failed', 'no_agreement', 'source_verified', 'source_plan'}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write_json(path, value):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + '\n')
    temporary.replace(path)


def tree_hashes(root, *, exclude_locks=False):
    paths = list(Path(root).rglob('*'))
    files = [p for p in paths if p.is_file() and '__pycache__' not in p.parts
             and p.suffix != '.pyc' and not (exclude_locks and p.name.endswith('.lock'))]
    if any(p.is_symlink() for p in paths) or any(p.suffix == '.wal' or '.tmp' in p.suffixes for p in files):
        raise ValueError('symlink or changing input artifact')
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(files)}


def load_questions(split):
    split = Path(split)
    for path in split.rglob('*'):
        relative = path.relative_to(split)
        if path.is_symlink() or re.search(r'answer|gold|label|reference|annotation|expected|solution', relative.as_posix(), re.I):
            raise ValueError('forbidden inference input: ' + str(relative))
        if relative.parts[0] not in {'questions.jsonl', 'rulebook.md', 'calendar.csv', 'data'}:
            raise ValueError('unexpected inference input: ' + str(relative))
    rows = read_rows(split / 'questions.jsonl')
    ids = []
    for q in rows:
        if set(q) != FIELDS or any(not isinstance(q[k], str) or not q[k].strip() for k in FIELDS):
            raise ValueError('question must contain exactly four nonempty string fields')
        if any(not re.fullmatch(r'[A-Za-z0-9_-]+', q[k]) for k in ('id', 'business_id')):
            raise ValueError('unsafe question/business identity')
        date.fromisoformat(q['as_of_date'])
        ids.append(q['id'])
    if not rows or len(set(ids)) != len(ids):
        raise ValueError('cohort must be nonempty with unique IDs')
    businesses = {q['business_id'] for q in rows}
    if {p.name for p in (split / 'data').iterdir()} != businesses:
        raise ValueError('source businesses differ from question cohort')
    return rows


def infrastructure(record):
    return bool(record.get('retryable') or record.get('status') in {'prepare_failed', 'solve_failed', 'llm_error', 'norm_fail'}
                or any(s.get('status') == 'llm_error' for s in record.get('samples', [])))


def protected(source, split, prepared, fixed):
    return {'source': tree_hashes(source / 'src'), 'split': tree_hashes(split),
            'prepared': tree_hashes(prepared, exclude_locks=True), 'fixed': {str(p): sha(p) if p.is_file() else None for p in fixed}}


def check_augmented(original, augmented, businesses):
    from src.plan.intent import walk_plans
    from src.plan.json_schema import validate_surface
    from src.plan.schema import validate
    if len(original) != 238 or len(augmented) != 262 or augmented[:238] != original:
        raise ValueError('R2 must preserve original R0-238 followed by exactly 24 teachers')
    added = augmented[238:]
    excluded = set(businesses) | {r['business_id'] for r in original}
    if len({r.get('question') for r in added}) != 24:
        raise ValueError('new teachers must have 24 unique questions')
    for row in added:
        if set(row) != {'business_id', 'question', 'as_of_date', 'plan'} or any(
                not isinstance(row[k], str) or not row[k].strip() for k in ('business_id', 'question', 'as_of_date')):
            raise ValueError('teacher must contain only the original four example fields')
        if not row['business_id'].startswith('fictional_') or row['business_id'] in excluded:
            raise ValueError('new teachers must be fictional and disjoint from R0/receiving businesses')
        date.fromisoformat(row['as_of_date'])
        if any(leaf.get('type') in {'unsupported', 'unanswerable'} for _, leaf in walk_plans(row['plan'])):
            raise ValueError('new teachers must be supported executable plans')
        validate(row['plan'])
        validate_surface(row['plan'], True)


def run_pair(args, client=None):
    """Inject only a fake chat client for offline tests; preparation/execution stay native."""
    source, split, prepared, out = (Path(getattr(args, k)).resolve() for k in ('source', 'split', 'prepared', 'out'))
    if out.exists() or prepared.exists():
        raise ValueError('output and preparation directories must be fresh')
    if any(out == p or out in p.parents or p in out.parents for p in (source, split, prepared)):
        raise ValueError('output must be separate from protected inputs/preparation')
    if any(p == prepared or p in prepared.parents for p in (source, split)):
        raise ValueError('preparation must be outside protected source/split')
    freeze_path = source / 'research/v45-goal/source-freeze.json'
    config_path = Path(args.config).resolve() if args.config else source / 'research/v45-goal/candidate-config.json'
    if sha(freeze_path) != FREEZE_SHA or sha(config_path) != CONFIG_SHA:
        raise ValueError('frozen V45 manifest/config pin mismatch')
    freeze = json.loads(freeze_path.read_text())
    expected = {p.removeprefix('src/'): h for p, h in freeze.items() if p.startswith('src/')}
    if len(expected) != 58 or tree_hashes(source / 'src') != expected:
        raise ValueError('actual 58-file V45 source differs from freeze')
    questions = load_questions(split)
    businesses = sorted({q['business_id'] for q in questions})
    if args.workers < 1:
        raise ValueError('workers must be positive')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    import src
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    from src.plan.submit import EXAMPLES, append_records, prepare, terminal_failure
    if any(not Path(module.__file__).resolve().is_relative_to(source) for name, module in list(sys.modules.items())
           if (name == 'src' or name.startswith('src.')) and getattr(module, '__file__', None)):
        raise ValueError('fresh process required: src imported outside frozen root')
    from protocol import ProtocolClient
    if Path(sys.modules[ProtocolClient.__module__].__file__).resolve() != Path(__file__).with_name('protocol.py').resolve():
        raise ValueError('wrong research protocol imported')
    kind = getattr(args, 'study_kind', 'declaration')
    if kind not in {'declaration', 'corpus'} or (kind == 'declaration' and getattr(args, 'examples', None)):
        raise ValueError('choose declaration or corpus with a separate augmented examples file')
    arms = ARMS if kind == 'declaration' else ('base', 'augmented')
    cfg = PlanConfig(**json.loads(config_path.read_text()))
    pool = ExamplePool.load(EXAMPLES)
    if len(pool.rows) != 238 or {r['business_id'] for r in pool.rows} & set(businesses):
        raise ValueError('expected disjoint original R0-238 examples')
    fixed = [freeze_path, config_path, Path(__file__).resolve(), Path(__file__).with_name('protocol.py').resolve()]
    pool_paths, pools = {arm: EXAMPLES for arm in arms}, {arm: pool for arm in arms}
    wrapper_modes = {arm: arm if kind == 'declaration' else 'base' for arm in arms}
    if kind == 'corpus':
        if not getattr(args, 'examples', None):
            raise ValueError('corpus study requires --examples R2-262 file')
        augmented_path = Path(args.examples).resolve()
        augmented = ExamplePool.load(augmented_path)
        check_augmented(pool.rows, augmented.rows, businesses)
        if not augmented_path.read_bytes().startswith(EXAMPLES.read_bytes()):
            raise ValueError('R2 must preserve original R0 bytes unchanged')
        pool_paths['augmented'], pools['augmented'] = augmented_path, augmented
        fixed.append(augmented_path)
    out.mkdir(parents=True)
    for arm in arms:
        (out / arm).mkdir()
        for name in ('records.jsonl', 'calls.jsonl', 'submission.jsonl'):
            (out / arm / name).touch()
    before_prep = protected(source, split, prepared, fixed)
    manifest = {'status': 'RUNNING', 'source_root': str(source), 'split_root': str(split), 'prepared_root': str(prepared), 'source_freeze_sha256': sha(freeze_path),
        'config_sha256': sha(config_path), 'config': asdict(cfg), 'model': {'requested': args.model, 'base_url': args.base_url},
        'questions_sha256': sha(split / 'questions.jsonl'), 'question_count': len(questions), 'business_ids': businesses,
        'workers': args.workers, 'study_kind': kind, 'preparation_before': before_prep, 'arms': {}, 'reference_blind': True}
    for arm in arms:
        manifest['arms'][arm] = {'run_id': digest({'inputs': before_prep, 'config': asdict(cfg), 'model': manifest['model'], 'mode': arm}),
            'mode': arm, 'wrapper_mode': wrapper_modes[arm], 'examples_path': str(pool_paths[arm]),
            'pool_sha256': sha(pool_paths[arm]), 'pool_rows': len(pools[arm].rows)}
    write_json(out / 'study.json', manifest)
    records = {arm: {} for arm in arms}
    started = time.monotonic()
    stage, before = 'prepare_failed', None
    try:
        dbs, failed = prepare(split, businesses, prepared, llm=None)
        after_prep = protected(source, split, prepared, fixed)
        manifest['preparation_after'] = after_prep
        if any(before_prep[k] != after_prep[k] for k in ('source', 'split', 'fixed')):
            raise RuntimeError('protected input drift during preparation')
        if failed or set(dbs) != set(businesses):
            raise RuntimeError('not all businesses prepared: ' + str(failed))
        before = after_prep
        manifest['protected_before'] = before
        stage = 'solve_failed'
        native = client if client is not None else LLMClient(args.base_url, args.model)
        manifest['model'].update(native.check_model(args.expected_model_root))
        for arm in arms:
            manifest['arms'][arm]['run_id'] = digest({'inputs': before, 'config': asdict(cfg), 'model': manifest['model'], 'mode': arm})
        wrappers = {arm: ProtocolClient(native, out / arm / 'calls.jsonl', mode=wrapper_modes[arm]) for arm in arms}
        pipes = {arm: PlanPipeline(split, dbs, prepared / 'sem', wrappers[arm], pools[arm]) for arm in arms}
        ordered = sorted(questions, key=digest)
        tasks = [(arm, q) for q in ordered for arm in (arms if int(digest(q), 16) % 2 == 0 else arms[::-1])]
        manifest['task_order'] = [{'mode': arm, 'id': q['id']} for arm, q in tasks]
        write_json(out / 'study.json', manifest)
        def solve(arm, q):
            with wrappers[arm].question(q['id']):
                return pipes[arm].solve(q, cfg, {}, cfg.n_samples, cfg.temperature)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(solve, arm, q): (arm, q) for arm, q in tasks}
            for future in as_completed(futures):
                arm, q = futures[future]
                try:
                    record = {**q, **future.result()}
                except Exception as error:
                    record = terminal_failure(q, 'solve_failed', f'{type(error).__name__}: {error}')
                append_records(out / arm / 'records.jsonl', [record], run_id=manifest['arms'][arm]['run_id'])
                records[arm][q['id']] = record
    except Exception as error:
        manifest['error'] = f'{type(error).__name__}: {error}'
    finally:
        for arm in arms:
            for q in questions:
                if q['id'] not in records[arm]:
                    record = terminal_failure(q, stage, manifest.get('error', 'question did not finish'))
                    append_records(out / arm / 'records.jsonl', [record], run_id=manifest['arms'][arm]['run_id'])
                    records[arm][q['id']] = record
            path = out / arm / 'records.jsonl'
            raw_lines = path.read_bytes().splitlines()
            rows = [json.loads(line) for line in raw_lines]
            submission = [{ 'id': q['id'], **(records[arm][q['id']].get('prediction') or {'type': 'abstain'})} for q in questions]
            with (out / arm / 'submission.jsonl').open('w') as stream:
                for row in submission:
                    stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            manifest['arms'][arm].update({'records_sha256': sha(path), 'submission_sha256': sha(out / arm / 'submission.jsonl'),
                'calls_sha256': sha(out / arm / 'calls.jsonl'), 'raw_record_sha256_by_id': {r['id']: hashlib.sha256(line).hexdigest() for r, line in zip(rows, raw_lines)},
                'infrastructure_ids': [r['id'] for r in rows if infrastructure(r)], 'status_counts': dict(Counter(r['status'] for r in rows))})
        try:
            after = protected(source, split, prepared, fixed)
            manifest['protected_after'] = after
            manifest['inputs_unchanged'] = before is not None and before == after
        except Exception as error:
            manifest['inputs_unchanged'] = False
            manifest['snapshot_error'] = f'{type(error).__name__}: {error}'
        terminal = all(
            len(records[a]) == len(questions) and all(r.get('status') in TERMINAL and not infrastructure(r) for r in records[a].values()) for a in arms)
        complete = manifest['inputs_unchanged'] and not manifest.get('error') and terminal
        manifest['status'] = 'COMPLETE' if complete else 'FAILED'
        manifest['inference_finish'] = {'utc': datetime.now(timezone.utc).isoformat(), 'wall_s': round(time.monotonic() - started, 3),
            'all_terminal_noninfra': terminal}
        write_json(out / 'study.json', manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'split', 'prepared', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--study-kind', choices=('declaration', 'corpus'), default='declaration')
    parser.add_argument('--examples', type=Path, help='R2-262 pool for a corpus study')
    parser.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    parser.add_argument('--model', required=True)
    parser.add_argument('--expected-model-root')
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args(argv)
    return 0 if run_pair(args)['status'] == 'COMPLETE' else 1


if __name__ == '__main__':
    sys.exit(main())
