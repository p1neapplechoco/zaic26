"""Synthetic terminal artifacts only; never inspect a running evaluation."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import zlib

import pytest


HERE = Path(__file__).parent


def load(name):
    path = HERE / (name + '.py')
    spec = importlib.util.spec_from_file_location('test_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def pair(tmp_path):
    ev = load('evaluate')
    from src.plan.run_identity import question_digest
    questions = [dict(id=f'fictional_{i}',business_id='fictional_dev' if i<88 else 'fictional_other',
                      question='Fictional amount?',as_of_date='2049-04-30') for i in range(94)]
    qpath=tmp_path/'questions.jsonl';ev.write_rows(qpath,questions)
    meta=dict(n=94,DEV=88,fictional=6,questions_sha256=ev.sha(qpath),question_ids=[q['id'] for q in questions],
              partitions={q['id']:'business_validation' if i<54 else 'template_validation' if i<88
                          else 'synthetic_validation' for i,q in enumerate(questions)})
    mpath=tmp_path/'questions.meta.json';ev.write(mpath,meta)
    common=dict(question_ids=meta['question_ids'],questions_sha256=ev.sha(qpath),
                source_freeze_sha256=ev.FREEZE,config_sha256=ev.CONFIG,retrieval_pool_sha256=ev.POOL)
    summaries={}
    for arm in ['base','adapter']:
        directory=tmp_path/arm;directory.mkdir()
        manifest=dict(common=common,common_id=ev.digest(common),arm=arm)
        manifest['run_id']=ev.digest(manifest);ev.write(directory/'records.run.json',manifest)
        records=[]
        for i,q in enumerate(questions):
            value=11 if arm=='base' and i==0 or arm=='adapter' and i==88 else 10
            prediction=None if arm=='adapter' and i==54 else {'type':'number','answer':value}
            samples=[]
            for sample in range(2):
                attempts=[dict(attempt_index=0,mode='initial',seed=zlib.crc32(f"{q['id']}|{sample}".encode()),
                    thinking=True,requested_max_tokens=4096,temperature=.6,output_mode='json_schema',
                    message_hash='a'*64,schema_hash='b'*64,prompt_tokens=100,completion_tokens=10,
                    reasoning_tokens=4,finish_reason='stop',call_error=None)]
                if arm=='adapter' and i==0 and sample==0:
                    attempts.extend([dict(attempt_index=1,mode='repair',prompt_tokens=200,completion_tokens=20,
                        reasoning_tokens=8,finish_reason='length'),dict(attempt_index=2,mode='cutoff_fresh',
                        prompt_tokens=300,completion_tokens=30,reasoning_tokens=12,finish_reason='stop')])
                samples.append(dict(i=sample,attempts=attempts))
            records.append(dict(**q,run_id=manifest['run_id'],data_version='8:36',question_hash=question_digest(q),
                                status='agree',prediction=prediction,samples=samples))
        history=deepcopy(records)
        if arm=='base':
            retry=deepcopy(records[1]);retry.update(status='llm_error',retryable=True)
            retry['samples']=[dict(i=0,attempts=[dict(attempt_index=0,mode='initial',prompt_tokens=7,
                completion_tokens=None,reasoning_tokens=None,finish_reason=None,call_error='fictional outage')])]
            history.insert(0,retry)
        ev.write_rows(directory/'records.jsonl',records);ev.write_rows(directory/'attempt-records.jsonl',history)
        ev.write(directory/'INFERENCE_COMPLETE.json',dict(run_id=manifest['run_id'],n=94,all_terminal_noninfra=True,
            records_sha256=ev.sha(directory/'records.jsonl'),journal_sha256=ev.sha(directory/'attempt-records.jsonl'),
            reference_contents_read=False))
        for name in ['frozen-inputs.before.json','frozen-inputs.after.json']:ev.write(directory/name,{})
        refs={q['id']:{'type':'number','answer':10} for q in questions}
        metrics=dict(arm=arm,common_id=manifest['common_id'],run_id=manifest['run_id'],n=94,
            question_ids=meta['question_ids'],all_terminal_noninfra=True,
            reference_first_opened_after_both_arms_terminal=True,shared_context_cache_one_process=True,
            inference_reference_blind=True,manifest_sha256=ev.sha(directory/'records.run.json'),
            planner_calls=189 if arm=='base' else 190,prompt_tokens=18807 if arm=='base' else 19300,
            completion_tokens=1880 if arm=='base' else 1930,cutoff_calls=0 if arm=='base' else 1,
            completion_token_counts_missing=1 if arm=='base' else 0,
            canonical_planner_calls=188 if arm=='base' else 190,
            record_attempts=95 if arm=='base' else 94,historical_infrastructure_records=1 if arm=='base' else 0)
        ev.write(directory/'inference-metrics.json',metrics)
        ev.finish_arm(directory,refs,metrics,unchanged=lambda:True)
        summaries[arm]=metrics['all']
    first=ev.compare_initial_requests(ev.read(tmp_path/'base/records.jsonl'),ev.read(tmp_path/'adapter/records.jsonl'))
    report=dict(status='both94_arms_independently_source_scored',base=summaries['base'],adapter=summaries['adapter'],
        signed_points_gain=-1,PA_delta=-1/94,common_id=ev.digest(common),pipeline_validation_denominator=94,
        base_run_id=json.loads((tmp_path/'base/metrics.json').read_text())['run_id'],
        adapter_run_id=json.loads((tmp_path/'adapter/metrics.json').read_text())['run_id'],
        actual_initial_request_controls=first,
        transitions=[dict(base_score=-1,adapter_score=1,n=1),dict(base_score=1,adapter_score=-1,n=1),
                     dict(base_score=1,adapter_score=0,n=1),dict(base_score=1,adapter_score=1,n=91)])
    ev.write(tmp_path/'paired-evaluation.json',report)
    kwargs=dict(pair_sha256=ev.sha(tmp_path/'paired-evaluation.json'),base_metrics_sha256=ev.sha(tmp_path/'base/metrics.json'),
        adapter_metrics_sha256=ev.sha(tmp_path/'adapter/metrics.json'),meta_path=mpath,meta_sha256=ev.sha(mpath),questions_path=qpath)
    return tmp_path,kwargs,ev


def test_partition_points_transitions_and_recorded_costs(pair):
    root,kwargs,_=pair;report=load('analyze_pair').analyze(root,**kwargs)
    assert report['all']['signed_points_gain']==-1
    assert {k:(v['n'],v['signed_points_gain']) for k,v in report['partitions'].items()}=={
        'business_validation':(54,2),'template_validation':(34,-1),'synthetic_validation':(6,-2)}
    assert report['by_business']['fictional_dev']['signed_points_gain']==1
    assert report['by_business']['fictional_other']['signed_points_gain']==-2
    base=report['telemetry']['base'];adapter=report['telemetry']['adapter']
    assert base['canonical']['planner_calls']==188 and base['journal']['planner_calls']==189
    assert base['journal']['tokens']['completion_tokens']=={'known_sum':1880,'missing_calls':1}
    assert adapter['canonical']['repair_calls']==adapter['canonical']['cutoff_fresh_calls']==1
    assert adapter['canonical']['cutoff_calls']==1
    assert adapter['canonical']['post_initial_calls']==2
    assert adapter['canonical']['tokens']['completion_tokens']['known_sum']==1930
    assert adapter['canonical']['tokens']['reasoning_tokens']['known_sum']==772


@pytest.mark.parametrize('fault',['pair_hash','metrics_hash','journal','partition','pair_gain','stamp',
    'not_terminal','not_paired','resealed_stamp','frozen_context','pair_identity','request_controls','telemetry'])
def test_corrupt_or_incomplete_artifacts_cannot_report_gain(pair,fault,monkeypatch):
    root,kwargs,ev=pair;module=load('analyze_pair')
    if fault in {'pair_hash','pair_gain','pair_identity','request_controls'}:
        path=root/'paired-evaluation.json';v=json.loads(path.read_text())
        if fault=='pair_identity':v['base_run_id']='unrelated-run'
        elif fault=='request_controls':v['actual_initial_request_controls']['shared_initial_requests']=999
        else:v['signed_points_gain']=999
        ev.write(path,v)
        if fault!='pair_hash':kwargs['pair_sha256']=ev.sha(path)
    elif fault=='journal':
        with (root/'base/attempt-records.jsonl').open('a') as f:f.write('{}\n')
    elif fault=='partition':
        path=kwargs['meta_path'];v=json.loads(path.read_text());v['partitions'][v['question_ids'][0]]='template_validation'
        ev.write(path,v);kwargs['meta_sha256']=ev.sha(path)
    elif fault in {'stamp','resealed_stamp'}:
        path=root/'adapter/INFERENCE_COMPLETE.json';v=json.loads(path.read_text());v['n']=93;ev.write(path,v)
        if fault=='resealed_stamp':
            metrics_path=root/'adapter/metrics.json';m=json.loads(metrics_path.read_text())
            m['files'][path.name]=ev.sha(path);ev.write(metrics_path,m)
            kwargs['adapter_metrics_sha256']=ev.sha(metrics_path)
    elif fault=='frozen_context':
        from src.plan.run_identity import question_digest
        for name in ['records.jsonl','attempt-records.jsonl']:
            path=root/'base'/name;rows=ev.read(path)
            for row in rows:
                if row['id']=='fictional_0':
                    row['business_id']='fictional_impostor';row['question_hash']=question_digest(row)
            ev.write_rows(path,rows)
        path=root/'base/INFERENCE_COMPLETE.json';stamp=json.loads(path.read_text())
        stamp.update(records_sha256=ev.sha(root/'base/records.jsonl'),journal_sha256=ev.sha(root/'base/attempt-records.jsonl'))
        ev.write(path,stamp)
        path=root/'base/metrics.json';m=json.loads(path.read_text())
        for name in ['records.jsonl','attempt-records.jsonl','INFERENCE_COMPLETE.json']:m['files'][name]=ev.sha(root/'base'/name)
        ev.write(path,m);kwargs['base_metrics_sha256']=ev.sha(path)
    else:
        path=root/'adapter/metrics.json';v=json.loads(path.read_text())
        if fault=='metrics_hash':v['n']=93
        elif fault=='not_terminal':v['all_terminal_noninfra']=False
        elif fault=='telemetry':v['cutoff_calls']=999
        else:v['reference_first_opened_after_both_arms_terminal']=False
        ev.write(path,v)
        if fault!='metrics_hash':kwargs['adapter_metrics_sha256']=ev.sha(path)
    if fault in {'not_terminal','not_paired'}:
        monkeypatch.setattr(module.ev,'verify_terminal',lambda *a:pytest.fail('reference read before both paired arms terminal'))
    if fault=='resealed_stamp':
        original_read=module.ev.read
        def no_predictions(path):
            if Path(path).name in {'records.jsonl','attempt-records.jsonl','references.jsonl'}:
                pytest.fail('prediction read before both inference stamps pass')
            return original_read(path)
        monkeypatch.setattr(module.ev,'read',no_predictions)
    with pytest.raises((ValueError,KeyError)):
        module.analyze(root,**kwargs)
