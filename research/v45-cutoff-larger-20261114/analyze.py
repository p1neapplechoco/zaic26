"""Offline, receipt-gated analysis of the historically seen TRAIN cutoff20 screen."""
import argparse
from collections import Counter, defaultdict, deque
import hashlib
import importlib.util
from pathlib import Path
import sys
import json
import zlib

SUPPORT = Path(__file__).parents[1] / 'v45-intent-prefix-20261114'
sys.path.insert(0, str(SUPPORT))
from analyze_study import (CONFIG_SHA, EVALUATOR_SHA, FREEZE_SHA, QUESTION_FIELDS,
                           SCORER_SHA, pipeline_hash, read, require, rows, sha)
from analyze_corpus import example_section

ARMS = ('legacy', 'larger')
RUNNER_SHA = 'ca964699f12bcad88a9d136039973d627178fd4d5ed7e76eab574553730712b7'
REFERENCE_SHA = '8fbf6ebd6b69efd47f77903a374f3f8b366663ec244159a50c8a799714d15d4b'


def check_generation(arm, cfg, seed, attempt, request, previous, initial_messages):
    kwargs = {k: v for k, v in request['kwargs'].items() if k != 'response_format'}
    large = kwargs.get('max_tokens') == 8192
    require(kwargs == {'temperature': cfg['temperature'], 'max_tokens': 8192 if large else cfg['max_tokens'],
                       'thinking': cfg['thinking'], 'seed': seed}, 'generation kwargs differ')
    require(attempt['requested_max_tokens'] == kwargs['max_tokens'] and attempt['thinking'] == kwargs['thinking']
            and attempt['temperature'] == kwargs['temperature'], 'generation telemetry differs')
    require(attempt['mode'] in {'initial', 'repair', 'cutoff_fresh'}, 'foreign generation mode')
    if large or attempt['mode'] == 'cutoff_fresh':
        require(large and arm == 'larger' and attempt['mode'] == 'cutoff_fresh'
                and previous is not None and previous['finish_reason'] == 'length', 'unauthorized larger recovery')
        budget = attempt.get('context_budget')
        require(isinstance(budget, dict) and budget == previous.get('large_recovery_context'), 'missing actual recovery budget')
        require(type(budget.get('input_tokens')) is int and type(budget.get('max_model_len')) is int
                and budget['input_tokens'] >= 0 and budget['input_tokens'] + 8192 <= budget['max_model_len']
                and budget.get('max_tokens') == 8192 and budget['input_tokens'] == attempt['prompt_tokens'],
                'recovery does not fit actual prompt/context budget')
        require(request['messages'] == initial_messages + [{'role': 'user', 'content':
                'Return a concise complete plan in one bare JSON object.'}], 'larger retry is not fresh')
    else:
        require(attempt.get('context_budget') is None, 'foreign non-recovery context budget')
    return large


