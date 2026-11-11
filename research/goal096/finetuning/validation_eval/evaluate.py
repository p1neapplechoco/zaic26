#!/usr/bin/env python3
"""Frozen V48 paired pipeline validation. Reference plans are opened after inference."""
import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import zlib

FREEZE = '5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a'
CONFIG = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
POOL = 'cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a'
REVISION = '43c9d014b231474fa7212dbb48a762566c2b255d'
MODEL_FILES = {
 'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4',
 'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9',
 'generation_config.json': 'a8349d9bd64cc5841297fcb5002f0fdc4749c473c8f1b10ea337f9ce4ee7014e',
 'processor_config.json': '6b938e76555b3e9946890770e1abcd442a4718f34041a58e8139dc8ad34545c9',
 'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb',
 'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9',
 'model.safetensors': '5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d'}
FORBIDDEN = {'gold', 'correct', 'score', 'reference', 'expected_answer'}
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


def read(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write(path, value):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + '\n')
    temporary.replace(path)


def write_rows(path, values):
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(''.join(json.dumps(v, ensure_ascii=False, default=str, allow_nan=False)+'\n' for v in values))
    temporary.replace(path)


def pinned(path, expected):
    require(sha(path) == expected, 'artifact_pin:' + str(path))
    return json.loads(Path(path).read_text())


def frozen_config(root):
    """Bind actual settings to both the frozen source manifest and 29f bytes."""
    directory = Path(root) / 'research/v48-goal'
    manifest = pinned(directory / 'source-freeze.json', FREEZE)
    require(manifest.get('research/v48-goal/candidate-config.json') == CONFIG,
            'frozen_config_manifest_entry')
    return pinned(directory / 'candidate-config.json', CONFIG)


def retryable(record):
    return bool(record.get('retryable') or record.get('status') in {'prepare_failed', 'solve_failed', 'llm_error'}
                or any(s.get('status') == 'llm_error' for s in record.get('samples', [])))


def recover_tail(path):
    if not path.exists():
        return
    raw = path.read_bytes()
    if not raw or raw.endswith(b'\n'):
        return
    end = raw.rfind(b'\n') + 1
    try:
        json.loads(raw[end:])
    except (ValueError, UnicodeDecodeError):
        backup = path.with_name('truncated-' + hashlib.sha256(raw[end:]).hexdigest() + '.bin')
        if backup.exists():
            require(backup.read_bytes() == raw[end:], 'truncated_backup_changed')
        else:
            backup.write_bytes(raw[end:])
        path.write_bytes(raw[:end])
    else:
        path.write_bytes(raw + b'\n')


def latest(path, questions, run_id):
    from src.plan.run_identity import question_digest
    expected = {q['id']: question_digest(q) for q in questions}
    results, attempts = {}, Counter()
    for row in read(path) if path.exists() else []:
        qid = row.get('id')
        require(qid in expected and row.get('run_id') == run_id and row.get('data_version') == '8:36', 'foreign_journal_record')
        require(row.get('question_hash') == expected[qid] == question_digest(row), 'changed_journal_question')
        require(not FORBIDDEN & row.keys(), 'reference_in_inference_journal')
        require(qid not in results or retryable(results[qid]), 'terminal_question_retried')
        attempts[qid] += 1
        require(attempts[qid] <= 3, 'infrastructure_retry_budget_exceeded')
        results[qid] = row
    return results


def score_predictions(predictions, references):
    from src.evaluator import score_single_prediction
    require(len(references) == len(predictions) == 94 and predictions.keys() == references.keys(), 'exact94_scoring_ids')
    details = [{'id': qid, 'score': score_single_prediction(predictions[qid], ref)} for qid, ref in references.items()]
    counts = Counter(r['score'] for r in details)
    return {'all': dict(n=94, correct=counts[1], wrong=counts[-1], abstain=counts[0], PA=(counts[1]-counts[-1])/94),
            'details': details}


