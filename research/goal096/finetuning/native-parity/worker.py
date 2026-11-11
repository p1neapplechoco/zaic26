#!/usr/bin/env python3
"""Replay V48 sources natively; compare CPU tokens or explicitly re-export them."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict
import hashlib
import importlib.metadata
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import re
import sys

FREEZE = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'
CPU_MANIFEST = '0fd11fec657692d21953a60236f61b65ad7560f0c9c6ddb8b59457235992958c'
POOL = 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
sys.dont_write_bytecode = True


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), default=str).encode()).hexdigest()


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_json(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, default=str)
        stream.write('\n')


def write_rows(path, values):
    with path.open('x') as stream:
        for value in values:
            stream.write(json.dumps(value, ensure_ascii=False, default=str) + '\n')


def fresh(path):
    require(not path.exists() and not path.is_symlink(), 'fresh_destination:' + str(path))


def verify_inventory(root, expected):
    require(root.is_dir() and not root.is_symlink(), 'source_inventory_directory')
    actual = {}
    for path in root.rglob('*'):
        require(not path.is_symlink(), 'source_inventory_symlink')
        require(path.is_file() or path.is_dir(), 'source_inventory_nonregular')
        if path.is_file():
            actual[path.relative_to(root).as_posix()] = sha(path)
    require(actual == expected, 'source_inventory_changed:' + str(root))


def sections(messages):
    user = next(m['content'] for m in messages if m['role'] == 'user')
    pairs = re.split(r'(?m)^## ', user)
    return {part.split('\n', 1)[0]: part.split('\n', 1)[1].strip() if '\n' in part else ''
            for part in pairs[1:]}


def compare_context(cpu, native):
    a, b = sections(cpu['messages']), sections(native['messages'])
    candidate_a, candidate_b = a.get('Name candidates', ''), b.get('Name candidates', '')
    result = {name + '_exact': a.get(key) == b.get(key) for name, key in
              [('rendered_profile', 'Business profile'), ('candidates', 'Name candidates'),
               ('examples', 'Examples'), ('intent', 'Established intent evidence')]}
    result.update(messages_exact=cpu['messages'] == native['messages'],
        response_format_exact=cpu['response_format'] == native['response_format'],
        candidate_membership_equal=Counter(candidate_a.splitlines()) == Counter(candidate_b.splitlines()),
        native_prefix_exact=cpu['input_ids'][:cpu['prompt_tokens']] == native['input_ids'][:native['prompt_tokens']],
        tokens_exact=cpu['input_ids'] == native['input_ids'], labels_exact=cpu['labels'] == native['labels'],
        attention_mask_exact=cpu['attention_mask'] == native['attention_mask'],
        target_json_exact=cpu['target_json'] == native['target_json'])
    result['candidate_order_only'] = not result['candidates_exact'] and result['candidate_membership_equal']
    result['exact_context_and_token_parity'] = all(result[k] for k in
        ['rendered_profile_exact', 'candidates_exact', 'examples_exact', 'intent_exact', 'messages_exact',
         'response_format_exact', 'native_prefix_exact', 'tokens_exact', 'labels_exact', 'attention_mask_exact', 'target_json_exact'])
    if not result['rendered_profile_exact']:
        try:
            pa, pb = json.loads(a['Business profile']), json.loads(b['Business profile'])
            result['changed_profile_keys'] = sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))
        except (KeyError, ValueError):
            result['changed_profile_keys'] = ['unparsed_profile']
    return result


def pipeline_validation_ids(targets):
    return [r['teacher_id'] for r in targets if r['split'] == 'validation']


def training_eligible(summary):
    return (summary['all_247_targets_terminal'] and summary['source_typed_execution_matches'] == 247
        and summary['request_source_gate_decisions_match_CPU'] and summary['quarantine_unchanged']
        and summary['teacher_loss_counts'] == {'train': 153, 'validation': 93}
        and summary['pipeline_validation_denominator'] == 94 and summary['native_export_rows_roundtrip_verified']
        and summary['input_pins_unchanged'] and summary['derivation'] == 'explicit_native_reexport')


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def gate_decisions(certificates, intent_findings, scope):
    facts = [{k: c[k] for k in ('fact', 'decision', 'reason', 'question_matches') if k in c} for c in certificates]
    return dict(source_facts=sorted(facts, key=digest),
                intent_contradictions=sorted([f for f in intent_findings if f.get('state') == 'contradiction'], key=digest),
                scope_findings=sorted(scope, key=digest))


def check_inputs(args):
    manifest_path = args.bundle / 'manifest.json'
    require(sha(manifest_path) == args.bundle_manifest_sha256, 'bundle_manifest_pin')
    bundle = json.loads(manifest_path.read_text())
    verify_inventory(args.bundle, {**bundle['files'], 'manifest.json': args.bundle_manifest_sha256})
    control = json.loads((args.bundle / 'controls.json').read_text())
    require(control['source_freeze_sha256'] == FREEZE and control['cpu_dataset_manifest_sha256'] == CPU_MANIFEST
            and control['retrieval_pool_sha256'] == POOL and control['model_revision'] == REVISION, 'control_pins')
    freeze = args.source_root / 'research/v48-goal/source-freeze.json'
    require(sha(freeze) == FREEZE, 'V48_source_freeze_pin')
    for name, pin in control['source_files'].items():
        require(name.startswith('src/') and sha(args.source_root / name) == pin, 'V48_source_pin:' + name)
    require(len(control['source_files']) == 58, 'source58_count')
    require(sha(args.source_root / 'research/v48-goal/candidate-config.json') == control['config_sha256'], 'config_pin')
    require(sha(args.cpu_dataset / 'manifest.json') == CPU_MANIFEST, 'CPU_dataset_manifest_pin')
    cpu_manifest = json.loads((args.cpu_dataset / 'manifest.json').read_text())
    verify_inventory(args.cpu_dataset, {**cpu_manifest['files'], 'manifest.json': CPU_MANIFEST})
    for name, pin in control['tokenizer'].items():
        require(sha(args.tokenizer_root / name) == pin, 'tokenizer_pin:' + name)
    for biz, record in control['DEV_sources'].items():
        verify_inventory(args.dev_split / 'data' / biz, record['physical_file_sha256'])
    require(sha(args.dev_split / 'rulebook.md') == control['DEV_policy_sha256']
            and sha(args.dev_split / 'calendar.csv') == control['DEV_calendar_sha256'], 'DEV_policy_calendar_pin')
    # Source restore contains exactly the93 approved files, no question/answer files.
    expected_dev = {'calendar.csv': control['DEV_calendar_sha256'], 'rulebook.md': control['DEV_policy_sha256']}
    expected_dev.update({'data/' + biz + '/' + name: pin for biz, record in control['DEV_sources'].items()
                         for name, pin in record['physical_file_sha256'].items()})
    require(len(expected_dev) == 93, 'DEV93_count')
    verify_inventory(args.dev_split, expected_dev)
    targets = rows(args.bundle / 'targets.jsonl')
    require(len(targets) == len({r['teacher_id'] for r in targets}) == 247, 'target247_identity')
    require(len(pipeline_validation_ids(targets)) == 94, 'pipeline_validation_denominator')
    cpu_rows = rows(args.cpu_dataset / 'train.jsonl') + rows(args.cpu_dataset / 'validation.jsonl')
    cpu = {r['teacher_id']: r for r in cpu_rows}
    cpu.update({r['teacher_id']: r for r in rows(args.bundle / 'CPU-quarantine-context.jsonl')})
    require(set(cpu) == {r['teacher_id'] for r in targets} and len(cpu_rows) == 246, 'CPU_all247_contexts')
    pool = rows(args.cpu_dataset / 'retrieval.train.jsonl')
    require(sha(args.cpu_dataset / 'retrieval.train.jsonl') == POOL and len(pool) == 153, 'pool153_pin')
    train = [r for r in targets if r['split'] == 'train']
    require(pool == [{k: r[k] for k in ('business_id', 'question', 'as_of_date', 'plan')} for r in train], 'fixed_pool_target_binding')
    reserved = rows(args.bundle / 'reserved-validation-contexts.jsonl')
    context = lambda r: (r['business_id'], r['question'], r['as_of_date'])
    require(not {context(r) for r in pool} & {context(r) for r in reserved}, 'validation_in_demonstrations')
    return control, targets, cpu, pool


def build_context(job):
    source_root, biz, split, work, pins = job
    sys.path.insert(0, str(source_root))
    import src
    require(Path(src.__file__).resolve().parent == source_root / 'src', 'wrong_production_import')
    from src.agent.data_layer import CACHE_VERSION, build_business_db
    from src.plan.semantic import SEM_VERSION, build_semantic
    require((CACHE_VERSION, SEM_VERSION) == (8, 36), 'native_CACHE8_SEM36_required')
    source = split / 'data' / biz
    verify_inventory(source, pins)
    raw = build_business_db(source, work / 'raw', split / 'calendar.csv')
    sem = build_semantic(biz, raw, (source / 'README.md').read_text(), work / 'semantic', llm=None)
    require(sem.status == 'ok', 'native_semantic_failure:' + biz)
    verify_inventory(source, pins)
    print('fresh_native_context', biz, flush=True)
    return biz, str(raw), str(work / 'semantic'), dict(profile_sha256=digest(sem.profile),
        raw_db_sha256=sha(raw), semantic_db_sha256=sha(sem.path),
        semantic_json_sha256=sha(work / 'semantic' / (biz + '.semantic.json')),
        CACHE_VERSION=8, SEM_VERSION=36, model_calls=0, fresh_rebuild=True)


def run(args):
    control, targets, cpu, pool_rows = check_inputs(args)
    if args.check_inputs:
        print(json.dumps({'checked': True, 'targets': 247, 'pipeline_validation': 94,
                          'source_freeze_sha256': FREEZE, 'model_calls': 0}))
        return
    require(importlib.metadata.version('duckdb') == '1.5.4', 'native_DuckDB1.5.4_required')
    for path in (args.work, args.output, args.reexport):
        if path is not None:
            fresh(path)
            for input_path in (args.bundle, args.cpu_dataset, args.dev_split, args.source_root):
                require(not path.resolve().is_relative_to(input_path.resolve()), 'output_inside_immutable_input')
    args.work.mkdir(parents=True)
    args.output.mkdir(parents=True)
    os.environ['HF_HUB_OFFLINE'] = '1'
    os.environ['TRANSFORMERS_OFFLINE'] = '1'
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    helpers = load_module(args.bundle / 'helpers/export_initial_plans.py', 'native_initial_context_helper')
    runner = load_module(args.bundle / 'helpers/runner.py', 'native_row_validator')
    # The historical helper adds a checkout path; restore the frozen V48 precedence.
    sys.path.insert(0, str(args.source_root))
    import src
    require(Path(src.__file__).resolve().parent == args.source_root / 'src', 'wrong_production_import')
    from src.plan.pipeline import PlanPipeline, PlanConfig
    from src.plan.examples import ExamplePool
    from src.plan.engine import evaluate
    from src.plan.intent import check_intent, walk_plans
    from src.plan.schema import validate
    from src.plan.json_schema import validate_surface, decoder_ordered_plan
    from src.plan.scope import check_scope
    from src.plan.source_facts import RATING_FACTS
    from jsonschema.validators import validator_for
    cfg, pool = PlanConfig(**control['config']), ExamplePool(pool_rows)
    jobs = [(args.source_root, biz, args.dev_split, args.work / 'DEV', record['physical_file_sha256'])
            for biz, record in control['DEV_sources'].items()]
    for biz, record in control['fictional_sources'].items():
        split = args.bundle / 'fictional' / biz
        jobs.append((args.source_root, biz, split, args.work / biz, record['physical_file_sha256']))
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context('spawn')) as executor:
        built = list(executor.map(build_context, jobs))
    pipes = {}
    for biz, raw, sem_dir, _ in built:
        split = args.dev_split if biz in control['DEV_sources'] else args.bundle / 'fictional' / biz
        pipes[biz] = PlanPipeline(split, {biz: Path(raw)}, Path(sem_dir), None, pool)
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(args.tokenizer_root, local_files_only=True)
    expected_ids = {digest({k: r[k] for k in ('business_id', 'question', 'as_of_date', 'plan')}): r['teacher_id']
                    for r in targets if r['split'] == 'train'}
    validators, records, generated, quarantine, references = {}, [], {'train': [], 'validation': []}, [], []
    for target in targets:
        tid = target['teacher_id']
        record = dict(teacher_id=tid, split=target['split'], cpu_status=target['cpu_status'],
                      target_plan_sha256=digest(target['plan']), status='pending')
        try:
            pipe = pipes[target['business_id']]
            sem, names = pipe._sem_names(target['business_id'])
            q = {**{k: target[k] for k in ('business_id', 'question', 'as_of_date')}, 'id': tid}
            messages, response, audit, (examples, intent, enabled, fields) = helpers.initial_context(pipe, q, cfg)
            selected = [expected_ids[digest(e)] for e in examples]
            require(tid not in selected and all(e['business_id'] != target['business_id'] for e in examples), 'self_retrieval')
            certs = pipe._source_preflight(q)
            findings = check_intent(target['plan'], intent, as_of=target['as_of_date'], calendar=pipe.cal)
            scope = check_scope(target['plan'], target['question'], names, deterministic_intent=intent)
            decisions = gate_decisions(certs, findings, scope)
            direct = pipe._execute_source_plan(q, cfg, intent, certs)
            direct_result = bool(direct and 'answer' in direct)
            record['request_source_gate_decisions_match_CPU'] = decisions == target['cpu_gate_decisions']
            record['deterministic_source_plan_branch_matches_CPU'] = direct_result == cpu[tid]['provenance']['deterministic_branch_replayed_with_result']
            record['native_gate_decisions'] = decisions
            record['native_source_certificates'] = certs
            failures = []
            try:
                validate(target['plan'], enabled, pipe.comparisons, fields=fields)
                validate_surface(target['plan'], True, profile=sem.profile)
                key = digest(response)
                if key not in validators:
                    cls = validator_for(response['json_schema']['schema'])
                    cls.check_schema(response['json_schema']['schema'])
                    validators[key] = cls(response['json_schema']['schema'])
                validators[key].validate(decoder_ordered_plan(target['plan'], extended_tools=True))
            except Exception as error:
                failures.append('schema:' + type(error).__name__ + ':' + str(error)[:160])
            if any(c.get('decision') == 'absent' for c in certs):
                failures.append('current_source_preflight_absent')
            if decisions['intent_contradictions']:
                failures.append('current_intent_contradiction')
            if scope:
                failures.append('current_scope_contradiction')
            if any(c.get('fact') in RATING_FACTS and c.get('question_matches') is True for c in certs) and any('measure' in leaf for _, leaf in walk_plans(target['plan'])):
                failures.append('missing_rating_dependency')
            # Execute every unchanged target separately from eligibility, including the known false-absence quarantine.
            actual = evaluate(target['plan'], sem, names, target['as_of_date'], pipe.cal)
            record['source_execution'] = actual
            record['source_typed_execution_matches'] = digest(actual) == target['expected_execution_sha256']
            if not record['source_typed_execution_matches']:
                failures.append('source_execution_drift')
            encoded = helpers.encode_target(tokenizer, messages, target['plan'], 16384)
            row = dict(teacher_id=tid, business_id=target['business_id'], split=target['split'],
                       messages=messages, response_format=response, **encoded,
                       provenance={**deepcopy(cpu[tid]['provenance']), 'origin': 'reconstructed_native_initial_context_not_observed_trajectory',
                           'profile_sha256': digest(sem.profile), 'prompt_sha256': digest(messages),
                           'response_format_sha256': digest(response), 'retrieved_teacher_ids': selected,
                           'retrieval': audit, 'source_freeze_sha256': FREEZE,
                           'deterministic_branch_replayed_with_result': direct_result,
                           'CPU_parent_dataset_manifest_sha256': CPU_MANIFEST,
                           'model_calls': 0, 'thinking': True})
            runner.validate_row(row, tokenizer, 16384)
            record['context_comparison'] = compare_context(cpu[tid], row)
            record['retrieved_teacher_ids_match_CPU'] = selected == cpu[tid]['provenance']['retrieved_teacher_ids']
            record['native_profile_sha256'] = digest(sem.profile)
            record['CPU_profile_sha256'] = cpu[tid]['provenance']['profile_sha256']
            if target['cpu_status'] == 'quarantine':
                record['status'] = 'quarantine'
                record['reasons'] = failures or ['CPU_quarantine_preserved_native_status_changed']
            elif failures:
                record['status'] = 'quarantine'
                record['reasons'] = failures
            else:
                record['status'] = 'accepted'
                generated[target['split']].append(row)
            if target['split'] == 'validation':
                references.append({'id': tid, **actual})
        except Exception as error:
            record.update(status='quarantine', reasons=['native_replay_error:' + type(error).__name__ + ':' + str(error)[:300]])
        if record['status'] == 'quarantine':
            quarantine.append({k: record[k] for k in ('teacher_id', 'split', 'status', 'reasons')})
        records.append(record)
        print('native_target', tid, record['status'], flush=True)
    check_inputs(args)  # Exact source, tokenizer, corpus, target and CPU bytes remain unchanged.
    write_rows(args.output / 'replay-records.jsonl', records)
    write_json(args.output / 'contexts.json', {biz: receipt for biz, _, _, receipt in built})
    summary = dict(status='native_replay_completed', source_freeze_sha256=FREEZE,
        model_revision=REVISION, tokenizer=control['tokenizer'], retrieval_pool_sha256=POOL,
        cpu_dataset_manifest_sha256=CPU_MANIFEST, dataset_manifest_sha256=None,
        native_runtime={k: importlib.metadata.version(k) for k in ('duckdb', 'pandas', 'transformers', 'tokenizers')},
        all_247_targets_terminal=len(records) == 247,
        source_typed_execution_matches=sum(r.get('source_typed_execution_matches') is True for r in records),
        request_source_gate_decisions_match_CPU=all(r.get('request_source_gate_decisions_match_CPU') is True
            and r.get('deterministic_source_plan_branch_matches_CPU') is True for r in records),
        quarantine_unchanged={r['teacher_id'] for r in quarantine} == {t['teacher_id'] for t in targets if t['cpu_status'] == 'quarantine'},
        teacher_loss_counts={s: len(v) for s, v in generated.items()}, pipeline_validation_denominator=94,
        CPU_exact_context_and_token_parity=all(r.get('context_comparison', {}).get('exact_context_and_token_parity') is True for r in records),
        comparison_counts=dict(Counter(key for r in records for key, value in r.get('context_comparison', {}).items()
                                      if key.endswith('_exact') and value is False)),
        native_export_rows_roundtrip_verified=False, input_pins_unchanged=True,
        derivation='comparison_only', model_calls=0, optimizer_steps=0,
        worker_sha256=sha(Path(__file__)), bundle_manifest_sha256=args.bundle_manifest_sha256,
        native_export=None)
    if args.reexport is not None:
        args.reexport.mkdir(parents=True)
        for split, values in generated.items():
            write_rows(args.reexport / (split + '.jsonl'), values)
        write_json(args.reexport / 'quarantine.json', quarantine)
        write_rows(args.reexport / 'evaluation-validation.jsonl', [t for t in targets if t['split'] == 'validation'])
        write_rows(args.reexport / 'validation-reference.jsonl', references)
        (args.reexport / 'retrieval.train.jsonl').write_bytes((args.cpu_dataset / 'retrieval.train.jsonl').read_bytes())
        manifest = dict(status='explicit_native_reexport_no_training', source_freeze_sha256=FREEZE,
            model_revision=REVISION, tokenizer=control['tokenizer'], retrieval_pool_sha256=POOL,
            cpu_parent_dataset_manifest_sha256=CPU_MANIFEST, validation_excluded_from_demonstrations=True,
            config_sha256=control['config_sha256'], source_files=control['source_files'],
            max_length=16384, train=len(generated['train']), validation=len(generated['validation']),
            quarantined=len(quarantine), pipeline_validation_denominator=94,
            native_runtime=summary['native_runtime'], model_calls=0, optimizer_steps=0,
            files={p.name: sha(p) for p in args.reexport.iterdir() if p.is_file()})
        write_json(args.reexport / 'manifest.json', manifest)
        expected = dict(dataset_manifest_sha256=sha(args.reexport / 'manifest.json'), source_freeze_sha256=FREEZE,
                        retrieval_pool_sha256=POOL, model_revision=REVISION, tokenizer=control['tokenizer'], max_length=16384)
        runner.load_dataset(args.reexport, expected, tokenizer)
        summary.update(dataset_manifest_sha256=expected['dataset_manifest_sha256'],
                       native_export_rows_roundtrip_verified=True, derivation='explicit_native_reexport',
                       native_export=str(args.reexport))
        if training_eligible(summary):
            summary['status'] = 'native_context_export_verified'
    summary['files'] = {p.name: sha(p) for p in args.output.iterdir() if p.is_file()}
    write_json(args.output / 'summary.json', summary)
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('bundle', 'source-root', 'dev-split', 'cpu-dataset', 'tokenizer-root', 'work', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--bundle-manifest-sha256', required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--reexport', type=Path, help='Explicit fresh native dataset destination; never overwrite CPU tokens')
    parser.add_argument('--check-inputs', action='store_true')
    args = parser.parse_args()
    for name in ('bundle', 'source_root', 'dev_split', 'cpu_dataset', 'tokenizer_root', 'work', 'output', 'reexport'):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).resolve())
    require(1 <= args.workers <= 8, 'workers_1_to_8')
    run(args)


if __name__ == '__main__':
    main()
