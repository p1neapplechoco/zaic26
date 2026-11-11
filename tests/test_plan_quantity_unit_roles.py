"""Fictional 2038 source-bound unit cohorts, conversions and repair failures."""
import copy
import datetime as dt
import json

import pandas as pd
import pytest

from src.plan import engine,intent,semantic
from src.plan.compiler import ExecError
from src.plan.names import NameIndex

D=dt.date
ASOF='2038-03-05'
COHORT='Cộng mọi mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly?'
CONVERSION='Tổng số lượng đã bán hôm qua, quy đổi sang đơn vị ly?'


def binding(table,roles):
    return {'table':table,'roles':roles,'source_identities':[{'declared':table+'.csv','extracted':table+'.csv','identity':table+'.csv','transform':'exact'}]}


@pytest.fixture
def unit_shop(tmp_path):
    def make(*,alternate=False,missing_base=False,unknown_base=False,native_alternate=False,unquantified_alt=False,missing_alt_base=False,unknown_service_alt=False):
        rows=[dict(order_id='R1',d=D(2038,3,4),status='completed',counted=True,ik=k,item_name=n,i_group='Goods',i_base_unit=u,unit=u,qty=q,qty_base=q,amount=q*10,service=False)
              for k,n,u,q in [('A','Aster','ly',2),('B','Birch','ly',5),('C','Cedar','cai',11)]]
        if unquantified_alt:rows.append({**rows[2],'qty':None,'unit':'ly','i_base_unit':None if missing_alt_base else 'cai'})
        if unknown_service_alt:rows.append({**rows[2],'qty':None,'unit':'ly','service':None})
        if missing_base:rows[0]['qty_base']=None
        if unknown_base:rows[0]['i_base_unit']=None
        if native_alternate:rows[2]['unit']='ly'
        factors=[('A','ly',1),('B','ly',1),('C','cai',1)]+([('C','ly',0.5)] if alternate else [])
        path=tmp_path/f'unit-{len(list(tmp_path.glob("*.duckdb")))}.duckdb'
        semantic.write_tables(path,pd.DataFrame([dict(order_id='R1',d=D(2038,3,4),status='completed',counted=True)]),pd.DataFrame(rows),pd.DataFrame([('A','Aster'),('B','Birch'),('C','Cedar')],columns=['ik','label']),pd.DataFrame(columns=['ckey','label']),unit_factors=pd.DataFrame(factors,columns=['ik','unit','factor']))
        with semantic.connect_ro(path) as con:profile=semantic.make_profile(con,True,False,False,D(2038,1,1),D(2038,3,5))
        profile.update(source_errors=[],unmatched_declared_sources=[],source_bindings=[binding('sales',{'ID':'order_id','Date':'ordered_at','Item':'item_id','Qty':'qty'}),binding('catalog',{'Code':'item_id','Name':'item_name','Unit':'unit'})])
        sem=semantic.Semantic('fictional',path,'ok',{},[],D(2038,1,1),D(2038,3,5),True,False,False,False,profile)
        return sem,NameIndex.from_semantic(sem)
    return make


def contract(sem,names,question=COHORT):return intent.question_evidence(question,names,sem.profile,as_of=ASOF)
def plan(args=None,**changes):return dict(type='number',measure='qty',args={'base_unit':'ly'} if args is None else args,period={'kind':'yesterday'})|changes

def contradicted(p,c):return [x for x in intent.check_intent(p,c,as_of=ASOF) if x['state']=='contradiction']


@pytest.mark.parametrize('question',[
    COHORT,
    'cong moi mat hang tinh theo ly, hom qua ban ra dc may ly',
    'Cộng tất cả các mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly?',
])
def test_complete_sum_frame_establishes_scalar_base_unit_cohort(unit_shop,question):
    sem,names=unit_shop();c=contract(sem,names,question);f=c['fields']
    assert f['measure']['value']=='qty'
    assert f['unit']['value']=='ly' and f['unit']['argument']=='base_unit'
    assert f['grouping']['state']=='known' and f['grouping']['value'] is None
    assert f['operation']['value']=='aggregate' and f['output']['value']=={'type':'number','output':'scalar'}
    assert not contradicted(plan(),c)
    assert engine.evaluate(plan(),sem,names,ASOF,None)=={'type':'number','answer':7}
    for v in f.values():
        for e in v['evidence']:
            if e['source']=='question':assert question[e['start']:e['end']]==e['text']


@pytest.mark.parametrize('wrong',[
    plan({'unit':'ly'}),plan({}),plan({'base_unit':'ly','unit':'ly'}),
    plan(type='table',by='item',pick={'output':'table'}),
])
def test_proven_single_sum_rejects_wrong_role_or_distributed_output(unit_shop,wrong):
    sem,names=unit_shop();assert contradicted(wrong,contract(sem,names))


