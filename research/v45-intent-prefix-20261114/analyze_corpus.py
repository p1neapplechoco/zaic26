"""Blind, matched R0-238 versus R2-262 analysis with unchanged base protocol."""
import argparse
from collections import Counter, defaultdict, deque
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zlib

from analyze_study import (CONFIG_SHA, EVALUATOR_SHA, FREEZE_SHA, QUESTION_FIELDS,
                           SCORER_SHA, pipeline_hash, read, require, rows, sha)


ARMS = ('base', 'augmented')


def example_section(messages):
    require(len(messages) == 2 and [m['role'] for m in messages] == ['system', 'user'], 'foreign initial message structure')
    text = messages[1]['content']
    require(text.count('## Examples\n') == text.count('## Your task\n') == 1, 'ambiguous example section')
    start, end = text.index('## Examples\n'), text.index('## Your task\n')
    require(start < end and text[start-2:start] == text[end-2:end] == '\n\n', 'foreign example section boundaries')
    stripped = deepcopy(messages)
    stripped[1]['content'] = text[:start] + text[end:]
    return text[start:end-2], stripped


def load_pools(manifest, source, override):
    from run_study import check_augmented
    require(Path(sys.modules['run_study'].__file__).resolve() == Path(__file__).with_name('run_study.py').resolve(), 'foreign corpus validation helper')
    base_path = source / 'src/plan/examples.jsonl'
    augmented_path = Path(override).resolve() if override else Path(manifest['arms']['augmented']['examples_path'])
    paths = {'base': base_path, 'augmented': augmented_path}
    pools = {}
    require(set(manifest['arms']) == set(ARMS), 'foreign corpus arms')
    for arm, size in zip(ARMS, (238, 262)):
        identity = manifest['arms'][arm]
        require(identity.get('mode') == arm and identity.get('wrapper_mode') == 'base', 'corpus wrapper mode differs')
        require(Path(identity['examples_path']).is_absolute(), 'pool runtime path must be absolute')
        require(identity.get('pool_rows') == size and sha(paths[arm]) == identity.get('pool_sha256'), 'pool identity differs')
        pools[arm] = rows(paths[arm])
        require(len(pools[arm]) == size, 'pool row count differs')
    runtime_base = Path(manifest['source_root']) / 'src/plan/examples.jsonl'
    require(Path(manifest['arms']['base']['examples_path']) == runtime_base, 'baseline uses foreign examples')
    runtime_augmented = manifest['arms']['augmented']['examples_path']
    require(manifest['protected_before']['fixed'].get(runtime_augmented) == manifest['arms']['augmented']['pool_sha256'], 'augmented pool not runtime protected')
    require(augmented_path.read_bytes().startswith(base_path.read_bytes()) and pools['augmented'][:238] == pools['base'], 'original corpus byte prefix changed')
    require(all(set(r) == {'business_id', 'question', 'as_of_date', 'plan'} for r in pools['augmented'][238:]), 'teacher row fields differ')
    require(not ({r['business_id'] for r in pools['augmented']} & set(manifest['business_ids'])), 'example and target businesses overlap')
    check_augmented(pools['base'], pools['augmented'], manifest['business_ids'])
    return pools, list(paths.values())


