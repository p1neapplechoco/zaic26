"""Offline replay gates exercised only with fictional native inference."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from test_native_arm import HERE, PYTHON, SUPPORT, native_fixture


def load():
    path = HERE/'replay_arm.py'
    assert path.is_file(), 'offline native replay helper is not implemented'
    spec = importlib.util.spec_from_file_location('request_contract_replay_test',path)
    module = importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def call(qid='invented',seed=17):
    return {'question_id':qid,'mode':'base','started_ns':17,
            'request':{'messages':[{'role':'user','content':'Fictional question'}],
                       'kwargs':{'seed':seed,'response_format':{'type':'json_schema','json_schema':{'schema':{'type':'object'}}}}},
            'reply':{'content':'{"type":"number","answer":17}','finish_reason':'stop',
                     'prompt_tokens':11,'completion_tokens':13,'reasoning_tokens':0,
                     'latency_s':0.17,'request_id':'invented'},
            'declaration':None,'protocol_errors':[],'plan_sha256':None,'usage':{},'call_error':None}


def test_recorded_client_replays_each_question_in_its_audited_order_and_keeps_reply_untouched():
    module=load();first,other,last=call(),call('other'),call(seed=23)
    client=module.RecordedClient([first,other,last],['invented','other','zero'])
    with client.question('other'):
        assert client.chat(other['request']['messages'],**other['request']['kwargs'])==other['reply']
    with client.question('invented'):
        reply=client.chat(first['request']['messages'],**first['request']['kwargs']);reply['content']='mutated'
        assert first['reply']['content']=='{"type":"number","answer":17}'
        assert client.chat(last['request']['messages'],**last['request']['kwargs'])==last['reply']
    with client.question('zero'):
        pass
    client.assert_consumed()
    assert client.consumed==3


@pytest.mark.parametrize('mutation',['messages','seed','schema','extra_kwarg'])
def test_recorded_client_rejects_a_request_mismatch_outside_native_exception_repairs(mutation):
    module=load();row=call();request=deepcopy(row['request'])
    if mutation=='messages':request['messages'][0]['content']='Changed'
    elif mutation=='seed':request['kwargs']['seed']=18
    elif mutation=='schema':request['kwargs']['response_format']['json_schema']['schema']['type']='array'
    else:request['kwargs']['extra']=True
    client=module.RecordedClient([row],['invented'])
    assert not issubclass(module.ReplayMismatch,Exception)
    with client.question('invented'),pytest.raises(module.ReplayMismatch,match='request'):
        client.chat(request['messages'],**request['kwargs'])


def test_recorded_client_rejects_missing_extra_error_and_unscoped_calls():
    module=load();row=call()
    client=module.RecordedClient([row],['invented'])
    with pytest.raises(module.ReplayMismatch,match='unconsumed'):client.assert_consumed()
    with pytest.raises(module.ReplayMismatch,match='scope'):client.chat(row['request']['messages'],**row['request']['kwargs'])
    with client.question('invented'):
        client.chat(row['request']['messages'],**row['request']['kwargs'])
        with pytest.raises(module.ReplayMismatch,match='extra'):client.chat(row['request']['messages'],**row['request']['kwargs'])
    for field,value in [('call_error','RuntimeError: invented'),('reply',None),('mode','declaration'),
                        ('protocol_errors',['invented']),('question_id','foreign')]:
        broken=deepcopy(row);broken[field]=value
        with pytest.raises(ValueError):module.RecordedClient([broken],['invented'])
    broken=deepcopy(row);broken['reply']['error']='invented'
    with pytest.raises(ValueError,match='error'):module.RecordedClient([broken],['invented'])
    with pytest.raises(module.ReplayMismatch,match='identity'):client.check_model('/fictional')


def test_api_rejects_preloaded_source_before_importing_or_opening_inference_inputs(tmp_path,monkeypatch):
    module=load();monkeypatch.setitem(sys.modules,'src',SimpleNamespace())
    args=SimpleNamespace(**{n:tmp_path/n for n in ('source','split','prepared','run','out')})
    receipt=module.run(args)
    assert receipt['status']=='FAILED' and 'fresh process required' in receipt['error']
    assert receipt['model_calls']==receipt['network_calls']==0


@pytest.fixture(scope='module')
def replay_fixture(native_fixture,tmp_path_factory):
    root=native_fixture;fixture=tmp_path_factory.mktemp('fictional-native-replay')
    split=fixture/'split';shutil.copytree(root/'split',split)
    business='fictional_contract_books'
    (split/'data'/business/'Sales.csv').write_text('Mã đơn,Ngày bán,Mã hàng,Tên hàng,Đơn vị tính,Số lượng,Thành tiền\nZ1,2038-01-30,A,Amber tea,ly,2,74000\nZ2,2038-02-03,A,Amber tea,ly,1,37000\n')
    (split/'data'/business/'catalog.csv').write_text('Mã hàng,Tên hàng,Đơn vị cơ bản\nA,Amber tea,ly\n')
    readme=split/'data'/business/'README.md'
    readme.write_text('''# Fictional shop
## Cột trong `Sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Đơn vị tính**: đơn vị tính
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
## Cột trong `catalog.csv`
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Đơn vị cơ bản**: đơn vị cơ bản
## Quy ước
- Dữ liệu có đến hết 04/02/2038.
- Dữ liệu không ghi địa chỉ khách hàng.
''')
    rows=[json.loads(line) for line in (split/'questions.jsonl').read_text().splitlines()]
    rows += [dict(id='fictional_absent',business_id=business,question='Địa chỉ khách hàng là gì?',as_of_date='2038-02-04'),
             dict(id='fictional_direct',business_id=business,question='Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly?',as_of_date='2038-02-04')]
    (split/'questions.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows))
    code="""
