"""Fictional source lookups only; no public strings, QA, models or network."""
import copy
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.prompt import repair_message
from src.plan.schema import PlanError
from test_plan_auxiliary import aux, repair, sale
from test_plan_pipeline import Q, ScriptedPlanner

ROOT=Path(__file__).resolve().parents[1]
LOOKUP_MARKER='\nUNTRUSTED_LOOKUP_ADVICE_JSON\n'
CONTEXT_MARKER='\nUNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n'


def plan(value='Maple cakf'):
    return {'type':'number','measure':'revenue','period':{'kind':'this_month'},
            'where':[{'field':'item','value':value}]}


def reply(value):return ('```json\n'+json.dumps(value,ensure_ascii=False)+'\n```','stop')


@pytest.fixture
def cake_sem(tmp_path):
    return aux(tmp_path,{'sales':[{**sale('O1','CAKE_A',100),'item_name':'Maple cake'},
                                {**sale('O2','CAKE_B',200),'item_name':'Other dessert'}]})


def pipe(sem,llm,names=None):
    result=PlanPipeline(ROOT/'data/train',{},sem.path.parent,llm,ExamplePool.load(ROOT/'src/plan/examples.jsonl'))
    result._sems[sem.biz]=(sem,names or NameIndex.from_semantic(sem))
    return result


def question(sem):return {**Q,'business_id':sem.biz,'question':'Doanh thu tháng này của Maple cakf?'}


def lookup_payload(llm,feedback,index=1):
    content=llm.calls[index][0][-1]['content']
    assert 'UNTRUSTED' in content and 'not evidence' in content
    if feedback:
        payload=json.loads(content.split(CONTEXT_MARKER,1)[1]);latest=payload['latest_failure']
        diagnostic=payload['errors'][latest['diagnostic_index']]
        assert diagnostic['stage']=='execute'
        return diagnostic['lookup_advice']
    return json.loads(content.split(LOOKUP_MARKER,1)[1])


def test_lookup_advice_is_a_new_default_off_strict_bool():
    assert asdict(PlanConfig())['lookup_advice'] is False
    for bad in (1,None,'true'):
        with pytest.raises(ValueError,match='lookup_advice'):PlanConfig(lookup_advice=bad)


@pytest.mark.parametrize('feedback',[False,True])
def test_real_execute_lookup_error_reaches_both_repair_branches_without_binding(cake_sem,feedback):
    bad=plan();frozen=copy.deepcopy(bad)
    llm=ScriptedPlanner([reply(bad),reply({'type':'unsupported','reason':'original identity unresolved'})])
    rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,
        PlanConfig(intent_checks=True,repair_context=feedback,lookup_advice=True,value_hints=False))
    assert rec['status']=='unsupported' and rec['answer'] is None and len(llm.calls)==2
    advice=lookup_payload(llm,feedback)
    assert advice['trust']=='UNTRUSTED' and advice['binding']=='unresolved'
    assert advice['original_value']=='Maple cakf' and advice['filter_path']=='$.where[0]'
    assert advice['attempt_index']==0 and advice['plan_sha256']==rec['attempts'][0]['plan_hash']
    assert any(row['label']=='Maple cake' for row in advice['candidates'])
    assert all(row['source'] in {'item_labels.label','lines.item_name'} for row in advice['candidates'])
    assert len(json.dumps(advice,ensure_ascii=True,separators=(',',':')))<=600
    assert rec['attempts'][0]['lookup_advice']==advice and bad==frozen
    assert llm.calls[1][1].get('response_format')==llm.calls[0][1].get('response_format')
    assert 'value_hint' not in rec['attempts'][0]
    with pytest.raises(PlanError):NameIndex.from_semantic(cake_sem).resolve('item','Maple cakf')


@pytest.mark.parametrize('feedback',[False,True])
@pytest.mark.parametrize('structured',[False,True])
def test_original_source_name_allows_model_transcription_repair_to_execute(cake_sem,feedback,structured):
    q={**question(cake_sem),'question':'Doanh thu tháng này của Maple cake?'}
    bad=plan();good=plan('Maple cake');before=copy.deepcopy(bad)
    render=lambda value:(json.dumps(value,ensure_ascii=False),'stop') if structured else reply(value)
    llm=ScriptedPlanner([render(bad),render(good)])
    rec=pipe(cake_sem,llm).run_sample(q,0,
        PlanConfig(intent_checks=True,repair_context=feedback,lookup_advice=True,structured_output=structured))
    assert rec['status']=='answered' and rec['answer']=={'type':'number','answer':100}
    advice=lookup_payload(llm,feedback)
    assert advice['original_value']=='Maple cakf' and advice['binding']=='unresolved'
    assert rec['plans']==[bad,good] and bad==before
    assert all(not a.get('scope_findings') for a in rec['attempts'])
    assert all(f['state']!='contradiction' for a in rec['attempts'] for f in a['intent_findings'])
    assert q['question'] in llm.calls[0][0][-1]['content']
    assert llm.calls[0][1].get('response_format')==llm.calls[1][1].get('response_format')
    assert ('response_format' in llm.calls[0][1])==structured