def check_audits(runs, calls, questions, cfg, source):
    from protocol import _hash
    from src.agent.llm import strip_reasoning
    from src.plan.prompt import decoder_ordered_plan
    examples = rows(source / 'src/plan/examples.jsonl')
    originals = {q['id']: q for q in questions}
    first = {arm: {qid: next((c['request'] for c in calls[arm] if c['question_id'] == qid), None)
                   for qid in originals} for arm in ARMS}
    require(len(examples) == 238 and not ({r['business_id'] for r in examples} &
            {q['business_id'] for q in questions}), 'R0-238 example pool differs or overlaps cohort')
    for qid in originals:
        require(first['legacy'][qid] == first['larger'][qid], 'initial messages/schema/kwargs differ between arms')
    exposure = {}
    for arm in ARMS:
        pending = defaultdict(deque)
        for call in calls[arm]:
            pending[(call['question_id'], call['request']['kwargs']['seed'])].append(call)
        counts, budgets = Counter(), []
        for record in runs[arm]['records']:
            qid, samples = record['id'], record['samples']
            question = {k: record.get(k) for k in QUESTION_FIELDS}
            require(question == originals[qid] and record['question_hash'] == pipeline_hash(question, compact=True),
                    'record question identity differs')
            require(len(samples) <= cfg['n_samples'] and [s['i'] for s in samples] == list(range(len(samples))),
                    'foreign sample sequence')
            for sample in samples:
                i = sample['i']
                seed = zlib.crc32(f'{qid}|{i}'.encode())
                require(type(i) is int and sample['seed'] == seed, 'sample seed differs')
                require(len(sample['example_audit']) == cfg['n_examples'] == 2, 'sample must retrieve exactly two original examples')
                rendered = []
                for ordinal, example in enumerate(sample['example_audit'], 1):
                    index = example['row_index']
                    require(type(index) is int and 0 <= index < 238, 'foreign example index')
                    row = examples[index]
                    require(example['business_id'] == row['business_id'] != question['business_id']
                            and example['row_digest'] == pipeline_hash(row), 'foreign original example identity')
                    encoded = json.dumps(decoder_ordered_plan(row['plan'], extended_tools=cfg['extended_tools']),
                                         ensure_ascii=False, default=str)
                    rendered.append(f"### Example {ordinal}\nQuestion: {row['question']}\nAs-of date: {row['as_of_date']}\n```json\n{encoded}\n```")
                base = first[arm][qid]
                require(base is not None and example_section(base['messages'])[0] == '## Examples\n\n' + '\n\n'.join(rendered),
                        'retrieved rows differ from actual initial prompt')
                attempts = sample['attempts']
                require(0 < len(attempts) <= cfg['max_repairs'] + 1, 'attempt sequence differs')
                for position, attempt in enumerate(attempts):
                    require(pending[(qid, seed)], 'missing question/sample audit')
                    call = pending[(qid, seed)].popleft()
                    request, reply = call['request'], call['reply']
                    require(attempt['seed'] == seed and attempt['sample_index'] == i and attempt['attempt_index'] == position
                            and attempt['cutoff_recovery'] == arm and not attempt['call_error'], 'foreign attempt identity')
                    require(request['kwargs']['response_format'] == base['kwargs']['response_format']
                            and attempt['output_mode'] == 'json_schema', 'sample schema differs')
                    large = check_generation(arm, cfg, seed, attempt, request,
                                             attempts[position-1] if position else None, base['messages'])
                    counts['requests_8192'] += large
                    counts['cutoff_fresh_attempts'] += attempt['mode'] == 'cutoff_fresh'
                    if position == 0:
                        require(attempt['mode'] == 'initial' and request['messages'] == base['messages'], 'sample initial prompt differs')
                    else:
                        require(attempt['mode'] != 'initial', 'foreign later initial attempt')
                    budget = attempt.get('large_recovery_context')
                    if budget is not None:
                        require(arm == 'larger' and reply['finish_reason'] == 'length' and position < cfg['max_repairs']
                                and isinstance(budget, dict), 'foreign context-fit assessment')
                        fits = (type(budget.get('input_tokens')) is int and type(budget.get('max_model_len')) is int
                                and budget['input_tokens'] >= 0 and budget['input_tokens'] + 8192 <= budget['max_model_len']
                                and budget.get('max_tokens') == 8192)
                        counts['context_checks'] += 1
                        counts['context_fit'] += fits
                        require(position + 1 < len(attempts) and (attempts[position+1]['mode'] == 'cutoff_fresh') == fits,
                                'context fit differs from actual next recovery attempt')
                        budgets.append({'id': qid, 'sample': i, 'attempt': position, 'fits': fits, 'budget': budget})
                    require(pipeline_hash(request['messages']) == attempt['message_hash']
                            and pipeline_hash(request['kwargs']['response_format']) == attempt['schema_hash'],
                            'actual request differs from pipeline telemetry')
                    require(strip_reasoning(reply['raw_content']) == reply['content'], 'raw reply differs from parsed content')
                    try:
                        plan = json.loads(reply['content'])
                    except (ValueError, TypeError):
                        plan = None
                    require(call['declaration'] is None and not call['protocol_errors']
                            and call['plan_sha256'] == (_hash(plan) if isinstance(plan, dict) else None), 'baseline protocol audit differs')
                    if attempt.get('plan_hash') is not None:
                        require(pipeline_hash(plan) == attempt['plan_hash'], 'reply differs from executed plan')
                    usage = {k: v for k, v in reply.items() if 'token' in k or 'usage' in k or
                             k in {'latency_s', 'request_id', 'finish_reason'}}
                    require(call['usage'] == usage, 'usage audit differs')
                    for field in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id', 'latency_s'):
                        require(attempt.get(field) == reply.get(field), 'reply telemetry differs')
                    require(all(type(reply.get(k)) is int and reply[k] >= 0 for k in ('prompt_tokens', 'completion_tokens')),
                            'token accounting incomplete')
                require(sum(a['mode'] == 'cutoff_fresh' for a in attempts) <= 1, 'repeated fresh recovery')
        require(not any(pending.values()), 'unmatched model call audits')
        exposure[arm] = {key: counts[key] for key in ('requests_8192', 'cutoff_fresh_attempts', 'context_checks', 'context_fit')}
        exposure[arm]['context_evidence'] = budgets
    return exposure


