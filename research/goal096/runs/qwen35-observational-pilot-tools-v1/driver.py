"""Qwen BI0 observational treatment; completed Gemma BI1 remains immutable."""
import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
PARENT_SHA = 'd7950b478f77fff2f69695b588c96f293b94180d9d3e6788aa8526b6f3f9465c'
COHORT_SHA = '143d4b4a62bd9b514226b8333971fdedd6abfd18c16f8d86397f60a2559fdaa9'
SOURCE_SHA = '328aa5df05229f38bc512f60eb05b7bf1c71a95f5e467027c18e69e7c85aade4'
FULL_SHA = '915b399d4ad08af423cb43ba3e3fa7ed1b560e13714924753cb56f437366f55c'
OLD_SOURCE_SHA = 'c578eb6fd117d9b4d0804e09b064df4c359a47e23e78386a3e7ad809a00663b0'
OLD_FULL_SHA = 'a2f117f2ba9a72ce243474227d5e1208c1c17302612d322a9dcfdd804a04c129'
PREP_SHA = 'c2930a2c52b637ce8e66f2a46ec8e2456327e52ff063b819688df31bd1e6cce1'
CONFIG_SHA = '9a21f3864900413ae4acd73e4d1d8924f2c293597e4c57b124563ba14d211b9a'
NATIVE_ROOT = '/marimo/goal096-qwen35-observational-dev160-v1'
SCOPE = 'joint_model_and_serving_bi_observational'
EXPECTED_ENV = {'VLLM_BATCH_INVARIANT': '0', 'VLLM_USE_FLASHINFER_SAMPLER': '0'}
PROC_ROOT = Path('/proc')
FAMILIES = {
    'gemma': dict(root='/marimo/goal096-models/gemma-43c9d014b231', alias='gemma-43c9d014b231-43c9d014b231', repo='google/gemma-4-12B-it', revision='43c9d014b231474fa7212dbb48a762566c2b255d', parser='gemma4', files=7),
    'qwen35': dict(root='/marimo/goal096-models/qwen35-c20223623576', alias='qwen35-9b-c2022362', repo='Qwen/Qwen3.5-9B', revision='c202236235762e1c871ad0ccb60c8ee5ba337b9a', parser='qwen3', files=13)}
ASSET_NAMES = {'gemma': {'chat_template.jinja', 'config.json', 'generation_config.json', 'model.safetensors', 'processor_config.json', 'tokenizer.json', 'tokenizer_config.json'},
    'qwen35': {'chat_template.jinja', 'config.json', 'merges.txt', 'model.safetensors.index.json', 'preprocessor_config.json', 'tokenizer.json', 'tokenizer_config.json', 'video_preprocessor_config.json', 'vocab.json'} | {f'model.safetensors-{i:05d}-of-00004.safetensors' for i in range(1, 5)}}
sys.dont_write_bytecode = True

def parent():
    import hashlib
    path = HERE/'parent_driver.py'
    if hashlib.sha256(path.read_bytes()).hexdigest() != PARENT_SHA: raise ValueError('unchanged parent driver')
    spec = importlib.util.spec_from_file_location('family_parent', path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value); return value

P = parent()
require, sha = P.require, P.sha

def serving_environment(service, expected):
    require(expected == EXPECTED_ENV, 'explicit BI0 serving treatment')
    pid = service.get('pid'); require(type(pid) is int and pid > 1, 'serving process PID')
    raw = (PROC_ROOT/str(pid)/'environ').read_bytes().split(b'\0'); observed = {}
    for key, value in expected.items():
        prefix = (key+'=').encode('ascii'); matches = [part[len(prefix):] for part in raw if part.startswith(prefix)]
        require(matches == [value.encode('ascii')], 'actual serving treatment differs'); observed[key] = value
    return observed

def observed_runtime(guard, llm, service, expected):
    value = guard.runtime_observation(llm, service)
    value['stable']['serving_environment'] = serving_environment(service, expected)
    return value

