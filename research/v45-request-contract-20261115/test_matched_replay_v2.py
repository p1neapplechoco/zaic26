"""V2 changes only eligible final-record sample trace metadata comparison."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

import test_matched_replay as v1_tests
from test_replay_trace_policy import record

HERE=Path(__file__).resolve().parent


def load():
    path=HERE/'matched_replay_v2.py'
    assert path.is_file(),'matched replay v2 is not implemented'
    spec=importlib.util.spec_from_file_location('matched_replay_v2_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_v2_exists():assert callable(load().configured)


@pytest.fixture
def staged(tmp_path):
    wrapper=load();_,runtime,args=v1_tests.staged.__wrapped__(tmp_path)
    for name in ('matched_replay_v2.py','replay_trace_policy.py'):shutil.copyfile(HERE/name,runtime/name)
    return wrapper,runtime,args


def test_v2_canonical_serializes_original_native_cells_then_changes_only_sample_trace_bags(staged):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime)
    a=record(rows=[['zeta',date(2038,1,1),Decimal('1.00')],['alpha',date(2038,1,2),Decimal('2.00')]])
    b=json.loads(json.dumps(a,default=str));b['samples'][0]['sql'][0]['rows'].reverse()
    assert replay.canonical(a)==replay.canonical(b)
    for mutation in ('answer','prediction','plan','params','messages'):
        changed=deepcopy(b)
        if mutation=='answer':changed['samples'][0]['answer']['answer']=18
        elif mutation=='prediction':changed['prediction']['answer']=18
        elif mutation=='plan':changed['samples'][0]['plans'][0]['measure']='cost'
        elif mutation=='params':changed['samples'][0]['sql'][0]['params']=[17]
        else:changed['samples'][0]['messages'][0]['content']='Changed'
        assert replay.canonical(a)!=replay.canonical(changed)
    direct=v1_tests.direct([['zeta',date(2038,1,1)],['alpha',date(2038,1,2)]])
    other=deepcopy(direct);other['source_plan']['sql'][0]['rows'].reverse()
    assert replay.canonical(direct)!=replay.canonical(other)


def test_v2_requests_stay_exact_and_missing_or_extra_calls_raise(staged):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime)
    request={'messages':[{'role':'user','content':'Invented'}],'kwargs':{'seed':17,'response_format':{'type':'json_schema'},'payload':record()}}
    row={'question_id':'invented','mode':'base','call_error':None,'protocol_errors':[],
        'request':request,'reply':{'content':'{"type":"number","answer":17}'}}
    client=replay.RecordedClient([row],['invented'])
    with pytest.raises(replay.ReplayMismatch,match='unconsumed'):client.assert_consumed()
    changed=deepcopy(request);changed['kwargs']['payload']['samples'][0]['sql'][0]['rows'].reverse()
    with client.question('invented'):
        for bad in [changed,{'messages':request['messages'],'kwargs':{**request['kwargs'],'seed':18}},
                    {'messages':request['messages'],'kwargs':{**request['kwargs'],'response_format':{'type':'text'}}}]:
            with pytest.raises(replay.ReplayMismatch,match='request'):client.chat(bad['messages'],**bad['kwargs'])
        assert client.chat(request['messages'],**request['kwargs'])==row['reply']
        with pytest.raises(replay.ReplayMismatch,match='extra'):client.chat(request['messages'],**request['kwargs'])
    client.assert_consumed();assert client.consumed==1


@pytest.mark.parametrize('name',['matched_replay.py','replay_trace_policy.py'])
def test_v2_refuses_changed_helper_code_before_execution(staged,name):
    module,runtime,args=staged;(runtime/name).write_text("raise AssertionError('must not execute')\n")
    with pytest.raises(ValueError,match='pin'):module.configured(args,runtime=runtime)


def test_v2_receipt_binds_version_policy_and_keeps_v1_receipt_fields(staged,monkeypatch):
    module,runtime,args=staged;real_load=module.pinned_module
    def loader(path,pin,name):
        value=real_load(path,pin,name)
        if name=='_sample_trace_original_v1':
            real_configured=value.configured
            def configured(*positional,**kwargs):
                replay=real_configured(*positional,**kwargs)
                def run(current):
                    current.out.mkdir(parents=True)
                    return {'status':'COMPLETE','question_count':100,'records_matched':100,'recorded_calls':214,
                        'consumed_calls':214,'model_calls':0,'network_calls':0,
                        'matched_context':{'original_replay_sha256':'immutable','source_code_receipt_sha256':'source'}}
                replay.run=run
                return replay
            value.configured=configured
        return value
    monkeypatch.setattr(module,'pinned_module',loader)
    result=module.configured(args,runtime=runtime).run(args)
    assert result['status']=='COMPLETE' and result['records_matched']==100 and result['consumed_calls']==214
    assert result['matched_context']['original_replay_sha256']=='immutable'
    assert result['replay_trace_policy']['version']==2 and result['replay_trace_policy']['v1_helper_sha256']==module.V1_SHA
    assert result['replay_trace_policy']['code_pins_unchanged'] is True
    assert json.loads((args.out/'REPLAY.json').read_text())==result
