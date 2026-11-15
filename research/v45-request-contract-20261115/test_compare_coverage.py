"""Fictional coverage mutations must fail before a treatment claim is emitted."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False))


def implementation():
    path = HERE/'compare_coverage.py'
    assert path.is_file(), 'source-only coverage comparator is not implemented'
    spec = importlib.util.spec_from_file_location('fictional_coverage_comparison', path)
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def seal_row(row):
    row['question_sha256'] = digest(row['question_metadata'])
    row['contract_sha256'] = digest(row['contract'])
    request = row['request']
    row['request_sha256'] = digest(request) if request is not None else None
    row['messages_sha256'] = digest(request['messages']) if request is not None else None
    row['schema_sha256'] = digest(request['kwargs'].get('response_format')) if request is not None else None
    return row


def save_run(path, manifest, rows):
    data = ''.join(json.dumps(seal_row(row), ensure_ascii=False)+'\n' for row in rows)
    (path/'coverage.jsonl').write_text(data)
    manifest['files_sha256'] = {'coverage.jsonl': sha(path/'coverage.jsonl')}
    manifest['outcome_counts'] = {name:sum(row['outcome']==name for row in rows) for name in {r['outcome'] for r in rows}}
    manifest['new_proof_counts'] = {name:sum(name in row['new_proof_names'] for row in rows) for name in {p for r in rows for p in r['new_proof_names']}}
    write(path/'study.json', manifest)


@pytest.fixture
def coverage(tmp_path):
    root = tmp_path/'coverage-v2';(root/'runs').mkdir(parents=True)
    fixed = {'/original/research/v45-goal/source-freeze.json':'1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d',
        '/original/research/v45-goal/candidate-config.json':'29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8',
        '/runtime/native_arm.py':json.loads((HERE/'NATIVE_COVERAGE_CODE.json').read_text())['runtime/native_arm.py'],
        '/runtime/support/protocol.py':'d770450cc1671e805586bc74bcf23aa1621921777ccd4c44edea2cc7d93501c1',
        '/runtime/support/run_study.py':'2b064282288c8c7598e8c5f1844aeb0ebe1a6fd9bf0d3c7f32c74e7d71c45466'}
    cfg = json.loads((HERE.parent/'v45-goal/candidate-config.json').read_text())
    for cohort,count in [('train100',100),('public1000',1000)]:
        rows = []
        for i in range(count):
            q = dict(id=f'fictional_{cohort}_{i}',business_id='fictional_shop',question='Fictional revenue?',as_of_date='2037-02-04')
            rows.append(dict(id=q['id'],business_id=q['business_id'],question_metadata=q,contract={'fields':{}},candidate_hints=[],new_proof_names=[],
                request={'messages':[{'role':'user','content':'Fictional initial prompt'}],'kwargs':{'response_format':{'type':'json_schema','json_schema':{'schema':{'type':'object'}}}}},
                outcome='planner_request',example_audit=[],selected_examples=[]))
        for arm,count_source in [('baseline',58),('candidate',60)]:
            path=root/'runs'/f'{cohort}-{arm}';path.mkdir()
            protected=dict(source={f'module_{i}.py':'a'*64 for i in range(count_source)},split={'questions.jsonl':'b'*64},prepared={'db/fictional.duckdb':'c'*64},fixed=fixed)
            manifest=dict(format=1,status='COMPLETE',mode='coverage',source_root=f'/source/{arm}',source_kind=arm,source_file_count=count_source,
                split_root=f'/{cohort}/split',prepared_root=f'/{cohort}/prepared',source_freeze_sha256=fixed['/original/research/v45-goal/source-freeze.json'],
                config_sha256=fixed['/original/research/v45-goal/candidate-config.json'],config=cfg,
                example_pool_sha256='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3',example_pool_rows=238,
                question_count=count,question_ids=[r['id'] for r in rows],questions_sha256='b'*64,business_ids=['fictional_shop'],workers=1,
                prepared_metadata={'cache_version':8,'semantic_version':36,'businesses':{'fictional_shop':{'metadata':'fictional'}}},
                protected_before=protected,protected_after=deepcopy(protected),reference_blind=True,preparation_performed=False,model_calls=0,network_calls=0,
                inputs_unchanged=True,cohort_complete=True,infrastructure_ids=[])
            save_run(path,manifest,deepcopy(rows))
    write(root/'worker-exit.json',{'returncode':0,'pid':123})
    write(root/'worker-launch.json',{'pid':123,'credential_environment_present':False})
    write(root/'state.json',{'phase':'COMPLETE','model_calls':0,'code_pins_unchanged':True})
    write(root/'arm-exits.json',{f'{c}-{a}':{'pid':123+i,'returncode':0} for i,(c,a) in enumerate((c,a) for c in ('train100','public1000') for a in ('baseline','candidate'))})
    return root


def mutate(root, change, arm='candidate', cohort='train100'):
    path=root/'runs'/f'{cohort}-{arm}'
    manifest=json.loads((path/'study.json').read_text())
    rows=[json.loads(line) for line in (path/'coverage.jsonl').read_text().splitlines()]
    change(manifest,rows)
    save_run(path,manifest,rows)


def add_proof(row):
    row['new_proof_names']=['statistic.period_total']
    row['contract']['fields']['statistic']={'state':'known','value':'period_total','spans':[[0,8]]}


def test_complete_unchanged_source_pair_has_no_consumed_treatment(coverage):
    result=implementation().compare(coverage)
    assert result['status']=='PASS_SOURCE_ONLY_PAIRED_COVERAGE'
    assert result['consumed_exposure_count']==0
    assert result['cohorts']['train100']['unchanged_without_new_proof']==100
    assert result['cohorts']['public1000']['question_count']==1000
    assert 'quality' not in result


@pytest.mark.parametrize('field,value',[('contract',{'fields':{'foreign':17}}),('candidate_hints',[{'value':'table 13'}]),
    ('selected_examples',[{'question':'Foreign example'}]),('example_audit',[{'row_index':11}]),('request',{'messages':[],'kwargs':{'response_format':{'type':'json_schema','json_schema':{'schema':{'type':'object'}}}}}),
    ('outcome','source_verified')])
def test_unproved_contract_entity_example_prompt_or_outcome_drift_is_rejected(coverage,field,value):
    mutate(coverage,lambda m,rs:rs[0].__setitem__(field,value))
    with pytest.raises(ValueError):implementation().compare(coverage)


def test_schema_drift_is_rejected_even_with_an_advertised_new_proof(coverage):
    def change(m,rs):
        add_proof(rs[0]);rs[0]['request']['kwargs']['response_format']['json_schema']['schema']['type']='array'
    mutate(coverage,change)
    with pytest.raises(ValueError,match='schema'):implementation().compare(coverage)


@pytest.mark.parametrize('field,value',[('status','RUNNING'),('cohort_complete',False),('model_calls',1),('network_calls',1),('inputs_unchanged',False),('config_sha256','f'*64)])
def test_incomplete_or_nonblind_or_unpinned_run_is_rejected(coverage,field,value):
    mutate(coverage,lambda m,rs:m.__setitem__(field,value))
    with pytest.raises(ValueError):implementation().compare(coverage)


@pytest.mark.parametrize('target',['cohort','question','prepared','protocol','config','baseline_proof','snapshot'])
def test_resealed_metadata_drift_cannot_pass_pairing(coverage,target):
    def change(m,rs):
        if target=='cohort':rs.pop()
        elif target=='question':rs[0]['question_metadata']['question']='Unrelated fictional request'
        elif target=='prepared':m['protected_before']['prepared']['db/fictional.duckdb']='e'*64;m['protected_after']=deepcopy(m['protected_before'])
        elif target=='protocol':m['protected_before']['fixed']['/runtime/support/protocol.py']='e'*64;m['protected_after']=deepcopy(m['protected_before'])
        elif target=='config':m['config']['n_examples']=3
        elif target=='baseline_proof':add_proof(rs[0])
        else:m['protected_after']['split']['questions.jsonl']='e'*64
    mutate(coverage,change,arm='baseline' if target=='baseline_proof' else 'candidate')
    with pytest.raises(ValueError):implementation().compare(coverage)


def test_new_proof_counts_only_a_changed_actual_planner_request(coverage):
    def change(m,rs):
        add_proof(rs[0]);rs[0]['request']['messages'][0]['content']+=' Period total proved.'
        add_proof(rs[1])
    mutate(coverage,change)
    result=implementation().compare(coverage)
    cohort=result['cohorts']['train100']
    assert cohort['new_proof_count']==2 and cohort['consumed_exposure_count']==1
    assert cohort['consumed_exposure_ids']==['fictional_train100_0']
    assert cohort['unconsumed_proof_ids']==['fictional_train100_1']
    assert cohort['cases'][0]['exposure']=='changed_planner_request'


def test_shadow_proof_before_source_verified_is_not_consumed_and_latency_is_ignored(coverage):
    def direct(m,rs):
        rs[0].update(outcome='source_verified',request=None,native_result={'status':'source_verified','intent':None,'prediction':{'type':'unanswerable'},'latency_s':1.2})
    mutate(coverage,direct,arm='baseline');mutate(coverage,direct)
    def shadow(m,rs):
        add_proof(rs[0]);rs[0]['native_result']['latency_s']=3.4
    mutate(coverage,shadow)
    result=implementation().compare(coverage)
    assert result['consumed_exposure_count']==0
    assert result['cohorts']['train100']['cases'][0]['native_result_changed'] is False


def test_changed_actual_source_plan_is_consumed(coverage):
    def direct(m,rs):
        add_proof(rs[0]);rs[0].update(outcome='source_plan',request=None,native_result={'status':'source_plan','intent':rs[0]['contract'],
            'prediction':{'type':'number','answer':17},'source_plan':{'plan':{'type':'number','measure':'revenue'},'answer':{'type':'number','answer':17}},'latency_s':1})
    mutate(coverage,direct)
    result=implementation().compare(coverage)
    assert result['consumed_exposure_count']==1
    assert result['cohorts']['train100']['cases'][0]['exposure']=='changed_direct_source_result'


def test_native_result_drift_is_rejected_without_new_proofs(coverage):
    def direct(m,rs):rs[0].update(outcome='source_verified',request=None,native_result={'status':'source_verified','prediction':{'type':'unanswerable'},'latency_s':1})
    mutate(coverage,direct,arm='baseline');mutate(coverage,direct)
    mutate(coverage,lambda m,rs:rs[0]['native_result'].__setitem__('prediction',{'type':'number','answer':17}))
    with pytest.raises(ValueError):implementation().compare(coverage)


def test_actual_worker_exit_is_required_before_comparison(coverage):
    write(coverage/'worker-exit.json',{'returncode':1,'pid':123})
    with pytest.raises(ValueError,match='exit'):implementation().compare(coverage)
