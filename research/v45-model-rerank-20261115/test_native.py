"""Selector job plumbing with fictional clients, source-only R0, and no model launch."""
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import threading
from types import ModuleType,SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent
FROZEN=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')


def load(name):
    path=HERE/(name+'.py')
    assert path.exists(), 'native selector runner is not implemented'
    spec=importlib.util.spec_from_file_location('selector_native_test_'+name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def test_cpu_prepare_freezes_all_supported_indices_without_grading(tmp_path):
    module=load('worker')
    (tmp_path/'source').symlink_to(FROZEN,target_is_directory=True)
    result=module.prepare(tmp_path)
    assert len(result['query_indices'])==234 and result['query_indices']==sorted(set(result['query_indices']))
    assert result['pool_rows']==238 and len(result['source_before'])==58
    assert not any(k in result for k in ('matches','expected','target_tags'))
    assert not (tmp_path/'selector-audit.jsonl').exists()


def test_analyzer_refuses_failed_actual_exit_before_source_access(tmp_path):
    module=load('analyze')
    (tmp_path/'worker-exit.json').write_text('{"returncode":7}')
    with pytest.raises(ValueError,match='actual worker exit'):
        module.analyze(tmp_path,tmp_path/'source-does-not-exist',tmp_path/'analysis')


def test_paired_aggregation_counts_gains_losses_and_equal_operation_macro():
    module=load('analyze')
    def cases(values):
        return [dict(row_index=i,operation='number' if i<2 else 'list',matches={'joint':pair}) for i,pair in enumerate(values)]
    result=module.paired(cases([[True,False],[False,False],[True,True]]),cases([[True,True],[False,True],[False,False]]))
    assert result['micro']['joint']['neighbor_agreement_at2']==dict(gains=2,losses=1,ties=0,mean_delta=0.0)
    assert result['micro']['joint']['hit_at2']==dict(gains=1,losses=1,ties=1,mean_delta=0.0)
    assert result['macro_by_operation']['joint']['neighbor_agreement_at2']==-0.25


def test_launcher_excludes_credentials_from_offline_worker(tmp_path,monkeypatch):
    module=load('launcher')
    monkeypatch.setenv('HF_TOKEN','fictional');monkeypatch.setenv('OPENAI_API_KEY','fictional')
    argv,env=module.command(tmp_path)
    assert '--net' in argv and env['TENSOR_PARALLEL_SIZE']=='1'
    assert '-I' in argv
    assert 'HF_TOKEN' not in env and 'OPENAI_API_KEY' not in env


def test_terminal_checkpoint_keeps_actual_failure_and_selector_journals(tmp_path,monkeypatch):
    module=load('checkpoint');uploaded=[]
    class Api:
        def __init__(self,token): assert token=='fictional'
        def repo_info(self,repo): return SimpleNamespace(private=True)
        def upload_file(self,**kwargs): uploaded.append(kwargs);return SimpleNamespace(oid='fake-revision')
    hub=ModuleType('huggingface_hub');hub.HfApi=Api
    monkeypatch.setitem(sys.modules,'huggingface_hub',hub);monkeypatch.setenv('HF_TOKEN','fictional')
    monkeypatch.setattr(module,'__file__',str(tmp_path/'checkpoint.py'))
    (tmp_path/'worker-exit.json').write_text('{"returncode":7,"pid":731}')
    (tmp_path/'state.json').write_text('{"phase":"FAILED"}')
    (tmp_path/'records.jsonl').write_bytes(b'{"row_index":2}\n{"row_index":')
    (tmp_path/'selector-audit.jsonl').write_bytes(b'{"question_id":"r0_002","usage":{"completion_tokens":7}}\n')
    module.main()
    assert len(uploaded)==1 and '/v45-model-rerank/' in uploaded[0]['path_in_repo']
    assert uploaded[0]['path_in_repo'].endswith('/r0-v1/checkpoints/001-FAILED-1.tar.gz')
    with tarfile.open(fileobj=io.BytesIO(uploaded[0]['path_or_fileobj']),mode='r:gz') as archive:
        receipt=json.load(archive.extractfile('checkpoint.json'))
        assert json.load(archive.extractfile('worker-exit.json'))['returncode']==7
        assert archive.extractfile('records.jsonl').read()==b'{"row_index":2}\n'
    assert receipt['queries_completed']==1 and receipt['actual_worker_exit_recorded']


@pytest.mark.parametrize('stage',['records','json'])
def test_checkpoint_exit_appearing_mid_snapshot_waits_for_stable_terminal(tmp_path,monkeypatch,stage):
    module=load('checkpoint')
    (tmp_path/'records.jsonl').write_bytes(b'{"row_index":1}\n')
    (tmp_path/'state.json').write_text('{"phase":"RUNNING"}')
    (tmp_path/'study.json').write_text('{"status":"RUNNING"}')
    original=Path.read_bytes;changed=False
    def read(path):
        nonlocal changed
        value=original(path)
        if not changed and path==tmp_path/('records.jsonl' if stage=='records' else 'state.json'):
            changed=True
            (tmp_path/'records.jsonl').write_bytes(b'{"row_index":1}\n{"row_index":2}\n')
            (tmp_path/'state.json').write_text('{"phase":"COMPLETE"}')
            (tmp_path/'study.json').write_text('{"status":"COMPLETE"}')
            (tmp_path/'worker-exit.json').write_text('{"returncode":0,"pid":731}')
        return value
    monkeypatch.setattr(Path,'read_bytes',read)
    payload,manifest=module.payload_at(tmp_path)
    assert not manifest['actual_worker_exit_recorded'] and 'worker-exit.json' not in payload
    payload,manifest=module.payload_at(tmp_path)
    assert manifest['actual_worker_exit_recorded'] and manifest['queries_completed']==2
    assert json.loads(payload['worker-exit.json'])['returncode']==0
    assert json.loads(payload['state.json'])['phase']=='COMPLETE'
    assert json.loads(payload['study.json'])['status']=='COMPLETE'


def test_source_fresh_job_collects234_choices_without_target_plan_grading(tmp_path):
    module=load('worker')
    (tmp_path/'source').symlink_to(FROZEN,target_is_directory=True)
    module.prepare(tmp_path)
    names=['worker.py','rerank_pool.py','launcher.py','checkpoint.py','analyze.py',
           'support/gpu_worker.py','support/run_study.py','support/retrieval_screen.py','support/reranker.py']
    for name in names:
        target=tmp_path/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(HERE/name,target)
    (tmp_path/'code-inputs.json').write_text(json.dumps({n:module.sha(tmp_path/n) for n in names+['query-manifest.json']}))
    class Client:
        model=module.MODEL_ID
        def __init__(self): self.calls=0;self.lock=threading.Lock()
        def check_model(self,expected_root=None): return {'id':self.model,'root':str(tmp_path/'models/gemma'),'parent':None}
        def context_budget(self,messages,max_tokens,thinking=False): return dict(input_tokens=20,max_model_len=32768,max_tokens=512)
        def chat(self,messages,**kwargs):
            assert kwargs['thinking'] is False and kwargs['temperature']==0 and kwargs['seed']==0 and kwargs['max_tokens']==512
            items=kwargs['response_format']['json_schema']['schema']['properties']['indices']
            text=json.dumps({'indices':items['items']['enum'][-2:]})
            with self.lock: self.calls+=1;first=self.calls==1
            return {'content':text,'raw_content':text,'finish_reason':'length' if first else 'stop','prompt_tokens':20,'completion_tokens':7}
    client=Client()
    (tmp_path/'assets-ready.json').write_text('{"fixture":"invented model service"}')
    (tmp_path/'worker-launch.json').write_text('{"pid":731,"credential_environment_present":false,"argv":["unshare","--net","-I"]}')
    (tmp_path/'model-launch.json').write_text(json.dumps({'model_owner_sha256':module.MODEL_OWNER_SHA,
        'model_release_sha256':module.MODEL_RELEASE_SHA,'served':client.check_model(),'expected_model_root':str(tmp_path/'models/gemma'),
        'argv':['vllm.entrypoints.cli.main',str(tmp_path/'models/gemma')],'assets_ready_sha256':module.sha(tmp_path/'assets-ready.json')}))
    result=module.run_job(tmp_path,client)
    records=module.read_rows(tmp_path/'records.jsonl');calls=module.read_rows(tmp_path/'selector-audit.jsonl')
    assert result['status']=='COMPLETE' and len(records)==len(calls)==234
    assert all(len(r['baseline'])==len(r['selected'])==2 and 'matches' not in r for r in records)
    assert result['protected_before']==result['protected_after']
    assert len({r['row_index'] for r in records})==234
    assert not (tmp_path/'SUMMARY.json').exists()
    (tmp_path/'worker-exit.json').write_text('{"returncode":0,"pid":731}')
    (tmp_path/'state.json').write_text('{"phase":"COMPLETE","model_service_cleaned_up":true}')
    summary=load('analyze').analyze(tmp_path,FROZEN,tmp_path/'analysis')
    assert summary['supported_queries']==summary['paired']['count']==234
    assert summary['fallback_reasons']['cutoff']>=1 and 0<summary['successful_selection_queries']<234
    assert summary['usage_totals']['prompt_tokens']==20*summary['chat_attempts']
    assert summary['usage_totals']['completion_tokens']==7*summary['chat_attempts']
    saved={n:(tmp_path/n).read_bytes() for n in ('records.jsonl','selector-audit.jsonl','study.json','worker-exit.json')}
    target=next(r for r in records if r['selected']!=r['baseline'] and any(
        e['question_id']==r['question_id'] and e['model_called'] and not e['fallback_reason'] for e in calls))
    for change,message in [('choices','actual parsed model reply'),('budget','context replay'),('schema','context replay'),('raw','raw selector content'),
                           ('usage','usage/cache'),('exit_type','actual worker exit'),('exit_pid','launch/exit identity')]:
        for name,data in saved.items(): (tmp_path/name).write_bytes(data)
        changed_records=module.read_rows(tmp_path/'records.jsonl')
        changed_calls=module.read_rows(tmp_path/'selector-audit.jsonl')
        record=next(r for r in changed_records if r['row_index']==target['row_index'])
        event=next(e for e in changed_calls if e['question_id']==target['question_id'])
        if change=='choices':
            record['selected']=record['baseline']
            event['selected_indices']=[r['row_index'] for r in record['selected']]
            event['chosen_rows']=[{k:r[k] for k in ('row_index','row_digest')} for r in record['selected']]
        elif change=='budget': event['context_budget']['max_tokens']=511
        elif change=='schema': event['request']['kwargs']['response_format']['json_schema']['schema']['properties']['indices']['items']['enum'].append(9999)
        elif change=='raw': event['reply']['raw_content']='{"indices":[0,0]}'
        elif change=='usage': event['usage']['completion_tokens']+=1
        elif change=='exit_type': (tmp_path/'worker-exit.json').write_text('{"returncode":false,"pid":731}')
        else: (tmp_path/'worker-exit.json').write_text('{"returncode":0,"pid":732}')
        for name,data in [('records.jsonl',changed_records),('selector-audit.jsonl',changed_calls)]:
            (tmp_path/name).write_text(''.join(json.dumps(r)+'\n' for r in data))
        study=json.loads(saved['study.json']);study['files_sha256']={n:module.sha(tmp_path/n) for n in ('records.jsonl','selector-audit.jsonl')}
        (tmp_path/'study.json').write_text(json.dumps(study))
        with pytest.raises(ValueError,match=message): load('analyze').analyze(tmp_path,FROZEN,tmp_path/('bad_'+change))
    for name,data in saved.items(): (tmp_path/name).write_bytes(data)
    approved=tmp_path/'approved-local'
    for name in names:
        target=approved/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(HERE/name,target)
    with (approved/'support/retrieval_screen.py').open('a') as stream: stream.write('\n# changed after freeze\n')
    analyzer=load('analyze');analyzer.HERE=approved
    with pytest.raises(ValueError,match='approved local runtime/grading code'):
        analyzer.analyze(tmp_path,FROZEN,tmp_path/'bad_local_code')

