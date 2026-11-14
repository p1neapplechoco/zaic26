"""Pilot admission and recovery guards, without a model service or target labels."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


HERE=Path(__file__).resolve().parent


def load(name):
    path=HERE/(name+'.py')
    assert path.exists(), 'paired rerank pilot runtime is not implemented'
    spec=importlib.util.spec_from_file_location('rerank_pilot_test_'+name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def preselection(root,exposed):
    questions=[dict(id=f'fictional_{i}') for i in range(20)]
    cases=[dict(id=q['id'],planner_calls_blocked=1,example_audit=[dict(row_index=239 if exposed and i==0 else 0,row_digest='a'*64),
        dict(row_index=1,row_digest='b'*64)]) for i,q in enumerate(questions)]
    for name,rows in [('preselection-cases.jsonl',cases),('preselection-aux.jsonl',[dict(question_id=c['id'],chosen_rows=c['example_audit']) for c in cases])]:
        (root/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    module=load('worker')
    summary={'status':'COMPLETE','question_count':20,'selector_events':20,'planner_http_calls':0,
        'planner_calls_blocked':20,'potential_exercised':exposed,'teacher_pool_sha256':module.TEACHER_POOL_SHA,
        'added_stock_big_exposure_ids':[questions[0]['id']] if exposed else [],
        'added_teacher_exposure_ids':[questions[0]['id']] if exposed else [],
        'protected_before':{'source':{'fictional':'stable'}},'protected_after':{'source':{'fictional':'stable'}},
        'source_before':{'fictional':'stable'},'source_after':{'fictional':'stable'},
        'files_sha256':{n:module.sha(root/n) for n in ('preselection-cases.jsonl','preselection-aux.jsonl')}}
    (root/'preselection-summary.json').write_text(json.dumps(summary))
    (root/'preselect-exit.json').write_text('{"returncode":0,"pid":731}')
    return module,questions


@pytest.mark.parametrize('exposed',[False,True])
def test_stock_big_gate_preserves_all20_and_checks_actual_selected_indices(tmp_path,exposed):
    module,questions=preselection(tmp_path,exposed)
    result=module.selection_gate(tmp_path,questions,{'source':{'fictional':'stable'}})
    assert result is exposed and len(questions)==20


@pytest.mark.parametrize('change',['foreign_id','false_exposure','planner_call','exit_failure'])
def test_invalid_preselection_cannot_admit_full_planning(tmp_path,change):
    module,questions=preselection(tmp_path,True)
    p=tmp_path/'preselection-summary.json';value=json.loads(p.read_text())
    if change=='foreign_id': value['added_stock_big_exposure_ids']=['foreign']
    elif change=='false_exposure': value['added_stock_big_exposure_ids']=[]
    elif change=='planner_call': value['planner_http_calls']=1
    else: (tmp_path/'preselect-exit.json').write_text('{"returncode":1,"pid":731}')
    p.write_text(json.dumps(value))
    with pytest.raises(ValueError): module.selection_gate(tmp_path,questions,{'source':{'fictional':'stable'}})


@pytest.mark.parametrize('exposed',[False,True])
def test_admission_launches_both_complete_arms_or_neither(tmp_path,monkeypatch,exposed):
    module,questions=preselection(tmp_path,exposed);started=[]
    before={'source':{'fictional':'stable'}}
    monkeypatch.setattr(module,'snapshot',lambda root:before)
    monkeypatch.setattr(module,'child',lambda *args:None)
    class Process:
        def __init__(self,argv,**kwargs): self.pid=100+len(started);started.append(argv)
        def wait(self): return 0
        def poll(self): return 0
        def terminate(self): pytest.fail('completed child was terminated')
    monkeypatch.setattr(module.subprocess,'Popen',Process)
    admitted=module.execute(tmp_path,{'questions':questions,'snapshot':before})
    assert admitted is exposed and len(questions)==20
    assert [argv[-1] for argv in started]==(['baseline','teachers'] if exposed else [])
    assert all(argv[-2]=='--arm' and '-I' in argv for argv in started)


def test_launcher_is_isolated_and_drops_credentials(tmp_path,monkeypatch):
    module=load('launcher');monkeypatch.setenv('HF_TOKEN','fictional')
    argv,env=module.command(tmp_path)
    assert '-I' in argv and '--net' in argv and 'HF_TOKEN' not in env
    assert env['TENSOR_PARALLEL_SIZE']=='1'


def test_copied_source_certification_and_support_files_remain_byte_exact():
    old=HERE.parent/'v45-stock-teachers-20261115'
    for name in ('study.py','build_teachers.py','support/run_study.py','support/protocol.py','support/gpu_worker.py'):
        assert (HERE/name).read_bytes()==(old/name).read_bytes()


def test_checkpoint_late_exit_waits_for_complete_admission_and_journals(tmp_path,monkeypatch):
    module=load('checkpoint')
    out=tmp_path/'runs/baseline';out.mkdir(parents=True)
    (out/'records.jsonl').write_bytes(b'{"id":"one"}\n')
    (tmp_path/'state.json').write_text('{"phase":"RUNNING"}')
    for name in ('PROTOCOL.md','.gitignore'): (tmp_path/name).write_text('pinned documentation')
    (tmp_path/'code-inputs.json').write_text(json.dumps({n:module.hashlib.sha256((tmp_path/n).read_bytes()).hexdigest()
        for n in ('PROTOCOL.md','.gitignore')}))
    raw=tmp_path/'train20/split';raw.mkdir(parents=True)
    (raw/'questions.jsonl').write_text('fictional inputs')
    (raw/'rulebook.md').write_text('fictional policy')
    (raw/'calendar.csv').write_text('fictional calendar')
    prepared=tmp_path/'prepared';prepared.mkdir();(prepared/'no-copy.duckdb').write_bytes(b'private cache')
    original=Path.read_bytes;changed=False
    def read(path):
        nonlocal changed
        value=original(path)
        if not changed and path==out/'records.jsonl':
            changed=True
            (out/'records.jsonl').write_bytes(b'{"id":"one"}\n{"id":"two"}\n')
            (out/'admission-profiles.json').write_text('{"businesses":{}}')
            (tmp_path/'state.json').write_text('{"phase":"COMPLETE"}')
            (tmp_path/'worker-exit.json').write_text('{"returncode":0,"pid":731}')
        return value
    monkeypatch.setattr(Path,'read_bytes',read)
    payload,receipt=module.payload_at(tmp_path)
    assert not receipt['actual_worker_exit_recorded'] and 'worker-exit.json' not in payload
    payload,receipt=module.payload_at(tmp_path)
    assert receipt['actual_worker_exit_recorded'] and receipt['questions_completed']['baseline']==2
    assert 'runs/baseline/admission-profiles.json' in payload and 'train20/split/rulebook.md' in payload
    assert 'PROTOCOL.md' in payload and '.gitignore' in payload
    assert not any(name.startswith('prepared/') for name in payload)


def test_fresh_source59_arm_keeps_planner_seeds_and_separate_selector_attribution(tmp_path):
    code=r'''
import importlib.util,json,shutil,sys,zlib
from pathlib import Path
here=Path(sys.argv[1]);root=Path(sys.argv[2])
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
lot=here.parent/'v45-lot-stock-20261115';source=root/'source'
load(lot/'build_candidate.py','fixture_builder').build_candidate(source)
load(lot/'stock_arg_contract.py','fixture_args').apply_stock_arg_contract(source)
authored=load(here/'build_teachers.py','fixture_sources');world=authored.worlds()[1]
world['business_id']='fictional_receiver';world['id']='fictional_receiver'
split=root/'train20/split';authored.write_split(split,[world])
questions=[{k:world[k] for k in ('id','business_id','question','as_of_date')} for i in range(20)]
for i,q in enumerate(questions): q['id']='fictional_'+str(i)
(split/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in questions))
shutil.copytree(here/'certified',root/'teachers')
sys.path[:0]=[str(source),str(here),str(here/'support')]
from src.plan.submit import prepare
dbs,failed=prepare(split,[world['business_id']],root/'prepared',llm=None);assert not failed
arm=load(here/'run_arm.py','fixture_arm')
checked={'questions':questions,'businesses':[world['business_id']],'snapshot':{'fixture':'stable'}}
arm.validate=lambda root:checked;arm.validate_code=lambda root:{}
arm.snapshot=lambda root:checked['snapshot'];arm.runtime_snapshot=lambda root:{'fixture':'stable'}
identity={'id':'fictional','root':str(root/'models/gemma'),'parent':None}
(root/'model-launch.json').write_text(json.dumps({'served':identity}))
class Planner:
 def check_model(self,expected_root=None): return identity
 def chat(self,messages,**kwargs):
  assert kwargs['temperature']==.6 and kwargs['thinking'] is True and kwargs['max_tokens']==4096
  text=json.dumps(world['plan'],ensure_ascii=False)
  return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=20,reasoning_tokens=3,latency_s=.01)
class Auxiliary:
 def check_model(self,expected_root=None): return identity
 def context_budget(self,messages,max_tokens,thinking=False):
  assert max_tokens==512 and thinking is False
  return dict(input_tokens=100,max_model_len=32768,max_tokens=512)
 def chat(self,messages,**kwargs):
  assert kwargs['temperature']==0 and kwargs['thinking'] is False and kwargs['max_tokens']==512 and kwargs['seed']==0
  schema=kwargs['response_format']['json_schema']['schema']['properties']['indices']
  text=json.dumps({'indices':schema['items']['enum'][-2:]})
  return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=7,latency_s=.01)
result=arm.run(root,'teachers',Planner(),Auxiliary())
read=lambda name:[json.loads(s) for s in (root/'runs/teachers'/name).read_text().splitlines()]
records=read('records.jsonl');events=read('selector-audit.jsonl');calls=read('calls.jsonl')
assert result['status']=='COMPLETE' and len(records)==20
assert len(events)==sum(len(r['samples']) for r in records)>0
assert all(e['stage']=='planner_sample' and e['arm']=='teachers' and type(e['sample_index']) is int for e in events)
for r in records:
 for sample in r['samples']:
  selected=[e for e in events if e['question_id']==r['id'] and e['sample_index']==sample['i']]
  assert len(selected)==1 and selected[0]['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in sample['example_audit']]
for c in calls:
 assert c['request']['kwargs']['seed'] in [zlib.crc32(f"{c['question_id']}|{i}".encode()) for i in range(3)]
assert result['example_pool_rows']==242 and result['config']['n_samples']==3 and result['config']['early_stop']
admission=json.loads((root/'runs/teachers/admission-profiles.json').read_text())
assert admission['businesses'][world['business_id']]['semantic_status']=='ok'
assert admission['businesses'][world['business_id']]['no_items'] is False
print(json.dumps({'records':len(records),'selector_events':len(events),'planner_calls':len(calls)}))
'''
    result=subprocess.run([sys.executable,'-I','-B','-c',code,str(HERE),str(tmp_path)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    value=json.loads(result.stdout)
    assert value['records']==20 and value['selector_events']>0 and value['planner_calls']>0