@pytest.mark.parametrize('feedback',[False,True])
def test_disabled_is_byte_identical_and_initial_prompts_never_change(cake_sem,feedback):
    replies=[reply(plan()),reply({'type':'unsupported','reason':'unresolved'})]
    calls=[]
    for setting in ({},{'lookup_advice':False},{'lookup_advice':True}):
        llm=ScriptedPlanner(replies)
        rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,
            PlanConfig(intent_checks=True,repair_context=feedback,**setting))
        calls.append((llm.calls,rec))
    assert calls[0][0]==calls[1][0]
    assert calls[0][0][0]==calls[2][0][0]
    assert 'lookup_advice' not in str(calls[0][1]['attempts'])
    if not feedback:
        expected=repair_message("item not found: 'Maple cakf'",question=question(cake_sem)['question'],as_of=Q['as_of_date'])
        assert calls[0][0][1][0]==calls[0][0][0][0]+[expected]


def test_advice_is_associated_only_with_its_failed_candidate(cake_sem):
    bad=plan();changed=plan('Maple cake')
    llm=ScriptedPlanner([reply(bad),reply(changed),reply({'type':'unsupported','reason':'unresolved'})])
    rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,
        PlanConfig(intent_checks=True,repair_context=True,lookup_advice=True))
    data=json.loads(llm.calls[2][0][-1]['content'].split(CONTEXT_MARKER,1)[1])
    latest=data['errors'][data['latest_failure']['diagnostic_index']]
    assert latest['stage']=='scope' and 'lookup_advice' not in latest
    assert 'lookup_advice' in data['errors'][0]
    assert 'lookup_advice' not in rec['attempts'][1]
    assert rec['plans'][0]==bad and rec['plans'][1]==changed and rec['answer'] is None


@pytest.mark.parametrize('first,finish',[('not JSON','stop'),('not JSON','length')])
def test_parse_and_cutoff_errors_never_get_advice(cake_sem,first,finish):
    llm=ScriptedPlanner([(first,finish),reply({'type':'unsupported'})])
    rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,PlanConfig(lookup_advice=True))
    assert 'lookup_advice' not in str(rec['attempts']) and LOOKUP_MARKER not in str(llm.calls)


def test_service_error_never_gets_advice(cake_sem):
    llm=ScriptedPlanner([TimeoutError('fictional transport failure')])
    rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,PlanConfig(lookup_advice=True))
    assert rec['status']=='llm_error' and 'lookup_advice' not in str(rec['attempts'])


def test_spoofed_exception_and_non_eq_filters_withhold(cake_sem):
    names=NameIndex.from_semantic(cake_sem);error=PlanError("item not found: 'Maple cakf'")
    assert names.lookup_advice(error,plan(),attempt_index=0)
    spoof=type('PlanError',(ValueError,),{})(str(error))
    assert names.lookup_advice(spoof,plan(),attempt_index=0) is None
    for changed in [{'field':'item','op':'in','value':['Maple cakf']},{'field':'item','value':'Other literal'}]:
        bad={**plan(),'where':[changed]}
        assert names.lookup_advice(error,bad,attempt_index=0) is None


def test_only_observed_values_have_provenance_not_global_aliases(tmp_path,monkeypatch):
    from src.plan.semantic_relations import _JOB_ALIASES
    monkeypatch.setitem(_JOB_ALIASES,'buff frame','engine_oil')
    sem=repair(tmp_path);names=NameIndex.from_semantic(sem)
    p={'type':'number','measure':'order_count','where':[{'field':'job','value':'Buff frbme'}]}
    error=PlanError("job not found: 'Buff frbme'")
    assert names.resolve('job','Buff frame')==['engine_oil'] # A global alias is not an observed label.
    assert names.lookup_advice(error,p,attempt_index=0) is None
    p['where'][0]['value']='Thay nhớt máq'
    advice=names.lookup_advice(PlanError("job not found: 'Thay nhớt máq'"),p,attempt_index=0)
    assert advice and all(row['source']=='repair_jobs.job' for row in advice['candidates'])