def run_blind(pipe, questions, cfg, output, run_id, *, workers, reference_loader, unchanged, infra_retries=2):
    """Uses the production solver and its token/repair records; no labels enter solve."""
    from src.plan.submit import plan
    require(len(questions) == len({q['id'] for q in questions}) == 94, 'exact94_questions')
    require(0 <= infra_retries <= 2 and 1 <= workers <= 48, 'bounded_run_settings')
    output.mkdir(parents=True, exist_ok=True)
    require(not (output / 'metrics.json').exists(), 'preserving_completed_run')
    journal = output / 'attempt-records.jsonl'
    recover_tail(journal)
    started = time.monotonic()
    for _ in range(infra_retries + 1):
        current = latest(journal, questions, run_id)
        todo = [q for q in questions if q['id'] not in current or retryable(current[q['id']])]
        if not todo:
            break
        plan(pipe, todo, cfg, journal, workers, gold=None, run_id=run_id)
    current = latest(journal, questions, run_id)
    canonical = [current[q['id']] for q in questions if q['id'] in current]
    write_rows(output / 'records.jsonl', canonical)
    require(len(canonical) == 94 and not any(retryable(r) for r in canonical), 'inference_incomplete_no_reference_read')
    require(unchanged(), 'frozen_inputs_changed_no_reference_read')
    write(output / 'INFERENCE_COMPLETE.json', dict(run_id=run_id, all_terminal_noninfra=True,
          n=94, records_sha256=sha(output / 'records.jsonl'), journal_sha256=sha(journal),
          reference_contents_read=False))
    history=read(journal)
    attempts = [a for r in history for s in r.get('samples', []) for a in s.get('attempts', [])]
    metrics = dict(run_id=run_id, n=94, all_terminal_noninfra=True,
        reference_contents_read=False,
        question_ids=[q['id'] for q in questions], workers=workers,
        planner_calls=len(attempts), completion_tokens=sum(a.get('completion_tokens') or 0 for a in attempts),
        canonical_planner_calls=sum(len(s.get('attempts',[])) for r in canonical for s in r.get('samples',[])),
        record_attempts=len(history),historical_infrastructure_records=sum(retryable(r) for r in history),
        completion_token_counts_missing=sum(a.get('completion_tokens') is None for a in attempts),
        prompt_tokens=sum(a.get('prompt_tokens') or 0 for a in attempts),
        cutoff_calls=sum(a.get('finish_reason') == 'length' for a in attempts),
        source_plan_cases=sum(r.get('status') == 'source_plan' for r in canonical),
        source_verified_cases=sum(r.get('status') == 'source_verified' for r in canonical),
        wall_seconds=round(time.monotonic()-started, 3), inference_reference_blind=True,
        frozen_inputs_unchanged=True)
    write(output / 'inference-metrics.json', metrics)
    if reference_loader is None:
        return metrics
    # This is the first reference-plan/output content read in an arm.
    return finish_arm(output, reference_loader(), metrics, unchanged=unchanged)


def finish_arm(output, references, metrics, *, unchanged):
    canonical = read(output / 'records.jsonl')
    require(len(canonical) == 94 and not any(retryable(r) for r in canonical), 'all94_terminal_before_scoring')
    predictions = {r['id']: r.get('prediction') for r in canonical}
    evaluation = score_predictions(predictions, references)
    write_rows(output / 'references.jsonl', [{'id': k, **v} for k, v in references.items()])
    write_rows(output / 'submission.jsonl', [{'id': qid, **(value or {'type': 'abstain'})} for qid, value in predictions.items()])
    write(output / 'evaluation.json', evaluation)
    require(unchanged(), 'frozen_inputs_changed_after_source_reference_replay')
    metrics.update(reference_contents_read=True, reference_first_opened_after_all_terminal=True,
        all=evaluation['all'], files={p.name: sha(p) for p in output.iterdir()
            if p.is_file() and p.name in {'records.jsonl', 'attempt-records.jsonl', 'INFERENCE_COMPLETE.json',
                                         'references.jsonl', 'submission.jsonl', 'evaluation.json', 'inference-metrics.json'}})
    metrics['files'].update({name:sha(output/name) for name in ('frozen-inputs.before.json','frozen-inputs.after.json') if (output/name).exists()})
    write(output / 'metrics.json', metrics)
    return metrics


