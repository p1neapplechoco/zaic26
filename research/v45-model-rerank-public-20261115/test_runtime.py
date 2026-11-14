"""Fictional public admission, isolated paired launch, and recovery guards."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

HERE=Path(__file__).resolve().parent


def load(name):
    spec=importlib.util.spec_from_file_location('public_runtime_test_'+name,HERE/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def put(root,name,value):
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value) if not isinstance(value,str) else value)


def fixture(root,monkeypatch):
    module=load('worker');businesses=[f'fictional_{i:02}' for i in range(14)]
    rows=[dict(id=f'fictional_question_{i}',business_id=businesses[i%14],question='Invented quantity?',as_of_date='2025-01-01') for i in range(1000)]
    put(root,'public1000/split/questions.jsonl',''.join(json.dumps(r)+'\n' for r in rows))
    put(root,'public1000/split/calendar.csv','date\n2025-01-01\n');put(root,'public1000/split/rulebook.md','Fictional policy')
    for i in range(94): put(root,f'public1000/split/data/{businesses[i%14]}/raw_{i}.csv','key,qty\na,1\n')
    for b in businesses:
        for directory,suffix in [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]:
            put(root,f'prepared/{directory}/{b}{suffix}','fictional cache bytes')
    for i in range(56): put(root,f'source/src/module_{i}.py','pass\n')
    put(root,'source/src/plan/examples.jsonl',''.join(json.dumps({'business_id':f'teacher_{i}','question':'Fictional stored example'})+'\n' for i in range(238)))
    put(root,'source/src/plan/examples.py','pass\n')
    put(root,'source/research/v45-goal/source-freeze.json',{'src/'+n:h for n,h in module.tree_hashes(root/'source/src').items()})
    put(root,'source/research/v45-goal/candidate-config.json',{'n_examples':2})
    receipt={'returncode':0,'raw_files':97,'prepared_files':56,'question_count':1000,'business_count':14,
        'cache_version':8,'semantic_version':36,'example_business_disjointness_checked':True,
        'reference_content_copied':False,'prior_predictions_copied':False,
        'split_sha256':module.tree_hashes(root/'public1000/split'),'baseline_prepared_sha256':module.tree_hashes(root/'prepared')}
    put(root,'input-restore.json',receipt)
    for name,path in [('FREEZE_SHA','source/research/v45-goal/source-freeze.json'),('CONFIG_SHA','source/research/v45-goal/candidate-config.json'),
        ('POOL_SHA','source/src/plan/examples.jsonl'),('INPUT_RESTORE_SHA','input-restore.json')]: monkeypatch.setattr(module,name,module.sha(root/path))
    return module


@pytest.mark.parametrize('mutation',['none','raw','prepared','receipt_rehash','extra_input','source'])
def test_exact_public_admission_binds_receipt_and_every_protected_file(tmp_path,monkeypatch,mutation):
    module=fixture(tmp_path,monkeypatch)
    if mutation=='raw': (tmp_path/'public1000/split/calendar.csv').write_text('changed')
    elif mutation=='prepared': next((tmp_path/'prepared/db').glob('*.duckdb')).write_text('changed')
    elif mutation=='receipt_rehash':
        p=tmp_path/'input-restore.json';j=json.loads(p.read_text());j['split_sha256']={};p.write_text(json.dumps(j))
    elif mutation=='extra_input': put(tmp_path,'public1000/split/answers.jsonl','forbidden extra')
    elif mutation=='source': put(tmp_path,'source/src/module_0.py','changed\n')
    if mutation=='none':
        checked=module.validate(tmp_path)
        assert len(checked['questions'])==1000 and len(checked['businesses'])==14
        assert len(checked['snapshot']['source'])==58 and len(checked['snapshot']['split'])==97 and len(checked['snapshot']['prepared'])==56
    else:
        with pytest.raises(ValueError): module.validate(tmp_path)


def test_pair_starts_both_fresh_16_worker_children_without_preselection(tmp_path,monkeypatch):
    module=load('worker');started=[]
    class Process:
        def __init__(self,argv,**kwargs): self.pid=100+len(started);started.append(argv)
        def wait(self): return 0
        def poll(self): return 0
        def terminate(self): pytest.fail('completed child terminated')
    monkeypatch.setattr(module.subprocess,'Popen',Process)
    module.execute(tmp_path)
    assert module.WORKERS==16 and [a[-1] for a in started]==['lexical','selector']
    assert all('-I' in a and a[-2]=='--arm' for a in started)
    assert set(json.loads((tmp_path/'arm-exits.json').read_text()))=={'lexical','selector'}


def test_launcher_and_fresh_arm_import_are_isolated(tmp_path,monkeypatch):
    module=load('launcher');monkeypatch.setenv('HF_TOKEN','fictional')
    argv,env=module.command(tmp_path)
    assert '-I' in argv and '--net' in argv and 'HF_TOKEN' not in env
    result=subprocess.run([sys.executable,'-I','-B',str(HERE/'run_arm.py'),'--root',str(tmp_path),'--arm','lexical'],capture_output=True,text=True)
    assert result.returncode!=0 and 'input-restore.json' in result.stderr and 'ModuleNotFoundError' not in result.stderr


def test_checkpoint_late_exit_cannot_make_stale_records_terminal(tmp_path,monkeypatch):
    module=load('checkpoint');out=tmp_path/'runs/lexical';out.mkdir(parents=True)
    (out/'records.jsonl').write_bytes(b'{"id":"one"}\n')
    put(tmp_path,'state.json',{'phase':'RUNNING'});put(tmp_path,'PROTOCOL.md','pinned documentation')
    put(tmp_path,'code-inputs.json',{'PROTOCOL.md':'fictionalhash'})
    put(tmp_path,'prepared/skip.duckdb','private cache');put(tmp_path,'public1000/split/questions.jsonl','fictional questions')
    original=Path.read_bytes;changed=False
    def read(path):
        nonlocal changed
        value=original(path)
        if path==out/'records.jsonl' and not changed:
            changed=True;(out/'records.jsonl').write_bytes(b'{"id":"one"}\n{"id":"two"}\n')
            put(tmp_path,'state.json',{'phase':'COMPLETE'});put(tmp_path,'worker-exit.json',{'returncode':0,'pid':721})
        return value
    monkeypatch.setattr(Path,'read_bytes',read)
    payload,receipt=module.payload_at(tmp_path)
    assert not receipt['actual_worker_exit_recorded'] and 'worker-exit.json' not in payload
    payload,receipt=module.payload_at(tmp_path)
    assert receipt['actual_worker_exit_recorded'] and receipt['questions_completed']['lexical']==2
    assert 'PROTOCOL.md' in payload and 'public1000/split/questions.jsonl' in payload
    assert not any(n.startswith('prepared/') for n in payload)


def test_original_source_planner_preserves_settings_and_lexical_makes_no_auxiliary_calls(tmp_path):
    code=r'''
import datetime as dt,importlib.util,json,shutil,sys,zlib
from pathlib import Path
import pandas as pd
here=Path(sys.argv[1]);root=Path(sys.argv[2]);original=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
(root/'source').symlink_to(original,target_is_directory=True)
sys.path[:0]=[str(root/'source'),str(here),str(here/'support')]
from src.agent.data_layer import connect_ro
from src.plan.semantic import Semantic,make_profile,save_semantic,write_tables
prepared=root/'prepared';sem=prepared/'sem';sem.mkdir(parents=True)
import duckdb
(prepared/'db').mkdir();duckdb.connect(str(prepared/'db/fictional.duckdb')).close()
(prepared/'db/fictional.meta.json').write_text('{"tables":[]}')
orders=pd.DataFrame([('sale',pd.Timestamp('2026-06-02'),9,'completed',True,True,None)],columns=['order_id','d','hour','status','counted','walk_in','ckey'])
lines=pd.DataFrame([('sale','fictional tea','Fictional tea','cup',2,2,'cup',15,30,False)],columns=['order_id','ik','item_name','unit','qty','qty_base','i_base_unit','unit_price','amount','service']).merge(orders,on='order_id')
path=sem/'fictional.sem.duckdb'
write_tables(path,orders,lines,pd.DataFrame([('fictional tea','Fictional tea')],columns=['ik','label']),pd.DataFrame(columns=['ckey','label']))
con=connect_ro(path)
profile=make_profile(con,has_status=True,has_customers=False,no_items=False,data_min=dt.date(2026,6,1),data_end=dt.date(2026,6,30));con.close()
save_semantic(Semantic(biz='fictional',path=path,status='ok',roles={},checks=[],data_min=dt.date(2026,6,1),data_end=dt.date(2026,6,30),coded_items=False,coded_customers=False,has_customers=False,no_items=False,profile=profile),fingerprint=None)
split=root/'public1000/split';split.mkdir(parents=True)
shutil.copy('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md',split/'rulebook.md')
(split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2026-06-02,2,1,1,2026,false,\n')
questions=[dict(id='invented_'+str(i),business_id='fictional',question='Doanh thu tháng này là bao nhiêu?',as_of_date='2026-06-16') for i in range(2)]
(split/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in questions))
spec=importlib.util.spec_from_file_location('fixture_arm',here/'run_arm.py');arm=importlib.util.module_from_spec(spec);spec.loader.exec_module(arm)
checked={'questions':questions,'businesses':['fictional'],'snapshot':{'fictional':'stable'}}
arm.validate=lambda root:checked;arm.validate_code=lambda root:{}
arm.snapshot=lambda root:checked['snapshot'];arm.runtime_snapshot=lambda root:{'fictional':'stable'}
identity={'id':'fictional','root':str(root/'models/gemma'),'parent':None}
(root/'model-launch.json').write_text(json.dumps({'served':identity}))
class Planner:
 def check_model(self,expected_root=None): return identity
 def chat(self,messages,**kwargs):
  assert kwargs['temperature']==.6 and kwargs['thinking'] is True and kwargs['max_tokens']==4096
  text=json.dumps(dict(type='number',measure='revenue',period={'kind':'this_month'}))
  return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=20,reasoning_tokens=3,latency_s=.01)
class Auxiliary:
 calls=0
 def check_model(self,expected_root=None): return identity
 def context_budget(self,messages,max_tokens,thinking=False): return dict(input_tokens=100,max_model_len=32768,max_tokens=512)
 def chat(self,messages,**kwargs):
  self.calls+=1
  assert kwargs['temperature']==0 and kwargs['thinking'] is False and kwargs['max_tokens']==512 and kwargs['seed']==0
  enum=kwargs['response_format']['json_schema']['schema']['properties']['indices']['items']['enum'];text=json.dumps({'indices':enum[-2:]})
  return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=7,latency_s=.01)
aux=Auxiliary()
for label in ('lexical','selector'):
 result=arm.run(root,label,Planner(),aux)
 read=lambda name:[json.loads(s) for s in (root/'runs'/label/name).read_text().splitlines()]
 records,events,calls=read('records.jsonl'),read('selector-audit.jsonl'),read('calls.jsonl')
 assert result['status']=='COMPLETE' and result['workers']==16 and result['example_pool_rows']==238 and len(records)==2
 assert len(calls)==4 and sum(len(r['samples']) for r in records)==4
 assert all(r['prediction']=={'type':'number','answer':30} for r in records)
 assert len(events)==(sum(len(r['samples']) for r in records) if label=='selector' else 0)
 assert all(c['request']['kwargs']['seed'] in [zlib.crc32(f"{c['question_id']}|{i}".encode()) for i in range(3)] for c in calls)
 if label=='lexical': assert aux.calls==0
 else:
  assert aux.calls>0
  for r in records:
   for sample in r['samples']:
    matches=[e for e in events if e['question_id']==r['id'] and e['sample_index']==sample['i']]
    assert len(matches)==1 and matches[0]['arm']=='selector' and matches[0]['chosen_rows']==[{k:a[k] for k in ('row_index','row_digest')} for a in sample['example_audit']]
print('original58 two-arm fictional smoke passed')
'''
    result=subprocess.run([sys.executable,'-I','-B','-c',code,str(HERE),str(tmp_path)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert 'two-arm fictional smoke passed' in result.stdout