def test_profile_alias_without_observed_label_is_not_an_advisory_source(cake_sem):
    original=copy.deepcopy(cake_sem.profile)
    try:
        cake_sem.profile['item_aliases']={'Forest slice':['CAKE_A']}
        names=NameIndex.from_semantic(cake_sem)
        assert names.resolve('item','Forest slice')==['CAKE_A']
        assert names.lookup_advice(PlanError("item not found: 'Forest slicf'"),plan('Forest slicf'),attempt_index=0) is None
    finally:cake_sem.profile=original


def test_pairs_without_semantic_provenance_do_not_become_observed():
    names=NameIndex({'item':[('Maple cake','I1')]},set(),set())
    assert names.lookup_advice(PlanError("item not found: 'Maple cakf'"),plan(),attempt_index=0) is None


def test_ambiguous_and_numeric_source_candidates_are_never_selected(tmp_path):
    sem=aux(tmp_path,{'sales':[{**sale('O1','CAKE_A'),'item_name':'Maple cake'},
                             {**sale('O2','CAKE_B'),'item_name':'Maple make'},sale('O3','CODE1234')]})
    names=NameIndex.from_semantic(sem)
    for value in ['Maple lake','CODE1235']:
        assert names.lookup_advice(PlanError(f'item not found: {value!r}'),plan(value),attempt_index=0) is None
    assert names.lookup_advice(PlanError("plate not found: 'ZZ1234'"),
        {'type':'number','measure':'revenue','where':[{'field':'plate','value':'ZZ1234'}]},attempt_index=0) is None


def test_nested_original_eq_filter_and_whole_payload_budget(cake_sem):
    names=NameIndex.from_semantic(cake_sem);bad={'type':'list','items':[plan()]};before=copy.deepcopy(bad)
    advice=names.lookup_advice(PlanError("item not found: 'Maple cakf'"),bad,attempt_index=1)
    assert advice and advice['filter_path']=='$.items[0].where[0]'
    assert advice['plan_sha256']==hashlib.sha256(json.dumps(bad,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
    assert len(json.dumps(advice,ensure_ascii=True,separators=(',',':')))<=600 and bad==before


def test_alphabetic_code_or_code_equal_name_is_not_natural_name_evidence(tmp_path):
    for index,name in enumerate((None,'ALPHA','Maple cake')):
        directory=tmp_path/str(index);directory.mkdir()
        sem=aux(directory,{'sales':[{**sale('O1','ALPHA'),'item_name':name}]})
        names=NameIndex.from_semantic(sem)
        assert sem.coded_items and names.resolve('item','ALPHA')==['ALPHA']
        value='ALPHB' if name in (None,'ALPHA') else 'Maple cakf'
        advice=names.lookup_advice(PlanError(f'item not found: {value!r}'),plan(value),attempt_index=0)
        assert (advice is not None)==(name=='Maple cake')


def test_whole_ascii_payload_overflow_is_withheld_without_truncating(tmp_path):
    label='é'*80;value='é'*79+'a'
    sem=aux(tmp_path,{'sales':[{**sale('O1','NAMED_A'),'item_name':label}]})
    names=NameIndex.from_semantic(sem);bad=plan(value);before=copy.deepcopy(bad)
    assert names.lookup_advice(PlanError(f'item not found: {value!r}'),bad,attempt_index=0) is None
    assert bad==before


def test_schema_spoof_cannot_trigger_a_lookup_error_tool(cake_sem,monkeypatch):
    import src.plan.pipeline as pipeline
    original=pipeline.validate;n=0
    def bad_schema(*args,**kwargs):
        nonlocal n
        n+=1
        if n==1:raise PlanError("item not found: 'Maple cakf'")
        return original(*args,**kwargs)
    monkeypatch.setattr(pipeline,'validate',bad_schema)
    llm=ScriptedPlanner([reply(plan()),reply({'type':'unsupported'})])
    rec=pipe(cake_sem,llm).run_sample(question(cake_sem),0,PlanConfig(lookup_advice=True))
    assert 'lookup_advice' not in str(rec['attempts']) and LOOKUP_MARKER not in str(llm.calls)


def test_actual_in_lookup_failure_cannot_be_associated_with_another_eq_filter(cake_sem):
    from src.plan.engine import evaluate
    names=NameIndex.from_semantic(cake_sem)
    bad={**plan(),'type':'percent','where':[{'field':'item','op':'in','value':['Maple cakf']}],
         'compare':{'kind':'share','denom_where':[{'field':'item','op':'eq','value':'Maple cakf'}]}}
    with pytest.raises(PlanError) as error:evaluate(bad,cake_sem,names,Q['as_of_date'],None)
    frame=error.value.__traceback__;origin=[]
    while frame:
        if frame.tb_frame.f_code.co_name=='_cond':origin.append(frame.tb_frame.f_locals['w'])
        frame=frame.tb_next
    assert origin==bad['where']
    assert names.lookup_advice(error.value,bad,attempt_index=0) is None