def validate_reuse(path, root, split, work, source):
    require(sha(path) == PREP_SHA, 'original V66 preparation pin')
    prep = json.loads(Path(path).read_bytes())
    P.validate_preparation(prep, root, split, work, source, OLD_SOURCE_SHA, OLD_FULL_SHA)
    return dict(cache_reuse_by_exact_dependency_proof=True, new_preparation_performed=False,
        original_preparation_sha256=PREP_SHA, original_source_sha256=OLD_SOURCE_SHA,
        original_full_sha256=OLD_FULL_SHA, dependency_count=27,
        raw_sha256=prep['raw_inputs_sha256'], prepared_sha256=prep['prepared_files'])

def validate_model(binding):
    family = FAMILIES[binding['family']]
    require(binding['model_root'] == family['root'], 'known family model root')
    proof = json.loads(Path(binding['model_proof']).read_bytes())
    require(proof.get('repo') == family['repo'] and proof.get('revision') == family['revision'], 'base checkpoint provenance')
    require(type(proof.get('total_parameters')) is int and 0 < proof['total_parameters'] <= 15000000000, 'complete parameter eligibility')
    if binding['family'] == 'qwen35':
        require(proof['total_parameters'] == 9653104368 and proof.get('full_checkpoint_including_vision_and_MTP') is True, 'full Qwen vision/MTP checkpoint')
    else: require(proof['total_parameters'] == 11959730224 and proof.get('full_checkpoint') is True, 'complete Gemma checkpoint')
    files = proof.get('files', {}); require(set(files) == ASSET_NAMES[binding['family']], 'complete named runtime asset manifest')
    paths = {}
    for name, entry in files.items():
        require(isinstance(name, str) and Path(name).name == name and name not in {'.', '..'}, 'runtime asset basename')
        path = Path(family['root'])/name
        require(path.stat().st_nlink == 1 and path.stat().st_size == entry['bytes'] and sha(path) == entry['sha256'], 'runtime asset bytes')
        paths[str(path)] = entry['sha256']
    return family, paths

def validate_family_argv(argv, family):
    require(not any(a.split('=', 1)[0] in {'--enable-lora', '--lora-modules', '--qlora-adapter-name-or-path', '--quantization'} for a in argv), 'base checkpoint without adapters or quantization')
    require(argv.count('--reasoning-parser') == 1 and argv.index('--reasoning-parser')+1 < len(argv)
        and argv[argv.index('--reasoning-parser')+1] == family['parser'], 'family reasoning protocol')
    if family['parser'] == 'qwen3': require('--language-model-only' in argv, 'Qwen text-only serving')

