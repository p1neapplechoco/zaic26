"""Score the V2 stock-argument TRAIN100 pair with the preserved V1 audit gates."""
import argparse
from collections import Counter, defaultdict, deque
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import zlib

HERE = Path(__file__).resolve().parent
SUPPORT = HERE.parent / 'v45-intent-prefix-20261114'
sys.path.insert(0, str(SUPPORT))
from analyze_study import (CONFIG_SHA, EVALUATOR_SHA, FREEZE_SHA, SCORER_SHA,
    QUESTION_FIELDS, pipeline_hash, read, require, rows, sha)
from analyze_corpus import example_section
from run_study import infrastructure, load_questions, tree_hashes

ARMS = ('baseline', 'candidate')
REFERENCE_SHA = '8fbf6ebd6b69efd47f77903a374f3f8b366663ec244159a50c8a799714d15d4b'
CANDIDATE_FREEZE_SHA = '50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe'
V1_FREEZE_SHA = '04f43c2f3dad467c4fc31d1fdeba0d57fbf25128e3c0a5d75a823ff61754f4b5'
RUN_FIELDS = ('arm', 'config', 'source', 'prepared', 'protected_before', 'questions_sha256',
              'example_pool_sha256', 'workers', 'reference_blind', 'model')


def verify_exit(root):
    code = read(root / 'worker-exit.json')['returncode']
    require(type(code) is int and code == 0, 'actual worker exit is not zero')
    state, exits = read(root / 'state.json'), read(root / 'arm-exits.json')
    require(state.get('phase') == 'COMPLETE' and state.get('model_service_cleaned_up') is True, 'worker state incomplete')
    require(set(exits) == set(ARMS) and all(type(exits[a].get('returncode')) is int
        and exits[a]['returncode'] == 0 for a in ARMS), 'actual arm exit is not zero')
    launch = read(root / 'worker-launch.json')
    require(launch['pid'] == read(root / 'worker-exit.json')['pid']
        and launch.get('credential_environment_present') is False, 'exit differs from launched worker')


def verify_archive(root, receipt_path):
    checkpoint, receipt = read(root / 'checkpoint.json'), read(receipt_path)
    require(checkpoint.get('actual_worker_exit_recorded') is True
        and checkpoint.get('questions_completed') == dict.fromkeys(ARMS, 100), 'checkpoint is not terminal100')
    require(receipt.get('status') == 'VERIFIED_ALL_ARCHIVE_MEMBERS'
        and re.fullmatch('[0-9a-f]{64}', receipt.get('archive_sha256', ''))
        and receipt.get('checkpoint_sha256') == sha(root / 'checkpoint.json')
        and receipt.get('files_sha256') == checkpoint['files_sha256'], 'all-member archive receipt differs')
    for name, expected in checkpoint['files_sha256'].items():
        path = Path(name)
        require(not path.is_absolute() and '..' not in path.parts and re.fullmatch('[0-9a-f]{64}', expected), 'unsafe archive member')
        local = root / path
        require(not local.is_symlink() and (not local.exists() or sha(local) == expected), 'extracted archive member changed: ' + name)
    return checkpoint['files_sha256']


def check_run_id(manifest):
    expected = pipeline_hash({k: manifest[k] for k in RUN_FIELDS})
    require(manifest['run_id'] == expected, 'run identity differs')
    return expected


def local_code_path(name):
    if name.startswith('support/'):
        return SUPPORT / name.removeprefix('support/')
    return HERE / {'gpu_lot_worker.py': 'gpu_lot_worker_v2.py', 'checkpoint.py': 'checkpoint_v2.py'}.get(name, name)


