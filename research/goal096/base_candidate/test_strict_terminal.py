"""Fictional1000-case journals; no owner-reference or model access."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


HERE=Path(__file__).parent


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n')
def rows(path,value):Path(path).write_text(''.join(json.dumps(v)+'\n' for v in value))


@pytest.fixture
def case(tmp_path):
    root=tmp_path/'frozen';research=root/'research/v50-goal';research.mkdir(parents=True)
    (root/'src').mkdir();(root/'src/toy.py').write_text('# fictional source\n')
    cfg=dict(n_samples=3,temperature=.6,thinking=True,max_tokens=4096,max_repairs=2,n_examples=2,
        early_stop=True,extended_tools=True,cutoff_recovery='legacy',retrieval='lexical',intent_checks=True,
        intent_source='deterministic',structured_output=True,source_fact_checks=True,tool_docs='compact',
        value_hints=False,allowed_example_businesses=None,repair_context=False)
    write(research/'candidate-config.json',cfg)
    assert sha(research/'candidate-config.json')=='29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8'
    freeze={'src/toy.py':sha(root/'src/toy.py'),'research/v50-goal/candidate-config.json':sha(research/'candidate-config.json')}
    write(research/'source-freeze.json',freeze);freeze_sha=sha(research/'source-freeze.json')
    questions=[dict(id=f'fictional_{i:04}',business_id=f'fictional_shop_{i%14}',question='Fictional count?',as_of_date='2052-03-14') for i in range(1000)]
    qpath=tmp_path/'questions.jsonl';rows(qpath,questions)
    qdigest=lambda q:digest({k:q.get(k) for k in ('id','business_id','question','as_of_date')})
    run=tmp_path/'run';run.mkdir()
    manifest=dict(config=cfg,questions=[qdigest(q) for q in questions],examples='5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3',
        model=dict(requested='gemma-43c9d014b231-43c9d014b231',served=dict(id='gemma-43c9d014b231-43c9d014b231',root='google/gemma-4-12B-it',parent=None),
            revision='43c9d014b231474fa7212dbb48a762566c2b255d',tokenizer_revision='43c9d014b231474fa7212dbb48a762566c2b255d'),
        full_public=dict(infra_retry_passes=2,reference_used_only_after_all_terminal=True,frozen_artifacts=dict(source={'src/toy.py':freeze['src/toy.py']},fixed={
            '/marimo/zaic26-v50/research/v50-goal/source-freeze.json':freeze_sha,
            '/marimo/zaic26-v50/research/v50-goal/candidate-config.json':sha(research/'candidate-config.json')})))
    manifest['run_id']=digest(manifest);write(run/'records.run.json',manifest)
    canonical=[dict(**q,run_id=manifest['run_id'],question_hash=qdigest(q),data_version='8:37',status='agree',samples=[],prediction={'type':'number','answer':10}) for q in questions]
    rows(run/'records.jsonl',canonical);rows(run/'attempt-records.jsonl',canonical)
    metrics=dict(n=1000,expected_questions=1000,all_terminal_noninfra=True,infrastructure_record_ids=[],
        inference_reference_blind=True,frozen_artifacts_unchanged=True,config=cfg,record_attempts=1000,historical_infrastructure_records=0)
    for name in ['frozen-artifacts.before.json','frozen-artifacts.after.json','evaluation.json','evaluation-oracle-freeze.json']:write(run/name,{})
    rows(run/'submission.jsonl',[dict(id=q['id'],type='number',answer=10) for q in questions])
    names={'records.run.json','records.jsonl','attempt-records.jsonl','metrics.json','evaluation.json',
        'evaluation-oracle-freeze.json','submission.jsonl','frozen-artifacts.before.json','frozen-artifacts.after.json'}
    pinpath=tmp_path/'pins.json'
    def seal():
        manifest=json.loads((run/'records.run.json').read_text());manifest.pop('run_id');manifest['run_id']=digest(manifest);write(run/'records.run.json',manifest)
        metrics.update(run_id=manifest['run_id'],manifest_sha256=sha(run/'records.run.json'),records_sha256=sha(run/'records.jsonl'),submission_sha256=sha(run/'submission.jsonl'))
        write(run/'metrics.json',metrics)
        write(pinpath,dict(run_id=manifest['run_id'],source_freeze_sha256=freeze_sha,preflight_sha256='0'*64,files={n:sha(run/n) for n in names}))
        return sha(pinpath)
    seal()
    return dict(run=run,questions=qpath,pins=pinpath,frozen_root=root,seal=seal,canonical=canonical,metrics=metrics,freeze=freeze_sha)


def check(case,monkeypatch):
    path=HERE/'strict_terminal.py';spec=importlib.util.spec_from_file_location('strict_v50_test',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    monkeypatch.setattr(m,'SOURCE_FREEZE',case['freeze']);monkeypatch.setattr(m,'QUESTIONS_SHA',sha(case['questions']))
    return m.verify(case['run'],case['questions'],case['pins'],sha(case['pins']),case['frozen_root'])


def test_complete_unique_canonical_journal_passes_without_score(case,monkeypatch):
    report=check(case,monkeypatch)
    assert report['status']=='strict_terminal_journal_verified' and report['n']==1000
    assert report['journal_records']==1000 and report['infrastructure_records']==0
    assert 'PA' not in report and 'evaluation' not in report and report['reference_contents_parsed'] is False


def test_two_infrastructure_failures_before_unique_terminal_are_allowed(case,monkeypatch):
    prefix=deepcopy(case['canonical'][0]);prefix.update(status='llm_error',retryable=True,prediction=None)
    rows(case['run']/'attempt-records.jsonl',[prefix,prefix,*case['canonical']])
    case['metrics'].update(record_attempts=1002,historical_infrastructure_records=2);case['seal']()
    report=check(case,monkeypatch)
    assert report['journal_records']==1002 and report['infrastructure_records']==2


@pytest.mark.parametrize('fault,reason',[
    ('duplicate_same','terminal_question_retried'),('duplicate_changed','terminal_question_retried'),
    ('foreign_run','journal_identity'),('wrong_version','journal_identity'),('foreign_context','journal_context'),
    ('contamination','journal_reference_contamination'),('extra_id','journal_context'),
    ('over_budget','infrastructure_retry_budget'),('norm_failure_retry','terminal_question_retried'),
    ('unfinished','unique_terminal1000_required'),('canonical_changed','canonical_journal_drift'),
    ('canonical_order','canonical_journal_drift'),('config','frozen_config'),('adapter','base_identity'),
    ('source_freeze','frozen_source_identity'),('terminal_pin','terminal_file_pin'),
])
def test_tampering_or_terminal_replacement_is_rejected(case,monkeypatch,fault,reason):
    history=deepcopy(case['canonical']);run=case['run']
    if fault.startswith('duplicate'):
        second=deepcopy(history[0])
        if fault=='duplicate_changed':second['prediction']['answer']=20
        history.append(second)
    elif fault=='foreign_run':history[0]['run_id']='1'*64
    elif fault=='wrong_version':history[0]['data_version']='8:36'
    elif fault=='foreign_context':history[0]['question']='A different fictional question?'
    elif fault=='contamination':history[0]['gold']={'type':'number','answer':10}
    elif fault=='extra_id':history[0]['id']='outside_official_population'
    elif fault in {'over_budget','norm_failure_retry'}:
        prefix=deepcopy(history[0]);prefix.update(status='llm_error' if fault=='over_budget' else 'norm_fail',prediction=None)
        history=([prefix]*3 if fault=='over_budget' else [prefix])+history
    elif fault=='unfinished':history[-1].update(status='llm_error',prediction=None)
    elif fault.startswith('canonical'):
        canonical=deepcopy(case['canonical'])
        if fault=='canonical_changed':canonical[0]['prediction']['answer']=True
        else:canonical[0],canonical[1]=canonical[1],canonical[0]
        rows(run/'records.jsonl',canonical)
    elif fault in {'config','adapter','source_freeze'}:
        manifest=json.loads((run/'records.run.json').read_text())
        if fault=='config':manifest['config']['n_examples']=0
        elif fault=='adapter':manifest['model']['served']['parent']='another-model'
        else:manifest['full_public']['frozen_artifacts']['fixed']['/marimo/zaic26-v50/research/v50-goal/source-freeze.json']='2'*64
        write(run/'records.run.json',manifest)
    rows(run/'attempt-records.jsonl',history);case['seal']()
    if fault=='terminal_pin':
        with (run/'attempt-records.jsonl').open('a') as f:f.write('{}\n')
    with pytest.raises(ValueError,match=reason):check(case,monkeypatch)
