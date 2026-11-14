"""Fictional fail-closed analysis fixtures; no receiving questions or references."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE=Path(__file__).resolve().parent


def implementation():
    spec=importlib.util.spec_from_file_location('paired_rerank_analysis',HERE/'analyze.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))


def exits(root,code=0):
    write(root/'worker-exit.json',{'returncode':code,'pid':73})
    write(root/'worker-launch.json',{'pid':73,'credential_environment_present':False,'argv':['unshare','--net','-I']})
    write(root/'state.json',{'phase':'COMPLETE','model_service_cleaned_up':True})
    write(root/'arm-exits.json',{a:{'returncode':0,'pid':i+80} for i,a in enumerate(('baseline','teachers'))})
    write(root/'preselect-exit.json',{'returncode':0,'pid':75})


def test_failed_actual_worker_exit_prevents_even_missing_reference_access(tmp_path):
    m=implementation();exits(tmp_path,7)
    with pytest.raises(ValueError,match='worker exit'):
        m.analyze(SimpleNamespace(artifact_root=tmp_path,references=tmp_path/'missing-private-reference'))


@pytest.mark.parametrize('kind',['bool_exit','wrong_pid','arm_failure','preselect_failure','no_cleanup'])
def test_partial_or_foreign_native_exit_cannot_admit_analysis(tmp_path,kind):
    m=implementation();exits(tmp_path)
    if kind=='bool_exit': write(tmp_path/'worker-exit.json',{'returncode':False,'pid':73})
    elif kind=='wrong_pid': write(tmp_path/'worker-exit.json',{'returncode':0,'pid':74})
    elif kind=='arm_failure': write(tmp_path/'arm-exits.json',{'baseline':{'returncode':0,'pid':80},'teachers':{'returncode':3,'pid':81}})
    elif kind=='preselect_failure': write(tmp_path/'preselect-exit.json',{'returncode':2,'pid':75})
    else: write(tmp_path/'state.json',{'phase':'COMPLETE','model_service_cleaned_up':False})
    with pytest.raises(ValueError):m.verify_exit(tmp_path)


def test_all_member_archive_receipt_binds_small_files_and_terminal_pair(tmp_path):
    m=implementation();(tmp_path/'trace.jsonl').write_text('{"id":"fictional"}\n')
    members={'trace.jsonl':m.sha(tmp_path/'trace.jsonl')}
    write(tmp_path/'checkpoint.json',{'actual_worker_exit_recorded':True,'questions_completed':{'baseline':20,'teachers':20},'files_sha256':members})
    receipt=tmp_path/'receipt.json';write(receipt,{'status':'VERIFIED_ALL_ARCHIVE_MEMBERS','archive_sha256':'a'*64,
        'checkpoint_sha256':m.sha(tmp_path/'checkpoint.json'),'files_sha256':members})
    assert m.verify_archive(tmp_path,receipt)==members
    (tmp_path/'trace.jsonl').write_text('changed')
    with pytest.raises(ValueError,match='archive member'):m.verify_archive(tmp_path,receipt)


def test_unsafe_archive_name_is_rejected_before_any_outside_read(tmp_path):
    m=implementation();members={'../private':'a'*64}
    write(tmp_path/'checkpoint.json',{'actual_worker_exit_recorded':True,'questions_completed':{'baseline':20,'teachers':20},'files_sha256':members})
    receipt=tmp_path/'receipt.json';write(receipt,{'status':'VERIFIED_ALL_ARCHIVE_MEMBERS','archive_sha256':'a'*64,
        'checkpoint_sha256':m.sha(tmp_path/'checkpoint.json'),'files_sha256':members})
    with pytest.raises(ValueError,match='unsafe'):m.verify_archive(tmp_path,receipt)


def test_admission_profiles_bind_parent_semantic_hash_rulebook_and_arm():
    m=implementation()
    profile={'measures':['stock','stock_big'],'fields':['item'],'capabilities':{'lot_stock':{'status':'available'}}}
    admission={'businesses':{'fictional':{'semantic_json_sha256':'s'*64,'semantic_status':'ok','no_items':False,'profile':profile}},
               'rulebook_sha256':'r'*64,'calendar_sha256':'c'*64}
    expected={'sem/fictional.semantic.json':'s'*64}
    assert m.verify_admission(admission,expected,{'rulebook.md':'r'*64,'calendar.csv':'c'*64})==admission['businesses']
    bad=deepcopy(admission);bad['businesses']['fictional']['semantic_json_sha256']='x'*64
    with pytest.raises(ValueError,match='semantic'):m.verify_admission(bad,expected,{'rulebook.md':'r'*64,'calendar.csv':'c'*64})


def test_run_identity_binds_admission_but_not_terminal_outputs():
    m=implementation();initial={k:k for k in m.RUN_FIELDS}
    manifest={**initial,'status':'COMPLETE','files_sha256':{},'protected_after':{}}
    manifest['run_id']=m.digest(initial)
    assert m.check_run_id(manifest)==manifest['run_id']
    manifest['admission_profiles_sha256']='changed'
    with pytest.raises(ValueError,match='run identity'):m.check_run_id(manifest)


@pytest.fixture
def trace():
    import sys,zlib
    from collections import defaultdict
    sys.path.insert(0,'/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45')
    from src.plan.examples import ExamplePool
    from src.plan.prompt import build_messages
    from src.plan.rules import approved_ranking_criteria
    from src.plan.json_schema import build_decoder_json_schema
    m=implementation();cfg=json.loads(Path('/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/research/v45-goal/candidate-config.json').read_text())
    rulebook=Path('/home/pineapple/Desktop/projects/zaic26/data/train/rulebook.md').read_text()
    pool=[dict(business_id='fictional_teacher',question=f'Fictional revenue {i}?',as_of_date='2031-01-01',plan={'type':'number','measure':'revenue'}) for i in range(238)]
    pool += [dict(business_id='fictional_teacher',question='Fictional stock?',as_of_date='2031-01-01',plan={'type':'number','measure':'stock'}),
             dict(business_id='fictional_teacher',question='Fictional pack and remainder?',as_of_date='2031-01-01',plan={'type':'list','measure':'stock_big','args':{'unit':'pack'}}),
             dict(business_id='fictional_teacher',question='Fictional largest unit?',as_of_date='2031-01-01',plan={'type':'list','measure':'stock_big'}),
             dict(business_id='fictional_teacher',question='Disabled physical unit?',as_of_date='2031-01-01',plan={'type':'number','measure':'delivered_qty','args':{'unit':'crate'}})]
    profile={'measures':['stock','stock_big','revenue','qty'],'fields':['item'],'top_values':{'item':['Amber']},
             'capabilities':{'lot_stock':{'status':'available'}},'stock_unreadable':False}
    entry={'semantic_status':'ok','no_items':False,'semantic_json_sha256':'s'*64,'profile':profile}
    q=dict(id='fictional_query',business_id='fictional_shop',question='Amber còn bao nhiêu pack và phần dư?',as_of_date='2031-03-31')
    candidates=[{'value':'Amber','where':['item']}];intent={'origin':'deterministic','fields':{}}
    base=ExamplePool(pool);events=[]
    model={'id':'fictional-model','root':'/fictional/model','parent':None}
    class Client:
        def check_model(self):return model
        def context_budget(self,*a,**k):return dict(input_tokens=100,max_model_len=32768,max_tokens=512)
        def chat(self,*a,**k):
            text='{"indices":[239,238]}'
            return dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=100,completion_tokens=7,reasoning_tokens=0,request_id='fictional-selector',latency_s=.1)
    selector=m.helper('rerank_pool').LLMBasedExamplePool(base,Client(),events.append)
    records=[];calls=[];audits=[];first_messages=None;first_schema=None
    native_plan={'type':'list','measure':'stock_big','args':{'unit':'pack'},'where':[{'field':'item','value':'Amber'}]}
    for i in range(2):
        selected=[]
        with selector.question(q['id']): chosen=selector.pick(q['question'],q['business_id'],2,candidates=candidates,intent=intent,audit=selected,**m.admission_args(profile,cfg,rulebook))
        events[-1].update(sample_index=i,stage='planner_sample',arm='teachers')
        admission=m.admission_args(profile,cfg,rulebook)
        messages=build_messages(q['question'],q['as_of_date'],SimpleNamespace(profile=profile,no_items=False),admission['enabled'],candidates,chosen,admission['comparisons'],
            structured_output=True,intent=intent,fields=admission['fields'],extended_tools=True,tool_docs='compact',source_fact_checks=True,ranking_criteria=approved_ranking_criteria(rulebook))
        schema={'type':'json_schema','json_schema':{'name':'plan_v4','schema':build_decoder_json_schema(admission['enabled'],admission['comparisons'],extended_tools=True,fields=admission['fields'],profile=profile,source_fact_checks=True)}}
        if i==0:first_messages,first_schema=messages,schema
        seed=zlib.crc32(f"{q['id']}|{i}".encode());text=json.dumps(native_plan)
        reply=dict(content=text,raw_content=text,finish_reason='stop',prompt_tokens=120,completion_tokens=9,reasoning_tokens=0,request_id=f'fictional-planner-{i}',latency_s=.2)
        kwargs=dict(temperature=.6,max_tokens=4096,thinking=True,seed=seed,response_format=schema)
        call=dict(question_id=q['id'],mode='base',call_error=None,request=dict(messages=messages,kwargs=kwargs),reply=reply,declaration=None,protocol_errors=[],plan_sha256=m.digest(native_plan,True),
                  usage={k:v for k,v in reply.items() if k not in {'content','raw_content'}})
        attempt=dict(seed=seed,sample_index=i,attempt_index=0,call_error=None,cutoff_recovery='legacy',mode='initial',message_hash=m.digest(messages),schema_hash=m.digest(schema),
                     output_mode='json_schema',requested_max_tokens=4096,temperature=.6,thinking=True,plan_hash=m.digest(native_plan),
                     **{k:reply[k] for k in ('finish_reason','prompt_tokens','completion_tokens','reasoning_tokens','request_id','latency_s')})
        records.append(dict(i=i,seed=seed,status='answered',answer={'type':'list','answer':[2,3]},plans=[native_plan],messages=messages,attempts=[attempt],example_audit=selected))
        calls.append(call);audits.append(selected)
    record={**q,'question_hash':m.digest(q,True),'entities':candidates,'intent':intent,'samples':records,'prediction':{'type':'list','answer':[2,3]},'status':'agree'}
    case={k:q[k] for k in ('id','business_id')};case.update(entities=candidates,intent=intent,production_input_sha256=m.digest({'entities':candidates,'intent':intent}),
        example_audit=audits[0],planner_calls_blocked=1,planner_message_hash=m.digest(first_messages),planner_schema_hash=m.digest(first_schema),
        admission={'no_items':False,'semantic_status':'ok','profile_sha256':m.digest(profile),'semantic_file_sha256':'s'*64})
    return SimpleNamespace(m=m,cfg=cfg,rulebook=rulebook,base=base,entry=entry,q=q,candidates=candidates,intent=intent,
        selected=audits[0],event=events[0],events=events,calls=calls,record=record,case=case,model=model)


def test_selector_replay_uses_receiving_profile_and_source59_structural_bank(trace):
    from collections import defaultdict
    t=trace;groups=defaultdict(list)
    chosen=t.m.replay_selector(t.event,t.base,t.q,t.entry,t.candidates,t.intent,t.selected,t.cfg,t.rulebook,t.model,groups)
    assert [r['plan']['measure'] for r in chosen]==['stock_big','stock']
    bank=json.loads(t.event['request']['messages'][0]['content'].split('\nBANK\n')[1])
    assert 241 not in [r['index'] for r in bank]
    t.m.verify_cache(groups)


@pytest.mark.parametrize('change',['query_hint','schema','budget','raw_content','choice','usage','profile'])
def test_rehashed_selector_annotation_cannot_escape_actual_request_and_admission(trace,change):
    from collections import defaultdict
    t=trace;e=deepcopy(t.event);selected=deepcopy(t.selected)
    if change=='query_hint':e['request']['messages'][1]['content']='{"question":"foreign hint","k":2}'
    elif change=='schema':e['request']['kwargs']['response_format']['json_schema']['schema']['properties']['indices']['items']['enum'].append(999)
    elif change=='budget':e['context_budget']['max_tokens']=511
    elif change=='raw_content':e['reply']['raw_content']='{"indices":[238,239]}'
    elif change=='choice':
        selected.reverse();e['selected_indices'].reverse();e['chosen_rows'].reverse()
    elif change=='usage':e['usage']['completion_tokens']+=1
    else:
        selected[0]={'row_index':241};e['selected_indices'][0]=241
    with pytest.raises(ValueError):t.m.replay_selector(e,t.base,t.q,t.entry,t.candidates,t.intent,selected,t.cfg,t.rulebook,t.model,defaultdict(list))


def test_preselection_reconstructs_intercept_hashes_and_keeps_cost_separate(trace):
    t=trace;event=deepcopy(t.event)
    for k in ('sample_index','stage','arm'):event.pop(k)
    result=t.m.audit_preselection([t.case],[event],[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)
    assert result['added_stock_big_exposure_ids']==[t.q['id']]
    assert result['tokens']['completion_tokens']==7 and result['planner_http_calls']==0
    bad=deepcopy(t.case);bad['planner_message_hash']='wrong'
    with pytest.raises(ValueError,match='intercept'):t.m.audit_preselection([bad],[event],[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)


def test_live_trace_binds_selector_cache_planner_prompts_and_consensus(trace):
    t=trace
    result=t.m.audit_arm('teachers',[t.record],t.calls,t.events,[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)
    assert result['selector']['model_calls']==1 and result['selector']['cache_hits']==1
    assert result['planner']['completion_tokens']==18 and result['selector']['completion_tokens']==7
    assert result['new_stock_big_teacher_ids']==[t.q['id']] and result['accepted_stock_ids']==[t.q['id']]


@pytest.mark.parametrize('change',['planner_examples','planner_kwargs','raw_plan','final_answer','event_sample','event_missing'])
def test_native_trace_cannot_be_rebound_by_rehashing_journal_metadata(trace,change):
    t=trace;record,calls,events=deepcopy((t.record,t.calls,t.events))
    if change=='planner_examples':calls[0]['request']['messages'][1]['content']=calls[0]['request']['messages'][1]['content'].replace('Fictional pack and remainder?','Foreign example?')
    elif change=='planner_kwargs':calls[0]['request']['kwargs']['thinking']=False
    elif change=='raw_plan':calls[0]['reply']['raw_content']='{}'
    elif change=='final_answer':record['prediction']={'type':'number','answer':99}
    elif change=='event_sample':events[0]['sample_index']=2
    else:events.pop()
    with pytest.raises(ValueError):t.m.audit_arm('teachers',[record],calls,events,[t.q],{'fictional_shop':t.entry},t.base,t.cfg,t.rulebook,t.model)


def test_answer_scoring_filters_full_reference_in_memory_and_separates_sample_from_quorum(trace):
    import importlib.util
    t=trace
    path=HERE.parents[1]/'scripts/score_public.py';spec=importlib.util.spec_from_file_location('fictional_answer_scorer',path)
    scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)
    reference=[{'id':t.q['id'],'type':'list','answer':[2,3]},{'id':'outside_cohort','type':'number','answer':99}]
    record=deepcopy(t.record);record['prediction']=None;record['status']='no_agreement'
    record['samples'][1].update(status='failed',answer=None)
    runs={a:{'records':[deepcopy(record)],'predictions':[{'id':t.q['id'],'type':'abstain'}]} for a in ('baseline','teachers')}
    report=t.m.grade_answers(runs,[t.q],reference,scorer)
    assert report['scores']['teachers']['all']=={'n':1,'correct':0,'wrong':0,'abstain':1,'PA':0.0}
    assert report['samples']['teachers']['correct_sample_but_final_abstain_ids']==[t.q['id']]
    assert report['samples']['teachers']['correct_stock_sample_but_final_abstain_ids']==[t.q['id']]
    assert report['transitions']=={'A->A':1}
    assert all('reference' not in d for arm in report['details'].values() for d in arm.values())


def test_missing_or_duplicate_cohort_reference_is_not_silently_scored(trace):
    import importlib.util
    t=trace;path=HERE.parents[1]/'scripts/score_public.py';spec=importlib.util.spec_from_file_location('fictional_missing_scorer',path)
    scorer=importlib.util.module_from_spec(spec);spec.loader.exec_module(scorer)
    runs={a:{'records':[t.record],'predictions':[{'id':t.q['id'],**t.record['prediction']}]} for a in ('baseline','teachers')}
    with pytest.raises(ValueError,match='reference'):t.m.grade_answers(runs,[t.q],[],scorer)
