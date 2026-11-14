"""Score only complete matched studies; declarations are measured against private annotations."""
import argparse
from collections import Counter, defaultdict, deque
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zlib

FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
SCORER_SHA = 'dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3'
EVALUATOR_SHA = '957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77'
FIELDS = ('measure', 'output', 'grain', 'grouping', 'target_period', 'comparison_period')
QUESTION_FIELDS = ('id', 'business_id', 'question', 'as_of_date')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text())


def rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pipeline_hash(value, compact=False):
    options = {'separators': (',', ':')} if compact else {}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, **options).encode()).hexdigest()


def check_audits(runs, calls, questions, cfg, source):
    from protocol import _wrap, _envelope, _hash, _INSTRUCTION
    from src.agent.llm import strip_reasoning
    examples = rows(source / 'src/plan/examples.jsonl')
    originals = {q['id']: q for q in questions}
    require({c['question_id'] for c in calls['base']} == {c['question_id'] for c in calls['declaration']}, 'model-call question sets differ')
    first_base = {qid: next((c['request'] for c in calls['base'] if c['question_id'] == qid), None) for qid in originals}
    for arm in ('base', 'declaration'):
        pending = defaultdict(deque)
        for call in calls[arm]:
            pending[(call['question_id'], call['request']['kwargs']['seed'])].append(call)
        for record in runs[arm]['records']:
            qid = record['id']
            q = {k: record.get(k) for k in QUESTION_FIELDS}
            require(q == originals[qid] and record['question_hash'] == pipeline_hash(q, compact=True), 'record question identity differs')
            require([s['i'] for s in record['samples']] == list(range(len(record['samples']))), 'foreign sample sequence')
            for sample in record['samples']:
                i = sample['i']
                seed = zlib.crc32(f'{qid}|{i}'.encode())
                require(type(i) is int and 0 <= i < cfg['n_samples'] and sample['seed'] == seed, 'sample seed differs')
                require(len(sample['example_audit']) == cfg['n_examples'] == 2, 'sample must retrieve two original examples')
                for ordinal, example in enumerate(sample['example_audit'], 1):
                    index = example['row_index']
                    require(type(index) is int and 0 <= index < len(examples), 'foreign example index')
                    row = examples[index]
                    require(example['business_id'] == row['business_id'] != q['business_id']
                            and example['row_digest'] == pipeline_hash(row), 'foreign example identity')
                    require(first_base[qid] is not None and f"### Example {ordinal}\nQuestion: {row['question']}\nAs-of date: {row['as_of_date']}" in first_base[qid]['messages'][1]['content'], 'retrieved example absent from actual initial prompt')
                for position, attempt in enumerate(sample['attempts']):
                    require(pending[(qid, seed)], 'missing question/sample audit')
                    call = pending[(qid, seed)].popleft()
                    request, reply = deepcopy(call['request']), call['reply']
                    require(attempt['seed'] == seed and attempt['sample_index'] == i and attempt['attempt_index'] == position, 'foreign attempt identity')
                    base = first_base[qid]
                    require(base is not None, 'unmatched arm model call')
                    expected_schema = _wrap(base['messages'], base['kwargs'])[1]['response_format'] if arm == 'declaration' else base['kwargs']['response_format']
                    require(request['kwargs']['response_format'] == expected_schema, 'schema differs beyond declaration wrapping')
                    if arm == 'declaration':
                        suffix = '\n\n' + _INSTRUCTION
                        require(request['messages'][0]['role'] == 'system' and request['messages'][0]['content'].endswith(suffix), 'protocol instruction differs')
                        request['messages'][0]['content'] = request['messages'][0]['content'][:-len(suffix)]
                        errors = ['cutoff'] if reply.get('finish_reason') == 'length' else []
                        try:
                            declaration, plan = _envelope(reply['content'])
                        except (ValueError, TypeError, KeyError) as error:
                            errors.append(f'invalid_envelope: {error}')
                            declaration, plan = None, None
                        require(call['protocol_errors'] == errors and call['declaration'] == declaration
                                and call['plan_sha256'] == (_hash(plan) if plan is not None else None), 'raw declaration/envelope audit differs')
                    else:
                        try:
                            plan = json.loads(reply['content'])
                        except (ValueError, TypeError, KeyError):
                            plan = None
                        require(call['declaration'] is None and not call['protocol_errors']
                                and call['plan_sha256'] == (_hash(plan) if isinstance(plan, dict) else None), 'baseline raw plan audit differs')
                    require(strip_reasoning(reply['raw_content']) == reply['content'], 'raw reply differs from parsed content')
                    kwargs = {k: v for k, v in request['kwargs'].items() if k != 'response_format'}
                    require(kwargs == {'temperature': cfg['temperature'], 'max_tokens': cfg['max_tokens'], 'thinking': cfg['thinking'], 'seed': seed}, 'generation kwargs differ')
                    require(pipeline_hash(request['messages']) == attempt['message_hash']
                            and pipeline_hash(base['kwargs']['response_format']) == attempt['schema_hash'], 'request differs from pipeline telemetry')
                    if attempt.get('plan_hash') is not None:
                        require(pipeline_hash(plan) == attempt['plan_hash'], 'reply plan differs from executed plan')
                    if position == 0:
                        require(attempt['mode'] == 'initial' and request['messages'] == base['messages'], 'initial prompts differ between arms')
                    for field in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id'):
                        require(attempt.get(field) == reply.get(field), 'reply telemetry differs')
        require(not any(pending.values()), 'unmatched model call audits')