def initial_requests(records):
    requests, model_questions = {}, set()
    for record in records:
        if record.get('samples'):
            model_questions.add(record['id'])
        for sample in record.get('samples', []):
            attempts = sample.get('attempts', [])
            require(attempts, 'initial_request_telemetry_missing')
            first = attempts[0]
            require(first.get('attempt_index') == 0 and first.get('mode') == 'initial', 'initial_request_mode')
            require(first.get('seed') == zlib.crc32(f"{record['id']}|{sample['i']}".encode()), 'initial_request_seed')
            require((first.get('thinking'), first.get('requested_max_tokens'), first.get('temperature'), first.get('output_mode'))
                    == (True, 4096, .6, 'json_schema'), 'initial_request_settings')
            require(all(isinstance(first.get(k), str) and len(first[k]) == 64 for k in ('message_hash','schema_hash')), 'initial_hashes_missing')
            requests[(record['id'],sample['i'])] = {k:first[k] for k in
                ('message_hash','schema_hash','seed','thinking','requested_max_tokens','temperature','output_mode')}
    return requests, model_questions


def compare_initial_requests(base_records, adapter_records):
    b, bquestions = initial_requests(base_records)
    a, aquestions = initial_requests(adapter_records)
    overlap = b.keys() & a.keys()
    differences = [{'id':qid, 'sample_index':i, 'changed':sorted(k for k in b[(qid,i)] if b[(qid,i)][k] != a[(qid,i)][k])}
                   for qid,i in sorted(overlap) if b[(qid,i)] != a[(qid,i)]]
    mandatory_missing = [dict(id=qid,sample_index=i) for qid in sorted(bquestions | aquestions)
                         for i in (0,1) if (qid,i) not in b or (qid,i) not in a]
    bypass=lambda records:{r['id']:{k:r.get(k) for k in ('status','prediction','intent','source_fact_certificates')}
                           for r in records if not r.get('samples')}
    bp,ap=bypass(base_records),bypass(adapter_records)
    bypass_drift=sorted(k for k in bp.keys()|ap.keys() if bp.get(k)!=ap.get(k))
    return dict(matched=not differences and not mandatory_missing and not bypass_drift and bquestions == aquestions,
        shared_initial_requests=len(overlap), prompt_or_schema_or_settings_drift=differences,
        mandatory_requests_missing=mandatory_missing, model_question_sets_equal=bquestions == aquestions,
        deterministic_bypass_mismatches=bypass_drift,
        adaptive_third_sample_only_in_base=[list(k) for k in sorted(b.keys()-a.keys()) if k[1] == 2],
        adaptive_third_sample_only_in_adapter=[list(k) for k in sorted(a.keys()-b.keys()) if k[1] == 2])


class Router:
    def __init__(self, pipes):
        self.pipes = pipes
    def solve(self, question, *args, **kwargs):
        return self.pipes[question['business_id']].solve(question, *args, **kwargs)


def import_source(root):
    sys.path.insert(0, str(root))
    import src
    require(Path(src.__file__).resolve().parent == root / 'src', 'wrong_V48_source_import')
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.semantic import SEM_VERSION
    require((CACHE_VERSION, SEM_VERSION) == (8, 36), 'V48_CACHE8_SEM36_required')


def snapshot(inputs):
    """Hash only: validation target plans and answers are never decoded here."""
    expected = inputs['fixed_files']
    result = {name: sha(name) for name in sorted(expected)}
    require(result == expected, 'frozen_input_snapshot_changed')
    return result


def context_paths(inputs, business):
    if business in inputs['DEV_businesses']:
        return Path(inputs['dev_split']), Path(inputs['native_work']) / 'DEV'
    require(business in inputs['fictional_businesses'], 'unapproved_validation_business')
    return Path(inputs['native_bundle']) / 'fictional' / business, Path(inputs['native_work']) / business


