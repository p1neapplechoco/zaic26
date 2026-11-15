"""Owned fictional quantity subtraction; request meaning is not a conversion certificate."""
from copy import deepcopy
import datetime as dt
from pathlib import Path
import shutil

import duckdb
import pandas as pd
import pytest

from src.plan import intent, schema
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.semantic import Semantic, make_profile, write_tables

ITEM = 'Bánh Lam hộp 10x10'
ASOF = '2041-03-31'
PERIOD = {'kind': 'month', 'month': '2041-03'}
QUESTION = f'Lấy số nhập trừ số bán của {ITEM} trong tháng 3/2041 thì được bao nhiêu gói?'


def bindings():
    roles = [dict(ID='order_id', Placed='ordered_at', Item='item_name', Quantity='qty', Unit='unit'),
             dict(ID='import_id', Received='imported_at', Item='item_name', Quantity='qty', Unit='import_unit')]
    return [{'table': f'fictional_{i}', 'roles': role, 'source_identities': [dict(
        declared=f'fictional_{i}.csv', extracted=f'fictional_{i}.csv', identity=f'fictional_{i}.csv', transform='exact')]}
        for i, role in enumerate(roles)]


@pytest.fixture
def source():
    names = NameIndex({role: [] for role in {*RAW, 'item', 'customer', 'job', 'payment_method'}}, set(), set())
    names.pairs['item'] = [(ITEM, 'fictional_lam'), ('Bánh Lam', 'fictional_lam')]
    names.staff_aliases = {}
    names.quantity_unit_roles = {'complete': True, 'base': {'goi': {'fictional_lam'}},
        'native': {'goi': {'fictional_lam'}, 'hop': {'fictional_lam'}},
        'declared': {'goi': {'fictional_lam'}, 'hop': {'fictional_lam'}}}
    return names, {'measures': ['qty', 'import_qty', 'import_count'], 'fields': ['item'],
                   'imports_unreadable': False, 'source_bindings': bindings()}


def evidence(source, question=QUESTION):
    return intent.question_evidence(question, *source, as_of=ASOF)


def expected(item=ITEM):
    leaf = {'type': 'number', 'args': {'unit': 'gói'}, 'where': [{'field': 'item', 'value': item}], 'period': PERIOD}
    return {**deepcopy(leaf), 'measure': 'import_qty', 'compare': {'kind': 'diff', 'other': {**deepcopy(leaf), 'measure': 'qty'}}}


@pytest.mark.parametrize('question', [
    QUESTION,
    f'{ITEM} tháng 3/2041 lấy số gói nhập vô trừ số gói bán ra thì được bao nhiêu?',
    f'Tháng 3/2041 {ITEM}, số gói nhập trừ số gói bán ra chênh bnhiu?',
    f'Chênh lệch nhập trừ bán {ITEM} T3/2041 là bao nhiêu gói?',
    f'{ITEM} T3/2041 tổng gói nhập trừ tổng gói bán?',
])
def test_complete_layouts_share_one_binary_operator_and_original_spans(source, question):
    contract = evidence(source, question)
    proof = contract.get('quantity_difference')
    assert proof, 'fully owned import minus sales needs its own request proof'
    assert proof['operator'] == 'import_minus_sale' and proof['period'] == PERIOD
    assert contract['fields']['measure']['state'] == contract['fields']['comparison']['state'] == 'unknown'
    plan = intent.source_plan(question, source[0], contract)
    assert plan == expected()
    schema.validate(plan)
    assert not [f for f in intent.check_intent(plan, contract, as_of=ASOF) if f['state'] == 'contradiction']
    assert any(e['source'] == 'semantic' for e in proof['evidence'])
    for span in (e for e in proof['evidence'] if e['source'] == 'question'):
        assert question[span['start']:span['end']] == span['text']
    assert contract['fields']['period']['evidence'][0]['text'].lower() in {'tháng 3/2041', 't3/2041'}


