"""Independent fictional preflight controls. No native, DB, model or network calls."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


TOOLS = Path(__file__).parents[1]/'dev160-source-repair-tools-v1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location('independent_pilot_driver', TOOLS/'driver.py')
    driver = importlib.util.module_from_spec(spec); spec.loader.exec_module(driver)
    root = tmp_path/'candidate'; (root/'src').mkdir(parents=True)
    source = {}
    for i in range(60):
        path = root/'src'/('__init__.py' if i == 0 else f'fictional_{i}.py')
        path.write_text(f'fictional = {i}\n'); source[path.relative_to(root).as_posix()] = sha(path)
    split = tmp_path/'raw'; split.mkdir(); work = tmp_path/'fresh-work'
    for family in ['db','sem','metadata']:(work/family).mkdir(parents=True)
    for i in range(30):
        business = 'fictional-'+str(i)
        for family,suffix,raw in [('db','.duckdb',b'fictional prepared values A'),
            ('db','.meta.json',json.dumps({'business_id':business,'fingerprint':['fictional']}).encode()),
            ('sem','.sem.duckdb',b'fictional semantic values'),
            ('sem','.semantic.json',json.dumps({'biz':business,'version':38,'status':'ok','fingerprint':['fictional']}).encode())]:
            (work/family/(business+suffix)).write_bytes(raw)
    db = work/'db/fictional-0.duckdb'
    frozen_prepared = {path.relative_to(work).as_posix():sha(path) for path in work.rglob('*') if path.is_file()}
    assert len(frozen_prepared)==120

    def save(name, value):
        path = tmp_path/name; path.write_text(json.dumps(value)); return path

    source_map = save('SOURCE_FREEZE.json', source)
    full = save('FULL_GATE.json', dict(status='PASS_NATIVE_FULL_CPU_GATE', returncode=0, failures=0,
        errors=0, passed=4462, skipped=13, selected_cases=4475, source_freeze_sha256=sha(source_map),
        candidate_name='V66-source-inspection', source_before_after_unchanged=True))
    prep_value = dict(status='native_train_sources_prepared_no_inference', source_freeze_sha256=sha(source_map),
        full_gate_sha256=sha(full), prepared_files=frozen_prepared, cold=True, old_cache_adopted=False,
        preparation_llm_calls=0, model_calls=0, question_payloads_decoded=0, reference_files_opened=0,
        metadata_cards_supplied=False, raw_before_after_unchanged=True, source_before_after_unchanged=True,
        cache_version=8, semantic_version=38, source_archive_sha256='a'*64,
        config_sha256='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8',
        businesses=['fictional-'+str(i) for i in range(30)],
        preparation_dependencies=dict(list(source.items())[:27]),failed={},
        databases={'fictional-'+str(i):str(work/'db'/('fictional-'+str(i)+'.duckdb')) for i in range(30)},
        readiness={'fictional-'+str(i):str(work/'db'/('fictional-'+str(i)+'.duckdb')) for i in range(30)},
        duckdb_version='1.5.4',worker_sha256='b'*64,source_report_sha256='c'*64)
    prep = save('PREPARATION.json', prep_value); service = save('service.json', {'fictional': True})
    values = []; selected = []
    for i in range(3000):
        business = 'fictional-'+str(i % 20)
        q = dict(id='fictional-q-'+str(i), business_id=business,
                 question='A wholly fictional request '+str(i), as_of_date='2048-02-01')
        line = json.dumps(q).encode(); values.append(line)
        if i < 160:
            selected.append(dict(id=q['id'], business_id=business, raw_row_sha256=hashlib.sha256(line).hexdigest()))
    raw = b'\n'.join(values)+b'\n'; (split/'questions.jsonl').write_bytes(raw)
    (split/'rulebook.md').write_bytes(b'wholly fictional policy')
    (split/'calendar.csv').write_bytes(b'wholly fictional calendar')
    for i in range(158):
        folder = split/'data'/('fictional-'+str(i%30));folder.mkdir(parents=True,exist_ok=True)
        (folder/('Fictional'+str(i)+'.csv')).write_bytes(b'Item,Qty\nFictional,1\n')
    prep_value['raw_inputs_sha256'] = {path.relative_to(split).as_posix():sha(path) for path in split.rglob('*') if path.is_file()}
    assert len(prep_value['raw_inputs_sha256'])==161
    prep.write_text(json.dumps(prep_value))
    cohort = save('fictional-cohort.json', dict(question_file_sha256=hashlib.sha256(raw).hexdigest(),
        rows=selected, selected=160, selected_businesses=20, all_headers=3000))
    driver.COHORT_SHA = sha(cohort)
    base = dict(n_samples=3, max_repairs=2, max_tokens=4096, temperature=.6, thinking=True,
        intent_checks=True, intent_source='deterministic', source_fact_checks=True,
        repair_context=True, repair_source_inspection=False)
    arms = {name:copy.deepcopy(base) for name in driver.ARMS}
    arms['repair_context_and_source_inspection']['repair_source_inspection'] = True
    arms['repair_context_no_thinking']['thinking'] = False
    configs = {name:str(save(name+'.json', value)) for name,value in arms.items()}
    fixed = [source_map, full, prep, service, cohort, *map(Path, configs.values()),
             TOOLS/'driver.py', *[TOOLS/name for name in driver.HELPERS]]
    binding = dict(status='BOUND_FROZEN_DEV160_PILOT', native_root=str(tmp_path/'native-control'),
        source_root=str(root), source_map=str(source_map), full_gate=str(full), split=str(split), work=str(work),
        preparation=str(prep), service=str(service), model_root='/marimo/goal096-models/gemma-43c9d014b231',
        cohort=str(cohort), configs=configs, protected_files={str(path):sha(path) for path in fixed})

    # Stub the real runtime/import boundary. The driver still runs its real binding,
    # metadata, whole-pool selection, serialization and completion checks.
    def prohibited(*args, **kwargs):
        raise AssertionError('runtime/DB/model execution is outside this source-only review')
    modules = {name:ModuleType(name) for name in ['src','src.agent','src.agent.llm','src.plan',
        'src.plan.pipeline','src.plan.run_identity','src.plan.submit']}
    modules['src'].__file__ = str(root/'src/__init__.py')
    modules['src.agent.llm'].LLMClient = prohibited
    modules['src.plan.pipeline'].PlanConfig = lambda **kw:SimpleNamespace(**kw)
    modules['src.plan.run_identity'].build_run_identity = prohibited
    modules['src.plan.run_identity'].digest = lambda value:hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
    modules['src.plan.submit'].EXAMPLES = tmp_path/'unused-fictional-examples'
    modules['src.plan.submit'].make_pipeline = modules['src.plan.submit'].plan = prohibited
    for name,module in modules.items():monkeypatch.setitem(sys.modules,name,module)
    monkeypatch.setattr(sys,'path',list(sys.path))
    process = dict(max_num_seqs=48, pid=99999, birth=123)
    guard = SimpleNamespace(process_observation=lambda receipt:dict(process))
    ready = SimpleNamespace(validate_prepared=lambda split,work,businesses:{b:work/'db'/(b+'.duckdb') for b in businesses},
        artifact_snapshot=lambda *a,**kw:{'prepared':{path.relative_to(work).as_posix():sha(path)
            for path in work.rglob('*') if path.is_file()}})
    original_load = driver.load_helper
    driver.load_helper = lambda name:ready if name=='runner_readiness.py' else guard if name=='train_guard.py' else original_load(name)

    def run():
        binding['protected_files'][str(prep)] = sha(prep)
        path = save('binding.json',binding)
        driver.main(path,sha(path),'repair_context_only','preflight')
        result = Path(binding['native_root'])/'out/preflight/repair_context_only/RESULT.json'
        return json.loads(result.read_text())

    return SimpleNamespace(driver=driver,run=run,prep=prep,prep_value=prep_value,db=db,guard=guard,
        result=Path(binding['native_root'])/'out/preflight/repair_context_only/RESULT.json')


def test_fictional_registered_preflight_has_no_generation(pilot):
    result = pilot.run()
    assert result['status']=='PASS_SOURCE_ONLY_PREFLIGHT' and result['generation_calls']==0


def test_preparation_semantic_claims_cannot_be_ignored(pilot):
    pilot.prep_value.update(status='FAILED',cold=False,old_cache_adopted=True,model_calls=1)
    pilot.prep.write_text(json.dumps(pilot.prep_value))
    with pytest.raises(ValueError):pilot.run()


def test_changed_prepared_bytes_cannot_be_adopted_as_fresh(pilot):
    pilot.db.write_bytes(b'fictional prepared values B')
    with pytest.raises(ValueError):pilot.run()


def test_final_service_failure_must_not_leave_a_success_result(pilot):
    calls = []
    def observation(receipt):
        calls.append(True)
        if len(calls)>1:raise ValueError('fictional service changed')
        return dict(max_num_seqs=48,pid=99999,birth=123)
    pilot.guard.process_observation = observation
    with pytest.raises(ValueError):pilot.run()
    assert json.loads(pilot.result.read_text())['status'].startswith('FAILED')