def test_explicit_conversion_requires_target_role_and_keeps_all_selected_items(unit_shop):
    sem,names=unit_shop(alternate=True);c=contract(sem,names,CONVERSION)
    assert c['fields']['unit']['argument']=='unit'
    good=plan({'unit':'ly'})
    assert not contradicted(good,c)
    assert engine.evaluate(good,sem,names,ASOF,None)=={'type':'number','answer':29}
    assert contradicted(plan({'base_unit':'ly'}),c)
    assert contradicted(plan({'base_unit':'ly','unit':'ly'}),c)


@pytest.mark.parametrize('argument',['base_unit','unit','untrusted'])
def test_imported_model_argument_metadata_is_rederived_from_original_request(unit_shop,argument):
    sem,names=unit_shop();raw=contract(sem,names,CONVERSION);raw['fields']['unit']['argument']=argument;raw['fields']['unit']['exclusive_argument']=False
    checked=intent.validate_evidence(CONVERSION,raw,origin='model',profile=sem.profile,names=names,as_of=ASOF)
    assert checked['fields']['unit']['argument']=='unit'
    assert contradicted(plan({'base_unit':'ly'}),checked)


@pytest.mark.parametrize('change',['alternate','native_alternate','unknown_base'])
def test_ambiguous_or_partial_source_domain_cannot_prove_cohort(unit_shop,change):
    sem,names=unit_shop(**{change:True});c=contract(sem,names)
    assert c['fields']['unit']['state']=='unknown'
    assert c['fields']['output']['state']=='unknown'


def test_explicit_base_unit_disambiguates_a_recorded_alternate_unit(unit_shop):
    sem,names=unit_shop(alternate=True)
    c=contract(sem,names,'Cộng mọi mặt hàng có đơn vị cơ bản ly, hôm qua bán ra được bao nhiêu ly?')
    assert c['fields']['unit']['argument']=='base_unit'
    assert engine.evaluate(plan(),sem,names,ASOF,None)['answer']==7


@pytest.mark.parametrize('change',['no_names','no_domain','no_bindings','source_error','no_qty'])
def test_missing_source_support_does_not_create_sum_contract(unit_shop,change):
    sem,names=unit_shop()
    if change=='no_names':names=None
    elif change=='no_domain':names=NameIndex(names.pairs,names.ckeys,names.pmc)
    elif change=='no_bindings':sem.profile['source_bindings']=[]
    elif change=='source_error':sem.profile['source_errors']=[{'family':'units','error':'unknown'}]
    elif change=='no_qty':sem.profile['measures']=[x for x in sem.profile['measures'] if x!='qty']
    c=contract(sem,names);assert c['fields']['unit']['state']=='unknown' and c['fields']['output']['state']=='unknown'


@pytest.mark.parametrize('question',[
    'Mỗi mặt hàng hôm qua bán được bao nhiêu ly?',
    'Cộng mỗi nhân viên tính theo ly, hôm qua bán ra được bao nhiêu ly?',
    'Cộng mọi mặt hàng tính theo ly và cái, hôm qua bán ra được bao nhiêu ly?',
    'Cộng mọi mặt hàng tính theo chai, hôm qua bán ra được bao nhiêu ly?',
    'Cộng mọi mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly và doanh thu bao nhiêu?',
    'Không cộng mọi mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly?',
    'Giải thích cụm "cộng mọi mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly".',
    'Cộng mọi mặt hàng tính theo ly, hôm qua và hôm nay bán ra được bao nhiêu ly?',
    'Cộng mọi mặt hàng tính theo ly, hôm qua trung bình mỗi khách bán ra được bao nhiêu ly?',
    'Cộng mọi mặt hàng tính theo ly, hôm qua quy đổi sang đơn vị chai bán ra được bao nhiêu ly?',
])
def test_unsupported_distributed_dual_compound_negative_or_meta_forms_stay_unknown(unit_shop,question):
    sem,names=unit_shop();f=contract(sem,names,question)['fields']
    assert f['unit']['state']=='unknown' and f['output']['state']=='unknown'


def test_source_identity_cannot_become_unit_cohort_request(unit_shop):
    sem,names=unit_shop();names.pairs['customer'].append(('Cộng mọi mặt hàng tính theo ly','CUST'))
    c=contract(sem,names);assert c['fields']['unit']['state']=='unknown'


def test_target_failure_explains_target_role_without_changing_plan_or_scope(unit_shop):
    sem,names=unit_shop();p=plan({'unit':'ly'});before=copy.deepcopy(p)
    with pytest.raises(ExecError) as error:engine.evaluate(p,sem,names,ASOF,None)
    text=str(error.value)
    assert 'args.unit' in text and 'target' in text and 'base quantities' in text and 'args.base_unit' in text
    assert p==before


def test_base_failure_does_not_claim_a_missing_requested_target_factor(unit_shop):
    sem,names=unit_shop(missing_base=True)
    with pytest.raises(ExecError) as error:engine.evaluate(plan(),sem,names,ASOF,None)
    assert 'base' in str(error.value) and 'args.unit' not in str(error.value)


