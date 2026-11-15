"""Fictional input gates and native no-network request capture."""
from datetime import date, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
SUPPORT = HERE.parent/'v45-model-rerank-public-20261115/support'
BASE = next(p/'research/goal096/frozen-v45' for p in HERE.parents if (p/'research/goal096/frozen-v45').is_dir())
PYTHON = Path('/home/pineapple/Desktop/projects/zaic26/.venv/bin/python')


def load():
    path = HERE/'native_arm.py'
    assert path.is_file(), 'native request-contract arm is not implemented'
    spec = importlib.util.spec_from_file_location('request_contract_native_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_offline_capture_stops_before_native_repairs_and_keeps_complete_request():
    module = load()
    client = module.CaptureClient()
    messages = [{'role':'user','content':'Invented request'}]
    kwargs = {'seed':7,'response_format':{'type':'json_schema','json_schema':{'schema':{'type':'object'}}}}
    with pytest.raises(module.RequestCaptured):
        client.chat(messages, **kwargs)
    messages[0]['content'] = 'mutated'
    assert client.request == {'messages':[{'role':'user','content':'Invented request'}], 'kwargs':kwargs}
    assert not issubclass(module.RequestCaptured, Exception)


def test_tree_hashes_linked_inputs_by_bytes_and_rejects_cycles_or_live_artifacts(tmp_path):
    module = load()
    raw = tmp_path/'raw';raw.mkdir();(raw/'invented.csv').write_text('value\n17\n')
    root = tmp_path/'split';root.mkdir();(root/'data').symlink_to(raw,target_is_directory=True)
    assert module.input_tree(root) == {'data/invented.csv':hashlib.sha256(b'value\n17\n').hexdigest()}
    (raw/'cycle').symlink_to(root,target_is_directory=True)
    with pytest.raises(ValueError,match='cycle'):
        module.input_tree(root)
    (raw/'cycle').unlink();(raw/'cache.duckdb.wal').write_text('live')
    with pytest.raises(ValueError,match='live'):
        module.input_tree(root)


def test_loaded_helpers_are_pinned_before_execution(tmp_path):
    module = load()
    helpers = tmp_path/'support';shutil.copytree(SUPPORT, helpers)
    loaded = module.load_helpers(helpers)
    assert loaded['run_study'].load_questions
    (helpers/'protocol.py').write_text("raise RuntimeError('must not execute')\n")
    with pytest.raises(ValueError,match='helper pin'):
        module.load_helpers(helpers)



@pytest.mark.parametrize('cache_name',[
    'plan/__pycache__/fictional.cpython-311.pyc',
    'plan/fictional.pyc',
    'plan/fictional.pyo',
])
def test_source_gate_rejects_valid_unpinned_bytecode_before_import(tmp_path,cache_name):
    module = load()
    source = tmp_path/'source'
    shutil.copytree(BASE/'src',source/'src',ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo'))
    metadata = source/'research/v45-goal';metadata.mkdir(parents=True)
    for name in ('source-freeze.json','candidate-config.json'):
        shutil.copyfile(BASE/'research/v45-goal'/name,metadata/name)
    fictional = tmp_path/'fictional.py'
    fictional.write_text("raise RuntimeError('unpinned bytecode must never execute')\n")
    cached = source/'src'/cache_name;cached.parent.mkdir(parents=True,exist_ok=True)
    py_compile.compile(str(fictional),cfile=str(cached),doraise=True)
    with pytest.raises(ValueError,match='bytecode cache'):
        module.validate_source(source)


def test_prepared_version_gate_rejects_rebuilt_semantics_and_cache(tmp_path):
    module = load()
    prepared = tmp_path/'prepared'
    for folder in ('db','sem'):(prepared/folder).mkdir(parents=True)
    for filename in ('db/fictional.duckdb','sem/fictional.sem.duckdb'):(prepared/filename).write_bytes(b'fixture')
    (prepared/'db/fictional.meta.json').write_text(json.dumps({'fingerprint':[8]}))
    semantic = prepared/'sem/fictional.semantic.json'
    semantic.write_text(json.dumps({'version':36,'status':'ok'}))
    assert module.prepared_inputs(prepared,['fictional'])['semantic_version'] == 36
    semantic.write_text(json.dumps({'version':37,'status':'ok'}))
    with pytest.raises(ValueError,match='SEM36'):
        module.prepared_inputs(prepared,['fictional'])
    semantic.write_text(json.dumps({'version':36,'status':'ok'}))
    (prepared/'db/fictional.meta.json').write_text(json.dumps({'fingerprint':[9]}))
    with pytest.raises(ValueError,match='CACHE8'):
        module.prepared_inputs(prepared,['fictional'])


@pytest.fixture(scope='module')
def native_fixture(tmp_path_factory):
    """Prepare once with unmodified V45; the tested runner receives only existing files."""
    root = tmp_path_factory.mktemp('fictional-contract-arm')
    baseline = root/'baseline';freeze = json.loads((BASE/'research/v45-goal/source-freeze.json').read_text())
    for name in [n for n in freeze if n.startswith('src/')]+['research/v45-goal/source-freeze.json','research/v45-goal/candidate-config.json']:
        destination = baseline/name;destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(BASE/name,destination)
    spec = importlib.util.spec_from_file_location('native_fixture_builder',HERE/'build_candidate.py')
    builder = importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
    builder.build(root/'candidate',baseline)
    split = root/'split';business = 'fictional_contract_books';data = split/'data'/business;data.mkdir(parents=True)
    (data/'Sales.csv').write_text('Mã đơn,Ngày bán,Tên hàng,Số lượng,Thành tiền\nZ1,2038-01-30,Amber tea,2,74000\nZ2,2038-02-01,Amber tea,1,37000\n')
    readme = '# Fictional shop\n\n## Cột trong `Sales.csv`\n- **Mã đơn**: mã đơn\n- **Ngày bán**: ngày bán\n- **Tên hàng**: tên hàng\n- **Số lượng**: số lượng\n- **Thành tiền**: thành tiền sau giảm\n\n## Quy ước\n- Dữ liệu có đến hết 04/02/2038.\n- Dữ liệu không ghi địa chỉ khách hàng.\n'
    (data/'README.md').write_text(readme)
    shutil.copyfile(HERE.parent/'v45-stock-teachers-20261115/certified/split/rulebook.md',split/'rulebook.md')
    days = [date(2038,1,1)+timedelta(days=i) for i in range(35)]
    (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n'+''.join(f'{d},{d.isoweekday()},1,1,2038,false,\n' for d in days))
    rows = [dict(id='fictional_total',business_id=business,question='Tổng doanh thu tháng 1/2038 là bao nhiêu?',as_of_date='2038-02-04'),
            dict(id='fictional_rolling',business_id=business,question='Doanh thu 13 ngày gần nhất là bao nhiêu?',as_of_date='2038-02-04')]
    (split/'questions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    code = """
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from src.plan.submit import prepare
split,prepared=map(Path,sys.argv[2:])
dbs,failed=prepare(split,['fictional_contract_books'],prepared,llm=None)
assert not failed and len(dbs)==1,failed
"""
    process = subprocess.run([str(PYTHON),'-I','-B','-c',code,str(baseline),str(split),str(root/'prepared')],capture_output=True,text=True)
    assert process.returncode == 0,process.stdout+process.stderr
    return root


def test_actual_native_coverage_captures_all_questions_without_model_or_preparation(native_fixture):
    root = native_fixture;out = root/'coverage'
    process = subprocess.run([str(PYTHON),'-I','-B',str(HERE/'native_arm.py'),'--source',str(root/'candidate'),
        '--split',str(root/'split'),'--prepared',str(root/'prepared'),'--out',str(out),'--coverage-only'],capture_output=True,text=True)
    assert process.returncode == 0,process.stdout+process.stderr
    study = json.loads((out/'study.json').read_text())
    rows = [json.loads(line) for line in (out/'coverage.jsonl').read_text().splitlines()]
    assert study['status']=='COMPLETE' and study['inputs_unchanged'] is True
    assert study['question_count']==len(rows)==2 and study['network_calls']==study['model_calls']==0
    assert study['source_file_count']==60 and study['config']['retrieval']=='lexical'
    indexed = {r['id']:r for r in rows}
    assert indexed['fictional_total']['contract']['fields']['statistic']['value']=='period_total'
    assert indexed['fictional_rolling']['contract']['fields']['period']['value']=={'kind':'last_n_days','n':13}
    for row in rows:
        assert row['outcome']=='planner_request' and row['request']['messages'] and row['schema_sha256']
        assert row['example_audit'] and row['selected_examples']
        assert set(row['question_metadata'])=={'id','business_id','question','as_of_date'}
    assert study['protected_before']==study['protected_after']


def test_actual_native_infer_uses_original_sampling_and_emits_full_cohort_with_fake_transport(native_fixture):
    root = native_fixture;out = root/'inference'
    code = """
import importlib.util,json,sys
from pathlib import Path
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('native_arm',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
root,out=map(Path,sys.argv[2:4])
class Fake:
    def check_model(self,expected_root):return {'id':'fictional-model','root':expected_root,'parent':None}
    def chat(self,messages,**kwargs):
        text=messages[-1]['content']
        rolling='13 ngày' in text
        plan={'type':'number','measure':'revenue','period':{'kind':'last_n_days','n':13} if rolling else {'kind':'month','month':'2038-01'}}
        return {'content':json.dumps(plan),'finish_reason':'stop','prompt_tokens':11,'completion_tokens':13,'latency_s':0,'request_id':'fictional','reasoning_tokens':0}
args=SimpleNamespace(source=root/'candidate',split=root/'split',prepared=root/'prepared',out=out,helper_dir=Path(sys.argv[4]),model_root=root/'fictional-model',model_id='fictional-model',workers=2,coverage_only=False,infer=True)
result=m.run(args,client=Fake())
assert result['status']=='COMPLETE',result
"""
    process = subprocess.run([str(PYTHON),'-I','-B','-c',code,str(HERE/'native_arm.py'),str(root),str(out),str(SUPPORT)],capture_output=True,text=True)
    assert process.returncode == 0,process.stdout+process.stderr
    study = json.loads((out/'study.json').read_text())
    records = [json.loads(line) for line in (out/'records.jsonl').read_text().splitlines()]
    calls = [json.loads(line) for line in (out/'calls.jsonl').read_text().splitlines()]
    assert json.loads((out/'admission.json').read_text())['run_id']==study['run_id']
    assert len(records)==2 and {r['id'] for r in records}=={'fictional_total','fictional_rolling'}
    assert not study['infrastructure_ids'] and study['inputs_unchanged']
    assert len(calls)==4 and all(c['mode']=='base' and c['question_id'] for c in calls)
    assert study['network_calls'] is None and study['http_attempts'] is None
    assert study['logical_chat_calls']==study['model_calls']==4
    assert all(len(r['samples'])==2 and r['data_version']=='8:36' for r in records)
    assert len((out/'submission.jsonl').read_text().splitlines())==2


def test_baseline_coverage_reads_same_prepared_root_without_new_proofs(native_fixture):
    root = native_fixture;out = root/'baseline-coverage'
    process = subprocess.run([str(PYTHON),'-I','-B',str(HERE/'native_arm.py'),'--source',str(root/'baseline'),
        '--split',str(root/'split'),'--prepared',str(root/'prepared'),'--out',str(out),'--coverage-only'],capture_output=True,text=True)
    assert process.returncode==0,process.stdout+process.stderr
    study=json.loads((out/'study.json').read_text())
    rows=[json.loads(line) for line in (out/'coverage.jsonl').read_text().splitlines()]
    assert study['source_file_count']==58 and study['prepared_root']==str(root/'prepared')
    assert all(not r['new_proof_names'] for r in rows)
    assert study['protected_before']['prepared']==study['protected_after']['prepared']


def test_native_model_identity_failure_still_closes_complete_infrastructure_cohort(native_fixture):
    root = native_fixture;out = root/'model-failure'
    code = """
import importlib.util,sys
from pathlib import Path
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('native_arm',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
root,out=map(Path,sys.argv[2:4])
class WrongModel:
    def check_model(self,expected_root):raise RuntimeError('fictional wrong model')
args=SimpleNamespace(source=root/'candidate',split=root/'split',prepared=root/'prepared',out=out,helper_dir=Path(sys.argv[4]),model_root=root/'fictional-model',model_id='fictional-model',workers=2,coverage_only=False,infer=True)
assert m.run(args,client=WrongModel())['status']=='FAILED'
"""
    process=subprocess.run([str(PYTHON),'-I','-B','-c',code,str(HERE/'native_arm.py'),str(root),str(out),str(SUPPORT)],capture_output=True,text=True)
    assert process.returncode==0,process.stdout+process.stderr
    study=json.loads((out/'study.json').read_text())
    rows=[json.loads(line) for line in (out/'records.jsonl').read_text().splitlines()]
    assert study['cohort_complete'] and study['inputs_unchanged']
    assert len(rows)==len(study['infrastructure_ids'])==2
    assert all(r['status']=='solve_failed' and r['retryable'] for r in rows)
    assert len((out/'submission.jsonl').read_text().splitlines())==2


@pytest.mark.parametrize('guarded',[False,True])
def test_native_coverage_records_direct_source_or_rulebook_guard_without_chat(native_fixture,tmp_path,guarded):
    root=native_fixture;split=tmp_path/'split';shutil.copytree(root/'split',split)
    if guarded:
        (split/'rulebook.md').write_text('Fictional unapproved replacement rules.')
        question='Doanh thu tháng 1/2038 là bao nhiêu?'
    else:
        question='Địa chỉ khách hàng là gì?'
    (split/'questions.jsonl').write_text(json.dumps(dict(id='fictional_branch',business_id='fictional_contract_books',question=question,as_of_date='2038-02-04'))+'\n')
    out=tmp_path/'result'
    process=subprocess.run([str(PYTHON),'-I','-B',str(HERE/'native_arm.py'),'--source',str(root/'candidate'),
        '--split',str(split),'--prepared',str(root/'prepared'),'--out',str(out),'--coverage-only'],capture_output=True,text=True)
    assert process.returncode==0,process.stdout+process.stderr
    row=json.loads((out/'coverage.jsonl').read_text())
    assert row['outcome']==('guarded' if guarded else 'source_verified')
    assert row['request'] is None and row['example_audit']==[]
    if not guarded:
        assert row['native_result']['prediction']=={'type':'unanswerable'} and row['native_result']['samples']==[]
