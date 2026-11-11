#!/usr/bin/env python3
"""Pinned synthetic initial-plan SFT data; reconstruction only, no inference/training."""
import argparse
from copy import deepcopy
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
MANIFEST_SHA = '8b68b85a41d2a58877605ee6788fe490380c4dbdca8331f9c475884339b3fc8c'
CORPUS_SHA = 'a55ffa31883561d30e835f3fad5c3d7671a8354f85d7022dfc66b7e9b443e856'
FREEZE_SHA = '1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d'
CONFIG_SHA = '29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
TOKENIZER = Path.home() / '.cache/huggingface/hub/models--google--gemma-4-12B-it/snapshots/43c9d014b231474fa7212dbb48a762566c2b255d'
TOKENIZER_PINS = {'config.json': '478c46e8d2c52d5c2d85bf67e3b3e8c90e7c9d91086cee27e3c267907e936bd9',
    'tokenizer_config.json': 'a62f4e85a47c0c136edaaa3a4f591fd6783717299a9def47e5ad03a49f6a5eb9',
    'tokenizer.json': '9788bdb6a021b3170357cd3587b5d622b1177561ad3c5bf43d73728fd71aeacb',
    'chat_template.jinja': 'ae53464bf3be25802b3a5b37def7fd89667067d7577049b3b2d74c4d8de4c6d4'}
AUTHOR_PINS = {'phone.py': 'c296eeed3eab046450e67c8ab2b86ce0ec9c37a98131284e8bb8f568eb7a988a',
    'worlds.py': 'fe44738a179b7ffb9a9923a1ce940bf501a420e8a87fddd16d5c70c75d6267fb',
    'build_teachers.py': '285a1b955c978b4e20ddb4d8a081f58769aea6c65675f39556c74bc8ccc9e833'}


def require(value, reason):
    if not value: raise ValueError(reason)


def sha(path):
    with Path(path).open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), default=str).encode()).hexdigest()


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def has_answer_fields(value):
    if isinstance(value, dict):
        return bool(set(value) & {'answer', 'gold', 'prediction', 'expected_answer', 'sql_results', 'correct'}) \
            or any(has_answer_fields(v) for v in value.values())
    return isinstance(value, list) and any(has_answer_fields(v) for v in value)


def retrieval_row(row):
    return {key: row[key] for key in ('business_id', 'question', 'as_of_date', 'plan')}


def check_pool(rows, train, validation):
    require(len(rows) == 256, 'R1_count')
    require(not any(has_answer_fields(row) or set(row) != {'business_id', 'question', 'as_of_date', 'plan'} for row in rows), 'R1_fields')
    forbidden = {row['business_id'] for row in validation}
    require(not any(row['business_id'] in forbidden for row in rows), 'validation_in_R1')
    require(rows[-18:] == [retrieval_row(row) for row in train], 'R1_synthetic_tail')


def check_selected(rows, teacher, validation):
    forbidden = {(r['question'], r['as_of_date']) for r in validation}
    require(all(row['business_id'] != teacher['business_id'] for row in rows), 'self_business_retrieval')
    require(all((r['question'], r['as_of_date']) not in forbidden for r in rows), 'validation_retrieval')
    require(all((r['question'], r['as_of_date']) != (teacher['question'], teacher['as_of_date']) for r in rows), 'self_target_retrieval')


def verify_teacher(row, certificate):
    require(not has_answer_fields(row), 'answer_fields')
    require(row['origin_kind'] == 'synthetic' and row['provenance_tag'] == 'provided_public_policy_fictional_source', 'teacher_origin')
    require(digest({k: v for k, v in row.items() if k != 'teacher_pair_sha256'}) == row['teacher_pair_sha256'], 'teacher_pair')
    require(digest(row['source_profile']) == row['profile_sha256'], 'teacher_profile_pin')
    require(certificate['decision'] == 'certified' and certificate['teacher_pair_sha256'] == row['teacher_pair_sha256']
            and certificate['source_bundle_sha256'] == row['source_bundle_sha256']
            and certificate['raw_reference_matches'] is True
            and certificate['authored_request_constraints_checked'] is True, 'certificate')