def check_audits(runs, calls, questions, cfg, pools):
    from protocol import _hash
    from src.agent.llm import strip_reasoning
    from src.plan.prompt import decoder_ordered_plan
    originals = {q['id']: q for q in questions}
    first = {arm: {qid: next((c['request'] for c in calls[arm] if c['question_id'] == qid), None)
                   for qid in originals} for arm in ARMS}
    require({c['question_id'] for c in calls['base']} == {c['question_id'] for c in calls['augmented']}, 'model-call question sets differ')
    for qid in originals:
        if first['base'][qid] is not None:
            require(example_section(first['base'][qid]['messages'])[1] == example_section(first['augmented'][qid]['messages'])[1], 'initial prompts differ beyond example section')
            require(first['base'][qid]['kwargs']['response_format'] == first['augmented'][qid]['kwargs']['response_format'], 'initial schema differs between corpus arms')
    retrieval = {}
    for arm in ARMS:
        pending, selected = defaultdict(deque), Counter({qid: 0 for qid in originals})
        new_samples = 0
        for call in calls[arm]:
            pending[(call['question_id'], call['request']['kwargs']['seed'])].append(call)
        for record in runs[arm]['records']:
            qid = record['id']
            question = {k: record.get(k) for k in QUESTION_FIELDS}
            require(question == originals[qid] and record['question_hash'] == pipeline_hash(question, compact=True), 'record question identity differs')
            samples = record['samples']
            require(len(samples) <= cfg['n_samples'] and [s['i'] for s in samples] == list(range(len(samples))), 'foreign sample sequence')
            for sample in samples:
                i = sample['i']
                seed = zlib.crc32(f'{qid}|{i}'.encode())
                require(type(i) is int and sample['seed'] == seed, 'sample seed differs')
                require(len(sample['example_audit']) == cfg['n_examples'] == 2, 'sample must retrieve exactly two examples')
                rendered, count = [], 0
                for ordinal, example in enumerate(sample['example_audit'], 1):
                    index = example['row_index']
                    require(type(index) is int and 0 <= index < len(pools[arm]), 'foreign example index')
                    row = pools[arm][index]
                    require(example['business_id'] == row['business_id'] != question['business_id']
                            and example['row_digest'] == pipeline_hash(row), 'foreign example identity')
                    encoded = json.dumps(decoder_ordered_plan(row['plan'], extended_tools=cfg['extended_tools']), ensure_ascii=False, default=str)
                    rendered.append(f"### Example {ordinal}\nQuestion: {row['question']}\nAs-of date: {row['as_of_date']}\n```json\n{encoded}\n```")
                    count += index >= 238
                selected[qid] += count
                new_samples += count > 0
                base = first[arm][qid]
                require(base is not None and example_section(base['messages'])[0] == '## Examples\n\n' + '\n\n'.join(rendered), 'retrieved rows differ from actual initial prompt')
                for position, attempt in enumerate(sample['attempts']):
                    require(pending[(qid, seed)], 'missing question/sample audit')
                    call = pending[(qid, seed)].popleft()
                    request, reply = call['request'], call['reply']
                    require(attempt['seed'] == seed and attempt['sample_index'] == i and attempt['attempt_index'] == position, 'foreign attempt identity')
                    require(request['kwargs']['response_format'] == base['kwargs']['response_format'], 'sample schema differs')
                    kwargs = {k: v for k, v in request['kwargs'].items() if k != 'response_format'}
                    require(kwargs == {'temperature': cfg['temperature'], 'max_tokens': cfg['max_tokens'], 'thinking': cfg['thinking'], 'seed': seed}, 'generation kwargs differ')
                    require(pipeline_hash(request['messages']) == attempt['message_hash'] and pipeline_hash(request['kwargs']['response_format']) == attempt['schema_hash'], 'request differs from pipeline telemetry')
                    if position == 0:
                        require(attempt['mode'] == 'initial' and request['messages'] == base['messages'], 'sample initial prompt differs')
                    require(strip_reasoning(reply['raw_content']) == reply['content'], 'raw reply differs from parsed content')
                    try:
                        plan = json.loads(reply['content'])
                    except (ValueError, TypeError):
                        plan = None
                    require(call['declaration'] is None and not call['protocol_errors'] and call['plan_sha256'] == (_hash(plan) if isinstance(plan, dict) else None), 'baseline protocol audit differs')
                    if attempt.get('plan_hash') is not None:
                        require(pipeline_hash(plan) == attempt['plan_hash'], 'reply differs from executed plan')
                    usage = {k: v for k, v in reply.items() if 'token' in k or 'usage' in k or k in {'latency_s', 'request_id', 'finish_reason'}}
                    require(call['usage'] == usage, 'usage audit differs')
                    for field in ('finish_reason', 'prompt_tokens', 'completion_tokens', 'reasoning_tokens', 'request_id', 'latency_s'):
                        require(attempt.get(field) == reply.get(field), 'reply telemetry differs')
                    require(all(type(reply.get(k)) is int and reply[k] >= 0 for k in ('prompt_tokens', 'completion_tokens')), 'token accounting incomplete')
        require(not any(pending.values()), 'unmatched model call audits')
        retrieval[arm] = {'row_retrievals': sum(selected.values()), 'samples': new_samples,
                          'questions': sum(n > 0 for n in selected.values()), 'by_question': dict(sorted(selected.items()))}
    return retrieval


