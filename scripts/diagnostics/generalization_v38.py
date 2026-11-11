#!/usr/bin/env python3
"""Fresh frozen-V38 ablation pilot. No training; references open only in score.

no_intent disables intent_checks only. Source facts, check_scope, aliases,
structured schema, rulebook, compiler/executor, voting and grounding remain.
polite_prefix measures wrapper sensitivity, not full paraphrase robustness.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import random
import sys
import threading
import time

SALT = 'generalization-v38-pilot-20261111'
MODEL = 'gemma-43c9d014b231-43c9d014b231'
FREEZE_SHA = 'e83c2f9c67ce09a1c0061efadde0c1cf4c5506dae215357437334ce1cfb157dc'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
PREP_SHA = 'c0fd6616ce6a47f0c4d49021fd6052686848c06ceb27b9a398d641dd9355001b'
QUESTION_KEYS = ('id', 'business_id', 'question', 'as_of_date')
CONDITIONS = [('original', a) for a in ('baseline', 'no_examples', 'no_intent', 'neither', 'control_repeat')] + [
    ('polite_prefix', a) for a in ('baseline', 'neither')]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_jsonl(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_exclusive(path, value):
    with Path(path).open('x') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
        stream.flush(); os.fsync(stream.fileno())
    Path(path).chmod(0o444)


def atomic(path, value, *, jsonl=False):
    path = Path(path)
    with path.with_suffix(path.suffix + '.tmp').open('w') as stream:
        if jsonl:
            for row in value:
                stream.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + '\n')
        else:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        stream.flush(); os.fsync(stream.fileno())
    path.with_suffix(path.suffix + '.tmp').replace(path)


def arm_configs(base):
    return {arm: {**copy.deepcopy(base), **changes} for arm, changes in (
        ('baseline', {}), ('control_repeat', {}), ('no_examples', {'n_examples': 0}),
        ('no_intent', {'intent_checks': False}), ('neither', {'n_examples': 0, 'intent_checks': False}))}


def make_study(questions, businesses, config, identity, *, n_per_business=10, paraphrases=None):
    require(type(n_per_business) is int and n_per_business > 0, 'invalid cohort size')
    businesses = sorted(businesses)
    require(len(businesses) == len(set(businesses)) == 10, 'expected ten historical holdout businesses')
    public = [{k: q[k] for k in QUESTION_KEYS} for q in questions]
    require(len({q['id'] for q in public}) == len(public), 'duplicate question ID')
    require(all(all(isinstance(q[k], str) and q[k] for k in QUESTION_KEYS) for q in public), 'invalid question')
    selected = []
    for biz in businesses:
        pool = [q for q in public if q['business_id'] == biz]
        require(len(pool) >= n_per_business, 'business has insufficient questions: ' + biz)
        selected += sorted(pool, key=lambda q: (hashlib.sha256(f"{SALT}\0{q['id']}".encode()).hexdigest(), q['id']))[:n_per_business]
    selected.sort(key=lambda q: (digest([SALT, 'order', q['id']]), q['id']))
    pairs = copy.deepcopy(paraphrases or [])
    require(len({p['original_id'] for p in pairs}) == len(pairs), 'duplicate paraphrase ID')
    chosen = {q['id']: q for q in selected}
    for pair in pairs:
        q = chosen.get(pair['original_id'])
        require(q is not None and pair.get('business_id') == q['business_id']
                and pair.get('as_of_date') == q['as_of_date'] and pair.get('original_question') == q['question'],
                'foreign paraphrase identity')
        text = pair.get('paraphrase')
        require(isinstance(text, str) and bool(text.strip()) and text.strip() != q['question'].strip(),
                'paraphrase must contain changed nonempty wording')
    pairs.sort(key=lambda p: p['original_id'])
    by_id = {p['original_id']: p for p in pairs}
    configs, groups = arm_configs(config), []
    for q in selected:
        conditions = CONDITIONS + ([('paraphrase', a) for a in ('baseline', 'neither')] if q['id'] in by_id else [])
        order = sorted(conditions, key=lambda c: digest([SALT, q['id'], *c]))
        group = []
        for variant, arm in order:
            condition = variant + '/' + arm
            text = (by_id[q['id']]['paraphrase'] if variant == 'paraphrase' else
                    ('Vui lòng trả lời câu hỏi sau: ' if variant == 'polite_prefix' else '') + q['question'])
            group.append({'case_id': condition + '/' + q['id'], 'condition': condition,
                          'variant': variant, 'arm': arm, 'original_id': q['id'],
                          'question': {**q, 'question': text}, 'config': copy.deepcopy(configs[arm])})
        groups.append(group)
    # Each position visits every question; each question has a deterministic shuffled condition order.
    cases = [group[position] for position in range(max(map(len, groups))) for group in groups if position < len(group)]
    study = {'format': 1, 'salt': SALT, 'n_per_business': n_per_business, 'businesses': businesses,
             'config': copy.deepcopy(config), 'identity': identity, 'questions': selected, 'cases': cases, 'paraphrases': pairs,
             'interpretation': {'paraphrase': 'authored wording pairs; original business/date retained; equivalence reviewed separately',
                'polite_prefix': 'wrapper sensitivity; not full paraphrase robustness',
                'no_intent': 'intent_checks=False only; source facts, check_scope, aliases, schema, rulebook, compiler/executor, grounding and voting retained',
                'control_repeat': 'fresh independent solve with baseline config and original question sampling seeds',
                'calls': 'logical LLMClient.chat invocations; SDK transport retries are not separately visible'}}
    return {**study, 'study_id': digest(study)}


def read_study(path):
    study = json.loads(Path(path).read_text())
    require(study.get('study_id') == digest({k: v for k, v in study.items() if k != 'study_id'}),
            'study fingerprint changed')
    rebuilt = make_study(study['questions'], study['businesses'], study['config'], study['identity'],
                         n_per_business=study['n_per_business'], paraphrases=study['paraphrases'])
    require({k: v for k, v in study.items() if k not in {'paths', 'study_id'}} ==
            {k: v for k, v in rebuilt.items() if k != 'study_id'}, 'study cases changed')
    return study


def read_records(path, study):
    expected = {c['case_id']: c for c in study['cases']}
    records = {}
    if not Path(path).exists():
        return records
    for row in read_jsonl(path):
        require(row.get('study_id') == study['study_id'], 'foreign study in journal')
        key = row.get('case_id')
        require(key in expected and all(row.get(k) == v for k, v in expected[key].items()), 'foreign or changed case')
        require(key not in records, 'duplicate case in journal')
        require(not {'gold', 'correct', 'score'} & row.keys(), 'labels present in inference journal')
        require('status' in row and 'prediction' in row and isinstance(row.get('calls'), list), 'nonterminal record')
        records[key] = row
    return records


def prepared_manifest(root):
    return {p.relative_to(root).as_posix(): sha(p) for family in ('db', 'sem', 'metadata')
            for p in sorted((root / family).rglob('*')) if p.is_file()}


def snapshot(paths):
    source, data, prepared = (Path(paths[k]) for k in ('source', 'data', 'prepared'))
    require(sha(paths['freeze']) == FREEZE_SHA and sha(paths['config']) == CONFIG_SHA, 'frozen source/config receipt changed')
    frozen = json.loads(Path(paths['freeze']).read_text())
    require(all((source / name).is_file() and sha(source / name) == pin for name, pin in frozen.items()),
            'frozen source file changed')
    source_files = {p.relative_to(source).as_posix(): sha(p) for p in sorted((source / 'src').rglob('*'))
                    if p.is_file() and p.suffix in {'.py', '.md', '.json', '.jsonl'}}
    require(all(frozen.get(name) == pin for name, pin in source_files.items()), 'unpinned source file')
    require(sha(prepared / 'preparation.json') == PREP_SHA, 'production preparation receipt changed')
    receipt = json.loads((prepared / 'preparation.json').read_text())
    files = prepared_manifest(prepared)
    require(files == receipt['prepared_files'], 'prepared bytes changed')
    for biz, db in receipt['databases'].items():
        require(Path(db).resolve() == (prepared / 'db' / (biz + '.duckdb')).resolve(), 'foreign prepared database')
    raw = [data / n for n in ('questions.jsonl', 'rulebook.md', 'calendar.csv')]
    raw += [p for p in sorted((data / 'data').rglob('*')) if p.is_file()]
    return {'source': source_files, 'freeze': FREEZE_SHA, 'config': CONFIG_SHA, 'preparation': PREP_SHA,
            'prepared_files': files, 'raw': {p.relative_to(data).as_posix(): sha(p) for p in raw},
            'reference_bytes_sha256': sha(data / 'answers.jsonl'), 'runner': sha(__file__)}


def frozen_modules(source):
    source = Path(source).resolve()
    existing = sys.modules.get('src')
    require(existing is None or Path(existing.__file__).resolve().parent == source / 'src', 'foreign src already imported')
    sys.path.insert(0, str(source)); sys.dont_write_bytecode = True
    llm = importlib.import_module('src.agent.llm')
    pipeline = importlib.import_module('src.plan.pipeline')
    examples = importlib.import_module('src.plan.examples')
    require(Path(pipeline.__file__).resolve() == source / 'src/plan/pipeline.py', 'wrong frozen pipeline import')
    return llm, pipeline, examples


def model_observation(client):
    served = client.check_model('google/gemma-4-12B-it')
    matches = [m.model_dump(mode='json') for m in client.client.models.list().data if m.id == MODEL]
    require(len(matches) == 1, 'model alias missing or duplicated')
    # Exclude volatile model creation timestamps; pin artifact identity and context limit.
    return {'served': served, 'max_model_len': matches[0].get('max_model_len'), 'alias': MODEL,
            'revision': '43c9d014b231474fa7212dbb48a762566c2b255d'}


def recording_client(base, url):
    class Recording(base):
        local = threading.local()
        def chat(self, *args, **kwargs):
            call = {}; self.local.calls.append(call)
            start = time.monotonic()
            try:
                reply = super().chat(*args, **kwargs)
                call.update({k: reply.get(k) for k in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id')})
                return reply
            except Exception as error:
                call['call_error'] = type(error).__name__
                raise
            finally:
                call['latency_s'] = time.monotonic() - start
    return Recording(url, MODEL)


def solve_case(study, case, pipe, config_type, client):
    client.local.calls = []
    started = time.monotonic()
    try:
        cfg = config_type(**case['config'])
        result = pipe.solve(dict(case['question']), cfg, {}, cfg.n_samples, cfg.temperature)
        require(not {'gold', 'correct', 'score'} & result.keys(), 'solver returned labels')
    except Exception as error:
        result = {'prediction': None, 'status': 'solve_failed', 'error_type': type(error).__name__, 'samples': []}
    row = {**result, **copy.deepcopy(case), 'study_id': study['study_id'], 'calls': client.local.calls,
           'wall_s': time.monotonic() - started}
    try:
        # Frozen SQL traces contain date/datetime/Decimal values; match stock append_records.
        return json.loads(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False))
    except Exception as error:
        try:
            calls = json.loads(json.dumps(client.local.calls, default=str), parse_constant=lambda value: None)
        except Exception:
            calls = [{'call_error': 'TelemetrySerializationError'} for _ in client.local.calls]
        return {**copy.deepcopy(case), 'study_id': study['study_id'], 'prediction': None,
                'status': 'solve_failed', 'error_stage': 'serialization', 'error_type': type(error).__name__,
                'samples': [], 'calls': calls, 'wall_s': time.monotonic() - started}


def summarize(rows, scores):
    values = list(scores)
    counts = Counter(values)
    calls = [c for r in rows for c in r['calls']]
    return {'n': len(rows), 'correct': counts[1], 'wrong': counts[-1], 'abstain': counts[0],
            'PA': sum(values) / len(rows) if rows else None, 'calls': len(calls),
            'solve_failures': sum(r['status'] == 'solve_failed' for r in rows),
            'call_errors': sum(bool(c.get('call_error')) for c in calls),
            'cutoffs': sum(c.get('finish_reason') == 'length' for c in calls),
            'missing_call_telemetry_cases': sum(r['status'] == 'solve_failed' and not r['calls'] for r in rows),
            'missing_telemetry': {k: sum(c.get(k) is None for c in calls)
                                  for k in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens')},
            **{k: sum(c.get(k) or 0 for c in calls) for k in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens')}}


def score_records(study, records, read_labels, score_one):
    require(set(records) == {c['case_id'] for c in study['cases']}, 'all matrix cases must be complete before labels open')
    labels = read_labels()
    require({q['id'] for q in study['questions']} <= set(labels), 'missing reference ID')
    scores = {key: score_one(row['prediction'], labels[row['original_id']]) for key, row in records.items()}
    conditions, paired = {}, {}
    for condition in sorted({c['condition'] for c in study['cases']}):
        rows = [records[c['case_id']] for c in study['cases'] if c['condition'] == condition]
        conditions[condition] = summarize(rows, [scores[r['case_id']] for r in rows])
        transitions, differences = Counter(), []
        for row in rows:
            baseline = scores['original/baseline/' + row['original_id']]
            value = scores[row['case_id']]
            transitions[f'{baseline}->{value}'] += 1
            differences.append(value - baseline)
        paired[condition] = {'n': len(rows), 'delta_PA': sum(differences) / len(rows), 'transitions': dict(transitions)}
    return {'study_id': study['study_id'], 'conditions': conditions, 'paired': paired,
            'interpretation': study['interpretation']}


def run(study, out, workers):
    require(1 <= workers <= 48, 'workers must be between 1 and 48')
    paths, identity = study['paths'], study['identity']
    require(snapshot(paths) == identity['files'], 'study inputs or runner changed')
    llm, pipeline, examples = frozen_modules(paths['source'])
    client = recording_client(llm.LLMClient, paths['base_url'])
    require(model_observation(client) == identity['model'], 'served model changed')
    receipt = json.loads((Path(paths['prepared']) / 'preparation.json').read_text())
    pool = examples.ExamplePool.load(Path(paths['source']) / 'src/plan/examples.jsonl')
    pipe = pipeline.PlanPipeline(Path(paths['data']), {b: Path(p) for b, p in receipt['databases'].items()},
                                 Path(paths['prepared']) / 'sem', client, pool)
    journal = out / 'journal.jsonl'
    with (out / 'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        records = read_records(journal, study)
        atomic(out / 'runtime-before.json', {'study_id': study['study_id'], 'workers': workers, 'model': identity['model']})
        with ThreadPoolExecutor(max_workers=workers) as executor, journal.open('a') as stream:
            futures = [executor.submit(solve_case, study, c, pipe, pipeline.PlanConfig, client)
                       for c in study['cases'] if c['case_id'] not in records]
            try:
                for future in as_completed(futures):
                    row = future.result()
                    stream.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + '\n')
                    stream.flush(); os.fsync(stream.fileno())
                    records[row['case_id']] = row
                    if len(records) % 25 == 0 or len(records) == len(study['cases']):
                        atomic(out / 'predictions.jsonl', [records[c['case_id']] for c in study['cases'] if c['case_id'] in records], jsonl=True)
                    atomic(out / 'progress.json', {'study_id': study['study_id'], 'complete': len(records), 'total': len(study['cases'])})
            except BaseException as error:
                print(json.dumps({'study_id': study['study_id'], 'publication_error': type(error).__name__,
                                  'complete': len(records)}), file=sys.stderr, flush=True)
                for future in futures:
                    future.cancel()
                raise
        atomic(out / 'predictions.jsonl', [records[c['case_id']] for c in study['cases'] if c['case_id'] in records], jsonl=True)
        after = {'study_id': study['study_id'], 'files_stable': snapshot(paths) == identity['files'],
                 'model_stable': model_observation(client) == identity['model'], 'complete': len(records), 'workers': workers}
        atomic(out / 'runtime-after.json', after)
        require(after['files_stable'] and after['model_stable'], 'inputs/model changed during inference')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare')
    for name in ('source', 'freeze', 'config', 'data-dir', 'prepared', 'out'):
        prepare.add_argument('--' + name, type=Path, required=True)
    prepare.add_argument('--base-url', default='http://localhost:8000/v1')
    prepare.add_argument('--n-per-business', type=int, default=10)
    prepare.add_argument('--paraphrases', type=Path)
    for command in ('run', 'score'):
        sub = commands.add_parser(command); sub.add_argument('--out', type=Path, required=True)
        if command == 'run': sub.add_argument('--workers', type=int, default=24)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if args.command == 'prepare':
        paths = {k: str(getattr(args, attr).resolve()) for k, attr in
                 (('source', 'source'), ('freeze', 'freeze'), ('config', 'config'), ('data', 'data_dir'), ('prepared', 'prepared'))}
        paths['base_url'] = args.base_url
        files = snapshot(paths)
        llm, pipeline, _ = frozen_modules(paths['source'])
        config = json.loads(Path(paths['config']).read_text()); pipeline.PlanConfig(**config)
        model = model_observation(llm.LLMClient(args.base_url, MODEL))
        businesses = json.loads((Path(paths['source']) / 'src/plan/splits.json').read_text())['holdout']
        payload = args.paraphrases.read_bytes() if args.paraphrases else None
        pairs = [json.loads(line) for line in payload.decode().splitlines() if line.strip()] if payload else []
        identity = {'files': files, 'model': model,
                    'paraphrases_sha256': hashlib.sha256(payload).hexdigest() if payload is not None else None}
        study = make_study(read_jsonl(Path(paths['data']) / 'questions.jsonl'), businesses, config,
                           identity, n_per_business=args.n_per_business, paraphrases=pairs)
        study.pop('study_id'); study['paths'] = paths; study['study_id'] = digest(study)
        require(snapshot(paths) == files, 'inputs changed during preparation')
        out.mkdir(parents=True, exist_ok=True)
        require(not any(out.iterdir()), 'study output directory must be empty')
        write_exclusive(out / 'study.json', study)
    else:
        study = read_study(out / 'study.json')
        if args.command == 'run':
            run(study, out, args.workers)
        else:
            require(snapshot(study['paths']) == study['identity']['files'], 'study inputs changed before score')
            records = read_records(out / 'journal.jsonl', study)
            require(set(records) == {c['case_id'] for c in study['cases']}, 'all matrix cases must be complete before score')
            after = json.loads((out / 'runtime-after.json').read_text())
            require(after.get('study_id') == study['study_id'] and after['files_stable'] and after['model_stable']
                    and after['complete'] == len(records), 'final stability evidence missing')
            frozen_modules(study['paths']['source'])
            score_one = importlib.import_module('src.evaluator').score_single_prediction
            def labels():
                return {r['id']: r for r in read_jsonl(Path(study['paths']['data']) / 'answers.jsonl')}
            report = score_records(study, records, labels, score_one)
            atomic(out / 'score.json', report)
    print(json.dumps({'command': args.command, 'study_id': study['study_id'], 'cases': len(study['cases'])}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