@pytest.mark.parametrize('question,month_text', [
    (QUESTION.replace('tháng 3/2041','tháng 3 năm 2041'),'tháng 3 năm 2041'),
    (f'{ITEM} tháng 3 năm 2041: số gói nhập trừ số gói bán ra chênh bnhiu?','tháng 3 năm 2041'),
    (f'{ITEM} T3/2041: tổng gói nhập trừ tổng gói bán?','T3/2041'),
    (f'Tháng 3 năm 2041 {ITEM}: lấy số gói nhập vô trừ số gói bán ra thì được bao nhiêu?','Tháng 3 năm 2041'),
    (f'Chênh lệch nhập trừ bán {ITEM} tháng 3 năm 2041 là bao nhiêu gói?','tháng 3 năm 2041'),
])
def test_explicit_word_year_and_context_colon_keep_the_same_owned_month(source,question,month_text):
    contract=evidence(source,question)
    assert contract.get('quantity_difference')
    assert intent.source_plan(question,source[0],contract)==expected()
    month=contract['fields']['period']['evidence'][0]
    assert month['text']==month_text and question[month['start']:month['end']]==month_text


@pytest.mark.parametrize('question', [
    f'{ITEM} tháng 3 năm 2041 và tháng 4/2041: tổng gói nhập trừ tổng gói bán?',
    f'{ITEM} T3/2041: tổng gói nhập trừ tổng gói bán và tổng nhập?',
    f'{ITEM}: T3/2041 tổng gói nhập trừ tổng gói bán?',
    f'{ITEM} T3/2041:: tổng gói nhập trừ tổng gói bán?',
    f'{ITEM} T3/2041: tổng gói nhập: trừ tổng gói bán?',
])
def test_context_colon_does_not_consume_extra_months_compounds_or_arbitrary_punctuation(source,question):
    assert 'quantity_difference' not in evidence(source,question)


def test_word_year_and_colon_inside_item_cannot_supply_missing_request_parts(source):
    names,profile=source
    literal='Bánh tháng 3 năm 2041: Nhập Trừ Bán hộp 10x10'
    names.pairs['item']=[(literal,'fictional_lam')]
    assert 'quantity_difference' not in evidence((names,profile),f'{literal}: tổng gói nhập trừ tổng gói bán?')
    assert 'quantity_difference' not in evidence((names,profile),f'{literal} T3/2041: được bao nhiêu gói?')


@pytest.mark.parametrize('question', [
    QUESTION.replace('trừ', 'trữ'), QUESTION.replace('bán', 'bàn'), QUESTION.replace('nhập', 'nhấp'),
    QUESTION.replace('số nhập', 'sổ nhập'), 'Không '+QUESTION, 'Ghi chú: '+QUESTION, '“'+QUESTION+'”',
    QUESTION.replace('nhập trừ số bán', 'bán trừ số nhập'),
    QUESTION.replace('số nhập trừ số bán', 'tiền nhập trừ tiền bán'),
    QUESTION.replace('bao nhiêu gói', 'bao nhiêu phần trăm'),
    QUESTION.replace('tháng 3/2041', 'tháng 3/2041 và tháng 4/2041'),
    QUESTION.replace('thì được', 'và nhập thêm thì được'),
    QUESTION.replace('bao nhiêu gói', 'bao nhiêu'),
    f'{ITEM} T3/2041 số hộp nhập trừ số gói bán là bao nhiêu gói?',
    f'{ITEM} T3/2041 nhập zìa trừ số bán ra được bnhiu gói?',
])
def test_unowned_or_ambiguous_syntax_never_authorizes_binary_request(source, question):
    assert 'quantity_difference' not in evidence(source, question)


def test_item_owns_its_pack_numbers_operator_words_and_month_like_tokens(source):
    names, profile = source
    literal = 'Bánh Nhập Trừ Bán T10/2041 hộp 10x10'
    names.pairs['item'] = [(literal, 'fictional_lam')]
    question = QUESTION.replace(ITEM, literal)
    proof = evidence(source, question)['quantity_difference']
    assert proof['period'] == PERIOD and proof['item']['literal'] == literal
    assert 'quantity_difference' not in evidence(source, question.replace(' trong tháng 3/2041', ''))


@pytest.mark.parametrize('damage', ['ambiguous_item', 'conflicting_accent', 'unit_absent', 'unit_metadata_missing',
                                  'source_error', 'unmatched_source', 'missing_identity', 'missing_import', 'unreadable'])