def declaration_metrics(calls, annotations):
    first = {}
    for call in calls:
        first.setdefault(call['question_id'], call)
    selected = {qid: c.get('declaration') for qid, c in first.items()}
    fields = {}
    for field in FIELDS:
        correct = sum(d is not None and d.get(field) == annotations[qid]['intended_declaration'][field]
                      for qid, d in selected.items())
        unknown = sum(d is None or d.get(field) in (None, 'unknown') for d in selected.values())
        fields[field] = {'n': len(selected), 'correct': correct, 'unknown_or_inapplicable': unknown}
    return {'scope': 'first model call per question; exact curated slot conventions, not arbitrary semantic equivalence',
            'questions_with_calls': len(selected), 'fields': fields,
            'all_six_match': sum(d == annotations[qid]['intended_declaration'] for qid, d in selected.items())}


def analyze(args):
    source, study, split, out = (Path(getattr(args, k)).resolve() for k in ('source', 'study', 'split', 'out'))
    require(not out.exists(), 'analysis output must be fresh')
    manifest = read(study / 'study.json')
    require({'status', 'inputs_unchanged', 'inference_finish', 'protected_before', 'protected_after', 'source_freeze_sha256',
             'config', 'config_sha256', 'model', 'questions_sha256', 'question_count', 'business_ids', 'arms'} <= set(manifest), 'partial study manifest')
    require(manifest.get('status') == 'COMPLETE' and manifest.get('inputs_unchanged')
            and manifest.get('inference_finish', {}).get('all_terminal_noninfra'), 'study incomplete, changed, or contains infrastructure failures')
    require(read(args.process_exit)['returncode'] == 0, 'actual worker exit is not zero')
    require(manifest['protected_before'] == manifest['protected_after'], 'protected inputs changed')
    freeze_path = source / 'research/v45-goal/source-freeze.json'
    require(sha(freeze_path) == manifest['source_freeze_sha256'] == FREEZE_SHA, 'wrong source freeze')
    freeze = read(freeze_path)
    config_path = source / 'research/v45-goal/candidate-config.json'
    cfg = read(config_path)
    require(sha(config_path) == manifest.get('config_sha256') == CONFIG_SHA and manifest.get('config') == cfg, 'frozen configuration differs')
    expected = {p.removeprefix('src/'): h for p, h in freeze.items() if p.startswith('src/')}
    require(len(expected) == 58 and manifest['protected_before']['source'] == expected, 'runtime source inventory differs')
    require(all(sha(source / 'src' / p) == h for p, h in expected.items()), 'local frozen source changed')
    require({p.relative_to(source / 'src').as_posix() for p in (source / 'src').rglob('*')
             if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'} == set(expected), 'local frozen source inventory changed')
    runtime_protocol = [h for p, h in manifest['protected_before']['fixed'].items() if Path(p).name == 'protocol.py']
    require(runtime_protocol == [sha(Path(__file__).with_name('protocol.py'))], 'runtime protocol differs from audited analyzer protocol')
    sys.path.insert(0, str(source))
    import src
    require(Path(src.__file__).resolve().parent == source / 'src' and all(
        Path(m.__file__).resolve().is_relative_to(source / 'src') for n, m in list(sys.modules.items())
        if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None)), 'wrong frozen source imported')
    qpath = split / 'questions.jsonl'
    require(sha(qpath) == manifest['questions_sha256'], 'cohort differs')
    questions = rows(qpath)
    require(all(set(q) == set(QUESTION_FIELDS) for q in questions), 'question fields differ')
    qids = {q['id'] for q in questions}
    require(len(qids) == len(questions) == manifest['question_count'], 'cohort identities differ')
    require(sorted({q['business_id'] for q in questions}) == manifest['business_ids'], 'business cohort differs')
    for name, h in manifest['protected_before']['split'].items():
        require(sha(split / name) == h, 'local source input differs: ' + name)
    require({p.relative_to(split).as_posix() for p in split.rglob('*') if p.is_file()} == set(manifest['protected_before']['split']), 'source input inventory changed')
    files = [study / 'study.json', qpath, Path(args.process_exit), Path(args.references), Path(args.annotations), Path(__file__)]
    runs, calls = {}, {}
    for arm in ('base', 'declaration'):
        identity = manifest['arms'][arm]
        require(identity['run_id'] == pipeline_hash({'inputs': manifest['protected_before'], 'config': cfg, 'model': manifest['model'], 'mode': arm}), 'run identity differs')
        require(not identity['infrastructure_ids'], 'terminal infrastructure IDs remain')
        for name, key in [('records.jsonl', 'records_sha256'), ('submission.jsonl', 'submission_sha256'), ('calls.jsonl', 'calls_sha256')]:
            path = study / arm / name
            require(sha(path) == identity[key], 'terminal artifact hash differs: ' + arm + '/' + name)
            files.append(path)
        records = rows(study / arm / 'records.jsonl')
        raw_lines = (study / arm / 'records.jsonl').read_bytes().splitlines()
        require(identity.get('raw_record_sha256_by_id') == {r['id']: hashlib.sha256(line).hexdigest() for r, line in zip(records, raw_lines)}, 'raw record hashes differ')
        require(len(records) == len(qids) and {r['id'] for r in records} == qids, 'record cohort incomplete')
        require(all(r['run_id'] == identity['run_id'] and r['data_version'] == '8:36' and 'gold' not in r and 'correct' not in r
                    and r.get('status') in {'agree', 'all_failed', 'no_agreement', 'source_verified', 'source_plan'}
                    and not r.get('retryable') and not any(s.get('status') == 'llm_error' for s in r['samples']) for r in records), 'foreign, labeled or failed record')
        require(identity['status_counts'] == dict(Counter(r['status'] for r in records)), 'record status counts differ')
        predictions = rows(study / arm / 'submission.jsonl')
        require(len(predictions) == len(qids) and {r['id']: r for r in predictions} ==
                {r['id']: {'id': r['id'], **(r.get('prediction') or {'type': 'abstain'})} for r in records}, 'submission differs from records')
        audit = rows(study / arm / 'calls.jsonl')
        require(len(audit) == sum(len(s['attempts']) for r in records for s in r['samples']), 'model call audit incomplete')
        for call in audit:
            require(call['mode'] == arm and call['question_id'] in qids and not call['call_error'], 'foreign or failed model call')
            require(call['request']['kwargs']['seed'] in {zlib.crc32(f"{call['question_id']}|{i}".encode()) for i in range(3)}, 'sample seed differs')
        calls[arm], runs[arm] = audit, {'records': records, 'predictions': predictions}
    check_audits(runs, calls, questions, cfg, source)
    scorer_path = source / 'scripts/score_public.py'
    require(sha(scorer_path) == SCORER_SHA and sha(source / 'src/evaluator.py') == EVALUATOR_SHA, 'wrong scorer')
    require(not any(Path(p).resolve().is_relative_to(split) for p in (args.references, args.annotations)), 'labels must remain outside inference split')
    # Reference content is first decoded after completeness, process exit, identity and audit checks.
    files += [config_path, scorer_path, Path(__file__).with_name('protocol.py')]
    files += [source / 'src' / p for p in expected] + [split / p for p in manifest['protected_before']['split']]
    protected = {str(p.resolve()): sha(p) for p in files}
    references, annotations = rows(args.references), rows(args.annotations)
    require(len(references) == len(annotations) == len(qids) and {r['id'] for r in references} ==
            {r['id'] for r in annotations} == qids, 'reference/annotation cohort differs')
    annotations = {r['id']: r for r in annotations}
    sys.path.insert(0, str(source))
    spec = importlib.util.spec_from_file_location('intent_frozen_scorer', scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    require(Path(sys.modules['src.evaluator'].__file__).resolve() == source / 'src/evaluator.py', 'wrong evaluator imported')
    details, scores, telemetry = {}, {}, {}
    for arm, run in runs.items():
        score = scorer.compare(run['predictions'], references, questions)
        details[arm] = {r['id']: r for r in score.pop('details')}
        scores[arm] = score
        audit = calls[arm]
        telemetry[arm] = {'logical_calls': len(audit), 'cutoffs': sum(c['reply'].get('finish_reason') == 'length' for c in audit),
            'protocol_error_calls': sum(bool(c['protocol_errors']) for c in audit),
            'noncutoff_protocol_error_calls': sum(bool(c['protocol_errors']) and c['reply'].get('finish_reason') != 'length' for c in audit)}
        for field in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens'):
            known = [c['reply'].get(field) for c in audit if type(c['reply'].get(field)) is int]
            telemetry[arm][field] = sum(known)
            telemetry[arm][field + '_missing'] = len(audit) - len(known)
    names = {1: 'C', -1: 'W', 0: 'A'}
    transitions = Counter(names[details['base'][q]['score']] + '->' + names[details['declaration'][q]['score']] for q in qids)
    families = defaultdict(lambda: {'base': [], 'declaration': []})
    for qid, annotation in annotations.items():
        for arm in runs:
            families[annotation['family']][arm].append(details[arm][qid]['score'])
    after = {str(p.resolve()): sha(p) for p in files}
    require(after == protected, 'analysis inputs changed')
    result = {'status': 'PASS_OFFLINE_MATCHED_ANALYSIS', 'scores': scores, 'telemetry': telemetry,
        'transitions_base_to_declaration': dict(sorted(transitions.items())),
        'PA_delta': round(scores['declaration']['all']['PA'] - scores['base']['all']['PA'], 6),
        'by_family': {f: {a: scorer.metrics(v) for a, v in arms.items()} for f, arms in families.items()},
        'declaration_precision': declaration_metrics(calls['declaration'], annotations), 'protected_unchanged': True,
        'files_sha256': protected,
        'limits': ['Synthetic pilot across three fictional businesses; not public PA or unseen-business generalization.',
            'One stochastic paired run; declaration schema and prompt both change, so this measures the complete protocol.',
            'Prefix serialization does not prove cognitive order while model thinking is enabled.',
            'Declarations are same-model hypotheses; no independent intent certificate or production rule is added.']}
    out.mkdir(parents=True)
    (out / 'ANALYSIS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'scores': {k: v['all'] for k, v in scores.items()}, 'PA_delta': result['PA_delta'], 'out': str(out)}))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'study', 'split', 'references', 'annotations', 'process-exit', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    analyze(parser.parse_args())