def model_identity_files(binding, assets):
    provenance = binding.get('model_provenance_files', {})
    if binding['family'] == 'gemma':
        require(not provenance, 'Gemma runtime has no owned-worker ledger'); return assets
    root = Path(binding['model_root']); names = set(provenance)
    known = {'OWNER.json', 'MODEL_MANIFEST.json', '.cache/hf-home/.agent_harnesses.json'}
    require({'OWNER.json', 'MODEL_MANIFEST.json'} < names and all(n in known
        or re.fullmatch(r'attempts/[0-9]+-[0-9]+/RESULT\.json', n) for n in names), 'sealed known Qwen provenance layout')
    require(all(sha(root/n) == pin for n, pin in provenance.items()), 'sealed provenance bytes')
    if '.cache/hf-home/.agent_harnesses.json' in names:
        require(provenance['.cache/hf-home/.agent_harnesses.json'] == '6b9243071c605c41a973720cb3b09dd8419eb0c4a5de23d31ccc1ef8ca665017', 'exact known opaque harness provenance')
    owner = json.loads((root/'OWNER.json').read_bytes()); proof = json.loads(Path(binding['model_proof']).read_bytes())
    family = FAMILIES['qwen35']; require(owner.get('repo') == family['repo'] and owner.get('revision') == family['revision']
        and owner.get('model_root') == str(root) and owner.get('assets_sha256') == proof.get('assets_sha256')
        == 'bb1a49207b4e7b65bcad9fc3ef13a1ff1fd780d57b7770115ae8b3e49cfddb55', 'owned public checkpoint lineage')
    require(provenance['MODEL_MANIFEST.json'] == sha(binding['model_proof']), 'owned manifest is the bound model proof')
    completed = 0
    for name in names - known:
        value = json.loads((root/name).read_bytes())
        require(value.get('repo') == family['repo'] and value.get('revision') == family['revision'] and value.get('model_loaded') is False
            and type(value.get('model_generation_calls')) is int and value['model_generation_calls'] == 0
            and value.get('status') in {'FAILED', 'MODEL_ASSETS_VERIFIED'} and isinstance(value.get('finished_utc'), str) and value['finished_utc'], 'closed source-only asset attempt')
        if value['status'] == 'MODEL_ASSETS_VERIFIED':
            require(value.get('manifest_sha256') == provenance['MODEL_MANIFEST.json'], 'successful attempt manifest'); completed += 1
    require(completed > 0, 'completed owned asset transfer')
    return {**assets, **{str(root/n): pin for n, pin in provenance.items()}}

def load_binding(path, expected_sha, family_name):
    require(sha(path) == expected_sha, 'binding hash')
    b = json.loads(Path(path).read_bytes())
    require(b.get('status') == 'BOUND_QWEN35_BI0_OBSERVATIONAL_DEV160' and b.get('family') == family_name == 'qwen35'
        and b.get('native_root') == NATIVE_ROOT and b.get('comparison_scope') == SCOPE
        and b.get('expected_serving_environment') == EXPECTED_ENV, 'reviewed isolated BI0 binding required')
    required = {'native_root', 'source_root', 'source_map', 'full_gate', 'split', 'work', 'preparation', 'service', 'model_root', 'model_proof', 'cohort', 'config', 'protocol', 'protected_files'}
    require(required <= b.keys(), 'complete family binding')
    require(all(sha(p) == pin for p, pin in b['protected_files'].items()), 'protected binding inputs')
    paths = {b[k] for k in ('source_map', 'full_gate', 'preparation', 'service', 'model_proof', 'cohort', 'config', 'protocol')}
    paths.update(str(HERE/n) for n in ('driver.py', 'controller.py', 'parent_driver.py', *P.HELPERS))
    require(paths <= b['protected_files'].keys(), 'unsealed required inputs')
    require(sha(b['source_map']) == SOURCE_SHA and sha(b['full_gate']) == FULL_SHA
        and sha(b['cohort']) == COHORT_SHA and sha(b['config']) == CONFIG_SHA, 'shared source/FULL/cohort/config pins')
    return b