def test_source_proof_requires_positive_item_unit_and_healthy_operand_bindings(source, damage):
    names, profile = source
    if damage == 'ambiguous_item': names.pairs['item'].append((ITEM, 'fictional_other'))
    elif damage == 'conflicting_accent': names.pairs['item'] = [(ITEM.replace('Lam', 'Lám'), 'fictional_lam')]
    elif damage == 'unit_absent': names.quantity_unit_roles['declared'].pop('goi'); names.quantity_unit_roles['base'].clear(); names.quantity_unit_roles['native'].pop('goi')
    elif damage == 'unit_metadata_missing': names.quantity_unit_roles = None
    elif damage == 'source_error': profile['source_errors'] = [{'family': 'units'}]
    elif damage == 'unmatched_source': profile['unmatched_declared_sources'] = ['missing.csv']
    elif damage == 'missing_identity': profile['source_bindings'][1]['source_identities'] = []
    elif damage == 'missing_import': profile['source_bindings'].pop()
    else: profile['imports_unreadable'] = True
    question = QUESTION.replace('Lam', 'Làm') if damage == 'conflicting_accent' else QUESTION
    assert 'quantity_difference' not in evidence((names, profile), question)


def test_unrelated_incomplete_units_do_not_erase_positive_target_unit_evidence(source):
    source[0].quantity_unit_roles['complete'] = False
    source[0].quantity_unit_roles['native']['unknown'] = {'unrelated_item'}
    assert evidence(source).get('quantity_difference')


def test_requested_unit_span_is_not_a_same_folded_count_word(source):
    source[0].quantity_unit_roles = {'base': {'so': {'fictional_lam'}}, 'declared': {'so': {'fictional_lam'}}}
    question = QUESTION.replace('bao nhiêu gói', 'bao nhiêu sọ')
    assert evidence(source, question)['quantity_difference']['unit'] == 'sọ'


@pytest.mark.parametrize('mutation', ['drop_other', 'root_measure', 'child_measure', 'reverse', 'root_period',
    'child_period', 'root_unit', 'child_unit', 'root_extra_arg', 'child_extra_arg', 'root_item', 'child_item',
    'nested', 'grouping', 'child_grouping', 'type', 'child_type', 'unsupported', 'unanswerable', 'list', 'extra_filter'])
def test_binary_checker_owns_both_operands_and_rejects_drift_or_override(source, mutation):
    plan = expected(); other = plan['compare']['other']
    if mutation == 'drop_other': plan.pop('compare')
    elif mutation == 'root_measure': plan['measure'] = 'qty'
    elif mutation == 'child_measure': other['measure'] = 'import_qty'
    elif mutation == 'reverse': plan['measure'], other['measure'] = other['measure'], plan['measure']
    elif mutation in {'root_period','child_period'}: (plan if mutation.startswith('root') else other)['period'] = {'kind':'month','month':'2041-04'}
    elif mutation in {'root_unit','child_unit'}: (plan if mutation.startswith('root') else other)['args']['unit'] = 'hộp'
    elif mutation in {'root_extra_arg','child_extra_arg'}: (plan if mutation.startswith('root') else other)['args']['per_day'] = True
    elif mutation in {'root_item','child_item'}: (plan if mutation.startswith('root') else other)['where'][0]['value'] = 'Other item'
    elif mutation == 'nested': other['compare'] = {'kind':'diff','vs':'previous'}
    elif mutation in {'grouping','child_grouping'}: (plan if mutation=='grouping' else other)['by']='item'
    elif mutation in {'type','child_type'}: (plan if mutation=='type' else other)['type']='percent'
    elif mutation in {'unsupported','unanswerable'}: plan={'type':mutation,'reason':'model override'}
    elif mutation == 'list': plan={'type':'list','items':[plan]}
    else: plan['where'].append({'field':'weekday','value':1})
    assert any(f['state']=='contradiction' for f in intent.check_intent(plan,evidence(source),as_of=ASOF))


def test_only_uniquely_source_resolved_aliases_are_accepted(source):
    contract = evidence(source)
    assert not any(f['state']=='contradiction' for f in intent.check_intent(expected('Bánh Lam'),contract,as_of=ASOF))
    assert any(f['state']=='contradiction' for f in intent.check_intent(expected(ITEM.replace('Lam','Làm')),contract,as_of=ASOF))


