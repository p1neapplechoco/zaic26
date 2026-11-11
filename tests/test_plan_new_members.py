"""Fictional future registration populations, independent of purchase activity."""
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import pytest
from jsonschema import Draft202012Validator

from src.plan import semantic, schema, json_schema, tool_contracts, rules
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex


class Source:
    def __init__(self,tables):
        self.tables={t:pd.DataFrame(rows) for t,rows in tables.items()}
        self.rows={t:len(f) for t,f in self.tables.items()}
        self.raw={t:list(f) for t,f in self.tables.items()}
    def data(self,t):return self.tables[t]
    def calendar(self):return dt.date(2034,1,1),dt.date(2034,12,31)


def member(key='M1',date='2034-06-02',**extra):
    return dict(customer_id=key,customer_name=key,registered_at=date)|extra


def build(tmp_path,members,*,extra_tables=None,role_overrides=None,sales=True):
    tables={'members':members}|(extra_tables or {})
    if sales:
        tables['sales']=[dict(order_id='O1',ordered_at='2034-06-10',customer_id='OLD',customer_name='Old buyer',item_id='I1',item_name='Aster',qty=1,amount=100)]
    source=Source(tables);roles={t:{c:c for c in f} for t,f in source.tables.items()}
    if role_overrides:roles.update(role_overrides)
    result=semantic._build(source,{'files':[],'columns':[],'conventions':[],'unit_conversions':[],'intro':''},roles)
    path=tmp_path/'members.sem.duckdb';label=lambda d,k:pd.DataFrame(d.items(),columns=[k,'label'])
    semantic.write_tables(path,result['orders'],result['lines'],label(result['item_labels'],'ik'),label(result['cust_labels'],'ckey'),relations=result['relations'])
    with semantic.connect_ro(path) as con:
        profile=semantic.make_profile(con,False,True,False,dt.date(2034,1,1),dt.date(2034,6,30),capabilities=result['capabilities'])
    good=all(c['passed'] for c in result['checks'])
    sem=semantic.Semantic('fictional',path,'ok' if good else 'norm_fail',roles,result['checks'],dt.date(2034,1,1),dt.date(2034,6,30),True,True,True,False,profile)
    return sem,result


def plan(**extra):return dict(type='number',measure='new_members',period={'kind':'month','month':'2034-06'})|extra


def value(sem,**extra):return evaluate(plan(**extra),sem,NameIndex.from_semantic(sem),'2034-06-15',None)['answer']


def test_catalog_population_counts_nonbuyers_and_inactive_members_not_old_new_purchases(tmp_path):
    sem,result=build(tmp_path,[member('OLD','2034-01-01'),member('NEW1','2034-06-01',active=False),member('NEW2','2034-06-15'),member('FUTURE','2034-06-16')])
    assert sem.status=='ok'
    assert value(sem)==2
    assert 'new_members' in sem.profile['measures']
    assert sem.profile['capabilities']['member_registrations']['status']=='available'
    with sem.connect() as con:
        assert con.execute('select count(*) from member_registrations').fetchone()==(4,)
    assert evaluate({'type':'number','measure':'revenue','period':{'kind':'this_month'}},sem,NameIndex.from_semantic(sem),'2034-06-15',None)['answer']==100


@pytest.mark.parametrize('period,expected',[
    ({'kind':'day','date':'2034-06-01'},1),({'kind':'range','from':'2034-06-01','to':'2034-06-15'},2),
    ({'kind':'until','date':'2034-06-01'},2),({'kind':'all'},3),({'kind':'month','month':'2034-07'},0),
])
def test_registration_period_endpoints_are_inclusive_and_capped_at_asof(tmp_path,period,expected):
    sem,_=build(tmp_path,[member('OLD','2034-01-01'),member('A','2034-06-01'),member('B','2034-06-15'),member('C','2034-06-16')])
    assert value(sem,period=period)==expected


def test_empty_bound_catalog_is_zero(tmp_path):
    frame=pd.DataFrame(columns=['customer_id','registered_at']);sem,_=build(tmp_path,frame)
    assert value(sem)==0
    assert sem.profile['capabilities']['member_registrations']['status']=='empty'


@pytest.mark.parametrize('rows',[
    [member(date=None)],[member(date='not-a-date')],[member(date=45000)],
    [member(),member(date='2034-06-03')],[member(key=None)],
    [dict(customer_name='Aster',registered_at='2034-06-01',phone='0901000001'),dict(customer_name='Aster',registered_at='2034-06-01',phone='0901000002')],
])
def test_partial_invalid_or_conflicting_member_facts_do_not_become_zero_or_unanswerable(tmp_path,rows):
    sem,_=build(tmp_path,rows)
    assert sem.status=='ok'
    assert sem.profile['capabilities']['member_registrations']['status']=='error'
    assert 'new_members' not in sem.profile['measures']
    with pytest.raises(ExecError):value(sem)


def test_identical_id_date_duplicates_count_once(tmp_path):
    sem,_=build(tmp_path,[member(),member()]);assert value(sem)==1


def test_unique_name_only_catalog_uses_full_source_identity_and_mixed_dates(tmp_path):
    sem,_=build(tmp_path,[dict(customer_name='Aster',registered_at='02/06/2034'),dict(customer_name='Birch',registered_at=pd.Timestamp('2034-06-03'))])
    assert value(sem)==2