def load_inputs(directory):
    require(sha(directory / 'manifest.json') == MANIFEST_SHA, 'teacher_manifest_pin')
    manifest = json.loads((directory / 'manifest.json').read_text())
    freeze_path = ROOT / 'research/v45-goal/source-freeze.json'
    require(sha(freeze_path) == FREEZE_SHA, 'V45_freeze_pin')
    freeze = json.loads(freeze_path.read_text())
    require(len(manifest['source_files']) == 58, 'source58_count')
    for name, pin in manifest['source_files'].items():
        require(freeze.get(name) == pin and sha(ROOT / name) == pin, 'source58_pin:' + name)
    for name, pin in {**manifest['files'], **AUTHOR_PINS}.items():
        require(Path(name).name == name and sha(directory / name) == pin, 'teacher_artifact_pin:' + name)
    policy_path = ROOT / manifest['policy_path']
    require(sha(policy_path) == manifest['policy_sha256'], 'policy_pin')
    config_path = ROOT / 'research/v45-goal/candidate-config.json'
    require(sha(config_path) == CONFIG_SHA, 'serving_config_pin')
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig
    train, validation = read_rows(directory / 'teachers.jsonl'), read_rows(directory / 'validation.jsonl')
    certificates = {row['teacher_id']: row for row in json.loads((directory / 'certification.json').read_text())}
    require(len(train) == 18 and len(validation) == 6 and len(certificates) == 24, 'teacher_counts')
    allowlists = manifest['fictional_business_allowlist']
    require(not set(allowlists['train']) & set(allowlists['validation']), 'business_split')
    for split, rows in [('train', train), ('validation', validation)]:
        require({r['business_id'] for r in rows} == set(allowlists[split]), 'business_allowlist')
        for row in rows: verify_teacher(row, certificates[row['teacher_id']])
    corpus = directory / 'examples.combined.jsonl'
    require(sha(corpus) == CORPUS_SHA, 'R1_pin')
    pool = ExamplePool.load(corpus)
    require(pool.rows[:238] == ExamplePool.load(ROOT / 'src/plan/examples.jsonl').rows, 'R1_base')
    check_pool(pool.rows, train, validation)
    config = PlanConfig(**json.loads(config_path.read_text()))
    require(config.thinking and config.n_examples == 2 and config.retrieval == 'lexical'
            and config.structured_output and config.intent_source == 'deterministic', 'serving_config')
    return dict(manifest=manifest, train=train, validation=validation, certificates=certificates,
                allowlists=allowlists, pool=pool, policy=policy_path.read_text(), config=config)


def verify_source_files(teacher, source):
    require({p.name for p in source.iterdir() if p.is_file()} == set(teacher['source_file_pins']), 'source_inventory')
    for name, pin in teacher['source_file_pins'].items():
        require(Path(name).name == name and not (source / name).is_symlink() and sha(source / name) == pin, 'physical_source_pin')


def authored_world(teacher):
    from research.goal096.teaching import phone, worlds
    variant = 'train' if teacher['business_id'].endswith('_train') else 'validation'
    candidates = [phone.make_world(variant)] + worlds.make_worlds(variant)
    world, = [row for row in candidates if row['id'] == teacher['business_id']]
    require(digest({k: world[k] for k in ('id', 'tables', 'readme', 'calendar_start', 'calendar_end')})
            == teacher['source_bundle_sha256'], 'authored_world_pin')
    return world


def rebuild_context(teacher, source_root, work, policy, pool):
    import pandas as pd
    from src.agent.data_layer import build_business_db
    from src.plan.pipeline import PlanPipeline
    from src.plan.semantic import build_semantic
    from src.plan.names import NameIndex
    biz, case = teacher['teacher_id'].split(':', 1)
    require(biz == teacher['business_id'] and all(re.fullmatch(r'[A-Za-z0-9_-]+', x) for x in (biz, case)), 'source_path')
    source = source_root / biz / case / 'base/source'
    verify_source_files(teacher, source)
    world = authored_world(teacher)
    require(set(teacher['source_file_pins']) == set(world['tables']) | {'README.md'}, 'authored_source_inventory')
    for name, rows in world['tables'].items():
        require(hashlib.sha256(pd.DataFrame(rows).to_csv(index=False).encode()).hexdigest()
                == teacher['source_file_pins'][name], 'authored_table_pin')
    require(hashlib.sha256(world['readme'].encode()).hexdigest() == teacher['source_file_pins']['README.md'], 'authored_readme_pin')
    split = work / 'split'; data = split / 'data' / biz
    data.mkdir(parents=True)
    for name in teacher['source_file_pins']: shutil.copyfile(source / name, data / name)
    (split / 'rulebook.md').write_text(policy)
    start, end = date.fromisoformat(world['calendar_start']), date.fromisoformat(world['calendar_end'])
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    calendar = split / 'calendar.csv'
    pd.DataFrame({'date': list(map(str, days)), 'weekday': [d.isoweekday() for d in days],
                  'holiday': [''] * len(days)}).to_csv(calendar, index=False)
    raw = build_business_db(data, work / 'raw', calendar)
    sem = build_semantic(biz, raw, world['readme'], work / 'semantic', llm=None)
    require(sem.status == 'ok', 'native_semantic_status')
    pipe = PlanPipeline(split, {biz: raw}, work / 'semantic', None, pool)
    pipe._sems[biz] = (sem, NameIndex.from_semantic(sem))
    return pipe