def test_target_error_does_not_guess_whether_base_or_target_evidence_is_missing(unit_shop):
    sem,names=unit_shop(alternate=True,missing_base=True)
    with pytest.raises(ExecError) as error:engine.evaluate(plan({'unit':'ly'}),sem,names,ASOF,None)
    assert 'base quantities' in str(error.value) and 'target' in str(error.value)


@pytest.mark.parametrize('change',['missing_native','conflicting_base','bad_members','bad_bindings'])
def test_partial_or_malformed_domain_stays_unknown_instead_of_guessing(unit_shop,change):
    sem,names=unit_shop();d=names.quantity_unit_roles
    if change=='missing_native':d['native']={}
    elif change=='conflicting_base':d['base']['cai'].add('A')
    elif change=='bad_members':d['native']['ly']=['A','B']
    elif change=='bad_bindings':sem.profile['source_bindings'][0]['roles']=None
    c=contract(sem,names);assert c['fields']['unit']['state']=='unknown'


@pytest.mark.parametrize('model_shape',['unknown','wrong_table'])
def test_independent_atomic_sum_proof_survives_missing_or_conflicting_model_fields(unit_shop,model_shape):
    sem,names=unit_shop();raw=intent.unknown_contract('model')
    if model_shape=='wrong_table':
        raw['fields']['grouping']={'state':'known','value':'item','evidence':[{'source':'question','start':0,'end':len(COHORT),'text':COHORT}]}
        raw['fields']['output']={'state':'known','value':{'type':'table','output':'table'},'evidence':[{'source':'question','start':0,'end':len(COHORT),'text':COHORT}]}
    c=intent.validate_evidence(COHORT,raw,origin='model',profile=sem.profile,names=names,as_of=ASOF)
    assert c['fields']['unit']['argument']=='base_unit'
    assert c['fields']['measure']['value']=='qty' and c['fields']['grouping']['value'] is None
    assert c['fields']['output']['value']=={'type':'number','output':'scalar'}
    assert contradicted(plan(type='table',by='item',pick={'output':'table'}),c)


def test_proven_sum_retains_original_period_against_model_period_drift(unit_shop):
    sem,names=unit_shop();raw=intent.unknown_contract('model')
    raw['fields']['period']={'state':'known','value':{'kind':'day','date':'2038-03-03'},'evidence':[{'source':'question','start':0,'end':len(COHORT),'text':COHORT}]}
    c=intent.validate_evidence(COHORT,raw,origin='model',profile=sem.profile,names=names,as_of=ASOF)
    assert c['fields']['period']['value']=={'kind':'yesterday'}
    assert contradicted(plan(period={'kind':'day','date':'2038-03-03'}),c)


@pytest.mark.parametrize('missing_alt_base',[False,True])
def test_unquantified_physical_row_cannot_disappear_from_unit_domain(unit_shop,missing_alt_base):
    sem,names=unit_shop(unquantified_alt=True,missing_alt_base=missing_alt_base)
    assert contract(sem,names)['fields']['unit']['state']=='unknown'


def test_explicit_catalog_base_unit_role_supports_the_same_source_cohort(unit_shop):
    sem,names=unit_shop();sem.profile['source_bindings'][1]['roles']['Unit']='base_unit'
    c=contract(sem,names)
    assert c['fields']['unit']['argument']=='base_unit'
    assert engine.evaluate(plan(),sem,names,ASOF,None)['answer']==7


def test_unclassified_service_row_cannot_prove_a_complete_unit_domain(unit_shop):
    sem,names=unit_shop(unknown_service_alt=True)
    assert contract(sem,names)['fields']['unit']['state']=='unknown'


@pytest.mark.parametrize('question,args',[(COHORT,{'base_unit':'ly'}),(COHORT,{}),(CONVERSION,{'unit':'ly'})])
def test_whole_unfiltered_unit_request_rejects_an_invented_item_subset(unit_shop,question,args):
    sem,names=unit_shop(alternate=question==CONVERSION);c=contract(sem,names,question)
    wrong=plan(args,where=[{'field':'item','value':'Aster'}])
    assert contradicted(wrong,c)


@pytest.mark.parametrize('question,role',[(COHORT,'base_unit'),(CONVERSION,'unit')])
def test_extra_unit_role_diagnostic_identifies_both_keys(unit_shop,question,role):
    sem,names=unit_shop();c=contract(sem,names,question)
    finding=next(f for f in contradicted(plan({'base_unit':'ly','unit':'ly'}),c) if f['field']=='unit')
    assert finding['expected_argument']==role and finding['actual_argument']=='base_unit+unit'


@pytest.mark.parametrize('extra',[{'per_day':True},{'sold_before':'2038-03-01'}])
def test_whole_total_request_rejects_unrequested_quantity_modifiers(unit_shop,extra):
    sem,names=unit_shop();c=contract(sem,names)
    assert contradicted(plan({'base_unit':'ly',**extra}),c)