def verify_v2_derivation(derivation, freezes):
    allowed = {'src/plan/semantic.py', 'src/plan/compiler.py', 'src/plan/lot_stock.py',
               'src/plan/schema.py', 'src/plan/json_schema.py'}
    parent = {k: v for k, v in freezes['baseline'].items() if k.startswith('src/')}
    require(set(derivation['changes']) == allowed and derivation['parent_source_files'] == parent
        and derivation['source_files'] == freezes['candidate'] and derivation['semantic_version'] == 37
        and derivation['source_file_count'] == 59, 'candidate derivation differs')
    require({k for k, v in freezes['candidate'].items() if parent.get(k) != v} == allowed
        and all(c == {'parent_sha256': parent.get(k), 'candidate_sha256': freezes['candidate'][k]}
            for k, c in derivation['changes'].items()), 'candidate source change inventory differs')
    require(derivation.get('stock_argument_contract') == {'allowed_args': ['unit'],
        'parent_candidate_source_freeze_sha256': V1_FREEZE_SHA,
        'scope': 'stock_big runtime validation and core/extended constrained decoding'}, 'stock argument contract derivation differs')


def verify_model_identity(root):
    prior = SUPPORT / 'runs/native-pilot-v1'
    originals = {name: (SUPPORT if name == 'bootstrap.py' else prior) / name
        for name in ('release.json', 'predict.py', 'requirements.lock', 'bootstrap.py')}
    pins = read(root / 'runtime-inputs.json')
    require(set(pins) == set(originals) and all(pins[n] == sha(p) == sha(root / n)
        for n, p in originals.items()), 'runtime release/owner/bootstrap pins differ')
    release, ready, model = (read(root / n) for n in ('release.json', 'assets-ready.json', 'model-launch.json'))
    require(ready['model_revision'] == release['model_revision'] and ready['files'] == release['model_files']
        and model['served']['id'] == release['served_model_name'] and model['model_owner_sha256'] == pins['predict.py'],
        'verified assets or served identity differs from pinned model release')
    return list(originals.values())


def stock_plan(plan):
    if isinstance(plan, dict):
        return plan.get('measure') in {'stock', 'stock_big'} or any(stock_plan(v) for v in plan.values())
    return isinstance(plan, list) and any(stock_plan(v) for v in plan)


def source_profile_strata(questions, profile_changes, details, scorer):
    changed, businesses, result = set(profile_changes), {q['business_id'] for q in questions}, {}
    for name, selected in [('changed_profiles', changed), ('unchanged_profiles', businesses - changed)]:
        ids = sorted(q['id'] for q in questions if q['business_id'] in selected)
        scores = {a: scorer.metrics([details[a][q]['score'] for q in ids]) for a in ARMS}
        result[name] = {'business_ids': sorted(selected), 'question_ids': ids, 'scores': scores,
            'PA_delta': round(scores['candidate']['PA'] - scores['baseline']['PA'], 6) if ids else None,
            'score_changed_ids': [q for q in ids if details['baseline'][q]['score'] != details['candidate'][q]['score']]}
    return result


