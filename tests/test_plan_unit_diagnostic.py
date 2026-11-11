"""Fictional unit-key diagnostics; checker decisions and engine behavior stay strict."""
import datetime as dt
import json

import pytest

from src.plan.intent import check_intent, question_evidence, unknown_contract
from src.plan.prompt import repair_context_message, repair_diagnostic
from src.plan.names import NameIndex
from src.plan.engine import evaluate
from src.plan.compiler import ExecError
from test_plan_auxiliary import aux, sale

REASON='base-unit selection requires args.base_unit; args.unit requests conversion'


def contract(unit='ly',origin='deterministic',argument='base_unit',text='Fictional ly request'):
    c=unknown_contract(origin)
    c['fields']['unit']={'state':'known','value':unit,'evidence':[
        {'source':'question','start':0,'end':len(text),'text':text}]}
    if argument is not None:c['fields']['unit']['argument']=argument
    return c


def plan(args=None,**extra):
    return {'type':'number','measure':'qty','args':{} if args is None else args}|extra


@pytest.mark.parametrize('origin',['deterministic','model'])
@pytest.mark.parametrize('unit',['ly','cup'])
def test_same_value_wrong_key_explains_the_existing_contradiction(origin,unit):
    finding=check_intent(plan({'unit':unit}),contract(unit,origin))[0]
    assert finding['state']=='contradiction' and finding['expected']==finding['actual']==unit
    assert finding['expected_argument']=='base_unit' and finding['actual_argument']=='unit'
    assert finding['reason']==REASON
    assert list(finding).index('expected_argument')<list(finding).index('evidence')


@pytest.mark.parametrize('args,key,actual',[
    ({},None,None),({'unit':None},'unit',None),({'unit':17},'unit',17),
    ({'unit':['ly']},'unit',['ly']),({'base_unit':'cup','unit':'ly'},'base_unit','cup'),
    ({'base_unit':None,'unit':'ly'},'base_unit',None),({'base_unit':17},'base_unit',17),
])
def test_argument_diagnostic_follows_existing_actual_value_precedence(args,key,actual):
    finding=check_intent(plan(args),contract())[0]
    assert finding['state']=='contradiction'
    assert finding['actual']==actual and finding['actual_argument']==key
    assert finding['expected_argument']=='base_unit'


@pytest.mark.parametrize('args',[{'base_unit':'ly'},{'base_unit':'LY'},
                                {'base_unit':'ly','unit':'cup'}])
def test_matching_base_unit_findings_retain_exact_existing_bytes(args):
    evidence=contract()['fields']['unit']['evidence']
    expected={'field':'unit','state':'match','expected':'ly','actual':args['base_unit'],
              'evidence':evidence,'plan_path':'$'}
    assert json.dumps(check_intent(plan(args),contract())[0])==json.dumps(expected)


@pytest.mark.parametrize('argument',[None,'unit'])
def test_conversion_contracts_do_not_gain_base_unit_explanation(argument):
    finding=check_intent(plan({'unit':'cup'}),contract(argument=argument))[0]
    assert finding=={'field':'unit','state':'contradiction','expected':'ly','actual':'cup',
                     'evidence':contract()['fields']['unit']['evidence'],'plan_path':'$'}


def test_source_scoped_missing_unit_remains_the_same_unknown():
    p=plan(where=[{'field':'item','value':'Aurora'}])
    finding=check_intent(p,contract())[0]
    assert finding=={'field':'unit','state':'unknown','expected':'ly','actual':None,
        'evidence':contract()['fields']['unit']['evidence'],'plan_path':'$',
        'reason':'selected item base units require source proof'}


@pytest.mark.parametrize('origin',['deterministic','model'])
def test_key_explanation_survives_512_byte_feedback_and_untrusted_encoding(origin):
    p=plan({'unit':'ly'});c=contract(origin=origin,text='Long fictional evidence '+('x'*4000))
    findings=[dict(f,origin=origin) for f in check_intent(p,c)]
    error='intent contradiction: '+json.dumps(findings,ensure_ascii=False)
    diagnostic=repair_diagnostic('intent',error,p,attempt_index=0)
    assert diagnostic['truncated'] and len(diagnostic['message'].encode())<=512
    assert '"expected_argument": "base_unit"' in diagnostic['message']
    assert '"actual_argument": "unit"' in diagnostic['message'] and REASON in diagnostic['message']
    content=repair_context_message([diagnostic],p,candidate_attempt=0)['content']
    payload=json.loads(content.split('UNTRUSTED_REPAIR_DIAGNOSTICS_JSON\n',1)[1])
    assert payload['trust']=='UNTRUSTED' and REASON in payload['errors'][0]['message']


def test_execution_error_disclosure_policy_is_unchanged():
    diagnostic=repair_diagnostic('execute','SELECT private_value FROM fictional_source',plan({'unit':'ly'}),attempt_index=0)
    assert diagnostic['message']=='Plan execution failed; recheck DSL requirements for the original question.'
    assert 'private_value' not in diagnostic['message']


def test_fictional_engine_witness_distinguishes_selection_from_conversion(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('A','Aurora',day='2030-07-02')|dict(qty=2,qty_base=2,unit='ly'),
                               sale('B','Nebula',day='2030-07-02')|dict(qty=3,qty_base=3,unit='cup')],
        'catalogue':[dict(item_id='Aurora',item_name='Aurora',unit='ly'),
                     dict(item_id='Nebula',item_name='Nebula',unit='cup')]})
    sem.data_min,sem.data_end=dt.date(2030,1,1),dt.date(2030,12,31)
    names=NameIndex.from_semantic(sem)
    c=question_evidence('Tháng 7/2030 bán được bao nhiêu ly?',names,sem.profile,as_of='2030-07-31')
    assert c['fields']['unit']['argument']=='base_unit'
    right=plan({'base_unit':'ly'},period={'kind':'month','month':'2030-07'})
    wrong=plan({'unit':'ly'},period={'kind':'month','month':'2030-07'})
    assert evaluate(right,sem,names,'2030-07-31',None)=={'type':'number','answer':2}
    assert not any(f['state']=='contradiction' for f in check_intent(right,c))
    with pytest.raises(ExecError,match=r'args\.unit target conversion'):
        evaluate(wrong,sem,names,'2030-07-31',None)
    findings=[f for f in check_intent(wrong,c) if f['field']=='unit']
    assert findings[0]['state']=='contradiction' and findings[0]['actual_argument']=='unit'