def test_model_namespace_is_discarded_and_independent_proof_is_rederived(source):
    owned=evidence(source); forged=deepcopy(owned); forged['origin']='model'
    forged['quantity_difference']['period']={'kind':'month','month':'2041-04'}
    checked=intent.validate_evidence(QUESTION,forged,origin='model',names=source[0],profile=source[1],as_of=ASOF)
    assert checked['quantity_difference']==owned['quantity_difference']
    assert intent.source_plan(QUESTION,source[0],checked) is None
    negative='Không '+QUESTION
    checked=intent.validate_evidence(negative,forged,origin='model',names=source[0],profile=source[1],as_of=ASOF)
    assert 'quantity_difference' not in checked


@pytest.fixture
def prepared(tmp_path):
    def make(sold):
        when=pd.Timestamp('2041-03-08')
        orders=pd.DataFrame([(key,when,status,status=='completed') for key,status in
            [('A','completed'),('B','cancelled'),('C','returned')]],columns=['order_id','d','status','counted'])
        lines=orders.assign(ik='fictional_lam',item_name=ITEM,i_base_unit='goi',unit='gói',qty=[sold,100,50],
                            qty_base=[sold,100,50],amount=20,service=False)
        imports=pd.DataFrame([('P1',when,False,3,36),('P2',when,True,50,600)],
            columns=['import_id','d','cancelled','qty','qty_base']).assign(ik='fictional_lam',item_name=ITEM,unit='hộp',unit_key='hop')
        factors=pd.DataFrame([('fictional_lam','goi',1),('fictional_lam','hop',12)],columns=['ik','unit','factor'])
        path=tmp_path/'fictional.sem.duckdb'
        write_tables(path,orders,lines,pd.DataFrame([('fictional_lam',ITEM)],columns=['ik','label']),
                     pd.DataFrame(columns=['ckey','label']),imports=imports,unit_factors=factors)
        with duckdb.connect(str(path),read_only=True) as con: profile=make_profile(con,True,False,False,dt.date(2041,3,1),dt.date(2041,3,31))
        profile['source_bindings']=bindings()
        sem=Semantic('fictional',path,'ok',{},[],dt.date(2041,3,1),dt.date(2041,3,31),False,False,False,False,profile)
        names=NameIndex.from_semantic(sem)
        split=tmp_path/'split';split.mkdir(exist_ok=True)
        rulebook=next(p/'data/train/rulebook.md' for p in Path(__file__).resolve().parents if (p/'data/train/rulebook.md').is_file())
        shutil.copyfile(rulebook,split/'rulebook.md')
        (split/'calendar.csv').write_text('date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2041-03-31,7,1,1,2041,false,\n')
        return sem,names,split
    return make


@pytest.mark.parametrize('sold,want',[(8,28),(36,0),(40,-4)])
def test_direct_prepared_execution_keeps_sign_zero_and_cancellation_return_rules(prepared,FakeLLM,tmp_path,sold,want):
    sem,names,split=prepared(sold);llm=FakeLLM(raise_exc=AssertionError('must not sample'))
    pipe=PlanPipeline(split,{},tmp_path,llm,ExamplePool([]));pipe._sems[sem.biz]=sem,names
    q=dict(id='fictional_difference',business_id=sem.biz,question=QUESTION,as_of_date=ASOF)
    result=pipe.solve(q,PlanConfig(intent_checks=True,source_fact_checks=True,extended_tools=True),{},3,.6)
    assert result['status']=='source_plan' and result['prediction']=={'type':'number','answer':want}
    assert llm.calls==0


def test_missing_numeric_conversion_fails_direct_execution_without_asserting_unanswerable(prepared,FakeLLM,tmp_path):
    sem,names,split=prepared(8);contract=evidence((names,sem.profile))
    assert contract.get('quantity_difference')
    with duckdb.connect(str(sem.path)) as con:con.execute("DELETE FROM unit_factors WHERE unit='goi'")
    llm=FakeLLM();pipe=PlanPipeline(split,{},tmp_path,llm,ExamplePool([]));pipe._sems[sem.biz]=sem,names
    q=dict(id='fictional_missing_factor',business_id=sem.biz,question=QUESTION,as_of_date=ASOF)
    cfg=PlanConfig(intent_checks=True,source_fact_checks=True,extended_tools=True,max_repairs=0)
    result=pipe._execute_source_plan(q,cfg,contract,[])
    assert result is not None and 'answer' not in result and result.get('error')
    result=pipe.solve(q,cfg,{},3,.6)
    assert result['prediction'] is None and result['status']!='source_verified' and llm.calls>0
