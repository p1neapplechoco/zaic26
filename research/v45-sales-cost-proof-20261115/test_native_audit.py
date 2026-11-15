"""Fictional fresh-process CPU audit; no receiving data or model service."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

HERE=Path(__file__).resolve().parent


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(scope='session')
def fixture_root(tmp_path_factory):
    root=tmp_path_factory.mktemp('fictional_native_cost_audit')
    code=r'''
from pathlib import Path
import importlib.util,json,sys,hashlib
import pandas as pd
here,root=map(Path,sys.argv[1:])
def load(name):
 s=importlib.util.spec_from_file_location('fixture_'+name,here/(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
b=load('build_candidate');b.build_candidate('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45',root/'source')
(root/'original-source').symlink_to('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45',target_is_directory=True)
sys.path.insert(0,str(root/'source'))
from src.agent.data_layer import build_business_db
from src.plan.semantic import build_semantic
split=root/'train100/split';split.mkdir(parents=True)
(split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2032-04-06,2,1,1,2032,false,\n')
(split/'rulebook.md').write_bytes(Path('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md').read_bytes())
base='## Cột trong `sales.csv`\n- **Order**: mã đơn\n- **Date**: ngày bán\n- **Item**: tên hàng\n- **Qty**: số lượng\n- **Price**: đơn giá\n- **Total**: thành tiền sau giảm\n'
businesses=[f'fictional_{i:02}' for i in range(10)]
for i,business in enumerate(businesses):
 raw=split/'data'/business;raw.mkdir(parents=True)
 row=dict(Order='invented_order',Date='06/04/2032',Item='Invented tea',Qty=2,Price=7,Total=14);readme=base
 if i in (1,2):row['Cost']=3 if i==1 else None;readme+='- **Cost**: giá vốn\n'
 pd.DataFrame([row]).to_csv(raw/'sales.csv',index=False);(raw/'README.md').write_text(readme)
 db=build_business_db(raw,root/'prepared/db',split/'calendar.csv')
 sem=build_semantic(business,db,readme,root/'prepared/sem',llm=None);assert sem.status=='ok'
questions=[dict(id=f'invented_{i:03}',business_id=businesses[i%10],question='Tính tổng lãi gộp tháng 4/2032 là bao nhiêu tiền?' if i<3 else 'Doanh thu tháng này là bao nhiêu?',as_of_date='2032-04-06') for i in range(100)]
(split/'questions.jsonl').write_text(''.join(json.dumps(q,ensure_ascii=False)+'\n' for q in questions))
'''
    result=subprocess.run([sys.executable,'-I','-B','-c',code,str(HERE),str(root)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    for name in ('native_audit.py','sales_cost_proof.py','build_candidate.py','PROTOCOL.md'):
        shutil.copyfile(HERE/name,root/name)
    pins={n:sha(root/n) for n in ('native_audit.py','sales_cost_proof.py','build_candidate.py','PROTOCOL.md')}
    (root/'code-inputs.json').write_text(json.dumps(pins))
    spec=importlib.util.spec_from_file_location('fixture_audit',HERE/'native_audit.py');audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)
    binding=dict(format=1,original_source_freeze_sha256=audit.ORIGINAL_FREEZE_SHA,source_freeze_sha256=sha(root/'source/source-freeze.json'),
        configuration_sha256=audit.CONFIG_SHA,code_inputs_sha256=sha(root/'code-inputs.json'),
        split_sha256=audit.tree(root/'train100/split'),prepared_sha256=audit.tree(root/'prepared',locks=True),
        parent_prepared_checkpoint={'revision':'fictional_parent_pin','sha256':'a'*64})
    (root/'input-binding.json').write_text(json.dumps(binding))
    return root


@pytest.mark.parametrize('mutation',['none','prepared','code'])
def test_native_cpu_audit_admits_only_absent_cost_and_binds_inputs(tmp_path,fixture_root,mutation):
    root=tmp_path/'root';shutil.copytree(fixture_root,root,symlinks=True)
    binding_pin=sha(root/'input-binding.json')
    if mutation=='prepared':next((root/'prepared/db').glob('*.duckdb')).write_bytes(b'changed cache')
    elif mutation=='code':(root/'sales_cost_proof.py').write_text('changed helper')
    result=subprocess.run([sys.executable,'-I','-B',str(root/'native_audit.py'),'--root',str(root),'--binding-sha256',binding_pin],capture_output=True,text=True)
    out=root/'runs/native-audit';exit_record=json.loads((out/'exit.json').read_text());summary=json.loads((out/'summary.json').read_text())
    assert type(exit_record['returncode']) is int and exit_record['pid']>0 and '-I' in exit_record['argv']
    assert result.returncode==exit_record['returncode']
    assert not any('submission' in p.name for p in out.iterdir())
    if mutation!='none':
        assert result.returncode!=0 and summary['status']=='FAILED';return
    assert result.returncode==0,result.stderr+(out/'worker.log').read_text()
    audit=json.loads((out/'audit.json').read_text())
    assert summary['status']==audit['status']=='COMPLETE'
    assert audit['questions']==100 and audit['businesses']==10 and len(audit['cases'])==3
    assert audit['decisions']=={'absent':1,'present':1,'unknown':1} and audit['direct_branches']==1
    assert audit['model_calls']==audit['network_calls']==0 and audit['protected_before']==audit['protected_after']
    assert audit['config']['n_samples']==3 and audit['config']['temperature']==.6
    admitted=[c for c in audit['cases'] if 'solve_record' in c]
    assert len(admitted)==1 and admitted[0]['solve_record']['status']=='source_verified'
    assert admitted[0]['solve_record']['prediction']=={'type':'unanswerable'} and admitted[0]['solve_record']['samples']==[]
    assert all('solve_record' not in c for c in audit['cases'] if c['decision']!='absent')