def pipelines(inputs, llm):
    from src.agent.data_layer import _fingerprint
    from src.plan.pipeline import PlanPipeline
    from src.plan.semantic import load_semantic
    from src.plan.examples import ExamplePool
    pool = ExamplePool.load(Path(inputs['native_dataset']) / 'retrieval.train.jsonl')
    require(len(pool.rows) == 153, 'fixed153_pool')
    pipes = {}
    for biz in inputs['validation_businesses']:
        split, work = context_paths(inputs, biz)
        raw = work / 'raw' / (biz + '.duckdb')
        current = _fingerprint(split / 'data' / biz, split / 'calendar.csv')
        for meta in (raw.with_suffix('.meta.json'), work / 'semantic' / (biz + '.semantic.json')):
            require(json.loads(meta.read_text()).get('fingerprint') == current, 'native_context_fingerprint')
        sem = load_semantic(work / 'semantic', biz)
        require(sem.status == 'ok', 'native_context_not_ok')
        with sem.connect() as con:
            con.execute('SELECT count(*) FROM orders').fetchone()
        pipes[biz] = PlanPipeline(split, {biz: raw}, work / 'semantic', llm, pool)
    return pipes


def derive_references(inputs, questions, pipes):
    """Called after all94 terminal records, never from preparation/inference."""
    from src.plan.engine import evaluate
    target_path = Path(inputs['native_dataset']) / 'evaluation-validation.jsonl'
    targets = read(target_path)
    require(len(targets) == len({t['teacher_id'] for t in targets}) == 94, 'source_reference94_targets')
    qmap = {q['id']: q for q in questions}
    result = {}
    for target in targets:
        tid = target['teacher_id']
        require(tid in qmap and {k: target[k] for k in ('business_id', 'question', 'as_of_date')}
                == {k: qmap[tid][k] for k in ('business_id', 'question', 'as_of_date')}, 'source_reference_question_changed')
        pipe = pipes[target['business_id']]
        sem, names = pipe._sem_names(target['business_id'])
        value = evaluate(target['plan'], sem, names, target['as_of_date'], pipe.cal)
        require(digest(value) == target['expected_execution_sha256'], 'certified_reference_execution_drift')
        result[tid] = value
    saved = {r['id']: {k:v for k,v in r.items() if k != 'id'}
             for r in read(Path(inputs['native_dataset']) / 'validation-reference.jsonl')}
    require(saved == result, 'stored_native_reference_differs_from_recalculation')
    return {q['id']: result[q['id']] for q in questions}


def validate_served(base, requested, control, arm, alias):
    require(base['id'] == control['base_alias'] and base['root'] == control['expected_base_root'], 'verified_base_card')
    require(requested['id'] == alias, 'requested_alias_missing')
    if arm == 'base':
        require(alias == base['id'] and requested == base, 'base_arm_alias')
    else:
        require(requested.get('parent') == base['id'], 'adapter_parent_must_be_verified_base')
        require(alias != base['id'] and Path(requested['root']).resolve() == Path(control['adapter']['root']).resolve(), 'adapter_root_or_alias')


def check_model_files(root):
    require(set(p.name for p in root.glob('*.safetensors')) == {'model.safetensors'}
            and not (root/'model.safetensors.index.json').exists(), 'exact_unsharded12B_weights')
    for name, expected in MODEL_FILES.items():
        require(sha(root / name) == expected, 'exact12B_model_file:' + name)
    require((root / 'model.safetensors').stat().st_size == 23919549408, 'exact12B_weight_size')
    cfg = json.loads((root / 'config.json').read_text())
    require(cfg.get('architectures') == ['Gemma4UnifiedForConditionalGeneration']
            and cfg.get('model_type') == 'gemma4_unified' and not cfg.get('quantization_config'), 'exact12B_architecture')