def test_multiple_catalogs_do_not_merge_coincident_ids_or_choose_first_source(tmp_path):
    sem,_=build(tmp_path,[member()],extra_tables={'other_members':[member()]})
    assert sem.profile['capabilities']['member_registrations']['status']=='error'
    with pytest.raises(ExecError):value(sem)


def test_unbound_plausible_second_registration_source_blocks_capability(tmp_path):
    sem,_=build(tmp_path,[member()],extra_tables={'other':[{'customer_name':'Birch','Ngày đăng ký':'2034-06-04'}]},role_overrides={'other':{'customer_name':'customer_name'}})
    assert sem.profile['capabilities']['member_registrations']['status']=='error'
    with pytest.raises(ExecError):value(sem)


def test_registry_only_shop_does_not_waive_existing_global_sales_checks(tmp_path):
    sem,_=build(tmp_path,[member()],sales=False)
    assert sem.status=='norm_fail'
    assert not next(c['passed'] for c in sem.checks if c['name']=='dated_orders')


@pytest.mark.parametrize('extra',[
    {'type':'percent'},{'type':'list'},{'by':'customer'},{'pick':{'output':'count'}},{'having':{'op':'gt','value':0}},
    {'compare':{'kind':'share'}},{'args':{'per_day':True}},{'where':[{'field':'customer','value':'M1'}]},
    {'period':None},
])
def test_scalar_registration_contract_rejects_invented_shapes_and_scopes(extra):
    with pytest.raises(schema.PlanError):schema.validate(plan(**extra))


def test_extended_surface_and_card_only_publish_actual_operation():
    assert 'new_members' in json_schema.surface_measures({'new_members'},extended_tools=True)
    assert 'new_members' not in json_schema.surface_measures({'new_members'},extended_tools=False)
    card=tool_contracts.tool_cards({'new_members'},extended_tools=True)['new_members']
    assert 'member_registrations' in card['source_facts'] if 'source_facts' in card else 'member_registrations' in str(card)
    assert 'no filters' in str(card).lower()


@pytest.mark.parametrize('enabled',[{'new_members'},{'new_members','revenue','order_count'}])
def test_native_decoder_accepts_only_scalar_registration_leaf(enabled):
    import xgrammar
    from xgrammar.testing import _is_grammar_accept_string
    value=json_schema.build_decoder_json_schema(enabled,extended_tools=True,fields={'customer','status'})
    grammar=xgrammar.Grammar.from_json_schema(value,any_order=False);validator=Draft202012Validator(value)
    for extra,ok in [({},True),({'type':'percent'},False),({'where':[{'field':'customer','value':'M1'}]},False),({'by':'customer'},False),({'args':{'per_day':True}},False),({'period':None},False)]:
        encoded=json_schema.decoder_ordered_plan(plan(**extra),extended_tools=True)
        assert validator.is_valid(encoded)==ok
        assert _is_grammar_accept_string(grammar,json.dumps(encoded))==ok


def test_rule_permission_requires_exact_registration_population_row():
    text=(Path(__file__).resolve().parents[1]/'data/public_test/rulebook.md').read_text()
    assert 'new_members' in rules.enabled_measures(text)
    assert 'new_members' not in rules.enabled_measures(text.replace('kể cả khách chưa mua lần nào','chỉ khách đã mua hàng'))


def test_registration_period_before_first_purchase_uses_catalog_not_sales_span(tmp_path):
    sem,_=build(tmp_path,[member('OLD','2034-01-01'),member('NEW','2034-06-01')])
    sem.data_min=dt.date(2034,6,10)
    assert value(sem,period={'kind':'month','month':'2034-01'})==1


def test_explicit_code_can_identify_a_nameless_member(tmp_path):
    sem,_=build(tmp_path,[member(customer_name=None)]);assert value(sem)==1


@pytest.mark.parametrize('rows',[
    [member(key=True)],
    [member(customer_name='Aster'),member(customer_name='Birch')],
    [dict(customer_name='Aster',registered_at='2034-06-02',phone='0901000001'),dict(customer_name='ASTER',registered_at='2034-06-02',phone='0901000002')],
])
def test_boolean_codes_conflicting_code_names_and_case_collisions_are_ambiguous(tmp_path,rows):
    sem,_=build(tmp_path,rows)
    assert sem.profile['capabilities']['member_registrations']['status']=='error'
    with pytest.raises(ExecError):value(sem)


def test_distinct_phone_suffixes_remain_part_of_source_name_identity(tmp_path):
    sem,_=build(tmp_path,[dict(customer_name='Aster 0901000001',registered_at='2034-06-02'),dict(customer_name='Aster 0901000002',registered_at='2034-06-02')])
    assert value(sem)==2


@pytest.mark.parametrize('date',['2034','06/03','2034-06-02 appended prose',pd.Timestamp('2034-01-01')])
def test_registration_dates_require_complete_whole_values_even_with_canonical_hint(tmp_path,date):
    sem,_=build(tmp_path,[member(date=date)|{'registered_at__date':pd.Timestamp('2034-06-02')}])
    assert sem.profile['capabilities']['member_registrations']['status']=='error'
    with pytest.raises(ExecError):value(sem)