def check_profile(teacher, pipe):
    from src.plan.prompt import profile_for_surface
    from src.plan.rules import enabled_fields
    sem, _ = pipe._sem_names(teacher['business_id'])
    profile = profile_for_surface(sem.profile, fields=enabled_fields(pipe.rulebook, sem.profile), extended_tools=True)
    require(digest(profile) == teacher['profile_sha256'] == digest(teacher['source_profile']), 'rebuilt_profile_drift')
    return digest(profile)


def question(teacher):
    return {**{k: teacher[k] for k in ('business_id', 'question', 'as_of_date')}, 'id': teacher['teacher_id']}


def initial_context(pipe, q, cfg):
    from src.plan.json_schema import surface_measures, surface_fields, build_decoder_json_schema
    from src.plan.rules import enabled_measures, enabled_fields, approved_ranking_criteria
    from src.plan.prompt import build_messages
    sem, _ = pipe._sem_names(q['business_id'])
    enabled = surface_measures(enabled_measures(pipe.rulebook, sem.profile), sem.profile, cfg.extended_tools)
    fields = enabled_fields(pipe.rulebook, sem.profile) & surface_fields(sem.profile, cfg.extended_tools)
    intent, _ = pipe._intent(q, cfg)
    candidates, audit = pipe.candidates(q), []
    examples = pipe.examples.pick(q['question'], q['business_id'], cfg.n_examples, enabled,
        candidates=candidates, comparisons=pipe.comparisons, policy=cfg.retrieval, intent=intent,
        allowed_businesses=cfg.allowed_example_businesses, audit=audit, fields=fields,
        extended_tools=cfg.extended_tools, profile=sem.profile)
    messages = build_messages(q['question'], q['as_of_date'], sem, enabled, candidates, examples, pipe.comparisons,
        structured_output=cfg.structured_output, fields=fields, extended_tools=cfg.extended_tools,
        tool_docs=cfg.tool_docs, source_fact_checks=cfg.source_fact_checks, intent=intent,
        ranking_criteria=approved_ranking_criteria(pipe.rulebook))
    response = {'type': 'json_schema', 'json_schema': {'name': 'plan_v4', 'schema':
        build_decoder_json_schema(enabled, pipe.comparisons, extended_tools=cfg.extended_tools,
                                  fields=fields, profile=sem.profile, source_fact_checks=cfg.source_fact_checks)}}
    return messages, response, audit, (examples, intent, enabled, fields)


def encode_target(tokenizer, messages, plan, max_length):
    from src.plan.json_schema import decoder_ordered_plan
    ids = lambda value: list(value['input_ids']) if hasattr(value, 'keys') else list(value)
    target = json.dumps(decoder_ordered_plan(plan, extended_tools=True), ensure_ascii=False, separators=(',', ':'))
    prompt = ids(tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, enable_thinking=True))
    complete = ids(tokenizer.apply_chat_template(messages + [{'role': 'assistant', 'content': target}],
                    tokenize=True, add_generation_prompt=False, enable_thinking=True))
    end = '<turn|>'
    continuation = ids(tokenizer(target + end, add_special_tokens=False))
    sequence = prompt + continuation
    require(complete[:len(sequence)] == sequence and sequence[-1] in tokenizer.all_special_ids, 'native_continuation_prefix')
    require(len(sequence) <= max_length, 'overlength_no_truncation')
    n = len(prompt)
    return dict(input_ids=sequence, attention_mask=[1] * len(sequence), labels=[-100] * n + continuation,
                loss_positions=list(range(n, len(sequence))), prompt_tokens=n, target_tokens=len(continuation),
                target_json=target, target_continuation=target + end)