import importlib.util,json,socket,sys
from pathlib import Path
from types import SimpleNamespace
root,fixture,helper=map(Path,sys.argv[2:])
sys.path.insert(0,str(root/'baseline'))
from src.plan.submit import prepare
dbs,failed=prepare(fixture/'split',['fictional_contract_books'],fixture/'prepared',llm=None)
assert not failed and len(dbs)==1,failed
"""
    process=subprocess.run([str(PYTHON),'-I','-B','-c',code,str(HERE/'native_arm.py'),str(root),str(fixture),str(SUPPORT)],capture_output=True,text=True)
    assert process.returncode==0,process.stdout+process.stderr
    code="""
import importlib.util,json,socket,sys
from pathlib import Path
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('native_arm',sys.argv[1]);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
source,fixture,helper=map(Path,sys.argv[2:])
class Fake:
    def check_model(self,expected_root):return {'id':'fictional-model','root':expected_root,'parent':None}
    def chat(self,messages,**kwargs):
        text=messages[-1]['content'];rolling='13 ngày' in text
        plan={'type':'number','measure':'revenue','period':{'kind':'last_n_days','n':13} if rolling else {'kind':'month','month':'2038-01'}}
        return {'content':json.dumps(plan),'finish_reason':'stop','prompt_tokens':11,'completion_tokens':13,'latency_s':0.125,'request_id':'fictional','reasoning_tokens':0}
with m.no_network() as counts:
    args=SimpleNamespace(source=source,split=fixture/'split',prepared=fixture/'prepared',out=fixture/source.name,helper_dir=helper,model_root=fixture/'fictional-model',model_id='fictional-model',workers=2,coverage_only=False,infer=True)
    result=m.run(args,client=Fake())