def analyze(args):
    # Fail before touching any inference inputs or reference file if the process failed.
    exit_code = read(args.process_exit)['returncode']
    require(type(exit_code) is int and exit_code == 0, 'actual worker exit is not zero')
    source, study, split, prepared, out = (Path(getattr(args, k)).resolve()
                                          for k in ('source', 'study', 'split', 'prepared', 'out'))
    require(not out.exists(), 'analysis output must be fresh')
    artifact = study.parents[1]
    code_path = Path(args.code_inputs or artifact / 'code-inputs.json').resolve()
    code = read(code_path)
    runner_path, protocol_path = Path(__file__).with_name('run_cutoff.py'), SUPPORT / 'protocol.py'
    require(sha(runner_path) == code['run_cutoff.py'] == RUNNER_SHA, 'wrong cutoff runner')
    code_files = [artifact / name for name in code if name.endswith('.py')]
    require(len(code_files) == 8 and all(sha(p) == code[p.relative_to(artifact).as_posix()] for p in code_files),
            'downloaded executable code differs from runtime receipt')
    require(code['support/run_study.py'] == sha(SUPPORT / 'run_study.py')
            and code['support/protocol.py'] == sha(protocol_path), 'local helpers differ from runtime')
    manifest = read(study / 'study.json')
    require(manifest['study_kind'] == 'cutoff_larger' and manifest['status'] == 'COMPLETE' and manifest['reference_blind'] is True
            and manifest['inputs_unchanged'] is True and manifest['inference_finish']['all_terminal_noninfra'] is True,
            'study incomplete, changed, not reference blind, or contains infrastructure failures')
    before = manifest['protected_before']
    require(before == manifest['protected_after'], 'protected inputs changed')
    freeze_path, config_path = source / 'research/v45-goal/source-freeze.json', source / 'research/v45-goal/candidate-config.json'
    require(sha(freeze_path) == manifest['source_freeze_sha256'] == FREEZE_SHA, 'wrong source freeze')
    cfg, freeze = read(config_path), read(freeze_path)
    require(sha(config_path) == manifest['config_sha256'] == CONFIG_SHA and manifest['config'] == cfg,
            'frozen configuration differs')
    expected = {p.removeprefix('src/'): h for p, h in freeze.items() if p.startswith('src/')}
    require(len(expected) == 58 and before['source'] == expected, 'runtime source inventory differs')
    from run_study import tree_hashes, load_questions
    require(tree_hashes(source / 'src') == expected and tree_hashes(split) == before['split']
            and tree_hashes(prepared, exclude_locks=True) == before['prepared'], 'local frozen source/raw/prepared inputs differ')
    prior_path, prior_calls_path = Path(args.prior_study).resolve(), Path(args.prior_calls).resolve()
    prior = read(prior_path)
    require(sha(prior_path) == manifest['prior_study_sha256'] and prior['status'] == 'COMPLETE'
            and prior['inputs_unchanged'] is True and prior['protected_before'] == prior['protected_after']
            and prior['config'] == cfg, 'prior TRAIN100 receipt differs')
    require(all(before[k] == prior['protected_after'][k] for k in ('source', 'split', 'prepared')),
            'source cohort/cache differs from completed TRAIN100')
    qpath, selection_path = study / 'questions.jsonl', study / 'selection.json'
    questions, selection = rows(qpath), read(selection_path)
    original = load_questions(split)
    require(len(original) == 100 and len({q['business_id'] for q in original}) == 10, 'original cohort is not TRAIN100')
    require(sha(qpath) == manifest['questions_sha256'] and selection == manifest['selection']
            and len(questions) == len({q['id'] for q in questions}) == manifest['question_count'] == 20
            and all(set(q) == set(QUESTION_FIELDS) and q in original for q in questions), 'selected20 question cohort differs')
    businesses = sorted({q['business_id'] for q in questions})
    require(businesses == manifest['business_ids'] and Counter(q['business_id'] for q in questions) == {b: 2 for b in businesses},
            'selected20 business cohort differs')
    require(sha(prior_calls_path) == selection['prior_calls_sha256'] == prior['arms']['base']['calls_sha256']
            and sha(split / 'questions.jsonl') == selection['original_questions_sha256'], 'selection source hashes differ')
    prior_calls = rows(prior_calls_path)
    require(all(c['mode'] == 'base' and c['question_id'] in {q['id'] for q in original} for c in prior_calls),
            'foreign prior model audit')
    cutoff_ids = sorted({c['question_id'] for c in prior_calls if c['reply']['finish_reason'] == 'length'})
    spec = importlib.util.spec_from_file_location('cutoff_pinned_runner', runner_path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    require(selection == {'salt': runner.SALT, 'per_business': 2, 'prior_cutoff_ids': cutoff_ids,
            'selected_ids': [q['id'] for q in questions],
            'selection_uses_only': 'prior finish_reason=length and stable question-ID hash',
            'prior_calls_sha256': sha(prior_calls_path), 'original_questions_sha256': sha(split / 'questions.jsonl')}
            and runner.select_pilot(original, [{'id': q, 'samples': [{'attempts': [{'finish_reason': 'length'}]}]}
                                               for q in cutoff_ids]) == questions, 'reference-blind selection differs')
    require(manifest['task_order'] == [{'mode': a, 'id': q['id']} for a, q in runner.task_order(questions)], 'task order differs')
    runtime_source, runtime_study = Path(manifest['source_root']), Path(manifest['questions_path']).parent
    runtime_prior = Path(prior['prepared_root']).parent / 'runs/pilot'
    fixed = {str(runtime_source / 'research/v45-goal/source-freeze.json'): sha(freeze_path),
             str(runtime_source / 'research/v45-goal/candidate-config.json'): sha(config_path),
             str(runtime_prior / 'study.json'): sha(prior_path), str(runtime_prior / 'base/calls.jsonl'): sha(prior_calls_path),
             str(runtime_study.parents[1] / 'run_cutoff.py'): RUNNER_SHA,
             str(runtime_study.parents[1] / 'support/run_study.py'): sha(SUPPORT / 'run_study.py'),
             str(runtime_study.parents[1] / 'support/protocol.py'): sha(protocol_path),
             str(runtime_study / 'questions.jsonl'): sha(qpath), str(runtime_study / 'selection.json'): sha(selection_path)}
    require(before['fixed'] == fixed, 'protected fixed runtime inputs differ')
    configs = runner.paired_configs(cfg)
    require(set(manifest['arms']) == set(ARMS), 'foreign arms')
    files = [study / 'study.json', qpath, selection_path, Path(args.process_exit), code_path, prior_path, prior_calls_path,
             Path(__file__), runner_path, SUPPORT / 'run_study.py', protocol_path, SUPPORT / 'analyze_study.py',
             SUPPORT / 'analyze_corpus.py', freeze_path, config_path] + code_files
    runs, calls = {}, {}
    qids = {q['id'] for q in questions}
    for arm in ARMS:
        identity = manifest['arms'][arm]
        require(identity['config'] == configs[arm] and identity['wrapper_mode'] == 'base' and identity['pool_rows'] == 238
                and identity['pool_sha256'] == sha(source / 'src/plan/examples.jsonl'), 'arm config or original example pool differs')
        require(identity['run_id'] == pipeline_hash({'inputs': before, 'config': configs[arm], 'model': manifest['model'], 'mode': arm})
                and not identity['infrastructure_ids'], 'run identity differs or infrastructure IDs remain')
        for name in ('records', 'submission', 'calls'):
            path = study / arm / (name + '.jsonl')
            require(sha(path) == identity[name + '_sha256'], 'terminal artifact hash differs: ' + arm + '/' + name)
            files.append(path)
        records, predictions, audit = (rows(study / arm / (n + '.jsonl')) for n in ('records', 'submission', 'calls'))
        raw = (study / arm / 'records.jsonl').read_bytes().splitlines()
        require(len(records) == len(raw) == 20 and {r['id'] for r in records} == qids
                and identity['raw_record_sha256_by_id'] == {r['id']: hashlib.sha256(line).hexdigest() for r, line in zip(records, raw)},
                'raw record cohort or hashes differ')
        require(all(r['run_id'] == identity['run_id'] and r['data_version'] == '8:36' and not ({'gold', 'correct'} & set(r))
                    and r.get('status') in {'agree', 'all_failed', 'no_agreement', 'source_verified', 'source_plan'}
                    and not runner.shared.infrastructure(r) for r in records), 'foreign, labeled, nonterminal or failed record')
        require(identity['status_counts'] == dict(Counter(r['status'] for r in records)), 'record status counts differ')
        require(len(predictions) == 20 and {p['id']: p for p in predictions} == {
                r['id']: {'id': r['id'], **(r.get('prediction') or {'type': 'abstain'})} for r in records}, 'submission differs from records')
        require(len(audit) == sum(len(s['attempts']) for r in records for s in r['samples'])
                and all(c['mode'] == 'base' and c['question_id'] in qids and not c['call_error'] for c in audit), 'foreign or incomplete model audits')
        calls[arm], runs[arm] = audit, {'records': records, 'predictions': predictions}
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(source))
    import src
    require(Path(src.__file__).resolve().parent == source / 'src' and all(Path(m.__file__).resolve().is_relative_to(source / 'src')
            for n, m in list(sys.modules.items()) if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None)), 'wrong frozen source imported')
    exposure = check_audits(runs, calls, questions, cfg, source)
    scorer_path = source / 'scripts/score_public.py'
    require(sha(scorer_path) == SCORER_SHA and sha(source / 'src/evaluator.py') == EVALUATOR_SHA, 'wrong scorer')
    references_path = Path(args.references).resolve()
    require(not references_path.is_relative_to(split) and sha(references_path) == REFERENCE_SHA, 'wrong original selected TRAIN100 references')
    files += [references_path, scorer_path] + [source / 'src' / p for p in expected]
    files += [split / p for p in before['split']] + [prepared / p for p in before['prepared']]
    protected = {str(p.resolve()): sha(p) for p in files}
    # Reference content is first decoded after both arms, receipt, request and recovery gates.
    all_references = rows(references_path)
    require(len(all_references) == 100 and {r['id'] for r in all_references} == {q['id'] for q in original}, 'reference TRAIN100 cohort differs')
    references = [r for r in all_references if r['id'] in qids]
    require(len(references) == 20, 'selected reference cohort differs')
    spec = importlib.util.spec_from_file_location('cutoff_frozen_scorer', scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    require(Path(sys.modules['src.evaluator'].__file__).resolve() == source / 'src/evaluator.py', 'wrong evaluator imported')
    scores, details, telemetry = {}, {}, {}
    for arm in ARMS:
        score = scorer.compare(runs[arm]['predictions'], references, questions)
        details[arm], scores[arm] = {r['id']: r for r in score.pop('details')}, score
        telemetry[arm] = {'logical_calls': len(calls[arm]), 'cutoffs': sum(c['reply']['finish_reason'] == 'length' for c in calls[arm]),
                          'status_counts': manifest['arms'][arm]['status_counts'],
                          'actual_max_tokens_counts': dict(Counter(str(c['request']['kwargs']['max_tokens']) for c in calls[arm])),
                          'attempt_mode_counts': dict(Counter(a['mode'] for r in runs[arm]['records'] for s in r['samples'] for a in s['attempts']))}
        for field in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'latency_s'):
            known = [c['reply'][field] for c in calls[arm] if type(c['reply'].get(field)) in (int, float)]
            telemetry[arm][field] = round(sum(known), 6)
            telemetry[arm][field + '_missing'] = len(calls[arm]) - len(known)
    names = {1: 'C', -1: 'W', 0: 'A'}
    transitions = Counter(names[details['legacy'][q]['score']] + '->' + names[details['larger'][q]['score']] for q in qids)
    require({str(p.resolve()): sha(p) for p in files} == protected, 'analysis inputs changed')
    require(tree_hashes(source / 'src') == expected and tree_hashes(split) == before['split']
            and tree_hashes(prepared, exclude_locks=True) == before['prepared'], 'analysis input inventories changed')
    result = {'status': 'PASS_OFFLINE_MATCHED_ANALYSIS', 'study_kind': 'cutoff_larger', 'question_count': 20,
              'selected_ids': selection['selected_ids'], 'prior_cutoff_ids': cutoff_ids, 'scores': scores,
              'PA_delta': round(scores['larger']['all']['PA'] - scores['legacy']['all']['PA'], 6),
              'transitions_legacy_to_larger': dict(sorted(transitions.items())),
              'details': {arm: {qid: {k: v for k, v in row.items() if k not in {'prediction', 'reference'}}
                               for qid, row in records.items()} for arm, records in details.items()},
              'telemetry': telemetry,
              'larger_recovery_exposure': exposure, 'recovery_path_exercised': exposure['larger']['requests_8192'] > 0,
              'protected_unchanged': True, 'files_sha256': protected,
              'limits': ['Cutoff-enriched selected20 from historically seen TRAIN100; not public PA or unseen-business generalization.',
                         'One stochastic policy comparison with eight concurrent workers; paired task scheduling is not identical execution ordering.',
                         'Only cutoff_recovery changes between declared policies; original R0-238 and exactly two retrieved examples are retained.',
                         'Larger-policy completion does not establish recovery-path efficacy when actual context-fit/8192 exposure is zero.',
                         'Context evidence, when present, is pipeline-recorded served-tokenizer budgeting checked against actual request usage.']}
    out.mkdir(parents=True)
    (out / 'ANALYSIS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'scores': {a: scores[a]['all'] for a in ARMS}, 'PA_delta': result['PA_delta'],
                      'larger_recovery_exposure': exposure, 'out': str(out)}))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'study', 'split', 'prepared', 'references', 'process-exit', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--code-inputs', type=Path)
    prior_root = SUPPORT / 'runs/train100-v1/runs/pilot'
    parser.add_argument('--prior-study', type=Path, default=prior_root / 'study.json')
    parser.add_argument('--prior-calls', type=Path, default=prior_root / 'base/calls.jsonl')
    analyze(parser.parse_args())