def audit_arm(records, calls, questions, cfg, source):
    from protocol import _hash
    from src.agent.llm import strip_reasoning
    from src.plan.prompt import decoder_ordered_plan
    examples, original = rows(source / 'src/plan/examples.jsonl'), {q['id']: q for q in questions}
    require(len(examples) == 238 and not ({r['business_id'] for r in examples}
        & {q['business_id'] for q in questions}), 'original pool differs or overlaps cohort')
    pending, exposed, accepted = defaultdict(deque), set(), set()
    for call in calls:
        require(call['mode'] == 'base' and call['question_id'] in original and not call['call_error'], 'foreign or failed model call')
        pending[(call['question_id'], call['request']['kwargs']['seed'])].append(call)
    for record in records:
        qid, samples = record['id'], record['samples']
        require({k: record.get(k) for k in QUESTION_FIELDS} == original[qid]
            and record['question_hash'] == pipeline_hash(original[qid], compact=True), 'record question identity differs')
        require(len(samples) <= cfg['n_samples'] and [s['i'] for s in samples] == list(range(len(samples))), 'foreign sample sequence')
        for sample in samples:
            i, attempts, rendered = sample['i'], sample['attempts'], []
            seed = zlib.crc32(f'{qid}|{i}'.encode())
            require(type(i) is int and sample['seed'] == seed, 'sample seed differs')
            require(len(sample['example_audit']) == cfg['n_examples'] == 2, 'example count differs')
            for ordinal, example in enumerate(sample['example_audit'], 1):
                index = example['row_index']
                require(type(index) is int and 0 <= index < 238, 'foreign example index')
                row = examples[index]
                require(example['business_id'] == row['business_id'] != record['business_id']
                    and example['row_digest'] == pipeline_hash(row), 'foreign example identity')
                encoded = json.dumps(decoder_ordered_plan(row['plan'], extended_tools=cfg['extended_tools']), ensure_ascii=False, default=str)
                rendered.append(f"### Example {ordinal}\nQuestion: {row['question']}\nAs-of date: {row['as_of_date']}\n```json\n{encoded}\n```")
            require(0 < len(attempts) <= cfg['max_repairs'] + 1, 'attempt sequence differs')
            base = pending[(qid, seed)][0]['request'] if pending[(qid, seed)] else None
            require(base and example_section(base['messages'])[0]
                == '## Examples\n\n' + '\n\n'.join(rendered), 'actual initial prompt differs')
            task = base['messages'][1]['content'].split('## Your task\n', 1)[1].split('\n\n## ', 1)[0]
            require(task == f"Question: {original[qid]['question']}\nAs-of date: {original[qid]['as_of_date']}", 'actual task/as-of differs')
            for position, attempt in enumerate(attempts):
                require(pending[(qid, seed)], 'missing question/sample audit')
                call = pending[(qid, seed)].popleft()
                request, reply = call['request'], call['reply']
                require(attempt['seed'] == seed and attempt['sample_index'] == i and attempt['attempt_index'] == position
                    and not attempt['call_error'] and attempt['cutoff_recovery'] == cfg['cutoff_recovery'], 'foreign attempt identity')
                require({k: v for k, v in request['kwargs'].items() if k != 'response_format'} == {
                    'temperature': cfg['temperature'], 'max_tokens': cfg['max_tokens'], 'thinking': cfg['thinking'], 'seed': seed}, 'generation kwargs differ')
                require(request['kwargs']['response_format'] == base['kwargs']['response_format']
                    and attempt['output_mode'] == 'json_schema' and attempt['requested_max_tokens'] == cfg['max_tokens']
                    and attempt['temperature'] == cfg['temperature'] and attempt['thinking'] == cfg['thinking'], 'generation/schema telemetry differs')
                require(attempt['mode'] == ('initial' if position == 0 else 'repair')
                    and pipeline_hash(request['messages']) == attempt['message_hash']
                    and pipeline_hash(request['kwargs']['response_format']) == attempt['schema_hash'], 'actual request differs from telemetry')
                require(strip_reasoning(reply['raw_content']) == reply['content'], 'raw reply differs from parsed content')
                try: plan = json.loads(reply['content'])
                except (ValueError, TypeError): plan = None
                require(call['declaration'] is None and not call['protocol_errors']
                    and call['plan_sha256'] == (_hash(plan) if isinstance(plan, dict) else None), 'raw plan audit differs')
                require(attempt.get('plan_hash') is None or pipeline_hash(plan) == attempt['plan_hash'], 'executed plan hash differs')
                usage = {k: v for k, v in reply.items() if 'token' in k or 'usage' in k or k in {'latency_s', 'request_id', 'finish_reason'}}
                require(call['usage'] == usage and all(attempt.get(k) == reply.get(k) for k in (
                    'finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id', 'latency_s')), 'usage telemetry differs')
                require(all(type(reply.get(k)) is int and reply[k] >= 0 for k in ('prompt_tokens', 'completion_tokens')), 'token accounting incomplete')
                if stock_plan(plan): exposed.add(qid)
            require(sample['messages'] == request['messages'], 'recorded final messages differ')
            if sample['status'] == 'answered' and sample.get('answer') is not None:
                require(sample['plans'][-1:] == [plan] and attempt.get('plan_hash') == pipeline_hash(plan), 'accepted plan differs from actual reply')
                if stock_plan(plan): accepted.add(qid)
        if stock_plan(record.get('source_plan', {}).get('plan')):
            exposed.add(qid)
            if record.get('source_plan', {}).get('answer') is not None: accepted.add(qid)
    require(not any(pending.values()), 'unmatched model call audits')
    return {'attempted_ids': sorted(exposed), 'accepted_ids': sorted(accepted), 'logical_calls': len(calls),
        'cutoffs': sum(c['reply'].get('finish_reason') == 'length' for c in calls),
        **{k: sum(c['reply'].get(k) or 0 for c in calls) for k in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens')}}


def analyze(args):
    root = Path(args.artifact_root).resolve()
    verify_exit(root)  # No reference file is touched before every gate below passes.
    source, split, out = (Path(getattr(args, k)).resolve() for k in ('source', 'split', 'out'))
    require(not out.exists(), 'analysis output must be fresh')
    members = verify_archive(root, args.archive_receipt) if args.archive_receipt else None
    code, restored, prepared = (read(root / n) for n in ('code-inputs.json', 'input-restore.json', 'candidate-prepare.json'))
    required_code = {'lot_stock.py', 'test_lot_stock.py', 'build_candidate.py', 'test_candidate.py', 'restore_inputs.py',
        'run_arm.py', 'gpu_lot_worker.py', 'launch.py', 'checkpoint.py', 'support/run_study.py', 'support/protocol.py', 'support/gpu_worker.py',
        'stock_arg_contract.py', 'test_stock_arg_contract.py'}
    require(set(code) == required_code, 'runtime code inventory differs')
    small = ['worker-exit.json', 'state.json', 'arm-exits.json', 'worker-launch.json', 'worker-finish.json',
        'code-inputs.json', 'input-restore.json', 'candidate-prepare.json', 'preparation-parity.json', 'model-launch.json', 'assets-ready.json',
        'runtime-inputs.json', 'release.json', 'predict.py', 'requirements.lock', 'bootstrap.py', 'stock-argument-contract.json']
    small += list(code) + ['candidate-source/' + n for n in ('source-freeze.json', 'DERIVATION.json')]
    small += [f'runs/{a}/{n}' for a in ARMS for n in ('study.json', 'records.jsonl', 'calls.jsonl', 'submission.jsonl')]
    require(members is None or all(members.get(n) == sha(root / n) for n in small), 'required artifact lacks verified archive binding')
    for name, expected in code.items():
        local = local_code_path(name)
        require(sha(root / name) == sha(local) == expected, 'runtime code pin differs: ' + name)
    require(sha(source / 'research/v45-goal/source-freeze.json') == FREEZE_SHA, 'wrong baseline freeze')
    candidate = root / 'candidate-source'
    require(sha(candidate / 'source-freeze.json') == CANDIDATE_FREEZE_SHA, 'wrong candidate freeze')
    freezes = {'baseline': read(source / 'research/v45-goal/source-freeze.json'), 'candidate': read(candidate / 'source-freeze.json')}
    derivation = read(candidate / 'DERIVATION.json')
    verify_v2_derivation(derivation, freezes)
    argument_receipt = read(root / 'stock-argument-contract.json')
    require(argument_receipt['source_freeze_sha256'] == CANDIDATE_FREEZE_SHA
        and argument_receipt['source_file_count'] == 59 and argument_receipt['semantic_version'] == 37
        and argument_receipt['changes'] == derivation['changes'], 'native stock argument receipt differs')
    questions = load_questions(split)
    require(len(questions) == 100 and tree_hashes(split) == restored['split_sha256'], 'blind TRAIN100 inputs differ')
    qids, businesses = {q['id'] for q in questions}, {q['business_id'] for q in questions}
    parity = read(root / 'preparation-parity.json')
    require(set(parity['normalized_tables']) == {f'{d}/{b}{s}.duckdb' for b in businesses
        for d, s in [('db', ''), ('sem', '.sem')]}, 'native table parity coverage differs')
    require(prepared['status'] == 'COMPLETE' and prepared['split'] == restored['split_sha256'], 'candidate preparation incomplete')
    model = read(root / 'model-launch.json')
    runtime_originals = verify_model_identity(root)
    require(model['assets_ready_sha256'] == sha(root / 'assets-ready.json')
        and model['pid'] > 0 and model['start_ticks'], 'model ownership receipt differs')
    cfg = read(source / 'research/v45-goal/candidate-config.json')
    require(sha(source / 'research/v45-goal/candidate-config.json') == CONFIG_SHA, 'wrong frozen config')
    sys.path.insert(0, str(source))
    import src
    require(Path(src.__file__).resolve().parent == source / 'src' and all(Path(m.__file__).resolve().is_relative_to(source)
        for n, m in list(sys.modules.items()) if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None)), 'foreign source import')
    runs, exposure, manifests, record_hashes = {}, {}, {}, {}
    protected_files = [p for p in root.rglob('*') if p.is_file() and p.suffix != '.duckdb' and '__pycache__' not in p.parts]
    for arm, local_source, version, count in [('baseline', source, '8:36', 58), ('candidate', candidate, '8:37', 59)]:
        manifest = read(root / 'runs' / arm / 'study.json')
        manifests[arm] = manifest
        before = manifest['protected_before']
        expected = {k.removeprefix('src/'): v for k, v in freezes[arm].items() if k.startswith('src/')}
        require(len(expected) == count and tree_hashes(local_source / 'src') == before['source'] == expected
            and before == manifest['protected_after'] and before['split'] == restored['split_sha256'], 'protected source/input/cache differs')
        require(members is None or arm != 'candidate' or all(members.get('candidate-source/src/' + n) == h
            for n, h in expected.items()), 'candidate source archive binding differs')
        cache = restored['baseline_prepared_sha256'] if arm == 'baseline' else prepared['prepared']
        require(before['prepared'] == cache and (arm != 'candidate' or prepared['source'] == expected), 'prepared cache manifest differs')
        require(all((members.get(arm + '-prepared/' + n) == h if members is not None else
            sha(root / (arm + '-prepared') / n) == h) for n, h in cache.items()) if arm == 'candidate' or members is None else True, 'prepared archive/cache hashes differ')
        require(manifest['status'] == 'COMPLETE' and not manifest.get('error') and not manifest['infrastructure_ids']
            and manifest['config'] == cfg and manifest['workers'] == 4 and manifest['reference_blind'] is True
            and manifest['questions_sha256'] == sha(split / 'questions.jsonl')
            and manifest['example_pool_sha256'] == sha(local_source / 'src/plan/examples.jsonl'), 'arm configuration/status differs')
        remote_root = Path(manifest['source']).parent
        require(Path(manifest['source']).name == ('source' if arm == 'baseline' else 'candidate-source')
            and Path(manifest['prepared']) == remote_root / (arm + '-prepared')
            and manifest['model'] == model['served'] and model['expected_model_root'] == str(remote_root / 'models/gemma')
            and 'vllm.entrypoints.cli.main' in model['argv'] and model['expected_model_root'] in model['argv'], 'arm paths/model differ')
        run_id = check_run_id(manifest)
        require(set(manifest['files_sha256']) == {'records.jsonl', 'calls.jsonl', 'submission.jsonl'}, 'terminal file inventory differs')
        for name, expected_hash in manifest['files_sha256'].items():
            require(sha(root / 'runs' / arm / name) == expected_hash, 'terminal file hash differs')
        records, predictions, calls = (rows(root / 'runs' / arm / (n + '.jsonl')) for n in ('records', 'submission', 'calls'))
        raw = (root / 'runs' / arm / 'records.jsonl').read_bytes().splitlines()
        require(len(raw) == len(records), 'raw record line count differs')
        record_hashes[arm] = {r['id']: hashlib.sha256(line).hexdigest() for r, line in zip(records, raw)}
        require(len(records) == len({r['id'] for r in records}) == 100 and {r['id'] for r in records} == qids
            and all(r['run_id'] == run_id and r['data_version'] == version and not ({'gold', 'correct'} & set(r))
            and r['status'] in {'agree', 'all_failed', 'no_agreement', 'source_verified', 'source_plan'} and not infrastructure(r) for r in records), 'record cohort/version/terminal status differs')
        require(len(predictions) == 100 and {p['id']: p for p in predictions} == {r['id']: {'id': r['id'],
            **(r.get('prediction') or {'type': 'abstain'})} for r in records}, 'submission differs from records')
        exposure[arm] = audit_arm(records, calls, questions, cfg, local_source)
        runs[arm] = {'records': records, 'predictions': predictions}
    require(manifests['baseline']['model'] == manifests['candidate']['model'], 'paired model differs')
    fallback_businesses = {b for b, p in parity['profile_changes'].items()
        if p['certificate']['status'] == 'available' and not p['old_stock_unreadable']}
    fallback_ids = sorted(q['id'] for q in questions if q['business_id'] in fallback_businesses
        and q['id'] in exposure['candidate']['accepted_ids'])
    scorer_path = source / 'scripts/score_public.py'
    require(sha(scorer_path) == SCORER_SHA and sha(source / 'src/evaluator.py') == EVALUATOR_SHA, 'wrong scorer')
    reference = Path(args.references).resolve()
    require(not reference.is_relative_to(split) and sha(reference) == REFERENCE_SHA, 'reference path/hash differs')
    protected_files += [source / 'research/v45-goal/source-freeze.json', source / 'research/v45-goal/candidate-config.json', scorer_path, reference, *runtime_originals]
    if args.archive_receipt: protected_files.append(Path(args.archive_receipt).resolve())
    protected = {str(p): sha(p) for p in protected_files}
    references = rows(reference)  # First reference decode, after exit, provenance, cache and actual-call gates.
    spec = importlib.util.spec_from_file_location('lot_pinned_scorer', scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    require(Path(sys.modules['src.evaluator'].__file__).resolve() == source / 'src/evaluator.py', 'foreign evaluator import')
    scores = {a: scorer.compare(runs[a]['predictions'], references, questions) for a in ARMS}
    details = {a: {r['id']: r for r in scores[a].pop('details')} for a in ARMS}
    controls = qids - set(exposure['baseline']['attempted_ids']) - set(exposure['candidate']['attempted_ids'])
    changed_controls = sorted(q for q in controls if details['baseline'][q]['prediction'] != details['candidate'][q]['prediction'])
    require({str(p): sha(p) for p in protected_files} == protected and sha(reference) == REFERENCE_SHA
        and tree_hashes(source / 'src') == manifests['baseline']['protected_before']['source']
        and tree_hashes(split) == restored['split_sha256'], 'analysis inputs changed')
    names = {1: 'C', 0: 'A', -1: 'W'}
    result = {'status': 'PASS_OFFLINE_MATCHED_ANALYSIS', 'candidate_version': 'lot-stock-v2-stock-arguments', 'question_count': 100, 'scores': scores,
        'PA_delta': round(scores['candidate']['all']['PA'] - scores['baseline']['all']['PA'], 6), 'stock_exposure': exposure,
        'source_profile_strata': source_profile_strata(questions, parity['profile_changes'], details, scorer),
        'strata_basis': 'pre-inference source-profile parity; independent of model stock attempts and labels',
        'transitions': dict(Counter(names[details['baseline'][q]['score']] + '->' + names[details['candidate'][q]['score']] for q in qids)),
        'negative_controls': {'n': len(controls), 'prediction_changed_ids': changed_controls,
            'scores': {a: scorer.metrics([details[a][q]['score'] for q in controls]) for a in ARMS}},
        'score_changed_ids': sorted(q for q in qids if details['baseline'][q]['score'] != details['candidate'][q]['score']),
        'candidate_lot_fallback_accepted_ids': fallback_ids, 'treatment_exercised': bool(fallback_ids), 'reference_sha256': REFERENCE_SHA,
        'files_sha256': protected, 'record_sha256_by_id': record_hashes,
        'limits': ['Historically seen TRAIN100; one stochastic paired run, not public PA or unseen-business validation.',
            'No lot-stock efficacy claim when accepted candidate stock exposure is zero.',
            'Recorded-lot inventory boundary excludes unrecorded opening inventory and external movements.']}
    out.mkdir(parents=True)
    (out / 'ANALYSIS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('artifact-root', 'source', 'split', 'references', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--archive-receipt', type=Path)
    result = analyze(parser.parse_args())
    print(json.dumps({k: result[k] for k in ('status', 'PA_delta', 'stock_exposure', 'treatment_exercised')}))