def check_adapter(control, inputs):
    adapter = control['adapter']
    root = Path(adapter['root'])
    require({'adapter_config.json', 'adapter_model.safetensors', 'adapter_identity.json'} <= set(adapter['files']), 'complete_adapter_metadata')
    for name, expected in adapter['files'].items():
        require(Path(name).name == name and sha(root / name) == expected, 'adapter_file_pin')
    identity = json.loads((root / 'adapter_identity.json').read_text())
    for name,pin in identity['files'].items():
        require(Path(name).name==name and sha(root/name)==pin,'saved_adapter_payload_identity')
    complete = pinned(adapter['training_complete'], adapter['training_complete_sha256'])
    require(complete.get('status') == 'one_epoch_adapter_saved_pipeline_accuracy_unmeasured'
            and complete.get('optimizer_steps_total') == 20 and len(set(complete.get('completed_teacher_ids', []))) == 153
            and identity.get('metrics',{}).get('completed_groups')==20,
            'completed_bounded_adapter_training')
    require(identity['identity'] == complete['identity'] and identity['identity']['source_freeze_sha256'] == FREEZE
            and identity['identity']['model_revision'] == REVISION
            and identity['identity']['dataset_manifest_sha256'] == inputs['dataset_manifest_sha256']
            and identity['identity']['native_receipt_sha256'] == inputs['native_receipt_sha256'], 'adapter_source_data_identity')
    cfg = json.loads((root / 'adapter_config.json').read_text())
    require((cfg['r'], cfg['lora_alpha'], cfg['lora_dropout']) == (8, 16, 0)
            and cfg['target_modules'] == r'^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$', 'adapter_qv_policy')
    return ({str(root / n): pin for n, pin in adapter['files'].items()}
            | {str(root/n):pin for n,pin in identity['files'].items()}
            | {adapter['training_complete']: adapter['training_complete_sha256']})


def require_pair(base, adapter):
    require(base.get('all_terminal_noninfra') is True and adapter.get('all_terminal_noninfra') is True, 'both_arms_terminal_required')
    require(base.get('arm') == 'base' and adapter.get('arm') == 'adapter', 'paired_arm_roles')
    require(base.get('common_id') == adapter.get('common_id') and base.get('question_ids') == adapter.get('question_ids'), 'paired_controls_changed')


def actual_runtime():
    software = {name: importlib.metadata.version(name) for name in ('duckdb', 'pandas', 'openai', 'vllm', 'torch', 'transformers')}
    gpu = subprocess.check_output(['nvidia-smi', '--query-gpu=uuid,name,driver_version', '--format=csv,noheader'], text=True).strip()
    return {'software': software, 'gpu': gpu}


def server_process(control):
    expected=control['engine_process']; process=Path('/proc')/str(expected['pid'])
    fields=(process/'stat').read_text().rsplit(')',1)[1].split()
    argv=[x.decode() for x in (process/'cmdline').read_bytes().split(b'\0') if x]
    require(fields[0] not in {'Z','X'} and int(fields[19])==expected['start_ticks']
            and int(fields[2])==expected['pgid'] and argv==expected['argv'], 'serving_process_identity_changed')
    return expected


