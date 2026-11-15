"""Matched replay boundaries; saved replies and native replay remain immutable."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent


def load():
    path=HERE/'matched_replay.py'
    assert path.is_file(),'matched replay is not implemented'
    spec=importlib.util.spec_from_file_location('matched_replay_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_matched_replay_exists():
    assert callable(load().configured)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def staged(tmp_path):
    module=load();study=tmp_path/'study';runtime=study/'runtime';runtime.mkdir(parents=True)
    for name in ('matched_replay.py','replay_arm.py','native_arm.py','matched_arm.py','matched_hints.py'):
        shutil.copyfile(HERE/name,runtime/name)
    shutil.copyfile(HERE/'trace_compare.py',study/'trace_compare.py')
    hints=study/'context/MATCHED_HINTS.json';hints.parent.mkdir();hints.write_text('{}\n')
    names=('runtime/native_arm.py','runtime/matched_arm.py','runtime/matched_hints.py',
           'context/MATCHED_HINTS.json','trace_compare.py')
    (study/'CODE.json').write_text(json.dumps({name:sha(study/name) for name in names}))
    args=SimpleNamespace(source=study/'source',split=study/'split',prepared=study/'prepared',
        run=study/'train100-v1/runs/candidate',out=study/'replay',helper_dir=runtime/'support',
        hints=hints,hints_sha256=sha(hints),cohort='train100')
    return module,runtime,args


def direct(rows=None):
    answer={'type':'number','answer':17}
    return {'status':'source_plan','prediction':answer,'source_plan':{
        'plan':{'type':'number','measure':'revenue'},'answer':deepcopy(answer),
        'sql':[{'sql':'SELECT k, sum(v) FROM fictional GROUP BY 1','params':[],
                'rows':rows or [['zeta',5],['alpha',12]]}]},'latency_s':1.5}


def test_canonical_changes_only_eligible_top_level_direct_trace_order(staged):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime)
    first=direct();other=deepcopy(first);other['source_plan']['sql'][0]['rows'].reverse()
    assert replay.canonical(first)==replay.canonical(other)
    for key in ('prediction','query','params'):
        changed=deepcopy(other)
        if key=='prediction':changed['prediction']['answer']=18
        elif key=='query':changed['source_plan']['sql'][0]['sql']+=' ORDER BY 1'
        else:changed['source_plan']['sql'][0]['params']=[17]
        assert replay.canonical(first)!=replay.canonical(changed)
    assert replay.canonical({'messages':[],'kwargs':first})!=replay.canonical({'messages':[],'kwargs':other})
    assert first==direct()


def test_fixed_control_bindings_accept_only_three_exact_absolute_paths(staged):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime)
    fixed={str(runtime/'native_arm.py'):'native',str(runtime/'matched_arm.py'):'arm',
        str(runtime/'matched_hints.py'):'helper',str(args.hints):'artifact',str(args.source/'research/freeze.json'):'freeze'}
    normalized=replay.fixed_bindings(fixed,args.source)
    assert normalized=={'runtime/native_arm.py':'native','runtime/matched_arm.py':'arm',
        'runtime/matched_hints.py':'helper','context/MATCHED_HINTS.json':'artifact','source/research/freeze.json':'freeze'}
    for filename in ('matched_arm.py','matched_hints.py','MATCHED_HINTS.json'):
        with pytest.raises(ValueError,match='unknown fixed'):
            replay.fixed_bindings({'/foreign/'+filename:'pin'},args.source)


@pytest.mark.parametrize('target',['original','native','arm','hints_code','artifact','trace','receipt'])
def test_replay_pins_fail_before_untrusted_modules_execute(staged,target):
    module,runtime,args=staged
    paths={'original':runtime/'replay_arm.py','native':runtime/'native_arm.py','arm':runtime/'matched_arm.py',
        'hints_code':runtime/'matched_hints.py','artifact':args.hints,'trace':runtime.parent/'trace_compare.py'}
    if target=='receipt':
        path=runtime.parent/'CODE.json';value=json.loads(path.read_text());value['runtime/matched_arm.py']='f'*64
        path.write_text(json.dumps(value))
    else:paths[target].write_text("raise AssertionError('untrusted code must not execute')\n")
    with pytest.raises(ValueError,match='pin|hash'):
        module.configured(args,runtime=runtime)


def test_preloaded_source_is_rejected_before_entering_matched_context(staged,monkeypatch):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime);events=[]
    monkeypatch.setitem(sys.modules,'src',SimpleNamespace())
    monkeypatch.setattr(replay,'native_helper',lambda:events.append('entered'))
    receipt=replay.run(args)
    assert receipt['status']=='FAILED' and 'fresh process' in receipt['error'] and events==[]
    assert receipt['network_calls']==receipt['model_calls']==0


def test_original_request_equality_and_exact_saved_reply_consumption_are_unchanged(staged):
    module,runtime,args=staged;replay=module.configured(args,runtime=runtime)
    request={'messages':[{'role':'user','content':'Invented'}],'kwargs':{'seed':17,'response_format':{'type':'json_schema'}}}
    reply={'content':'{"type":"number","answer":17}','finish_reason':'stop'}
    row={'question_id':'invented','mode':'base','call_error':None,'protocol_errors':[],
         'request':request,'reply':reply}
    client=replay.RecordedClient([row],['invented'])
    with client.question('invented'):
        with pytest.raises(replay.ReplayMismatch,match='request'):
            client.chat(request['messages'],seed=18,response_format={'type':'json_schema'})
        assert client.chat(request['messages'],**request['kwargs'])==reply
    client.assert_consumed();assert client.consumed==1
    with pytest.raises(replay.ReplayMismatch,match='identity'):client.check_model('/fictional')


@pytest.mark.parametrize('cleanup_error,changed_code',[(False,False),(True,False),(False,True),(False,'deleted')])
def test_matched_context_outlives_original_final_snapshots_and_exits_before_receipt(staged,monkeypatch,cleanup_error,changed_code):
    module,runtime,args=staged;events=[];active=False
    real_loader=module.pinned_module
    def loader(path,pin,name):
        value=real_loader(path,pin,name)
        if name=='_matched_original_replay':
            def run(current):
                assert not active
                value.native_helper()
                try:
                    assert active;events.append('snapshot-before')
                    current.out.mkdir(parents=True)
                    if changed_code=='deleted':(runtime.parent/'CODE.json').unlink()
                    elif changed_code:(runtime.parent/'CODE.json').write_text('{}')
                    return {'status':'COMPLETE','model_calls':0,'network_calls':0}
                finally:
                    assert active;events.append('snapshot-finally')
            value.run=run
        elif name=='_matched_replay_context':
            @contextmanager
            def controlled(native,hints,pin,**kwargs):
                nonlocal active
                assert kwargs['cohort']=='train100' and hints==args.hints and pin==args.hints_sha256
                active=True;events.append('entered')
                try:yield
                finally:
                    active=False;events.append('exited')
                    if cleanup_error:raise RuntimeError('fictional matched context cleanup failure')
            value.controlled=controlled
        return value
    monkeypatch.setattr(module,'pinned_module',loader)
    receipt=module.configured(args,runtime=runtime).run(args)
    assert events==['entered','snapshot-before','snapshot-finally','exited'] and not active
    assert receipt['status']==('FAILED' if cleanup_error or changed_code else 'COMPLETE')
    assert receipt['matched_context']['original_replay_sha256']==module.REPLAY_SHA
    assert receipt['matched_context']['matched_hints_sha256']==args.hints_sha256
    assert json.loads((args.out/'REPLAY.json').read_text())==receipt