assert result['status']=='COMPLETE' and counts['network_calls']==0,result
"""
    for source in ('baseline','candidate'):
        process=subprocess.run([str(PYTHON),'-I','-B','-c',code,str(HERE/'native_arm.py'),str(root/source),str(fixture),str(SUPPORT)],capture_output=True,text=True)
        assert process.returncode==0,process.stdout+process.stderr
        records={r['id']:r for r in map(json.loads,(fixture/source/'records.jsonl').read_text().splitlines())}
        assert records['fictional_absent']['status']=='source_verified'
        assert records['fictional_direct']['status']=='source_plan'
    return root,fixture


def replay_process(root,fixture,source,out,run=None):
    return subprocess.run([str(PYTHON),'-I','-B',str(HERE/'replay_arm.py'),'--source',str(root/source),
        '--split',str(fixture/'split'),'--prepared',str(fixture/'prepared'),'--run',str(run or fixture/source),
        '--out',str(out)],capture_output=True,text=True)


@pytest.mark.parametrize('source,count',[('baseline',58),('candidate',60)])
def test_replays_full_original_native_cohort_in_a_fresh_offline_process(replay_fixture,tmp_path,source,count):
    root,fixture=replay_fixture;out=tmp_path/'replay'
    process=replay_process(root,fixture,source,out)
    assert process.returncode==0,process.stdout+process.stderr
    receipt=json.loads((out/'REPLAY.json').read_text())
    assert receipt['status']=='COMPLETE' and receipt['question_count']==receipt['records_matched']==4
    assert receipt['recorded_calls']==receipt['consumed_calls']==4
    assert receipt['zero_chat_questions']==2 and receipt['source_file_count']==count
    assert receipt['network_calls']==receipt['model_calls']==0 and receipt['inputs_unchanged']
    assert 'quality' not in receipt and 'accuracy' not in receipt


def reseal(run):
    manifest=json.loads((run/'study.json').read_text())
    for name in ('records.jsonl','calls.jsonl','submission.jsonl'):
        manifest['files_sha256'][name]=hashlib.sha256((run/name).read_bytes()).hexdigest()
    manifest['raw_record_sha256_by_id']={json.loads(line)['id']:hashlib.sha256(line).hexdigest() for line in (run/'records.jsonl').read_bytes().splitlines()}
    manifest['model_calls']=manifest['logical_chat_calls']=len((run/'calls.jsonl').read_text().splitlines())
    (run/'study.json').write_text(json.dumps(manifest))


@pytest.mark.parametrize('mutation',['request','reply','extra_call','missing_call','record','cohort','raw_hash','incomplete','snapshot','source'])
def test_replay_fails_closed_on_tampered_audit_or_incomplete_native_run(replay_fixture,tmp_path,mutation):
    root,fixture=replay_fixture;run=tmp_path/'run';shutil.copytree(fixture/'candidate',run)
    rows=[json.loads(line) for line in (run/'calls.jsonl').read_text().splitlines()]
    records=[json.loads(line) for line in (run/'records.jsonl').read_text().splitlines()]
    if mutation=='request':rows[0]['request']['kwargs']['seed']+=1
    elif mutation=='reply':rows[0]['reply']['error']='fictional transport error'
    elif mutation=='extra_call':rows.append(deepcopy(rows[-1]))
    elif mutation=='missing_call':rows.pop()
    elif mutation=='record':records[0]['features']['invalid']=True
    elif mutation=='cohort':records.pop()
    (run/'calls.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
    (run/'records.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
    reseal(run)
    manifest=json.loads((run/'study.json').read_text())
    if mutation=='raw_hash':manifest['raw_record_sha256_by_id'][records[0]['id']]='f'*64
    elif mutation=='incomplete':manifest['status']='RUNNING'
    elif mutation=='snapshot':manifest['protected_after']['split']['questions.jsonl']='f'*64
    elif mutation=='source':manifest['protected_before']['source']['plan/intent.py']='f'*64;manifest['protected_after']=deepcopy(manifest['protected_before'])
    (run/'study.json').write_text(json.dumps(manifest))
    out=tmp_path/'replay';process=replay_process(root,fixture,'candidate',out,run)
    assert process.returncode!=0,mutation
    if (out/'REPLAY.json').exists():assert json.loads((out/'REPLAY.json').read_text())['status']=='FAILED'