def run_arm(args, *, shared_pipes=None, defer_references=False):
    inputs = pinned(args.inputs, args.inputs_sha256)
    control = pinned(args.serving_controls, args.serving_controls_sha256)
    require(inputs['source_freeze_sha256'] == FREEZE and inputs['config_sha256'] == CONFIG
            and inputs['retrieval_pool_sha256'] == POOL and inputs['model_revision'] == REVISION, 'frozen_V48_controls')
    root = Path(inputs['source_root'])
    config = frozen_config(root)
    import_source(root)
    snapshot(inputs)
    native = pinned(inputs['native_receipt'], inputs['native_receipt_sha256'])
    require(native['status'] == 'native_context_export_verified' and native['dataset_manifest_sha256'] == inputs['dataset_manifest_sha256']
            and native['source_typed_execution_matches'] == 247 and native['pipeline_validation_denominator'] == 94,
            'completed_native94_source_receipt')
    check_model_files(Path(inputs['model_root']))
    allowed_roots = {'google/gemma-4-12B-it', str(Path(inputs['model_root']).resolve())}
    require(control['expected_base_root'] in allowed_roots and isinstance(control['engine_common'], dict)
            and control['engine_common'].get('max_num_seqs') == args.server_max_num_seqs, 'declared_serving_controls')
    process=server_process(control)
    from src.agent.llm import LLMClient
    base = LLMClient(args.base_url, control['base_alias'])
    base_card = base.check_model(control['expected_base_root'])
    requested = base if args.arm == 'base' else LLMClient(args.base_url, args.model_alias)
    if args.arm == 'adapter':
        arm_files = check_adapter(control, inputs)
        card = requested.check_model(str(Path(control['adapter']['root']).resolve()))
    else:
        arm_files, card = {}, base_card
    validate_served(base_card, card, control, args.arm, args.model_alias)
    for path, pin in arm_files.items():
        require(sha(path) == pin, 'arm_artifact_changed')
    questions = read(inputs['questions'])
    require(len(questions) == len({q['id'] for q in questions}) == 94 and all(set(q) == {'id','business_id','question','as_of_date'} for q in questions), 'blind94_question_fields')
    from src.plan.pipeline import PlanConfig
    cfg = PlanConfig(**config)
    require(1 <= args.workers <= args.server_max_num_seqs == 48, 'serving_capacity')
    os.environ['MODEL_REVISION'] = os.environ['TOKENIZER_REVISION'] = REVISION
    common = dict(inputs_sha256=args.inputs_sha256, source_freeze_sha256=FREEZE,
        config=asdict(cfg), config_sha256=CONFIG, retrieval_pool_sha256=POOL,
        dataset_manifest_sha256=inputs['dataset_manifest_sha256'], native_receipt_sha256=inputs['native_receipt_sha256'],
        questions_sha256=sha(inputs['questions']), question_ids=[q['id'] for q in questions],
        base_alias=control['base_alias'], base_url=args.base_url, workers=args.workers,
        server_max_num_seqs=args.server_max_num_seqs, engine_common=control['engine_common'],
        runtime=actual_runtime(), server_process=process, evaluator_sha256=sha(Path(__file__)))
    common_id = digest(common)
    identity = dict(common=common, common_id=common_id, arm=args.arm, model_alias=args.model_alias,
        model_card=card, base_card=base_card, serving_controls_sha256=args.serving_controls_sha256,
        arm_files=arm_files, inference_reference_blind=True)
    run_id = digest(identity)
    identity['run_id'] = run_id
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = args.output / 'records.run.json'
    if manifest.exists():
        require(json.loads(manifest.read_text()) == identity, 'foreign_or_changed_arm_manifest')
    else:
        require(not any(args.output.iterdir()), 'refusing_unidentified_prior_outputs')
        write(manifest, identity)
    before = snapshot(inputs)
    def unchanged():
        server_process(control)
        for path, pin in arm_files.items():
            require(sha(path) == pin, 'adapter_changed_during_inference')
        require(sha(args.inputs) == args.inputs_sha256 and sha(args.serving_controls) == args.serving_controls_sha256,
                'arm_control_files_changed')
        return snapshot(inputs) == before
    pipes = pipelines(inputs, requested) if shared_pipes is None else shared_pipes
    if shared_pipes is not None:
        for pipe in pipes.values():
            pipe.llm = requested
    write(args.output / 'frozen-inputs.before.json', before)
    metrics = run_blind(Router(pipes), questions, cfg, args.output, run_id, workers=args.workers,
        reference_loader=None if defer_references else lambda: derive_references(inputs, questions, pipes), unchanged=unchanged)
    write(args.output / 'frozen-inputs.after.json', snapshot(inputs))
    metrics.update(common_id=common_id, arm=args.arm, manifest_sha256=sha(manifest),
                   dataset_manifest_sha256=inputs['dataset_manifest_sha256'], input_manifest_sha256=args.inputs_sha256,
                   comparability_limits='Matched settings, fixed per-question/sample seeds; asynchronous batching and timing are uncontrolled. This94-case validation is not full TRAIN/public PA.')
    metrics.setdefault('files', {}).update({name:sha(args.output/name) for name in ('frozen-inputs.before.json','frozen-inputs.after.json')})
    write(args.output / ('inference-metrics.json' if defer_references else 'metrics.json'), metrics)
    return (metrics,pipes,inputs,questions) if defer_references else metrics


