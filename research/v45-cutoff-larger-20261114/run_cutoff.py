"""Matched, reference-blind V45 legacy/larger pilot using existing prepared inputs."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

SUPPORT = Path(__file__).with_name('support')
if not SUPPORT.is_dir():
    SUPPORT = Path(__file__).parents[1] / 'v45-intent-prefix-20261114'
sys.path.insert(0, str(SUPPORT))
import run_study as shared
from protocol import ProtocolClient

ARMS = ('legacy', 'larger')
SALT = 'cutoff-larger-pilot20-v1'


def select_pilot(questions, legacy_records, per_business=2):
    index = {q['id']: q for q in questions}
    if len(index) != len(questions) or any(set(q) != shared.FIELDS for q in questions):
        raise ValueError('original four-field question identities must be unique')
    events, seen = set(), set()
    for record in legacy_records:
        qid = record.get('id')
        if qid not in index or qid in seen:
            raise ValueError('unknown or duplicate prior question identity')
        seen.add(qid)
        if any(a.get('finish_reason') == 'length' for s in record.get('samples', []) for a in s.get('attempts', [])):
            events.add(qid)
    businesses = sorted({q['business_id'] for q in questions})
    selected = []
    for business in businesses:
        candidates = [q for q in questions if q['business_id'] == business]
        forced = [q for q in candidates if q['id'] in events]
        if len(forced) > per_business or len(candidates) < per_business:
            raise ValueError('cutoff events exceed per-business slots or source cohort is too small')
        ranked = sorted((q for q in candidates if q['id'] not in events),
                        key=lambda q: hashlib.sha256(f"{SALT}|{q['id']}".encode()).hexdigest())
        selected.extend(sorted(forced + ranked[:per_business-len(forced)], key=lambda q: q['id']))
    return selected


def paired_configs(original):
    expected = {'cutoff_recovery': 'legacy', 'n_examples': 2, 'n_samples': 3,
                'max_tokens': 4096, 'thinking': True, 'max_repairs': 2}
    if any(original.get(k) != v for k, v in expected.items()):
        raise ValueError('expected original V45 two-example legacy configuration')
    return {'legacy': deepcopy(original), 'larger': {**deepcopy(original), 'cutoff_recovery': 'larger'}}


def task_order(questions):
    ordered = sorted(questions, key=lambda q: shared.digest(q['id']))
    return [(arm, q) for q in ordered for arm in
            (ARMS if int(shared.digest(q['id']), 16) % 2 == 0 else ARMS[::-1])]


def complete(records, questions):
    ids = {q['id'] for q in questions}
    return set(records) == set(ARMS) and all(len(records[a]) == len(ids) and {r['id'] for r in records[a]} == ids
        and all(r.get('status') in shared.TERMINAL and not shared.infrastructure(r) for r in records[a]) for a in ARMS)


def run_pilot(args, client=None):
    source, split, prepared, out = (Path(getattr(args, k)).resolve() for k in ('source', 'split', 'prepared', 'out'))
    prior_path, calls_path = Path(args.prior_study).resolve(), Path(args.prior_calls).resolve()
    if out.exists() or any(p == out or out in p.parents or p in out.parents for p in (source, split, prepared)):
        raise ValueError('output must be fresh and separate from protected inputs')
    prior = json.loads(prior_path.read_text())
    if not (prior['status'] == 'COMPLETE' and prior['inputs_unchanged'] and prior['protected_before'] == prior['protected_after']):
        raise ValueError('prior study is not complete and immutable')
    freeze_path, config_path = source / 'research/v45-goal/source-freeze.json', source / 'research/v45-goal/candidate-config.json'
    if shared.sha(freeze_path) != shared.FREEZE_SHA or shared.sha(config_path) != shared.CONFIG_SHA:
        raise ValueError('original frozen V45/config pin differs')
    original = json.loads(config_path.read_text())
    if prior['config'] != original or shared.sha(calls_path) != prior['arms']['base']['calls_sha256']:
        raise ValueError('prior configuration or base call audit differs')
    snapshot = shared.protected(source, split, prepared, [])
    expected_source = {p.removeprefix('src/'): h for p, h in json.loads(freeze_path.read_text()).items() if p.startswith('src/')}
    if len(expected_source) != 58 or snapshot['source'] != expected_source or any(
            snapshot[k] != prior['protected_after'][k] for k in ('source', 'split', 'prepared')):
        raise ValueError('actual frozen source/raw input/prepared hashes differ from completed TRAIN100')
    questions = shared.load_questions(split)
    if len(questions) != 100 or len({q['business_id'] for q in questions}) != 10 or getattr(args, 'workers', 8) < 1:
        raise ValueError('expected TRAIN100 over ten businesses and positive workers')
    grouped = defaultdict(list)
    for call in shared.read_rows(calls_path):
        if call['mode'] != 'base' or call['question_id'] not in {q['id'] for q in questions}:
            raise ValueError('foreign prior model audit')
        grouped[call['question_id']].append({'finish_reason': call['reply'].get('finish_reason')})
    events = [{'id': qid, 'samples': [{'attempts': attempts}]} for qid, attempts in grouped.items()]
    selected = select_pilot(questions, events)
    event_ids = sorted(r['id'] for r in events if any(a['finish_reason'] == 'length' for a in r['samples'][0]['attempts']))
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    from src.agent.llm import LLMClient
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    from src.plan.submit import EXAMPLES, append_records, terminal_failure
    if any(not Path(m.__file__).resolve().is_relative_to(source) for n, m in list(sys.modules.items())
           if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None)):
        raise ValueError('wrong frozen src imported')
    configs = {a: PlanConfig(**c) for a, c in paired_configs(original).items()}
    pool = ExamplePool.load(EXAMPLES)
    businesses = sorted({q['business_id'] for q in selected})
    if len(pool.rows) != 238 or set(businesses) & {r['business_id'] for r in pool.rows}:
        raise ValueError('original R0-238 overlaps receiving businesses')
    dbs = {b: prepared / 'db' / f'{b}.duckdb' for b in businesses}
    if not all(p.is_file() for p in dbs.values()):
        raise ValueError('missing pinned prepared database')
    out.mkdir(parents=True)
    qpath, selection_path = out / 'questions.jsonl', out / 'selection.json'
    qpath.write_text(''.join(json.dumps(q, ensure_ascii=False) + '\n' for q in selected))
    shared.write_json(selection_path, {'salt': SALT, 'per_business': 2, 'prior_cutoff_ids': event_ids,
        'selected_ids': [q['id'] for q in selected], 'selection_uses_only': 'prior finish_reason=length and stable question-ID hash',
        'prior_calls_sha256': shared.sha(calls_path), 'original_questions_sha256': shared.sha(split / 'questions.jsonl')})
    fixed = [freeze_path, config_path, prior_path, calls_path, Path(__file__).resolve(), Path(shared.__file__).resolve(),
             Path(sys.modules[ProtocolClient.__module__].__file__).resolve(), qpath, selection_path]
    before = shared.protected(source, split, prepared, fixed)
    model = {'requested': args.model, 'base_url': args.base_url}
    manifest = {'status': 'RUNNING', 'study_kind': 'cutoff_larger', 'source_root': str(source), 'split_root': str(split),
        'prepared_root': str(prepared), 'source_freeze_sha256': shared.sha(freeze_path), 'config_sha256': shared.sha(config_path),
        'config': original, 'model': model, 'question_count': 20, 'business_ids': businesses, 'questions_sha256': shared.sha(qpath),
        'questions_path': str(qpath), 'prior_study_sha256': shared.sha(prior_path), 'selection': json.loads(selection_path.read_text()),
        'protected_before': before, 'workers': getattr(args, 'workers', 8), 'reference_blind': True, 'arms': {}}
    records = {a: [] for a in ARMS}
    for arm in ARMS:
        (out / arm).mkdir()
        for name in ('records.jsonl', 'calls.jsonl'):
            (out / arm / name).touch()
        manifest['arms'][arm] = {'config': asdict(configs[arm]), 'wrapper_mode': 'base', 'pool_rows': 238, 'pool_sha256': shared.sha(EXAMPLES),
            'run_id': shared.digest({'inputs': before, 'config': asdict(configs[arm]), 'model': model, 'mode': arm})}
    tasks = task_order(selected)
    manifest['task_order'] = [{'mode': a, 'id': q['id']} for a, q in tasks]
    shared.write_json(out / 'study.json', manifest)
    began = time.monotonic()
    def solve(arm, q):
        with wrappers[arm].question(q['id']):
            c = configs[arm]
            return pipes[arm].solve(q, c, {}, c.n_samples, c.temperature)
    try:
        native = client if client is not None else LLMClient(args.base_url, args.model)
        model.update(native.check_model(args.expected_model_root))
        for arm in ARMS:
            manifest['arms'][arm]['run_id'] = shared.digest({'inputs': before, 'config': asdict(configs[arm]), 'model': model, 'mode': arm})
        wrappers = {a: ProtocolClient(native, out / a / 'calls.jsonl', mode='base') for a in ARMS}
        pipes = {a: PlanPipeline(split, dbs, prepared / 'sem', wrappers[a], pool) for a in ARMS}
        shared.write_json(out / 'study.json', manifest)
        with ThreadPoolExecutor(max_workers=getattr(args, 'workers', 8)) as executor:
            pending = {executor.submit(solve, a, q): (a, q) for a, q in tasks}
            for future in as_completed(pending):
                arm, q = pending[future]
                try:
                    record = {**q, **future.result()}
                except Exception as error:
                    record = terminal_failure(q, 'solve_failed', f'{type(error).__name__}: {error}')
                append_records(out / arm / 'records.jsonl', [record], run_id=manifest['arms'][arm]['run_id'])
                records[arm].append(record)
    except Exception as error:
        manifest['error'] = f'{type(error).__name__}: {error}'
    finally:
        for arm in ARMS:
            for q in selected:
                if q['id'] not in {r['id'] for r in records[arm]}:
                    r = terminal_failure(q, 'solve_failed', manifest.get('error', 'question did not finish'))
                    append_records(out / arm / 'records.jsonl', [r], run_id=manifest['arms'][arm]['run_id'])
                    records[arm].append(r)
            by_id = {r['id']: r for r in records[arm]}
            (out / arm / 'submission.jsonl').write_text(''.join(json.dumps({'id': q['id'], **(by_id[q['id']].get('prediction') or {'type': 'abstain'})}, ensure_ascii=False) + '\n' for q in selected))
            lines = (out / arm / 'records.jsonl').read_bytes().splitlines()
            manifest['arms'][arm].update({k + '_sha256': shared.sha(out / arm / (k + '.jsonl')) for k in ('records', 'submission', 'calls')})
            manifest['arms'][arm].update({'raw_record_sha256_by_id': {json.loads(line)['id']: hashlib.sha256(line).hexdigest() for line in lines},
                'infrastructure_ids': [r['id'] for r in records[arm] if shared.infrastructure(r)], 'status_counts': dict(Counter(r['status'] for r in records[arm]))})
        try:
            manifest['protected_after'] = shared.protected(source, split, prepared, fixed)
            manifest['inputs_unchanged'] = manifest['protected_after'] == before
        except Exception as error:
            manifest['inputs_unchanged'], manifest['snapshot_error'] = False, str(error)
        terminal = complete(records, selected)
        manifest['status'] = 'COMPLETE' if terminal and manifest['inputs_unchanged'] and not manifest.get('error') else 'FAILED'
        manifest['inference_finish'] = {'utc': datetime.now(timezone.utc).isoformat(), 'wall_s': round(time.monotonic()-began, 3), 'all_terminal_noninfra': terminal}
        shared.write_json(out / 'study.json', manifest)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'split', 'prepared', 'prior-study', 'prior-calls', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    parser.add_argument('--model', required=True)
    parser.add_argument('--expected-model-root')
    parser.add_argument('--workers', type=int, default=8)
    raise SystemExit(0 if run_pilot(parser.parse_args())['status'] == 'COMPLETE' else 1)
