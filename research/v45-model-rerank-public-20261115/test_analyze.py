"""Fictional receiving inputs; original source code and rulebook only."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import zlib

import pytest

HERE=Path(__file__).resolve().parent
SOURCE=Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')


def implementation():
    assert (HERE/'analyze.py').is_file(), 'public post-exit analyzer is missing'
    spec=importlib.util.spec_from_file_location('public_paired_analysis',HERE/'analyze.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))


def exits(root,code=0):
    write(root/'worker-exit.json',{'returncode':code,'pid':73})
    write(root/'worker-launch.json',{'pid':73,'credential_environment_present':False,'argv':['unshare','--net','-I']})
    write(root/'state.json',{'phase':'COMPLETE','model_service_cleaned_up':True})
    write(root/'arm-exits.json',{a:{'returncode':0,'pid':i+80} for i,a in enumerate(('lexical','selector'))})


def test_failed_actual_exit_blocks_reference_and_source_access(tmp_path):
    m=implementation();exits(tmp_path,9)
    with pytest.raises(ValueError,match='worker exit'):
        m.analyze(SimpleNamespace(artifact_root=tmp_path,references=tmp_path/'missing-private-reference'))


@pytest.mark.parametrize('kind',['bool_exit','wrong_pid','arm_failure','no_cleanup','no_isolation'])
def test_native_exit_gate_rejects_incomplete_or_foreign_run(tmp_path,kind):
    m=implementation();exits(tmp_path)
    if kind=='bool_exit':write(tmp_path/'worker-exit.json',{'returncode':False,'pid':73})
    elif kind=='wrong_pid':write(tmp_path/'worker-exit.json',{'returncode':0,'pid':74})
    elif kind=='arm_failure':write(tmp_path/'arm-exits.json',{'lexical':{'returncode':0,'pid':80},'selector':{'returncode':3,'pid':81}})
    elif kind=='no_cleanup':write(tmp_path/'state.json',{'phase':'COMPLETE','model_service_cleaned_up':False})
    else:write(tmp_path/'worker-launch.json',{'pid':73,'credential_environment_present':False,'argv':[]})
    with pytest.raises(ValueError):m.verify_exit(tmp_path)


def test_archive_requires_terminal1000_pair_and_every_declared_member(tmp_path):
    m=implementation();(tmp_path/'trace').write_text('fictional')
    members={'trace':m.sha(tmp_path/'trace')}
    write(tmp_path/'checkpoint.json',{'actual_worker_exit_recorded':True,'questions_completed':dict.fromkeys(m.ARMS,1000),'files_sha256':members})
    receipt=tmp_path/'receipt.json';write(receipt,{'status':'VERIFIED_ALL_ARCHIVE_MEMBERS','archive_sha256':'a'*64,
        'checkpoint_sha256':m.sha(tmp_path/'checkpoint.json'),'files_sha256':members})
    assert m.verify_archive(tmp_path,receipt)==members
    (tmp_path/'trace').write_text('changed')
    with pytest.raises(ValueError,match='member'):m.verify_archive(tmp_path,receipt)


def test_archive_rejects_unsafe_member_before_outside_read(tmp_path):
    m=implementation();members={'../private':'a'*64}
    write(tmp_path/'checkpoint.json',{'actual_worker_exit_recorded':True,'questions_completed':dict.fromkeys(m.ARMS,1000),'files_sha256':members})
    receipt=tmp_path/'receipt.json';write(receipt,{'status':'VERIFIED_ALL_ARCHIVE_MEMBERS','archive_sha256':'a'*64,
        'checkpoint_sha256':m.sha(tmp_path/'checkpoint.json'),'files_sha256':members})
    with pytest.raises(ValueError,match='unsafe'):m.verify_archive(tmp_path,receipt)


@pytest.fixture
def trace():
    import sys
    sys.path.insert(0,str(SOURCE))
    from src.plan.examples import ExamplePool
    m=implementation();shared=m.shared()
    cfg=json.loads((SOURCE/'research/v45-goal/candidate-config.json').read_text())
    rulebook=Path('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md').read_text()
    pool=[dict(business_id='fictional_teacher',question=f'Fictional revenue {i}?',as_of_date='2031-01-01',
        plan={'type':'number','measure':'revenue'}) for i in range(3)]
    base=ExamplePool(pool);profile={'measures':['revenue','qty'],'fields':['item'],'top_values':{},'capabilities':{}}
    entry={'semantic_status':'ok','no_items':False,'semantic_json_sha256':'a'*64,'profile':profile}
    q=dict(id='fictional_query',business_id='fictional_shop',question='Fictional revenue today?',as_of_date='2031-03-31')
    candidates=[];intent={'origin':'deterministic','fields':{}};model={'id':'fictional-model','root':'/fictional/model','parent':None}
    return SimpleNamespace(m=m,shared=shared,cfg=cfg,rulebook=rulebook,base=base,entry=entry,q=q,
        candidates=candidates,intent=intent,model=model)


def make_trace(t,arm='lexical',base=None):
    base=base or t.base;events=[];samples=[];calls=[]
    class Client:
        def check_model(self):return t.model
        def context_budget(self,*a,**k):return dict(input_tokens=100,max_model_len=32768,max_tokens=512)
        def chat(self,*a,**k):
            n=min(2,len(base.rows));text=json.dumps({'indices':list(reversed(range(n)))})
            return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=7,reasoning_tokens=0,request_id='fictional-selector',latency_s=.1)
    pool=t.shared.helper('rerank_pool').LLMBasedExamplePool(base,Client(),events.append) if arm=='selector' else base
    plan={'type':'number','measure':'revenue'};answer={'type':'number','answer':17}
    for i in range(2):
        audit=[];kwargs=t.shared.admission_args(t.entry['profile'],t.cfg,t.rulebook)
        if arm=='selector':
            with pool.question(t.q['id']):chosen=pool.pick(t.q['question'],t.q['business_id'],2,candidates=t.candidates,intent=t.intent,audit=audit,**kwargs)
            events[-1].update(arm=arm,stage='planner_sample',sample_index=i)
        else:chosen=pool.pick(t.q['question'],t.q['business_id'],2,candidates=t.candidates,intent=t.intent,audit=audit,**kwargs)
        messages,schema=t.shared.initial_request(t.q,t.entry,t.candidates,t.intent,chosen,t.cfg,t.rulebook)
        seed=zlib.crc32(f'{t.q["id"]}|{i}'.encode());text=json.dumps(plan)
        reply=dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=120,completion_tokens=9,reasoning_tokens=0,request_id=f'fictional-planner-{i}',latency_s=.2)
        request=dict(messages=messages,kwargs=dict(temperature=.6,max_tokens=4096,thinking=True,seed=seed,response_format=schema))
        calls.append(dict(question_id=t.q['id'],mode='base',call_error=None,request=request,reply=reply,declaration=None,
            protocol_errors=[],plan_sha256=t.m.digest(plan,True),usage={k:v for k,v in reply.items() if k not in {'content','raw_content'}}))
        attempt=dict(seed=seed,sample_index=i,attempt_index=0,call_error=None,cutoff_recovery='legacy',mode='initial',
            message_hash=t.m.digest(messages),schema_hash=t.m.digest(schema),output_mode='json_schema',requested_max_tokens=4096,
            temperature=.6,thinking=True,plan_hash=t.m.digest(plan),**{k:reply[k] for k in
                ('finish_reason','prompt_tokens','completion_tokens','reasoning_tokens','request_id','latency_s')})
        samples.append(dict(i=i,seed=seed,status='answered',answer=answer,plans=[plan],messages=messages,attempts=[attempt],example_audit=audit))
    record={**t.q,'question_hash':t.m.digest(t.q,True),'entities':t.candidates,'intent':t.intent,'samples':samples,'prediction':answer,'status':'agree'}
    return record,calls,events


def test_lexical_replay_matches_original_order_audits_prompts_and_zero_aux(trace):
    t=trace;r,c,e=make_trace(t)
    result=t.m.audit_arm('lexical',[r],c,e,[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)
    assert result['planner']['logical_calls']==2 and result['planner']['completion_tokens']==18
    assert result['selector']['model_calls']==result['selector']['cache_hits']==0
    assert result['example_rows']=={'0':2,'1':2}


@pytest.mark.parametrize('change',['order','audit','prompt','seed','raw_reply','vote','foreign_aux','missing_call'])
def test_rehashed_lexical_journal_mutants_fail(trace,change):
    t=trace;r,c,e=make_trace(t)
    if change=='order':r['samples'][0]['example_audit'].reverse()
    elif change=='audit':r['samples'][0]['example_audit'][0]['score']+=1
    elif change=='prompt':c[0]['request']['messages'][1]['content']+=' foreign hint'
    elif change=='seed':r['samples'][0]['seed']+=1
    elif change=='raw_reply':c[0]['reply']['raw_content']='{}'
    elif change=='vote':r['prediction']={'type':'number','answer':18}
    elif change=='foreign_aux':e.append({'kind':'example_selector'})
    else:c.pop()
    with pytest.raises(ValueError):t.m.audit_arm('lexical',[r],c,e,[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)


@pytest.mark.parametrize('size',[0,1,3])
def test_selector_replays_actual_parser_cache_and_short_eligible_banks(trace,size):
    from src.plan.examples import ExamplePool
    t=trace;base=ExamplePool(t.base.rows[:size]);r,c,e=make_trace(t,'selector',base)
    result=t.m.audit_arm('selector',[r],c,e,[t.q],{'fictional_shop':t.entry},base,t.cfg,t.rulebook,t.model)
    assert result['selector']['model_calls']==(1 if size else 0)
    assert result['selector']['cache_hits']==(1 if size else 0)


def test_grading_reports_all_cohort_paired_and_business_metrics_without_reference_copy(trace):
    t=trace;r,c,e=make_trace(t);wrong=deepcopy(r);wrong['prediction']={'type':'number','answer':18}
    spec=importlib.util.spec_from_file_location('public_original_scorer',HERE.parents[1]/'scripts/score_public.py')
    scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)
    runs={'lexical':{'records':[wrong],'predictions':[{'id':t.q['id'],**wrong['prediction']}]},
          'selector':{'records':[r],'predictions':[{'id':t.q['id'],**r['prediction']}]}}
    result=t.m.grade_answers(runs,[t.q],[{'id':t.q['id'],**r['prediction']}],scorer)
    assert result['PA_delta']==2 and result['transitions']=={'W->C':1}
    assert result['scores']['selector']['by_business']['fictional_shop']['PA']==1
    assert all('reference' not in d for arm in result['details'].values() for d in arm.values())
    with pytest.raises(ValueError,match='reference'):t.m.grade_answers(runs,[t.q],[],scorer)


def test_run_identity_binds_original_public_inputs_and_admission():
    m=implementation();initial={k:k for k in m.RUN_FIELDS};manifest={**initial,'run_id':m.digest(initial),'status':'COMPLETE'}
    assert m.check_run_id(manifest)==manifest['run_id']
    manifest['admission_profiles_sha256']='changed'
    with pytest.raises(ValueError,match='identity'):m.check_run_id(manifest)


@pytest.mark.parametrize('change',['one_sample','zero_samples_without_proof'])
def test_original_stopping_and_zero_call_source_proof_are_required(trace,change):
    t=trace;r,c,e=make_trace(t)
    if change=='one_sample':r['samples'].pop();c.pop();r['prediction']=None;r['status']='no_agreement'
    else:r['samples']=[];c=[]
    with pytest.raises(ValueError):t.m.audit_arm('lexical',[r],c,e,[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)


def fictional_bundle(root,m,monkeypatch):
    """Real pinned source/dependencies; invented receiving profiles, inputs and exits."""
    import shutil
    businesses=[f'fictional_shop_{i:02}' for i in range(14)]
    questions=[dict(id=f'invented_{i:04}',business_id=businesses[i%14],question='Does the source record this fictional fact?',
        as_of_date='2031-03-31') for i in range(1000)]
    split=root/'public1000/split';split.mkdir(parents=True)
    (split/'questions.jsonl').write_text(''.join(json.dumps(q)+'\n' for q in questions))
    (split/'rulebook.md').write_text('Fictional rulebook; no measures authorized.')
    (split/'calendar.csv').write_text('date\n2031-03-31\n')
    split_hashes={n:m.sha(split/n) for n in ('questions.jsonl','rulebook.md','calendar.csv')}
    split_hashes.update({f'data/{businesses[i%14]}/invented_{i}.csv':'a'*64 for i in range(94)})
    prepared={f'{d}/{b}{s}':'b'*64 for b in businesses for d,s in
        [('db','.duckdb'),('db','.meta.json'),('sem','.sem.duckdb'),('sem','.semantic.json')]}
    restore=dict(returncode=0,raw_files=97,prepared_files=56,question_count=1000,business_count=14,cache_version=8,semantic_version=36,
        example_business_disjointness_checked=True,reference_content_copied=False,prior_predictions_copied=False,
        split_sha256=split_hashes,baseline_prepared_sha256=prepared,prepared_archive={'revision':'fictional_prepared','sha256':'c'*64},
        raw_archive={'revision':'fictional_raw','sha256':'d'*64})
    write(root/'input-restore.json',restore);monkeypatch.setattr(m,'RESTORE_SHA',m.sha(root/'input-restore.json'))
    expected={n.removeprefix('src/'):h for n,h in json.loads((SOURCE/'research/v45-goal/source-freeze.json').read_text()).items() if n.startswith('src/')}
    for name in [*('src/'+n for n in expected),'research/v45-goal/source-freeze.json','research/v45-goal/candidate-config.json']:
        target=root/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(SOURCE/name,target)
    code={n:m.sha(HERE/n) for n in m.REQUIRED_CODE}
    for name in code:
        target=root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(HERE/name,target)
    write(root/'code-inputs.json',code);exits(root)
    owner_root=HERE.parents[1]
    for name in ('docker/predict.py','docker/release.json'):
        target=root/'model-owner-source'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(owner_root/name,target)
    release=json.loads((root/'model-owner-source/docker/release.json').read_text())
    write(root/'assets-ready.json',dict(model_revision=release['model_revision'],files=release['model_files']))
    model={'id':release['served_model_name'],'root':'/fictional/models/gemma','parent':None}
    write(root/'model-launch.json',dict(served=model,model_owner_sha256=m.OWNER_SHA,model_release_sha256=m.RELEASE_SHA,
        assets_ready_sha256=m.sha(root/'assets-ready.json'),expected_model_root='/fictional/models/gemma',
        argv=['python','vllm.entrypoints.cli.main','/fictional/models/gemma'],pid=92,start_ticks='123'))
    for name in ('bootstrap-exit.json','requirements.lock','runtime-inputs.json','gpu-info.json'):write(root/name,{'fixture':True})
    snapshot=dict(source=expected,source_freeze_sha256=m.SOURCE_SHA,configuration_sha256=m.CONFIG_SHA,pool_sha256=m.BASE_SHA,
        split=split_hashes,prepared=prepared,input_restore_sha256=m.RESTORE_SHA)
    write(root/'preflight.json',dict(status='VERIFIED',questions=1000,businesses=14,workers_per_arm=16,protected=snapshot,model_calls=0))
    runtime=dict(code_inputs_sha256=m.sha(root/'code-inputs.json'),code_sha256=code,receipts_sha256={n:m.sha(root/n) for n in
        ('model-launch.json','assets-ready.json','bootstrap-exit.json','requirements.lock','runtime-inputs.json','gpu-info.json','worker-launch.json')})
    cfg=json.loads((SOURCE/'research/v45-goal/candidate-config.json').read_text())
    admission=dict(businesses={b:dict(semantic_json_sha256='b'*64,semantic_status='ok',no_items=False,
        profile={'measures':[],'fields':['item'],'capabilities':{},'top_values':{}}) for b in businesses},
        rulebook_sha256=split_hashes['rulebook.md'],calendar_sha256=split_hashes['calendar.csv'])
    for arm in m.ARMS:
        directory=root/'runs'/arm;write(directory/'admission-profiles.json',admission)
        manifest=dict(arm=arm,model=model,backend='ExamplePool' if arm=='lexical' else 'LLMBasedExamplePool',
            backend_sha256=expected['plan/examples.py'] if arm=='lexical' else m.RERANK_SHA,
            auxiliary_generation=None if arm=='lexical' else dict(temperature=0,thinking=False,max_tokens=512,seed=0,http_max_retries=0,timeout_s=180),
            planner_transport=dict(http_max_retries=2,timeout_s=600,policy='original source58 LLMClient'),config=cfg,
            source='/fictional/source',prepared='/fictional/prepared',workers=16,reference_blind=True,
            example_pool_sha256=m.BASE_SHA,example_pool_rows=238,admission_profiles_sha256=m.sha(directory/'admission-profiles.json'),
            questions_sha256=split_hashes['questions.jsonl'],protected_before=dict(inputs=snapshot,runtime=runtime))
        manifest['run_id']=m.digest(manifest)
        records=[{**q,'question_hash':m.digest(q,True),'run_id':manifest['run_id'],'data_version':'8:36',
            'entities':[],'intent':None,'samples':[],'prediction':{'type':'unanswerable'},'status':'source_verified',
            'source_fact_certificates':[{'fact':'fictional_fact','decision':'absent'}]} for q in questions]
        (directory/'records.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        (directory/'submission.jsonl').write_text(''.join(json.dumps({'id':q['id'],'type':'unanswerable'})+'\n' for q in questions))
        for name in ('calls.jsonl','selector-audit.jsonl'):(directory/name).write_text('')
        manifest.update(status='COMPLETE',infrastructure_ids=[],protected_after=manifest['protected_before'],files_sha256={n:m.sha(directory/n)
            for n in ('records.jsonl','submission.jsonl','calls.jsonl','selector-audit.jsonl','admission-profiles.json')})
        write(directory/'study.json',manifest)
    def seal():
        members=m.tree_hashes(root);members.pop('checkpoint.json',None)
        checkpoint=dict(actual_worker_exit_recorded=True,questions_completed=dict.fromkeys(m.ARMS,1000),files_sha256=members,
            raw_sha256=split_hashes,prepared_sha256=prepared,parent_prepared_checkpoint=restore['prepared_archive'],parent_raw_archive=restore['raw_archive'])
        write(root/'checkpoint.json',checkpoint)
        receipt=root.parent/'archive-receipt.json';write(receipt,dict(status='VERIFIED_ALL_ARCHIVE_MEMBERS',archive_sha256='e'*64,
            checkpoint_sha256=m.sha(root/'checkpoint.json'),files_sha256=members))
        return receipt
    reference=root.parent/'fictional-reference.jsonl'
    reference.write_text(''.join(json.dumps({'id':q['id'],'type':'unanswerable'})+'\n' for q in questions))
    monkeypatch.setattr(m,'REFERENCE_SHA',m.sha(reference))
    return SimpleNamespace(root=root,source=SOURCE,receipt=seal(),reference=reference,seal=seal)


def test_complete_fictional1000_bundle_closes_archive_profiles_calls_before_reference_decode(tmp_path,monkeypatch):
    m=implementation();fixture=fictional_bundle(tmp_path/'native',m,monkeypatch)
    out=tmp_path/'private-analysis'
    result=m.analyze(SimpleNamespace(artifact_root=fixture.root,source=fixture.source,archive_receipt=fixture.receipt,
        references=fixture.reference,out=out))
    assert result['status']=='PASS_POST_EXIT_PAIRED_PUBLIC_ANSWER_ANALYSIS' and result['transitions']=={'C->C':1000}
    assert result['scores']['lexical']['all']['correct']==1000 and result['tokens']['lexical']['selector']['model_calls']==0
    summary=json.loads((out/'SUMMARY.json').read_text())
    assert not {'details','samples','record_sha256_by_id'}&set(summary)
    assert all('reference' not in d for arm in result['details'].values() for d in arm.values())


@pytest.mark.parametrize('mutation',['parent_binding','code','receiving_profile','planner_transport','raw_call'])
def test_rehashed_full_bundle_mutants_cannot_cross_reference_fence(tmp_path,monkeypatch,mutation):
    m=implementation();fixture=fictional_bundle(tmp_path/'native',m,monkeypatch);root=fixture.root
    if mutation=='parent_binding':
        checkpoint=json.loads((root/'checkpoint.json').read_text());checkpoint['parent_prepared_checkpoint']={'foreign':True}
        write(root/'checkpoint.json',checkpoint)
        receipt=json.loads(fixture.receipt.read_text());receipt['checkpoint_sha256']=m.sha(root/'checkpoint.json');write(fixture.receipt,receipt)
    else:
        directory=root/'runs/selector'
        if mutation=='code':(root/'support/paired_analysis.py').write_text('# tampered helper')
        elif mutation=='receiving_profile':
            admission=json.loads((directory/'admission-profiles.json').read_text());admission['businesses']['fictional_shop_00']['profile']['measures']=['stock_big']
            write(directory/'admission-profiles.json',admission)
        elif mutation=='planner_transport':
            manifest=json.loads((directory/'study.json').read_text());manifest['planner_transport']['http_max_retries']=0;write(directory/'study.json',manifest)
        else:(directory/'calls.jsonl').write_text('{"question_id":"foreign","mode":"base","call_error":null}\n')
        if mutation!='code':
            manifest=m.read(directory/'study.json')
            manifest['admission_profiles_sha256']=m.sha(directory/'admission-profiles.json')
            manifest['run_id']=m.digest({k:manifest[k] for k in m.RUN_FIELDS})
            records=m.rows(directory/'records.jsonl')
            for record in records:record['run_id']=manifest['run_id']
            (directory/'records.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
            manifest['files_sha256']={n:m.sha(directory/n) for n in manifest['files_sha256']}
            write(directory/'study.json',manifest)
        fixture.seal()
    # This file is intentionally absent: any reference access would be a failure.
    with pytest.raises(ValueError):m.analyze(SimpleNamespace(artifact_root=root,source=fixture.source,archive_receipt=fixture.receipt,
        references=tmp_path/'never-read',out=tmp_path/'analysis'))


def test_actual_original_source_fake_transport_two_arm_traces_replay(tmp_path):
    runtime=importlib.util.spec_from_file_location('public_runtime_cpu_fixture',HERE/'test_runtime.py')
    module=importlib.util.module_from_spec(runtime);runtime.loader.exec_module(module)
    module.test_original_source_planner_preserves_settings_and_lexical_makes_no_auxiliary_calls(tmp_path)
    m=implementation();split=tmp_path/'public1000/split';questions=m.rows(split/'questions.jsonl');rulebook=(split/'rulebook.md').read_text()
    m.shared().source_imports(SOURCE)
    from src.plan.examples import ExamplePool
    base=ExamplePool.load(SOURCE/'src/plan/examples.jsonl');cfg=m.read(SOURCE/'research/v45-goal/candidate-config.json')
    for arm in m.ARMS:
        directory=tmp_path/'runs'/arm;admission=m.read(directory/'admission-profiles.json')['businesses']
        records,calls,events=(m.rows(directory/(n+'.jsonl')) for n in ('records','calls','selector-audit'))
        result=m.audit_arm(arm,records,calls,events,questions,admission,base,cfg,rulebook,m.read(tmp_path/'model-launch.json')['served'])
        assert result['planner']['logical_calls']==4
        assert result['selector']['model_calls']==(1 if arm=='selector' else 0)