def analyze(args):
    source, study, split, out = (Path(getattr(args, k)).resolve() for k in ('source', 'study', 'split', 'out'))
    require(not out.exists(), 'analysis output must be fresh')
    require(Path(sys.modules['analyze_study'].__file__).resolve() == Path(__file__).with_name('analyze_study.py').resolve(), 'foreign analyzer helpers')
    manifest = read(study / 'study.json')
    require({'source_root', 'study_kind', 'status', 'inputs_unchanged', 'inference_finish', 'protected_before', 'protected_after',
             'source_freeze_sha256', 'config', 'config_sha256', 'model', 'questions_sha256', 'question_count', 'business_ids', 'arms'} <= set(manifest), 'partial corpus study manifest')
    require(manifest['study_kind'] == 'corpus' and manifest['status'] == 'COMPLETE' and manifest['inputs_unchanged']
            and manifest['inference_finish'].get('all_terminal_noninfra'), 'study incomplete, changed, or contains infrastructure failures')
    exit_code = read(args.process_exit)['returncode']
    require(type(exit_code) is int and exit_code == 0, 'actual worker exit is not zero')
    require(manifest['protected_before'] == manifest['protected_after'], 'protected inputs changed')
    freeze_path, config_path = source / 'research/v45-goal/source-freeze.json', source / 'research/v45-goal/candidate-config.json'
    require(sha(freeze_path) == manifest['source_freeze_sha256'] == FREEZE_SHA, 'wrong source freeze')
    cfg, freeze = read(config_path), read(freeze_path)
    require(sha(config_path) == manifest['config_sha256'] == CONFIG_SHA and manifest['config'] == cfg, 'frozen configuration differs')
    expected = {p.removeprefix('src/'): h for p, h in freeze.items() if p.startswith('src/')}
    require(len(expected) == 58 and manifest['protected_before']['source'] == expected, 'runtime source inventory differs')
    require(all(sha(source / 'src' / p) == h for p, h in expected.items()), 'local frozen source changed')
    require({p.relative_to(source / 'src').as_posix() for p in (source / 'src').rglob('*') if p.is_file()
             and '__pycache__' not in p.parts and p.suffix != '.pyc'} == set(expected), 'local frozen source inventory changed')
    protocol = Path(__file__).with_name('protocol.py')
    require([h for p, h in manifest['protected_before']['fixed'].items() if Path(p).name == 'protocol.py'] == [sha(protocol)], 'runtime protocol differs')
    sys.path.insert(0, str(source))
    import src
    require(Path(src.__file__).resolve().parent == source / 'src' and all(Path(m.__file__).resolve().is_relative_to(source / 'src')
            for n, m in list(sys.modules.items()) if (n == 'src' or n.startswith('src.')) and getattr(m, '__file__', None)), 'wrong frozen source imported')
    qpath = split / 'questions.jsonl'
    require(sha(qpath) == manifest['questions_sha256'], 'cohort differs')
    questions = rows(qpath)
    qids = {q['id'] for q in questions}
    require(all(set(q) == set(QUESTION_FIELDS) for q in questions) and len(qids) == len(questions) == manifest['question_count'], 'cohort identities differ')
    require(sorted({q['business_id'] for q in questions}) == manifest['business_ids'], 'business cohort differs')
    for name, pin in manifest['protected_before']['split'].items():
        require(sha(split / name) == pin, 'local source input differs: ' + name)
    require({p.relative_to(split).as_posix() for p in split.rglob('*') if p.is_file()} == set(manifest['protected_before']['split']), 'source input inventory changed')
    augmented_path = Path(getattr(args, 'examples', None) or manifest['arms']['augmented']['examples_path']).resolve()
    require(Path(args.references).resolve() not in {augmented_path, source / 'src/plan/examples.jsonl'}, 'references cannot be used as an example pool')
    pools, pool_paths = load_pools(manifest, source, augmented_path)
    files = [study / 'study.json', qpath, Path(args.process_exit), Path(__file__), config_path, freeze_path, protocol,
             Path(__file__).with_name('run_study.py'), Path(__file__).with_name('analyze_study.py')] + pool_paths
    runs, calls = {}, {}
    for arm in ARMS:
        identity = manifest['arms'][arm]
        require(identity['run_id'] == pipeline_hash({'inputs': manifest['protected_before'], 'config': cfg, 'model': manifest['model'], 'mode': arm}), 'run identity differs')
        require(not identity['infrastructure_ids'], 'terminal infrastructure IDs remain')
        for name in ('records', 'submission', 'calls'):
            path = study / arm / (name + '.jsonl')
            require(sha(path) == identity[name + '_sha256'], 'terminal artifact hash differs: ' + arm + '/' + name)
            files.append(path)
        records = rows(study / arm / 'records.jsonl')
        raw_lines = (study / arm / 'records.jsonl').read_bytes().splitlines()
        require(len(records) == len(raw_lines) and identity.get('raw_record_sha256_by_id') == {
            r['id']: hashlib.sha256(line).hexdigest() for r, line in zip(records, raw_lines)}, 'raw record hashes differ')
        require(len(records) == len(qids) and {r['id'] for r in records} == qids, 'record cohort incomplete')
        require(all(r['run_id'] == identity['run_id'] and r['data_version'] == '8:36' and not ({'gold', 'correct'} & set(r))
                    and r.get('status') in {'agree', 'all_failed', 'no_agreement', 'source_verified', 'source_plan'}
                    and not r.get('retryable') and not any(s.get('status') == 'llm_error' for s in r['samples']) for r in records), 'foreign, labeled or failed record')
        require(identity['status_counts'] == dict(Counter(r['status'] for r in records)), 'record status counts differ')
        predictions = rows(study / arm / 'submission.jsonl')
        require(len(predictions) == len(qids) and {p['id']: p for p in predictions} == {
            r['id']: {'id': r['id'], **(r.get('prediction') or {'type': 'abstain'})} for r in records}, 'submission differs from records')
        audit = rows(study / arm / 'calls.jsonl')
        require(len(audit) == sum(len(s['attempts']) for r in records for s in r['samples']), 'model call audit incomplete')
        require(all(c['mode'] == 'base' and c['question_id'] in qids and not c['call_error'] for c in audit), 'foreign or failed model call')
        calls[arm], runs[arm] = audit, {'records': records, 'predictions': predictions}
    retrieval = check_audits(runs, calls, questions, cfg, pools)
    scorer_path = source / 'scripts/score_public.py'
    require(sha(scorer_path) == SCORER_SHA and sha(source / 'src/evaluator.py') == EVALUATOR_SHA, 'wrong scorer')
    require(not Path(args.references).resolve().is_relative_to(split), 'labels must remain outside inference split')
    # TRAIN references are first opened only after both terminal arms and all audit gates.
    files += [Path(args.references), scorer_path] + [source / 'src' / p for p in expected] + [split / p for p in manifest['protected_before']['split']]
    protected = {str(p.resolve()): sha(p) for p in files}
    references = rows(args.references)
    require(len(references) == len(qids) and {r['id'] for r in references} == qids, 'reference cohort differs')
    spec = importlib.util.spec_from_file_location('intent_corpus_frozen_scorer', scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    require(Path(sys.modules['src.evaluator'].__file__).resolve() == source / 'src/evaluator.py', 'wrong evaluator imported')
    scores, details, telemetry = {}, {}, {}
    for arm in ARMS:
        score = scorer.compare(runs[arm]['predictions'], references, questions)
        details[arm], scores[arm] = {r['id']: r for r in score.pop('details')}, score
        telemetry[arm] = {'logical_calls': len(calls[arm]), 'cutoffs': sum(c['reply'].get('finish_reason') == 'length' for c in calls[arm])}
        for field in ('prompt_tokens', 'completion_tokens', 'reasoning_tokens'):
            known = [c['reply'].get(field) for c in calls[arm] if type(c['reply'].get(field)) is int]
            telemetry[arm][field] = sum(known)
            telemetry[arm][field + '_missing'] = len(calls[arm]) - len(known)
    names = {1: 'C', -1: 'W', 0: 'A'}
    transitions = Counter(names[details['base'][q]['score']] + '->' + names[details['augmented'][q]['score']] for q in qids)
    require({str(p.resolve()): sha(p) for p in files} == protected, 'analysis inputs changed')
    result = {'status': 'PASS_OFFLINE_MATCHED_ANALYSIS', 'study_kind': 'corpus', 'scores': scores, 'telemetry': telemetry,
              'PA_delta': round(scores['augmented']['all']['PA'] - scores['base']['all']['PA'], 6),
              'transitions_base_to_augmented': dict(sorted(transitions.items())), 'retrieval_new_rows': retrieval,
              'protected_unchanged': True, 'files_sha256': protected,
              'limits': ['One matched stochastic run with original R0-238 versus R2-262; both use the unchanged base protocol.',
                         'Only the selected cohort is scored; this is not public PA or unseen-business generalization.',
                         'Added fictional teachers are measured through actual retrieved rows, not assumed prompt exposure.']}
    out.mkdir(parents=True)
    (out / 'ANALYSIS.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'scores': {a: scores[a]['all'] for a in ARMS}, 'PA_delta': result['PA_delta'], 'out': str(out)}))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'study', 'split', 'references', 'process-exit', 'out'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--examples', type=Path, help='Local augmented-pool copy pinned to the runtime pool SHA256')
    analyze(parser.parse_args())