def run_paired(args):
    """Keep the exact NameIndex/Grounder/semantic objects; change only the LLM alias."""
    from copy import copy
    inputs = pinned(args.inputs, args.inputs_sha256)
    control = pinned(args.serving_controls, args.serving_controls_sha256)
    require(inputs['source_freeze_sha256'] == FREEZE and inputs['config_sha256'] == CONFIG
            and inputs['retrieval_pool_sha256'] == POOL and inputs['model_revision'] == REVISION, 'frozen_V48_controls')
    frozen_config(Path(inputs['source_root']))
    import_source(Path(inputs['source_root']))
    adapter_files = check_adapter(control, inputs)
    require(args.model_alias == control['base_alias'] and args.adapter_alias != args.model_alias, 'paired_explicit_aliases')
    from src.agent.llm import LLMClient
    base_card = LLMClient(args.base_url,args.model_alias).check_model(control['expected_base_root'])
    adapter_card = LLMClient(args.base_url,args.adapter_alias).check_model(str(Path(control['adapter']['root']).resolve()))
    validate_served(base_card,adapter_card,control,'adapter',args.adapter_alias)
    args.output.mkdir(parents=True,exist_ok=True)
    a = copy(args); a.arm='base'; a.output=args.output/'base'
    base,pipes,inputs,questions = run_arm(a,defer_references=True)
    a = copy(args); a.arm='adapter'; a.model_alias=args.adapter_alias; a.output=args.output/'adapter'
    adapter,shared,_,_ = run_arm(a,shared_pipes=pipes,defer_references=True)
    require(shared is pipes, 'shared_context_object_identity')
    for path,pin in adapter_files.items():
        require(sha(path)==pin,'adapter_changed_between_arms')
    controls = compare_initial_requests(read(args.output/'base/records.jsonl'),read(args.output/'adapter/records.jsonl'))
    write(args.output/'initial-request-controls.json',controls)
    require(controls['matched'],'paired_initial_prompt_schema_or_settings_drift_no_scoring')
    # Both94-case inference arms have now terminated. No reference was opened by either arm.
    references = derive_references(inputs,questions,pipes)
    for name,metrics in [('base',base),('adapter',adapter)]:
        metrics.update(reference_first_opened_after_both_arms_terminal=True,shared_context_cache_one_process=True,
                       initial_request_controls_sha256=sha(args.output/'initial-request-controls.json'))
        finish_arm(args.output/name,references,metrics,unchanged=lambda:snapshot(inputs)==inputs['fixed_files'])
    pair_args=copy(args); pair_args.base_run=args.output/'base';pair_args.adapter_run=args.output/'adapter'
    pair_args.output=args.output/'paired-evaluation.json'
    return compare(pair_args)


def verify_terminal(path):
    metrics = json.loads((path / 'metrics.json').read_text())
    manifest = json.loads((path / 'records.run.json').read_text())
    require(sha(path / 'records.run.json') == metrics['manifest_sha256']
            and digest({k:v for k,v in manifest.items() if k!='run_id'}) == manifest['run_id'] == metrics['run_id'], 'terminal_manifest_identity')
    require(metrics['common_id']==manifest['common_id']==digest(manifest['common'])
            and metrics['arm']==manifest['arm'], 'terminal_common_identity')
    for name, pin in metrics['files'].items():
        require(sha(path / name) == pin, 'terminal_file_pin')
    require(json.loads((path / 'frozen-inputs.before.json').read_text()) == json.loads((path / 'frozen-inputs.after.json').read_text()), 'terminal_source_inputs_changed')
    questions = [{'id': r['id'], 'business_id': r['business_id'], 'question':r['question'], 'as_of_date':r['as_of_date']}
                 for r in read(path / 'records.jsonl')]
    current = latest(path / 'attempt-records.jsonl', questions, metrics['run_id'])
    require(len(current) == 94 and not any(retryable(r) for r in current.values()), 'terminal94_required')
    require([current[q['id']] for q in questions] == read(path / 'records.jsonl'), 'canonical_records_differ')
    require(metrics['question_ids']==manifest['common']['question_ids']==[q['id'] for q in questions], 'canonical_question_order')
    require(metrics['reference_first_opened_after_all_terminal'] is True and metrics['inference_reference_blind'] is True, 'reference_blinding_receipt')
    refs = {r['id']:{k:v for k,v in r.items() if k!='id'} for r in read(path / 'references.jsonl')}
    result = score_predictions({qid:r.get('prediction') for qid,r in current.items()}, refs)
    require(result['all'] == metrics['all'], 'independent_score_mismatch')
    return metrics, result, refs