def main(binding_path, binding_sha, family_name, mode):
    b = load_binding(binding_path, binding_sha, family_name)
    require(mode in {'preflight', 'inference'}, 'registered execution mode')
    root, split, work = (Path(b[k]) for k in ('source_root', 'split', 'work'))
    require(not (split/'answers.jsonl').exists() and not (split/'answers.jsonl').is_symlink(), 'references outside inference split')
    freeze = json.loads(Path(b['source_map']).read_bytes()); full = json.loads(Path(b['full_gate']).read_bytes())
    require(len(freeze) == 60 and all(sha(root/n) == pin for n, pin in freeze.items()), 'frozen V67 source60')
    require(full['status'] == 'PASS_NATIVE_FULL_CPU_GATE' and type(full['returncode']) is int and full['returncode'] == full['failures'] == full['errors'] == 0
        and (full['selected_cases'], full['passed'], full['skipped'], full['deselected']) == (4485, 4472, 13, 1)
        and full['source_freeze_sha256'] == SOURCE_SHA and full['source_before_after_unchanged'] is True, 'actual V67 native gate')
    reuse = validate_reuse(b['preparation'], root, split, work, freeze)
    family, model_files = validate_model(b)
    model_files = model_identity_files(b, model_files)
    require(all(b['protected_files'].get(n) == pin for n, pin in model_files.items()), 'runtime assets protected before/after')
    cohort = json.loads(Path(b['cohort']).read_bytes())
    require((cohort['all_headers'], cohort['selected'], cohort['selected_businesses']) == (3000, 160, 20), 'frozen DEV160 population')
    questions, selection = P.select_questions((split/'questions.jsonl').read_bytes(), cohort)
    require(set(Counter(q['business_id'] for q in questions).values()) == {8}, 'eight per DEV business')
    businesses = sorted({q['business_id'] for q in questions})
    sys.path.insert(0, str(root))
    import src
    require(Path(src.__file__).resolve().parent == root/'src', 'exact production import')
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanConfig
    from src.plan.run_identity import build_run_identity, digest
    from src.plan.submit import EXAMPLES, make_pipeline, plan
    ready, guard = P.load_helper('runner_readiness.py'), P.load_helper('train_guard.py')
    guard.MODEL_ROOT, guard.MODEL, guard.REVISION = family['root'], family['alias'], family['revision']
    service = json.loads(Path(b['service']).read_bytes())
    process = guard.process_observation(service); validate_family_argv(service['argv'], family)
    environment = serving_environment(service, b['expected_serving_environment'])
    require(process['max_num_seqs'] == 48, 'declared serving capacity48')
    databases = ready.validate_prepared(split, work, businesses)
    cfg = PlanConfig(**json.loads(Path(b['config']).read_bytes()))
    out = Path(b['native_root'])/'out'/mode/family_name
    require(not out.exists() and all(not out.resolve().is_relative_to(p.resolve()) for p in (root, split, work, Path(family['root']))), 'fresh isolated output; no resume/replacement')
    out.mkdir(parents=True)
    fixed = [Path(p) for p in b['protected_files']] + [Path(binding_path), split/'questions.jsonl']
    before = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed)
    P.write_json(out/'frozen-before.json', before); P.write_rows(out/'questions.jsonl', questions); P.write_json(out/'selection.json', selection)
    shared = dict(source_sha256=SOURCE_SHA, full_sha256=FULL_SHA, cohort_sha256=COHORT_SHA, config_sha256=CONFIG_SHA,
        raw_sha256=reuse['raw_sha256'], prepared_sha256=reuse['prepared_sha256'], workers=32, serving_capacity=48, top_k=64, top_p=.95)
    P.write_json(out/'shared-inputs.json', shared)
    started = time.monotonic()
    result = dict(status='RUNNING', family=family_name, mode=mode, selected=160, shared_inputs_sha256=digest(shared),
        comparison_scope=SCOPE, actual_serving_environment=environment,
        cache_reuse_by_exact_dependency_proof=True, new_preparation_performed=False, original_preparation_sha256=PREP_SHA,
        reference_supplied_to_pipeline=False, whole_question_infrastructure_retries=0)
    try:
        if mode == 'preflight': result.update(status='PASS_SOURCE_ONLY_PREFLIGHT', ready_businesses=len(databases), generation_calls=0)
        else:
            os.environ.update(MODEL_PATH=family['root'], MODEL_REVISION=family['revision'], TOKENIZER_REVISION=family['revision'])
            llm = LLMClient('http://127.0.0.1:8000/v1', family['alias'])
            runtime = observed_runtime(guard, llm, service, b['expected_serving_environment']); P.write_json(out/'runtime-before.json', runtime)
            identity = build_run_identity(split, questions, cfg, family['alias'], examples=EXAMPLES,
                base_url='http://127.0.0.1:8000/v1', model_info=runtime['stable']['served'], workers=32, business_ids=businesses)
            actual_model = identity['model']['local_files']; expected_model = {Path(n).relative_to(family['root']).as_posix(): pin for n, pin in model_files.items()}
            require(len(actual_model) == len(dict(actual_model)) and dict(actual_model) == expected_model, 'exact checkpoint and sealed provenance identity')
            identity.pop('run_id'); identity['family_pilot'] = dict(family=family_name, binding_sha256=binding_sha, cohort_sha256=COHORT_SHA,
                shared_inputs_sha256=digest(shared), workers=32, infrastructure_retries=0, runtime=runtime['stable'], protected_snapshot_sha256=digest(before), cache_reuse_by_exact_dependency_proof=True)
            run_id = identity['run_id'] = digest(identity); P.write_json(out/'records.run.json', identity)
            journal = out/'records.jsonl'; pipe = make_pipeline(split, databases, work, llm)
            plan(pipe, questions, cfg, journal, 32, gold=None, run_id=run_id)
            rows = [json.loads(line) for line in journal.read_text().splitlines()]
            records, attempts = guard.strict_records(rows, questions, run_id, 0)
            require(not any(guard.infrastructure_failure(r) for r in records.values()), 'infrastructure failure remains unclosed')
            submission = P.terminal_submission(questions, rows, run_id); P.write_rows(out/'submission.jsonl', submission)
            after_runtime = observed_runtime(guard, llm, service, b['expected_serving_environment']); P.write_json(out/'runtime-after.json', after_runtime)
            require(runtime['stable'] == after_runtime['stable'], 'same stable runtime within family')
            model_attempts = [a for r in rows for s in r.get('samples', []) for a in s.get('attempts', [])]
            result.update(status='COMPLETE_UNSCORED_DEV160_FAMILY', completed=160, run_id=run_id,
                terminal_statuses=dict(Counter(r['status'] for r in rows)), recorded_generation_attempts=len(model_attempts),
                cutoffs=sum(a.get('finish_reason') == 'length' for a in model_attempts),
                submission_sha256=sha(out/'submission.jsonl'), records_sha256=sha(journal))
            for field in ('prompt_tokens', 'completion_tokens'):
                values = [a.get(field) for a in model_attempts]
                result[field] = sum(v for v in values if type(v) is int and v >= 0)
                result['missing_'+field.removesuffix('s')+'_counts'] = sum(type(v) is not int or v < 0 for v in values)
            result['usage_complete'] = not (result['missing_prompt_token_counts'] or result['missing_completion_token_counts'])
            result['token_usage_basis'] = 'Known recorded usage subtotal; missing counts explicit. SDK retries not counted separately.'
    except BaseException as error:
        result.update(status='FAILED_CLOSED', error_type=type(error).__name__); raise
    finally:
        try:
            after = ready.artifact_snapshot(root, split, work, businesses, freeze, fixed, validate=False)
            P.write_json(out/'frozen-after.json', after); result['protected_unchanged'] = before == after
            if before != after: result['status'] = 'FAILED_PROTECTED_INPUT_CHANGE'
            require(before == after, 'protected inputs changed')
            require(guard.process_observation(service) == process, 'service process changed')
            require(serving_environment(service, b['expected_serving_environment']) == environment, 'serving treatment changed')
        except BaseException as error:
            if not result['status'].startswith('FAILED'): result['status'] = 'FAILED_FINAL_CLOSURE'
            result['closure_error_type'] = type(error).__name__; raise
        finally:
            result['wall_s'] = round(time.monotonic()-started, 3); P.write_json(out/'RESULT.json', result)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binding', type=Path, required=True); parser.add_argument('--binding-sha256', required=True)
    parser.add_argument('--family', choices=tuple(FAMILIES), required=True); parser.add_argument('--mode', choices=('preflight', 'inference'), required=True)
    args = parser.parse_args(); main(args.binding, args.binding_sha256, args.family, args.mode)
