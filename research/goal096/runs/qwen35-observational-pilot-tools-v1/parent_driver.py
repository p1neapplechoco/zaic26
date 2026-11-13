"""Frozen DEV160 pilot; invoke the production solver without evaluation labels."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import time


HERE = Path(__file__).resolve().parent
ARMS = ('repair_context_only', 'repair_context_and_source_inspection',
        'repair_context_no_thinking')
COHORT_SHA = '2fbaded0a820b74cb1e6a5c785669932279f704c94ae8ed792acd2bf2261f7c9'
HELPERS = {'json_spans.py': '2ec42dea7b4486c4cb341d39da2291f046d776aec811387a01b53ca0ccdefa05',
           'runner_readiness.py': 'b2acd3fdf0728f2821b14d3f823140ddaef702efa5a715c09966e8536da31366',
           'train_guard.py': 'ded81ddfd27844073dfbf4711012d973cd71e021906455650b99052a38d4ca3d'}
KEYS = {'id', 'business_id', 'question', 'as_of_date'}
sys.dont_write_bytecode = True


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    path = Path(path)
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)), 'regular pinned input')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load_helper(name):
    path = HERE / name
    require(sha(path) == HELPERS[name], 'unchanged helper pin')
    spec = importlib.util.spec_from_file_location('dev160_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def select_questions(raw, cohort):
    require(hashlib.sha256(raw).hexdigest() == cohort['question_file_sha256'], 'question pool hash')
    wanted = {r['id']: r for r in cohort['rows']}
    require(len(wanted) == len(cohort['rows']) == cohort['selected'], 'cohort identities')
    spans = load_helper('json_spans.py')
    seen, selected = set(), {}
    for line in raw.splitlines():
        text = line.decode('utf-8')
        require(text.startswith('{') and spans.end(text, 0) == len(text), 'whole question object')
        pairs = list(spans.members(text)); values = dict(pairs)
        require(len(values) == len(pairs) and set(values) == KEYS, 'question root keys')
        qid, business = json.loads(values['id']), json.loads(values['business_id'])
        require(isinstance(qid, str) and qid and isinstance(business, str) and business, 'question header')
        require(qid not in seen, 'duplicate question header'); seen.add(qid)
        if qid not in wanted:
            continue
        expected = wanted[qid]
        require(business == expected['business_id'] and hashlib.sha256(line).hexdigest() == expected['raw_row_sha256'], 'selected row identity')
        q = json.loads(text)
        require(all(isinstance(q[k], str) and q[k] for k in KEYS), 'selected question values')
        selected[qid] = q
    require(len(seen) == cohort['all_headers'] and set(selected) == set(wanted), 'complete selected cohort')
    require(len({q['business_id'] for q in selected.values()}) == cohort['selected_businesses'], 'cohort businesses')
    return [selected[r['id']] for r in cohort['rows']], {
        'headers': len(seen), 'selected_values_decoded': len(selected),
        'unselected_question_values_decoded': 0}


def terminal_submission(questions, rows, run_id):
    require(len(rows) == len(questions), 'complete terminal population')
    expected = {q['id']: q for q in questions}; records = {}
    for row in rows:
        qid = row.get('id')
        require(qid in expected and qid not in records, 'foreign or duplicate terminal')
        require(all(row.get(k) == expected[qid][k] for k in KEYS) and row.get('run_id') == run_id, 'terminal identity')
        require(not row.get('retryable') and row.get('status') not in {
            'prepare_failed', 'solve_failed', 'llm_error', 'inference_error'}, 'infrastructure terminal')
        prediction = row.get('prediction')
        require(prediction is None or isinstance(prediction, dict) and 'id' not in prediction, 'prediction identity')
        records[qid] = {'id': qid, **(prediction or {'type': 'abstain'})}
    return [records[q['id']] for q in questions]


def validate_arm_configs(arms):
    require(set(arms) == set(ARMS), 'registered pilot arms')
    require(all(type(cfg.get(k)) is bool for cfg in arms.values() for k in
                ('thinking', 'intent_checks', 'source_fact_checks', 'repair_context',
                 'repair_source_inspection')), 'actual boolean controls required')
    base = arms['repair_context_only']
    expected = {'n_samples': 3, 'max_repairs': 2, 'max_tokens': 4096,
                'temperature': .6, 'thinking': True, 'intent_checks': True,
                'intent_source': 'deterministic', 'source_fact_checks': True,
                'repair_context': True, 'repair_source_inspection': False}
    require(all(base.get(k) == v for k, v in expected.items()), 'production control settings')
    require(arms['repair_context_and_source_inspection'] == {**base, 'repair_source_inspection': True}, 'source inspection is the only changed factor')
    require(arms['repair_context_no_thinking'] == {**base, 'thinking': False}, 'thinking is the only changed factor')


def load_binding(path, expected_sha):
    require(sha(path) == expected_sha, 'binding hash')
    value = json.loads(Path(path).read_bytes())
    require(value.get('status') == 'BOUND_FROZEN_DEV160_PILOT', 'actual reviewed source binding required')
    required = {'native_root', 'source_root', 'source_map', 'full_gate', 'split', 'work',
                'preparation', 'service', 'model_root', 'cohort', 'configs', 'protected_files'}
    require(required <= value.keys(), 'complete binding')
    require(value['model_root'] == '/marimo/goal096-models/gemma-43c9d014b231', 'pinned model root')
    require(all(sha(p) == pin for p, pin in value['protected_files'].items()), 'protected binding inputs')
    required_paths = {value[k] for k in ('source_map', 'full_gate', 'preparation', 'service', 'cohort')}
    required_paths.update(value['configs'].values())
    required_paths.update(str(HERE / n) for n in ('driver.py', *HELPERS))
    require(required_paths <= value['protected_files'].keys(), 'unsealed required input')
    require(sha(value['cohort']) == COHORT_SHA, 'original preregistered cohort')
    return value


def write_json(path, value):
    with Path(path).open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False, default=str)
        stream.write('\n')


def write_rows(path, rows):
    with Path(path).open('x') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False, default=str) + '\n')


def validate_preparation(prep, root, split, work, source, source_sha, full_sha):
    require(prep.get('status') == 'native_train_sources_prepared_no_inference'
            and prep.get('source_freeze_sha256') == source_sha
            and prep.get('full_gate_sha256') == full_sha, 'fresh same-source preparation')
    require(prep.get('cold') is True and prep.get('old_cache_adopted') is False
            and prep.get('source_before_after_unchanged') is True
            and prep.get('raw_before_after_unchanged') is True
            and prep.get('metadata_cards_supplied') is False and prep.get('failed') == {},
            'successful cold preparation claims')
    require(all(type(prep.get(k)) is int and prep[k] == 0 for k in
                ('preparation_llm_calls', 'model_calls', 'question_payloads_decoded', 'reference_files_opened')),
            'source-only preparation counters')
    require(prep.get('cache_version') == 8 and prep.get('semantic_version') == 38
            and prep.get('duckdb_version') == '1.5.4'
            and prep.get('config_sha256') == '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8',
            'held preparation versions/config')
    dependencies = prep.get('preparation_dependencies', {})
    require(len(dependencies) == 27 and all(source.get(n) == pin for n, pin in dependencies.items()),
            'preparation dependencies match source')
    raw = prep.get('raw_inputs_sha256', {})
    require(len(raw) == 161 and {'questions.jsonl', 'calendar.csv', 'rulebook.md'} <= raw.keys(),
            'complete raw preparation inventory')
    for name, pin in raw.items():
        require(not Path(name).is_absolute() and '..' not in Path(name).parts
                and sha(split / name) == pin, 'raw preparation bytes')
    live_raw = {p.relative_to(split).as_posix() for p in split.rglob('*') if p.is_file()}
    require(live_raw == set(raw), 'unchanged raw inventory')
    businesses = prep.get('businesses', [])
    require(len(businesses) == len(set(businesses)) == 30 and all(
        isinstance(b, str) and b and Path(b).name == b and b not in {'.', '..'} for b in businesses),
        'registered preparation businesses')
    database_paths = {b: str(work / 'db' / (b + '.duckdb')) for b in businesses}
    require(prep.get('databases') == prep.get('readiness') == database_paths, 'registered prepared work paths')
    expected = prep.get('prepared_files', {})
    require(len(expected) == 120, 'complete prepared receipt')
    live = {p.relative_to(work).as_posix(): sha(p) for family in ('db', 'sem', 'metadata')
            for p in (work / family).rglob('*') if p.is_file()}
    require(live == expected, 'prepared bytes differ from cold receipt')


def main(binding_path, binding_sha, arm, mode):
    binding = load_binding(binding_path, binding_sha)
    require(arm in ARMS and mode in {'preflight', 'inference'}, 'registered execution')
    root, split, work = (Path(binding[k]) for k in ('source_root', 'split', 'work'))
    require(not (split / 'answers.jsonl').exists() and not (split / 'answers.jsonl').is_symlink(),
            'references stay outside inference inputs')
    freeze = json.loads(Path(binding['source_map']).read_bytes())
    require(len(freeze) == 60 and all(sha(root / n) == pin for n, pin in freeze.items()), 'frozen source60')
    full = json.loads(Path(binding['full_gate']).read_bytes())
    require(full['status'] == 'PASS_NATIVE_FULL_CPU_GATE' and type(full['returncode']) is int
            and full['returncode'] == full['failures'] == full['errors'] == 0
            and full['passed'] + full['skipped'] == full['selected_cases'] and full['skipped'] == 13
            and full['source_freeze_sha256'] == sha(binding['source_map']), 'actual new-source native gate')
    prep = json.loads(Path(binding['preparation']).read_bytes())
    validate_preparation(prep, root, split, work, freeze, sha(binding['source_map']), sha(binding['full_gate']))
    arms = {name: json.loads(Path(p).read_bytes()) for name, p in binding['configs'].items()}
    validate_arm_configs(arms)
    cohort = json.loads(Path(binding['cohort']).read_bytes())
    require((cohort['all_headers'], cohort['selected'], cohort['selected_businesses']) == (3000, 160, 20), 'whole preregistered cohort')
    questions, selection = select_questions((split / 'questions.jsonl').read_bytes(), cohort)
    businesses = sorted({q['business_id'] for q in questions})
    sys.path.insert(0, str(root))
    import src
    require(Path(src.__file__).resolve().parent == root / 'src', 'exact production import')
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanConfig
    from src.plan.run_identity import build_run_identity, digest
    from src.plan.submit import EXAMPLES, make_pipeline, plan
    ready, guard = load_helper('runner_readiness.py'), load_helper('train_guard.py')
    # Only this deployment path differs from the held guard's historical repo ID.
    guard.MODEL_ROOT = binding['model_root']
    service = json.loads(Path(binding['service']).read_bytes())
    process = guard.process_observation(service)
    require(process['max_num_seqs'] == 48, 'same declared serving capacity')
    databases = ready.validate_prepared(split, work, businesses)
    cfg = PlanConfig(**arms[arm])
    out = Path(binding['native_root']) / 'out' / mode / arm
    require(not out.exists(), 'fresh arm output; no resume or row replacement')
    out.mkdir(parents=True)
    fixed = [Path(p) for p in binding['protected_files']] + [Path(binding_path), split / 'questions.jsonl']
    before = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed)
    write_json(out / 'frozen-before.json', before)
    write_rows(out / 'questions.jsonl', questions)
    write_json(out / 'selection.json', selection)
    started = time.monotonic()
    result = {'status': 'RUNNING', 'arm': arm, 'mode': mode, 'selected': 160,
              'reference_supplied_to_pipeline': False, 'whole_question_infrastructure_retries': 0}
    try:
        if mode == 'preflight':
            result.update(status='PASS_SOURCE_ONLY_PREFLIGHT', ready_businesses=len(databases), generation_calls=0)
        else:
            os.environ['MODEL_PATH'] = binding['model_root']
            os.environ['MODEL_REVISION'] = os.environ['TOKENIZER_REVISION'] = guard.REVISION
            llm = LLMClient('http://127.0.0.1:8000/v1', guard.MODEL)
            runtime = guard.runtime_observation(llm, service)
            write_json(out / 'runtime-before.json', runtime)
            identity = build_run_identity(split, questions, cfg, guard.MODEL, examples=EXAMPLES,
                base_url='http://127.0.0.1:8000/v1', model_info=runtime['stable']['served'], workers=32,
                business_ids=businesses)
            identity.pop('run_id'); identity['pilot'] = {'arm': arm, 'binding_sha256': binding_sha,
                'cohort_sha256': COHORT_SHA, 'workers': 32, 'infrastructure_retries': 0,
                'runtime': runtime['stable'], 'protected_snapshot_sha256': digest(before)}
            run_id = identity['run_id'] = digest(identity)
            write_json(out / 'records.run.json', identity)
            journal = out / 'records.jsonl'
            pipe = make_pipeline(split, databases, work, llm)
            plan(pipe, questions, cfg, journal, 32, gold=None, run_id=run_id)
            rows = [json.loads(line) for line in journal.read_text().splitlines()]
            records, attempts = guard.strict_records(rows, questions, run_id, 0)
            require(not any(guard.infrastructure_failure(r) for r in records.values()), 'infrastructure failure remains unclosed')
            submission = terminal_submission(questions, rows, run_id)
            write_rows(out / 'submission.jsonl', submission)
            after_runtime = guard.runtime_observation(llm, service)
            write_json(out / 'runtime-after.json', after_runtime)
            require(runtime['stable'] == after_runtime['stable'], 'same stable serving runtime')
            model_attempts = [a for r in rows for s in r.get('samples', []) for a in s.get('attempts', [])]
            inspection = [r.get('source_inspection', {}) for r in rows]
            result.update(status='COMPLETE_UNSCORED_DEV160', completed=160, run_id=run_id,
                terminal_statuses=dict(Counter(r['status'] for r in rows)), model_calls=len(model_attempts),
                cutoffs=sum(a.get('finish_reason') == 'length' for a in model_attempts),
                inspection_totals={k: sum(r.get(k, 0) for r in inspection) for k in
                    ('eligible_failures', 'collection_attempts', 'attached_batches', 'token_counter_calls', 'added_tokens')},
                inspection_statuses=dict(Counter(r.get('status', 'disabled') for r in inspection)),
                submission_sha256=sha(out / 'submission.jsonl'), records_sha256=sha(journal))
            result['model_calls_basis'] = 'Saved pipeline attempt entries; SDK transport retries are not separately counted.'
            result['recorded_generation_attempts'] = len(model_attempts)
            for field in ('prompt_tokens', 'completion_tokens'):
                values = [a.get(field) for a in model_attempts]
                result[field] = sum(v for v in values if type(v) is int and v >= 0)
                result['missing_' + field.removesuffix('s') + '_counts'] = sum(type(v) is not int or v < 0 for v in values)
            result['usage_complete'] = not (result['missing_prompt_token_counts'] or result['missing_completion_token_counts'])
            result['token_usage_basis'] = 'Known recorded usage subtotal; missing/invalid fields are counted separately.'
    except BaseException as error:
        result.update(status='FAILED_CLOSED', error_type=type(error).__name__)
        raise
    finally:
        try:
            after = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed, validate=False)
            write_json(out / 'frozen-after.json', after)
            result['protected_unchanged'] = before == after
            if before != after:
                result['status'] = 'FAILED_PROTECTED_INPUT_CHANGE'
            require(before == after, 'protected inputs changed')
            require(guard.process_observation(service) == process, 'service process changed')
        except BaseException as error:
            if not result['status'].startswith('FAILED'):
                result['status'] = 'FAILED_FINAL_CLOSURE'
            result['closure_error_type'] = type(error).__name__
            raise
        finally:
            result['wall_s'] = round(time.monotonic() - started, 3)
            write_json(out / 'RESULT.json', result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding', type=Path, required=True)
    parser.add_argument('--binding-sha256', required=True)
    parser.add_argument('--arm', choices=ARMS, required=True)
    parser.add_argument('--mode', choices=('preflight', 'inference'), required=True)
    args = parser.parse_args()
    main(args.binding, args.binding_sha256, args.arm, args.mode)