def compare(args):
    inputs = pinned(args.inputs, args.inputs_sha256)
    import_source(Path(inputs['source_root']))
    snapshot(inputs)
    base, bscore, bref = verify_terminal(args.base_run)
    adapter, ascore, aref = verify_terminal(args.adapter_run)
    require_pair(base, adapter)
    for path in (args.base_run,args.adapter_run):
        require(json.loads((path/'frozen-inputs.before.json').read_text())==inputs['fixed_files']
                ==json.loads((path/'frozen-inputs.after.json').read_text()),'paired_frozen_snapshot_identity')
    require(base['input_manifest_sha256'] == adapter['input_manifest_sha256'] == args.inputs_sha256, 'pair_input_pins')
    require(bref == aref, 'paired_source_references_differ')
    first = compare_initial_requests(read(args.base_run/'records.jsonl'),read(args.adapter_run/'records.jsonl'))
    if not first['matched']:
        require(not args.output.exists(),'preserving_paired_report')
        write(args.output,dict(status='rejected_initial_request_drift_no_gain_attribution',initial_request_controls=first))
        raise ValueError('paired_actual_initial_prompt_schema_or_settings_drift')
    # Independently recalculate all94 source references again after both arms finish.
    questions = read(inputs['questions'])
    source_refs = derive_references(inputs, questions, pipelines(inputs, None))
    require(source_refs == bref, 'paired_references_not_source_certified')
    b = {r['id']:r['score'] for r in bscore['details']}
    a = {r['id']:r['score'] for r in ascore['details']}
    transitions = Counter((b[k],a[k]) for k in b)
    result = dict(status='both94_arms_independently_source_scored', base=bscore['all'], adapter=ascore['all'],
        signed_points_gain=sum(a.values())-sum(b.values()), PA_delta=(sum(a.values())-sum(b.values()))/94,
        transitions=[dict(base_score=x,adapter_score=y,n=n) for (x,y),n in sorted(transitions.items())],
        common_id=base['common_id'], base_run_id=base['run_id'], adapter_run_id=adapter['run_id'],
        pipeline_validation_denominator=94, model_calls=0, parameters_updated=False,
        actual_initial_request_controls=first,
        scope='DEV88+fictional6 source-certified validation; does not replace full TRAIN/public evaluation')
    require(not args.output.exists(), 'preserving_paired_report')
    write(args.output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='mode', required=True)
    arm = commands.add_parser('arm')
    paired = commands.add_parser('paired')
    pair = commands.add_parser('compare')
    for command in (arm,pair,paired):
        command.add_argument('--inputs', type=Path, required=True)
        command.add_argument('--inputs-sha256', required=True)
        command.add_argument('--output', type=Path, required=True)
    for command in (arm,paired):
        command.add_argument('--serving-controls', type=Path, required=True)
        command.add_argument('--serving-controls-sha256', required=True)
        command.add_argument('--model-alias', required=True)
        command.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
        command.add_argument('--workers', type=int, default=32)
        command.add_argument('--server-max-num-seqs', type=int, default=48)
    arm.add_argument('--arm', choices=['base','adapter'], required=True)
    paired.add_argument('--adapter-alias',required=True)
    pair.add_argument('--base-run', type=Path, required=True)
    pair.add_argument('--adapter-run', type=Path, required=True)
    args = parser.parse_args()
    result=run_arm(args) if args.mode=='arm' else run_paired(args) if args.mode=='paired' else compare(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