def export(directory, source_root, work, output, tokenizer_dir=TOKENIZER, max_length=16384):
    require(not output.exists() and not work.exists(), 'fresh_output_and_work_required')
    inputs = load_inputs(directory)
    for name, pin in TOKENIZER_PINS.items(): require(sha(tokenizer_dir / name) == pin, 'tokenizer_pin')
    os.environ['HF_HUB_OFFLINE'] = '1'; os.environ['TRANSFORMERS_OFFLINE'] = '1'
    from transformers import AutoTokenizer
    from src.plan.engine import evaluate
    from src.plan.intent import check_intent
    from src.plan.scope import check_scope
    from src.plan.schema import validate
    from src.plan.json_schema import validate_surface
    from research.goal096.teaching.build_teachers import check_request_spec, check_requirements
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_dir, local_files_only=True)
    work.mkdir(parents=True); contexts, exported, quarantines = {}, {'train': [], 'validation': []}, []
    for split in ('train', 'validation'):
        for teacher in inputs[split]:
            try:
                verify_teacher(teacher, inputs['certificates'][teacher['teacher_id']])
                case = {**teacher, 'semantics': teacher['semantic_requirements']}; check_request_spec(case)
                biz = teacher['business_id']
                # Verify each physical input, even when its world shares one rebuilt context.
                verify_source_files(teacher, source_root / biz / teacher['teacher_id'].split(':')[1] / 'base/source')
                if biz not in contexts: contexts[biz] = rebuild_context(teacher, source_root, work / biz, inputs['policy'], inputs['pool'])
                pipe = contexts[biz]; check_profile(teacher, pipe)
                sem, names = pipe._sem_names(biz); check_requirements(sem, teacher)
                messages, response, audit, (examples, intent, enabled, fields) = initial_context(pipe, question(teacher), inputs['config'])
                check_selected(examples, teacher, inputs['validation'])
                validate(teacher['plan'], enabled, pipe.comparisons, fields=fields)
                validate_surface(teacher['plan'], True, profile=sem.profile)
                require(not any(f['state'] == 'contradiction' for f in check_intent(teacher['plan'], intent,
                    as_of=teacher['as_of_date'], calendar=pipe.cal)), 'current_intent_contradiction')
                require(not check_scope(teacher['plan'], teacher['question'], names, deterministic_intent=intent), 'current_scope_contradiction')
                actual = evaluate(teacher['plan'], sem, names, teacher['as_of_date'], pipe.cal)
                require(digest(actual) == inputs['certificates'][teacher['teacher_id']]['target_execution_sha256'], 'native_replay_drift')
                del actual
                preflight = pipe._source_preflight(question(teacher))
                direct = pipe._execute_source_plan(question(teacher), inputs['config'], intent, preflight)
                encoded = encode_target(tokenizer, messages, teacher['plan'], max_length)
                row = dict(teacher_id=teacher['teacher_id'], business_id=biz, split=split,
                    messages=messages, **encoded, provenance=dict(origin='reconstructed_initial_context_not_observed_trajectory',
                    teacher_pair_sha256=teacher['teacher_pair_sha256'], profile_sha256=teacher['profile_sha256'],
                    source_bundle_sha256=teacher['source_bundle_sha256'], prompt_sha256=digest(messages),
                    response_format_sha256=digest(response), retrieval=audit,
                    deterministic_branch_replayed_with_result=bool(direct and 'answer' in direct),
                    model_calls=0, thinking=True))
                require(not has_answer_fields(row), 'answer_field_in_export')
                exported[split].append(row)
            except Exception as error:
                quarantines.append({'teacher_id': teacher['teacher_id'], 'split': split,
                                    'reason': str(error)[:160], 'error_type': type(error).__name__})
    load_inputs(directory)  # Source/corpus bytes must remain pinned throughout reconstruction.
    output.mkdir(parents=True)
    for split, rows in exported.items():
        (output / (split + '.jsonl')).write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))
    (output / 'quarantine.json').write_text(json.dumps(quarantines, indent=2) + '\n')
    manifest = dict(status='initial_plan_export_no_training', train=len(exported['train']), validation=len(exported['validation']),
        quarantined=len(quarantines), DEV_certified_targets=0, source_freeze_sha256=FREEZE_SHA,
        teacher_manifest_sha256=MANIFEST_SHA, R1_sha256=CORPUS_SHA, source58=inputs['manifest']['source_files'],
        config_sha256=CONFIG_SHA, tokenizer=TOKENIZER_PINS, exporter_sha256=sha(__file__), max_length=max_length,
        model_calls=0, optimizer_steps=0, observed_model_trajectories=0,
        files={name: sha(output / name) for name in ('train.jsonl', 'validation.jsonl', 'quarantine.json')})
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--teachers', type=Path, default=ROOT / 'research/goal096/teaching')
    parser.add_argument('--source-root', type=Path, default=ROOT / 'local/goal096-teaching')
    parser.add_argument('--tokenizer-dir', type=Path, default=TOKENIZER)
    parser.add_argument('--work-root', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--max-length', type=int, default=16384)
    args = parser.parse_args(argv)
    print(json.dumps(export(args.teachers, args.source_root, args.work_root, args.output_dir,
                            args.tokenizer_dir, args.max_length)))


if __name__ == '__main__': main()
