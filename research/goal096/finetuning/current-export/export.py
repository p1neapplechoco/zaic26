#!/usr/bin/env python3
"""V48 initial-context planner targets; offline CPU replay, no model or training."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
FROZEN = ROOT / 'research/goal096/frozen-v48'
DEV = ROOT / 'research/goal096/dev-certification'
TEACHING = ROOT / 'research/goal096/teaching'
FREEZE_SHA = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
HELPER_SHA = 'e40f8b2dc655cb1e0053536b1497f9b0c3536a6e22c0af512906e38b14a60685'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FROZEN))
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
os.environ['CUDA_VISIBLE_DEVICES'] = ''

from research.goal096.finetuning import export_initial_plans as helpers
from research.goal096.finetuning.pilot_runner import data_gate
from research.goal096.finetuning.pilot_runner.runner import validate_row as validate_token_row

# The historical helper adds the checkout to sys.path; production must resolve to V48.
sys.path.insert(0, str(FROZEN))

initial_context = helpers.initial_context
encode_target = helpers.encode_target
TOKENIZER = helpers.TOKENIZER
TOKENIZER_PINS = helpers.TOKENIZER_PINS
sha = helpers.sha
digest = helpers.digest
require = helpers.require
project = helpers.retrieval_row
read_rows = helpers.read_rows
has_answer_fields = helpers.has_answer_fields


def verify_files(base, pins):
    for name, pin in pins.items():
        path = base / name
        require(path.is_file() and not path.is_symlink() and sha(path) == pin, 'source_pin:' + name)


def teacher_id(row):
    return row.get('teacher_id') or row['question_id']


def question(row):
    return {**{k: row[k] for k in ('business_id', 'question', 'as_of_date')}, 'id': teacher_id(row)}


def key(row):
    return row['business_id'], row['question'], row['as_of_date']


def check_pool(train, reserved, pool):
    data_gate.check_isolation(train, reserved, pool)
    require(len(pool) == len({key(r) for r in pool}) == len(train), 'retrieval_pool_count')
    require(pool == [project(r) for r in train], 'retrieval_pool_target_binding')
    require(not any(has_answer_fields(r) or set(r) != {'business_id', 'question', 'as_of_date', 'plan'}
                    for r in pool), 'retrieval_fields')


def selected_ids(selected, target, inputs):
    index = {digest(project(r)): teacher_id(r) for r in inputs['train']}
    forbidden = {key(r) for r in inputs['reserved']}
    out = []
    for row in selected:
        require(row['business_id'] != target['business_id'], 'self_business_retrieval')
        require(key(row) not in forbidden, 'validation_in_demonstrations')
        require(digest(row) in index, 'unrecognized_demonstration')
        out.append(index[digest(row)])
    require(teacher_id(target) not in out, 'self_target_retrieval')
    return out


def load_inputs():
    freeze_path = FROZEN / 'research/v48-goal/source-freeze.json'
    require(sha(freeze_path) == FREEZE_SHA, 'V48_freeze_pin')
    freeze = json.loads(freeze_path.read_text())
    source = {k: v for k, v in freeze.items() if k.startswith('src/')}
    require(len(source) == 58, 'source58_count')
    verify_files(FROZEN, source)
    require(sha(FROZEN / 'research/v48-goal/candidate-config.json') == CONFIG_SHA, 'config_pin')
    require(sha(DEV / 'summary.json') == data_gate.DEV_SUMMARY_SHA, 'DEV_summary_pin')
    summary = json.loads((DEV / 'summary.json').read_text())
    verify_files(DEV, summary['artifact_sha256'])
    require(sha(TEACHING / 'manifest.json') == data_gate.SYNTHETIC_MANIFEST_SHA, 'synthetic_manifest_pin')
    manifest = json.loads((TEACHING / 'manifest.json').read_text())
    verify_files(TEACHING, {**manifest['files'], **helpers.AUTHOR_PINS})
    # The helper is reused only for pure native context/token reconstruction, never its old input loader.
    require(sha(Path(helpers.__file__)) == HELPER_SHA, 'reconstruction_helper_pin')
    provenance = json.loads((DEV / 'source-provenance.json').read_text())
    verify_files(ROOT, {provenance['policy_path']: provenance['policy_sha256'],
                        provenance['calendar_path']: provenance['calendar_sha256'],
                        manifest['policy_path']: manifest['policy_sha256']})
    split = json.loads((FROZEN / 'src/plan/splits.json').read_text())
    dev_train = read_rows(DEV / 'accepted-train.jsonl')
    dev_val = read_rows(DEV / 'accepted-validation.jsonl')
    synthetic_train = read_rows(TEACHING / 'teachers.jsonl')
    synthetic_val = read_rows(TEACHING / 'validation.jsonl')
    dev_receipts = {r['question_id']: r for r in read_rows(DEV / 'execution-receipts.jsonl')}
    certificates = {r['teacher_id']: r for r in json.loads((TEACHING / 'certification.json').read_text())}
    require((len(dev_train), len(dev_val), len(synthetic_train), len(synthetic_val)) == (135, 88, 18, 6), 'target_counts')
    require({r['business_id'] for r in dev_train + dev_val} <= set(split['dev']), 'DEV_allowlist')
    require(not {r['business_id'] for r in dev_train + dev_val} & set(split['holdout']), 'holdout_exclusion')
    require({r['business_id'] for r in synthetic_train} == set(manifest['fictional_business_allowlist']['train'])
            and {r['business_id'] for r in synthetic_val} == set(manifest['fictional_business_allowlist']['validation']), 'fictional_allowlist')
    train, validation = dev_train + synthetic_train, dev_val + synthetic_val
    reserved = [r for r in read_rows(DEV / 'partitioned-candidates.jsonl') if r['partition'] != 'training'] + synthetic_val
    pool_rows = [project(r) for r in train]
    check_pool(train, reserved, pool_rows)
    require(len({teacher_id(r) for r in train + validation}) == 247, 'target_ids_unique')
    for row in dev_train + dev_val:
        receipt = dev_receipts[row['question_id']]
        verify_dev_result(row, receipt, receipt['native_prediction'])
    for row in synthetic_train + synthetic_val:
        helpers.verify_teacher(row, certificates[row['teacher_id']])
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig
    import src
    require(Path(src.__file__).resolve().parent == FROZEN / 'src', 'frozen_production_import')
    config = PlanConfig(**json.loads((FROZEN / 'research/v48-goal/candidate-config.json').read_text()))
    require(config.thinking and config.retrieval == 'lexical' and config.n_examples == 2
            and config.intent_source == 'deterministic' and config.structured_output and config.source_fact_checks, 'native_config')
    return dict(train=train, validation=validation, reserved=reserved, pool=ExamplePool(pool_rows),
        dev_train=dev_train, dev_validation=dev_val, synthetic_train=synthetic_train,
        synthetic_validation=synthetic_val, dev_receipts=dev_receipts, certificates=certificates,
        dev_provenance=provenance, source=source, config=config, synthetic_manifest=manifest)


def load_tokenizer(path=TOKENIZER):
    for name, pin in TOKENIZER_PINS.items():
        require((path / name).is_file() and sha(path / name) == pin, 'tokenizer_pin:' + name)
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(path, local_files_only=True)


def verify_dev_result(row, receipt, actual):
    require(receipt['status'] == 'accepted' and receipt['supplied_reference_matches'] is True
            and receipt['target_plan_sha256'] == digest(row['plan'])
            and receipt['business_id'] == row['business_id'], 'DEV_request_or_execution_certificate')
    require(digest(actual) == digest(receipt['native_prediction']), 'native_replay_drift')


def synthetic_context(teacher, work, pool):
    manifest = json.loads((TEACHING / 'manifest.json').read_text())
    return helpers.rebuild_context(teacher, ROOT / 'local/goal096-teaching', work,
                                   (ROOT / manifest['policy_path']).read_text(), pool)


def build_dev_context(job):
    biz, work, record = job
    from src.agent.data_layer import CACHE_VERSION, build_business_db
    from src.plan.semantic import SEM_VERSION, build_semantic
    source = ROOT / record['physical_source_path']
    verify_files(source, record['physical_file_sha256'])
    physical = {p.name: sha(p) for p in sorted(source.iterdir()) if p.is_file()}
    require(physical == record['physical_file_sha256'], 'DEV_source_inventory')
    raw = build_business_db(source, work / 'raw', ROOT / 'data/train/calendar.csv')
    sem = build_semantic(biz, raw, (source / 'README.md').read_text(), work / 'semantic', llm=None)
    require((CACHE_VERSION, SEM_VERSION, sem.status) == (8, 36, 'ok'), 'native_context_version_or_status')
    verify_files(source, physical)
    native = dict(business_id=biz, physical_file_sha256=physical, raw_db_sha256=sha(raw),
                  raw_meta_sha256=sha(raw.with_suffix('.meta.json')), semantic_db_sha256=sha(sem.path),
                  semantic_json_sha256=sha(work / 'semantic' / (biz + '.semantic.json')),
                  profile_sha256=digest(sem.profile), CACHE_VERSION=CACHE_VERSION, SEM_VERSION=SEM_VERSION,
                  llm_calls=0, fresh_rebuild=True)
    print('fresh_context', biz, flush=True)
    return biz, str(raw), native


def check_target(pipe, row, config):
    from src.plan.engine import evaluate
    from src.plan.intent import check_intent, walk_plans
    from src.plan.schema import validate
    from src.plan.json_schema import validate_surface, decoder_ordered_plan
    from src.plan.scope import check_scope
    from src.plan.source_facts import RATING_FACTS
    from jsonschema import validate as validate_json
    q = question(row)
    sem, names = pipe._sem_names(row['business_id'])
    require(sem.status == 'ok', 'native_semantic_status')
    messages, response, audit, (_, intent, enabled, fields) = initial_context(pipe, q, config)
    validate(row['plan'], enabled, pipe.comparisons, fields=fields)
    validate_surface(row['plan'], config.extended_tools, profile=sem.profile)
    validate_json(decoder_ordered_plan(row['plan'], extended_tools=True), response['json_schema']['schema'])
    findings = check_intent(row['plan'], intent, as_of=row['as_of_date'], calendar=pipe.cal)
    require(not any(f['state'] == 'contradiction' for f in findings), 'current_intent_contradiction:' + str(findings))
    scope = check_scope(row['plan'], row['question'], names, deterministic_intent=intent)
    require(not scope, 'current_scope_contradiction:' + str(scope))
    certificates = pipe._source_preflight(q)
    require(not any(c.get('decision') == 'absent' for c in certificates), 'current_source_preflight_absent')
    ratings = [c for c in certificates if c.get('fact') in RATING_FACTS and c.get('question_matches') is True]
    require(not (ratings and any('measure' in leaf for _, leaf in walk_plans(row['plan']))), 'missing_rating_dependency')
    trace = []
    actual = evaluate(row['plan'], sem, names, row['as_of_date'], pipe.cal, trace)
    require(actual.get('type') not in {'unsupported', 'unanswerable', 'abstain'}, 'native_nonanswer')
    direct = pipe._execute_source_plan(q, config, intent, certificates)
    return dict(messages=messages, response=response, audit=audit, intent=intent, certificates=certificates,
                actual=actual, trace=trace, profile_sha256=digest(sem.profile),
                deterministic_branch_replayed_with_result=bool(direct and 'answer' in direct))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n')


def write_rows(path, values):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False, default=str) + '\n' for row in values))


def export(work, output, tokenizer_path=TOKENIZER, max_length=16384, workers=4):
    require(not work.exists() and not output.exists(), 'fresh_work_and_output_required')
    inputs = load_inputs()
    tokenizer = load_tokenizer(tokenizer_path)
    work.mkdir(parents=True)
    output.mkdir(parents=True)
    pool_path = output / 'retrieval.train.jsonl'
    pool_path.write_text(''.join(json.dumps(r, ensure_ascii=False, sort_keys=True) + '\n' for r in inputs['pool'].rows))
    require(sha(pool_path) == 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a', 'filtered153_pool_pin')
    from src.plan.pipeline import PlanPipeline
    from research.goal096.teaching.build_teachers import check_request_spec, check_requirements
    dev_work = work / 'DEV_native'
    jobs = [(biz, dev_work, record) for biz, record in sorted(inputs['dev_provenance']['businesses'].items())]
    with ProcessPoolExecutor(max_workers=workers) as executor:
        built = list(executor.map(build_dev_context, jobs))
    dev_pipe = PlanPipeline(ROOT / 'data/train', {biz: Path(raw) for biz, raw, _ in built},
                            dev_work / 'semantic', None, inputs['pool'])
    contexts = {biz: dev_pipe for biz, _, _ in built}
    context_receipts = {biz: record for biz, _, record in built}
    exported, quarantines, receipts = {'train': [], 'validation': []}, [], []
    for split in ('train', 'validation'):
        for row in inputs[split]:
            tid = teacher_id(row)
            receipt = dict(teacher_id=tid, split=split, business_id=row['business_id'],
                           target_plan_sha256=digest(row['plan']), status='pending')
            try:
                synthetic = 'teacher_id' in row
                if synthetic:
                    helpers.verify_teacher(row, inputs['certificates'][tid])
                    helpers.verify_source_files(row, ROOT / 'local/goal096-teaching' / row['business_id'] /
                                                tid.split(':', 1)[1] / 'base/source')
                    check_request_spec({**row, 'semantics': row['semantic_requirements']})
                    if row['business_id'] not in contexts:
                        contexts[row['business_id']] = synthetic_context(row, work / row['business_id'], inputs['pool'])
                    pipe = contexts[row['business_id']]
                    helpers.check_profile(row, pipe)
                    check_requirements(pipe.semantic(row['business_id']), row)
                else:
                    pipe = dev_pipe
                result = check_target(pipe, row, inputs['config'])
                if synthetic:
                    require(digest(result['actual']) == inputs['certificates'][tid]['target_execution_sha256'], 'native_replay_drift')
                    certificate_sha = digest(inputs['certificates'][tid])
                else:
                    verify_dev_result(row, inputs['dev_receipts'][tid], result['actual'])
                    certificate_sha = digest(inputs['dev_receipts'][tid])
                selected = [inputs['pool'].rows[a['row_index']] for a in result['audit']]
                retrieved = selected_ids(selected, row, inputs)
                encoded = encode_target(tokenizer, result['messages'], row['plan'], max_length)
                record = dict(teacher_id=tid, business_id=row['business_id'], split=split,
                    messages=result['messages'], response_format=result['response'], **encoded,
                    provenance=dict(origin='reconstructed_initial_context_not_observed_trajectory',
                        origin_kind='synthetic' if synthetic else 'provided_DEV',
                        request_certificate_sha256=certificate_sha,
                        profile_sha256=result['profile_sha256'], prompt_sha256=digest(result['messages']),
                        response_format_sha256=digest(result['response']), retrieved_teacher_ids=retrieved,
                        retrieval=result['audit'], source_freeze_sha256=FREEZE_SHA,
                        deterministic_branch_replayed_with_result=result['deterministic_branch_replayed_with_result'],
                        model_calls=0, thinking=True))
                validate_token_row(record, tokenizer, max_length)
                exported[split].append(record)
                receipt.update(status='accepted', execution_sha256=digest(result['actual']),
                               trace_sha256=digest(result['trace']), source_preflight=result['certificates'],
                               prompt_sha256=digest(result['messages']), response_format_sha256=digest(result['response']),
                               retrieved_teacher_ids=retrieved, profile_sha256=result['profile_sha256'])
            except Exception as error:
                receipt.update(status='quarantine', reason=str(error)[:500], error_type=type(error).__name__)
                quarantines.append(dict(receipt))
            receipts.append(receipt)
            print('target', split, tid, receipt['status'], receipt.get('reason', '')[:100], flush=True)
    # Recheck every source/artifact pin after reconstruction; cached binary outputs are never transferred.
    final = load_inputs()
    for _, _, record in built:
        verify_files(ROOT / inputs['dev_provenance']['businesses'][record['business_id']]['physical_source_path'],
                     record['physical_file_sha256'])
    for split, rows in exported.items():
        write_rows(output / (split + '.jsonl'), rows)
    write_json(output / 'quarantine.json', quarantines)
    write_rows(output / 'replay-receipts.jsonl', receipts)
    write_json(output / 'contexts.json', context_receipts)
    files = {name: sha(output / name) for name in ['train.jsonl', 'validation.jsonl', 'quarantine.json',
                                                   'replay-receipts.jsonl', 'contexts.json', 'retrieval.train.jsonl']}
    manifest = dict(status='current_source_initial_plan_export_no_training',
        train=len(exported['train']), validation=len(exported['validation']), quarantined=len(quarantines),
        prospective_train=153, prospective_validation=94, source_freeze_sha256=FREEZE_SHA,
        source_files=inputs['source'], config_sha256=CONFIG_SHA, config=asdict(inputs['config']),
        retrieval_pool_sha256=sha(pool_path), retrieval_pool_rows=153,
        validation_excluded_from_demonstrations=True, reserved_validation_contexts=len(inputs['reserved']),
        model_revision=REVISION, tokenizer=TOKENIZER_PINS, max_length=max_length,
        DEV_summary_sha256=data_gate.DEV_SUMMARY_SHA, synthetic_manifest_sha256=data_gate.SYNTHETIC_MANIFEST_SHA,
        exporter_sha256=sha(Path(__file__)), reconstruction_helper_sha256=sha(Path(helpers.__file__)),
        model_calls=0, optimizer_steps=0, observed_model_trajectories=0, pretrained_weights_loaded=False,
        software={name: importlib.metadata.version(name) for name in ('duckdb', 'pandas', 'transformers', 'tokenizers')},
        context_portability='CPU2.0 binary caches stay local; receiving1.5.4 must rebuild raw source natively and prove parity',
        source_contexts_fresh_rebuilt=len(contexts), files=files)
    write_json(output / 'manifest.json', manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tokenizer', type=Path, default=TOKENIZER)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(export(args.work, args.output, args.tokenizer, workers=args.workers), indent=2))


if __name__ == '__main__':
    main()
