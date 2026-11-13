"""Fictional family/cache controls only; no real QA, DB, model or network."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).parent

def api():
    path = HERE / 'driver.py'
    assert path.exists(), 'the one-family pilot driver is missing'
    spec = importlib.util.spec_from_file_location('family_pilot_controls', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

@pytest.fixture
def cache(tmp_path, monkeypatch):
    driver = api()
    path = HERE.parent / 'dev160-source-repair-compat-review-r2/test_compatibility.py'
    spec = importlib.util.spec_from_file_location('original_pilot_fixture', path)
    owner = importlib.util.module_from_spec(spec); spec.loader.exec_module(owner)
    fixture = owner.pilot.__wrapped__(tmp_path, monkeypatch)
    prep = fixture.prep_value
    prep.update(source_freeze_sha256=driver.OLD_SOURCE_SHA, full_gate_sha256=driver.OLD_FULL_SHA)
    fixture.prep.write_text(json.dumps(prep))
    driver.PREP_SHA = sha(fixture.prep)
    source = json.loads((tmp_path/'SOURCE_FREEZE.json').read_bytes())
    return driver, fixture, tmp_path/'candidate', tmp_path/'raw', tmp_path/'fresh-work', source

def test_exact_old_cache_proof_reports_reuse_without_rewriting_history(cache):
    driver, fixture, root, split, work, source = cache
    before = fixture.prep.read_bytes()
    report = driver.validate_reuse(fixture.prep, root, split, work, source)
    assert report['cache_reuse_by_exact_dependency_proof'] is True
    assert report['new_preparation_performed'] is False and report['dependency_count'] == 27
    assert fixture.prep.read_bytes() == before

@pytest.mark.parametrize('kind', ['dependency', 'prepared'])
def test_reuse_refuses_dependency_or_cache_drift(cache, kind):
    driver, fixture, root, split, work, source = cache
    if kind == 'dependency': source[next(iter(fixture.prep_value['preparation_dependencies']))] = 'e'*64
    else: fixture.db.write_bytes(b'fictional drifted database')
    with pytest.raises(ValueError): driver.validate_reuse(fixture.prep, root, split, work, source)

def model(tmp_path, driver, family_name='gemma'):
    root = tmp_path/'model'; root.mkdir()
    files = {}
    for i, name in enumerate(sorted(driver.ASSET_NAMES[family_name])):
        path = root/name
        path.write_bytes(b'fictional runtime asset '+str(i).encode())
        files[path.name] = {'bytes': path.stat().st_size, 'sha256': sha(path)}
    family = {**driver.FAMILIES[family_name], 'root': str(root)}
    driver.FAMILIES = {**driver.FAMILIES, family_name: family}
    value = dict(repo=family['repo'], revision=family['revision'], total_parameters=11959730224 if family_name=='gemma' else 9653104368,
                 full_checkpoint=True, full_checkpoint_including_vision_and_MTP=family_name=='qwen35', files=files)
    proof = tmp_path/'model-proof.json'; proof.write_text(json.dumps(value))
    return dict(family=family_name, model_root=str(root), model_proof=str(proof)), value

@pytest.mark.parametrize('family_name', ['gemma', 'qwen35'])
def test_family_manifest_proves_complete_bounded_base_checkpoint(tmp_path, family_name):
    driver = api(); binding, proof = model(tmp_path, driver, family_name)
    family, files = driver.validate_model(binding)
    assert family['alias'] == driver.FAMILIES[family_name]['alias'] and len(files)==family['files']

@pytest.mark.parametrize('kind', ['revision', 'size', 'parameter'])
def test_wrong_model_manifest_cannot_start_an_arm(tmp_path, kind):
    driver = api(); binding, proof = model(tmp_path, driver)
    if kind == 'revision': proof['revision'] = '0'*40
    elif kind == 'size': proof['files']['config.json']['bytes'] += 1
    else: proof['total_parameters'] = 15000000001
    Path(binding['model_proof']).write_text(json.dumps(proof))
    with pytest.raises(ValueError): driver.validate_model(binding)

@pytest.mark.parametrize('kind', ['incomplete', 'renamed_weight'])
def test_manifest_must_prove_the_full_named_checkpoint(tmp_path, kind):
    driver = api(); binding, proof = model(tmp_path, driver)
    if kind == 'incomplete': proof['full_checkpoint'] = False
    else:
        root = Path(binding['model_root']); (root/'model.safetensors').rename(root/'unrelated.txt')
        proof['files']['unrelated.txt'] = proof['files'].pop('model.safetensors')
    Path(binding['model_proof']).write_text(json.dumps(proof))
    with pytest.raises(ValueError): driver.validate_model(binding)

@pytest.mark.parametrize('flag', ['--enable-lora', '--lora-modules=fictional', '--reasoning-parser wrong'])
def test_adapters_or_wrong_reasoning_protocol_are_refused(flag):
    driver = api(); family = driver.FAMILIES['gemma']
    argv = ['vllm', 'serve', family['root'], '--reasoning-parser', family['parser']]
    argv += flag.split()
    with pytest.raises(ValueError): driver.validate_family_argv(argv, family)

@pytest.fixture
def pilot(cache):
    driver, old, root, split, work, source = cache
    tmp = old.prep.parent
    full = tmp/'FULL_GATE.json'; value = json.loads(full.read_bytes())
    value.update(selected_cases=4485, passed=4472, deselected=1)
    full.write_text(json.dumps(value))
    driver.SOURCE_SHA = sha(tmp/'SOURCE_FREEZE.json'); driver.FULL_SHA = sha(full)
    driver.COHORT_SHA = sha(tmp/'fictional-cohort.json')
    model_binding, proof = model(tmp, driver)
    service = tmp/'service.json'
    service.write_text(json.dumps({'argv': ['vllm', 'serve', model_binding['model_root'], '--reasoning-parser', 'gemma4']}))
    fixed = [tmp/n for n in ['SOURCE_FREEZE.json', 'FULL_GATE.json', 'PREPARATION.json', 'service.json', 'fictional-cohort.json', 'model-proof.json']]
    fixed += [HERE/n for n in ['driver.py', 'controller.py', 'parent_driver.py', 'config.json', *driver.P.HELPERS]]
    fixed += [Path(model_binding['model_root'])/n for n in proof['files']]
    binding = dict(status='BOUND_FROZEN_MODEL_FAMILY_DEV160', native_root=str(tmp/'family-control'), source_root=str(root),
        source_map=str(tmp/'SOURCE_FREEZE.json'), full_gate=str(full), split=str(split), work=str(work),
        preparation=str(old.prep), service=str(service), cohort=str(tmp/'fictional-cohort.json'), config=str(HERE/'config.json'),
        protected_files={str(p):sha(p) for p in fixed}, **model_binding)
    path = tmp/'family-binding.json'; path.write_text(json.dumps(binding))
    driver.P.load_helper = old.driver.load_helper
    def run(mode='preflight'):
        driver.main(path, sha(path), 'gemma', mode)
        return json.loads((Path(binding['native_root'])/'out'/mode/'gemma/RESULT.json').read_bytes())
    return SimpleNamespace(driver=driver, run=run, binding=binding, path=path, old=old)

def test_registered_fictional_preflight_is_source_only_and_honest_reuse(pilot):
    result = pilot.run()
    assert result['status'] == 'PASS_SOURCE_ONLY_PREFLIGHT' and result['generation_calls'] == 0
    assert result['cache_reuse_by_exact_dependency_proof'] is True and result['new_preparation_performed'] is False

def test_final_changed_process_cannot_leave_success(pilot):
    calls = []
    def changed(_):
        calls.append(True); return {'max_num_seqs':48, 'pid':1 if len(calls)==1 else 2}
    pilot.old.guard.process_observation = changed
    with pytest.raises(ValueError): pilot.run()
    result = Path(pilot.binding['native_root'])/'out/preflight/gemma/RESULT.json'
    assert json.loads(result.read_bytes())['status'].startswith('FAILED')

@pytest.fixture
def inference(pilot):
    guard = pilot.driver.P.load_helper('train_guard.py')
    held = api().P.load_helper('train_guard.py')
    guard.strict_records, guard.infrastructure_failure = held.strict_records, held.infrastructure_failure
    guard.runtime_observation = lambda *_: {'stable': {'served': {'fictional': True}}}
    sys.modules['src.agent.llm'].LLMClient = lambda *a, **kw: SimpleNamespace()
    identity = sys.modules['src.plan.run_identity']; identity.digest = held.digest
    proof = json.loads(Path(pilot.binding['model_proof']).read_bytes())
    identity.build_run_identity = lambda *a, **kw: {'run_id':'placeholder', 'model':{'local_files':[[n,r['sha256']] for n,r in proof['files'].items()]}}
    submit = sys.modules['src.plan.submit']; submit.make_pipeline = lambda *a, **kw: SimpleNamespace()
    controls = SimpleNamespace(mutate=lambda rows:None)
    def plan(pipe, questions, cfg, journal, workers, *, gold, run_id):
        assert workers == 32 and gold is None and cfg.repair_source_inspection is False and cfg.thinking is True
        rows = [{**q, 'run_id':run_id, 'question_hash':held.digest(q), 'data_version':'8:38', 'status':'all_failed',
                 'prediction':None, 'samples':[{'status':'parse_failed', 'attempts':[{'finish_reason':'stop','prompt_tokens':11,'completion_tokens':7}]}]} for q in questions]
        controls.mutate(rows); journal.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    submit.plan = plan
    return pilot, controls

def test_complete_fictional_family_keeps_all_abstentions_and_known_usage(inference):
    pilot, _ = inference; result = pilot.run('inference')
    assert result['status'] == 'COMPLETE_UNSCORED_DEV160_FAMILY' and result['completed'] == 160
    assert result['recorded_generation_attempts'] == 160 and result['prompt_tokens'] == 1760
    assert result['completion_tokens'] == 1120 and result['usage_complete'] is True
    path = Path(pilot.binding['native_root'])/'out/inference/gemma/submission.jsonl'
    assert len(path.read_text().splitlines()) == 160

@pytest.mark.parametrize('defect', ['missing', 'duplicate', 'infra'])
def test_incomplete_or_infrastructure_family_never_closes(inference, defect):
    pilot, controls = inference
    def mutate(rows):
        if defect == 'missing': rows.pop()
        elif defect == 'duplicate': rows[-1] = dict(rows[0])
        else: rows[0].update(status='llm_error', samples=[{'status':'llm_error'}])
    controls.mutate = mutate
    with pytest.raises((ValueError, RuntimeError)): pilot.run('inference')
    path = Path(pilot.binding['native_root'])/'out/inference/gemma/RESULT.json'
    assert json.loads(path.read_bytes())['status'].startswith('FAILED')

def test_foreign_model_runtime_asset_cannot_close(inference):
    pilot, _ = inference
    path = Path(pilot.binding['model_root'])/'foreign.safetensors'; path.write_bytes(b'fictional foreign checkpoint')
    build = sys.modules['src.plan.run_identity'].build_run_identity
    def changed(*a, **kw):
        value = build(*a, **kw); value['model']['local_files'].append([path.name, sha(path)]); return value
    sys.modules['src.plan.run_identity'].build_run_identity = changed
    with pytest.raises(ValueError): pilot.run('inference')

@pytest.mark.parametrize('defect', [None, 'foreign_cache', 'open_attempt'])
def test_qwen_owned_provenance_is_explicit_closed_and_protected(tmp_path, defect):
    driver = api(); binding, proof = model(tmp_path, driver, 'qwen35'); root = Path(binding['model_root'])
    proof['assets_sha256'] = 'bb1a49207b4e7b65bcad9fc3ef13a1ff1fd780d57b7770115ae8b3e49cfddb55'
    Path(binding['model_proof']).write_text(json.dumps(proof)); (root/'MODEL_MANIFEST.json').write_bytes(Path(binding['model_proof']).read_bytes())
    (root/'OWNER.json').write_text(json.dumps(dict(repo=proof['repo'],revision=proof['revision'],assets_sha256=proof['assets_sha256'],model_root=str(root))))
    attempt = root/'attempts/123-456/RESULT.json'; attempt.parent.mkdir(parents=True)
    attempt.write_text(json.dumps(dict(repo=proof['repo'],revision=proof['revision'],model_loaded=False,model_generation_calls=0,
        status='RUNNING' if defect=='open_attempt' else 'MODEL_ASSETS_VERIFIED',finished_utc='2048-02-01T01:00:00+00:00',manifest_sha256=sha(root/'MODEL_MANIFEST.json'))))
    binding['model_provenance_files'] = {p.relative_to(root).as_posix():sha(p) for p in [root/'OWNER.json',root/'MODEL_MANIFEST.json',attempt]}
    if defect=='foreign_cache':
        foreign = root/'.cache/foreign.json'; foreign.parent.mkdir(); foreign.write_text('{}')
        binding['model_provenance_files'][foreign.relative_to(root).as_posix()] = sha(foreign)
    _, assets = driver.validate_model(binding)
    if defect is not None:
        with pytest.raises(ValueError): driver.model_identity_files(binding, assets)
    else: assert len(driver.model_identity_files(binding, assets)) == 16

def test_controller_refuses_inference_without_actual_preflight_wait(tmp_path):
    path = HERE/'controller.py'
    assert path.exists(), 'the actual-wait controller is missing'
    spec = importlib.util.spec_from_file_location('family_controller_controls', path)
    controller = importlib.util.module_from_spec(spec); spec.loader.exec_module(controller)
    with pytest.raises((ValueError, FileNotFoundError)):
        controller.preflight_admitted(tmp_path, 'gemma', 'b'*64, 'd'*64)
