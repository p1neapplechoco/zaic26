"""Fictional physical delivery quantities; placement and event dates are independent."""
import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

from src.plan import semantic, schema, json_schema, tool_contracts
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.readme import parse_readme


DESCRIPTIONS = {
    'order_id': 'mã đơn', 'ordered_at': 'ngày bán', 'item_id': 'mã hàng',
    'item_name': 'tên hàng', 'qty': 'số lượng', 'amount': 'thành tiền sau giảm',
    'status_raw': 'trạng thái đơn', 'delivery_batch': 'đợt giao (1, 2, 3)',
    'delivery_date': 'ngày giao', 'qty_base': 'số lượng đã đổi ra đơn vị cơ bản',
    'base_unit': 'đơn vị cơ bản', 'big_unit': 'đơn vị lớn (thùng, hộp, tấn...)',
    'factor': 'hệ số: số đơn vị cơ bản trong 1 đơn vị lớn',
    'unit': 'đơn vị tính',
}


class Source:
    def __init__(self, tables):
        self.tables = {t: pd.DataFrame(rows) for t, rows in tables.items()}
        self.rows = {t: len(f) for t, f in self.tables.items()}
        self.raw = {t: list(f) for t, f in self.tables.items()}
        self.meta = {'tables': [dict(name=t, source=t+'.csv', sheet=None,
                      source_identities=[dict(declared=t+'.csv', extracted=t+'.csv',
                      identity=t+'.csv', transform='direct')]) for t in tables],
                     'unmatched_declared_sources': []}
    def df(self, table): return self.tables[table]
    def data(self, table):
        frame=self.tables[table]
        return frame[frame['_row_kind']=='data'] if '_row_kind' in frame else frame
    def calendar(self): return dt.date(2038, 1, 1), dt.date(2038, 12, 31)


def event(order='O1', batch='B1', item='A', qty=10, day='2038-04-05', unit='kg', **extra):
    return dict(order_id=order, delivery_batch=batch, item_id=item,
                delivery_date=day, qty_base=qty, base_unit=unit) | extra


def build(tmp_path, deliveries=None, *, sales=None, catalog=None, mutate_source=None, mutate_roles=None):
    sales = sales if sales is not None else [
        dict(order_id='O1', ordered_at='2038-04-02', item_id='A', item_name='Aster', qty=40, amount=100),
        dict(order_id='O2', ordered_at='2038-04-03', item_id='B', item_name='Birch', qty=30, amount=100),
        dict(order_id='O3', ordered_at='2038-05-02', item_id='A', item_name='Aster', qty=1, amount=10),
    ]
    deliveries = deliveries if deliveries is not None else [event(), event(batch='B2', qty=5, day='2038-05-10'),
                                                           event(batch='B3', qty=7, day='2038-05-20')]
    tables = {'sales': sales, 'delivery': deliveries}
    if catalog is not None: tables['catalog'] = catalog
    source = Source(tables)
    roles = {t: {c: c for c in f if c in DESCRIPTIONS} for t, f in source.tables.items()}
    text = '# Fictional delivery source\n## File\n' + ''.join('- `'+t+'.csv` (csv)\n' for t in tables)
    for t, tr in roles.items():
        text += '\n## Cột trong `'+t+'.csv`\n'+''.join('- **'+c+'**: '+DESCRIPTIONS[r]+'\n' for c, r in tr.items())
    text += '\n## Quy ước\n- Dữ liệu có đến hết 30/06/2038.\n- **Trả hàng**: hàng trả ghi số lượng âm, cùng mã đơn với đơn đã bán: đơn có dòng số lượng âm là đơn có trả hàng.\n'
    readme = parse_readme(text)
    if mutate_source: mutate_source(source, readme)
    if mutate_roles: mutate_roles(roles)
    result = semantic._build(source, readme, roles)
    path = tmp_path/'delivery.sem.duckdb'
    labels = lambda data, key: pd.DataFrame(data.items(), columns=[key, 'label'])
    semantic.write_tables(path, result['orders'], result['lines'], labels(result['item_labels'], 'ik'),
                          labels(result['cust_labels'], 'ckey'), deliveries=result['deliveries'], relations=result['relations'])
    with semantic.connect_ro(path) as con:
        profile = semantic.make_profile(con, result['has_status'], result['has_customers'], False,
                 dt.date(2038, 4, 2), dt.date(2038, 6, 30), delivery_recorded=result['delivery_recorded'],
                 deliveries_unreadable=result['deliveries_unreadable'], capabilities=result['capabilities'])
    sem = semantic.Semantic('fictional', path, 'ok' if all(c['passed'] for c in result['checks']) else 'norm_fail',
          roles, result['checks'], dt.date(2038, 4, 2), dt.date(2038, 6, 30), True, False, False, result['has_status'], profile)
    return sem, result


def plan(**extra):
    return dict(type='number', measure='delivered_qty', args={'unit': 'kg'},
                period={'kind': 'month', 'month': '2038-04'}) | extra


def value(sem, asof='2038-05-15', **extra):
    return evaluate(plan(**extra), sem, NameIndex.from_semantic(sem), asof, None)['answer']


def cap(sem): return sem.profile.get('capabilities', {}).get('delivery_lines', {})


def test_order_month_and_physical_cutoff_are_two_separate_clocks(tmp_path):
    sem, _ = build(tmp_path)
    assert cap(sem).get('status') == 'available'
    assert value(sem) == 15
    assert value(sem, asof='2038-04-30') == 10
    assert value(sem, asof='2038-05-30') == 22
    assert value(sem, period={'kind':'month','month':'2038-05'}) == 0


def test_same_batch_two_items_and_repeated_batches_sum_each_item_event_once(tmp_path):
    sem, _ = build(tmp_path, [event(), event(item='B', order='O2', qty=6), event(batch='B2', qty=3)])
    assert value(sem) == 19
    assert value(sem, where=[{'field':'item','value':'Aster'}]) == 13


def test_two_items_of_one_order_in_one_batch_do_not_fan_out_or_collapse(tmp_path):
    sales=[dict(order_id='O1',ordered_at='2038-04-02',item_id=k,item_name=n,qty=20,amount=100)
           for k,n in [('A','Aster'),('B','Birch')]]
    sem,result=build(tmp_path,[event(),event(item='B',qty=6)],sales=sales)
    assert value(sem)==16
    assert len(result['deliveries'])==1


def test_tool_card_example_is_executable_when_all_item_units_are_incompatible(tmp_path):
    sem,_=build(tmp_path,[event(),event(order='O2',item='B',unit='m')])
    example=tool_contracts.tool_cards({'delivered_qty'},extended_tools=True,profile=sem.profile)['delivered_qty']['example']
    example['period']={'kind':'month','month':'2038-04'}
    assert evaluate(example,sem,NameIndex.from_semantic(sem),'2038-05-15',None)['answer']==10


def test_compact_card_does_not_emit_item_filter_when_field_is_disabled(tmp_path):
    import json
    sem,_=build(tmp_path)
    text=tool_contracts.compact_text('Physical quantity',{'delivered_qty'},extended_tools=True,
                                   profile=sem.profile,fields=set())
    example=json.loads(text.split('## Tool cards\n')[1])['delivered_qty']['example']
    schema.validate(example,fields=set())


def test_multi_item_totals_use_individual_declared_conversion_factors(tmp_path):
    catalog = [dict(item_id='A', item_name='Aster', base_unit='kg', big_unit='bao', factor=20),
               dict(item_id='B', item_name='Birch', base_unit='kg', big_unit='bao', factor=10)]
    sem, _ = build(tmp_path, [event(qty=40), event(order='O2',item='B',qty=30)], catalog=catalog)
    assert value(sem, args={'unit':'bao'}) == 5


def test_recorded_deliveries_survive_later_return_and_are_never_capped_by_sold_quantity(tmp_path):
    sales = [dict(order_id='O1',ordered_at='2038-04-02',item_id='A',item_name='Aster',qty=1,amount=100),
             dict(order_id='O1',ordered_at='2038-05-12',item_id='A',item_name='Aster',qty=-1,amount=-100),
             dict(order_id='O2',ordered_at='2038-05-01',item_id='B',item_name='Birch',qty=1,amount=10)]
    sem, _ = build(tmp_path, [event(qty=8)], sales=sales)
    assert value(sem) == 8


@pytest.mark.parametrize('extra', [
    {'qty_base':None}, {'qty_base':-1}, {'qty_base':True}, {'qty_base':float('inf')},
    {'qty_base':'2 kg trailing prose'}, {'base_unit':None}, {'item_id':'UNKNOWN'},
    {'order_id':'ORPHAN'}, {'delivery_date':'2038-04-05; note'}, {'delivery_date':'2038-04'},
    {'delivery_date':'2038-04-01'},
])
def test_bad_physical_rows_disable_new_quantity_without_becoming_zero(tmp_path, extra):
    sem, _ = build(tmp_path, [event() | extra])
    assert cap(sem).get('status') == 'error'
    with pytest.raises(ExecError): value(sem)


def test_zero_quantity_is_a_real_zero_and_fractional_quantity_uses_quantity_rounding(tmp_path):
    sem, _ = build(tmp_path, [event(qty=0)])
    assert value(sem) == 0
    sem, _ = build(tmp_path, [event(qty=1.235)])
    assert value(sem) == 1.24


def test_unknown_requested_unit_is_not_zero_and_incompatible_item_is_never_dropped(tmp_path):
    sem, _ = build(tmp_path, [event(), event(order='O2',item='B',unit='m')])
    with pytest.raises(ExecError): value(sem)
    assert value(sem, where=[{'field':'item','value':'Aster'}]) == 10
    with pytest.raises(ExecError): value(sem, args={'unit':'invented'})


def test_duplicate_event_grain_requires_explicit_duplicate_policy_or_stays_unknown(tmp_path):
    sem, _ = build(tmp_path, [event(), event(qty=20)])
    assert cap(sem).get('status') == 'error'
    with pytest.raises(ExecError): value(sem)


def test_conflicting_catalog_ratio_is_not_resolved_by_first_or_max(tmp_path):
    catalog=[dict(item_id='A',item_name='Aster',base_unit='kg',big_unit='bao',factor=n) for n in (20,25)]
    sem, _ = build(tmp_path, catalog=catalog)
    assert cap(sem).get('status') == 'error'
    with pytest.raises(ExecError): value(sem, args={'unit':'bao'})


@pytest.mark.parametrize('convert',[False,True])
def test_finite_source_values_cannot_return_a_nonfinite_delivery_result(tmp_path,convert):
    catalog=[dict(item_id='A',item_name='Aster',base_unit='kg',big_unit='g',factor=0.01)] if convert else None
    sem,_=build(tmp_path,[event(qty=1e308),event(batch='B2',qty=1e308)],catalog=catalog)
    with pytest.raises(ExecError,match='finite|overflow'):
        value(sem,args={'unit':'g' if convert else 'kg'})


def test_unknown_source_identity_does_not_authorize_the_new_ledger(tmp_path):
    def mutate(src, readme): src.meta['tables'][1]['source_identities']=[]
    sem, _ = build(tmp_path, mutate_source=mutate)
    assert cap(sem).get('status') == 'error'


@pytest.mark.parametrize('stage',['sales','delivery','catalog'])
@pytest.mark.parametrize('mode',['foreign_source','unknown_sheet','contradictory_sheet','known_sheet'])
def test_every_required_source_has_consistent_row_file_and_worksheet_provenance(tmp_path,stage,mode):
    def mutate(src,readme):
        frame=src.tables[stage]
        metadata=next(t for t in src.meta['tables'] if t['name']==stage)
        if mode=='foreign_source':
            frame['_source']='foreign.csv'
        else:
            frame['_sheet']='Ledger2038' if mode=='known_sheet' else 'Other2038'
            metadata['sheet']=None if mode=='unknown_sheet' else 'Ledger2038'
            for c in readme['columns']:
                if c['file']==stage+'.csv':c['sheet']='Ledger2038'
    catalog=[dict(item_id='A',item_name='Aster',base_unit='kg',big_unit='bao',factor=20)]
    sem,_=build(tmp_path,[event()],catalog=catalog,mutate_source=mutate)
    assert cap(sem).get('status')==('available' if mode=='known_sheet' else 'error')


@pytest.mark.parametrize('stage',['sales','delivery','catalog'])
@pytest.mark.parametrize('known_sheet',[False,True])
def test_unrelated_scoped_notes_do_not_override_complete_filewide_required_roles(tmp_path,stage,known_sheet):
    def mutate(src,readme):
        src.tables[stage]['_sheet']='Actual2038'
        next(t for t in src.meta['tables'] if t['name']==stage)['sheet']='Actual2038' if known_sheet else None
        readme['columns'].append(dict(file=stage+'.csv',sheet='Other2038',column='unused_note',description='ghi chú'))
    catalog=[dict(item_id='A',item_name='Aster',base_unit='kg',big_unit='bao',factor=20)]
    sem,_=build(tmp_path,[event()],catalog=catalog,mutate_source=mutate)
    assert cap(sem).get('status')=='available'


@pytest.mark.parametrize('axis',['source','sheet'])
def test_resource_provenance_does_not_erase_meaningful_filename_or_sheet_whitespace(tmp_path,axis):
    def mutate(src,readme):
        frame=src.tables['delivery'];metadata=src.meta['tables'][1]
        if axis=='source':frame['_source']='delivery.csv '
        else:
            metadata['sheet']='Ledger2038';frame['_sheet']='Ledger2038 '
    sem,_=build(tmp_path,[event()],mutate_source=mutate)
    assert cap(sem).get('status')=='error'


@pytest.mark.parametrize('extra',[{'order_id':'ORPHAN'},{'qty_base':None},{'base_unit':None}])
def test_quantity_capability_cannot_silently_discard_physical_rows_tagged_as_summary(tmp_path,extra):
    sem,_=build(tmp_path,[event(_row_kind='data'),event(batch='B2',_row_kind='total')|extra])
    assert cap(sem).get('status')=='error'


def test_quantity_error_does_not_mutate_old_batch_facts_or_sales(tmp_path):
    sem, result = build(tmp_path, [event(qty=None)])
    assert result['deliveries'].shape[0] == 1
    assert result['deliveries_unreadable'] is False
    assert evaluate(dict(type='number',measure='delivery_batches',period={'kind':'month','month':'2038-04'}),sem,
                    NameIndex.from_semantic(sem),'2038-05-15',None)['answer'] == 1
    assert evaluate(dict(type='number',measure='order_count',period={'kind':'month','month':'2038-04'}),sem,
                    NameIndex.from_semantic(sem),'2038-05-15',None)['answer'] == 2


@pytest.mark.parametrize('extra', [
    {'type':'list'}, {'type':'percent'}, {'args':{}}, {'args':{'unit':'kg','per_day':True}},
    {'period':None}, {'by':'item'}, {'pick':{'output':'count'}}, {'having':{'value':1}},
    {'compare':{'kind':'share'}}, {'where':[{'field':'customer','value':'Mira'}]},
    {'where':[{'field':'item','op':'in','value':['Aster']}]},
])
def test_new_operation_rejects_unsupported_shapes_and_filters(extra):
    with pytest.raises(schema.PlanError): schema.validate(plan(**extra))


def test_valid_operation_is_extended_and_source_capability_gated(tmp_path):
    sem, _ = build(tmp_path)
    schema.validate(plan())
    assert 'delivered_qty' in json_schema.surface_measures({'delivered_qty'}, sem.profile, True)
    assert 'delivered_qty' not in json_schema.surface_measures({'delivered_qty'}, sem.profile, False)
    assert 'delivered_qty' not in json_schema.surface_measures({'delivered_qty'}, {}, True)
    card=tool_contracts.tool_cards({'delivered_qty'},extended_tools=True,profile=sem.profile)['delivered_qty']
    assert 'order' in str(card).lower() and 'as-of' in str(card).lower()
    assert 'delivered_qty' not in tool_contracts.tool_cards({'delivered_qty'},extended_tools=True)




def test_native_decoder_accepts_number_and_only_source_declared_units(tmp_path):
    import json
    import xgrammar
    from jsonschema import Draft202012Validator
    from xgrammar.testing import _is_grammar_accept_string
    sem, _ = build(tmp_path)
    surface=json_schema.build_decoder_json_schema({'delivered_qty','order_count'},extended_tools=True,
             fields={'item','customer'},profile=sem.profile)
    grammar=xgrammar.Grammar.from_json_schema(surface,any_order=False)
    validator=Draft202012Validator(surface)
    for extra,ok in [({},True),({'args':{'unit':'invented'}},False),({'args':{}},False),
                     ({'period':None},False),({'by':'item'},False),({'type':'percent'},False),
                     ({'where':[{'field':'customer','value':'Mira'}]},False)]:
        encoded=json_schema.decoder_ordered_plan(plan(**extra),extended_tools=True)
        assert validator.is_valid(encoded)==ok
        assert _is_grammar_accept_string(grammar,json.dumps(encoded))==ok


def test_conflicting_positive_placement_dates_do_not_select_first_source_date(tmp_path):
    sales=[dict(order_id='O1',ordered_at=d,item_id='A',item_name='Aster',qty=1,amount=100)
           for d in ('2038-04-02','2038-04-03')]
    sem,_=build(tmp_path,[event()],sales=sales)
    assert cap(sem).get('status')=='error'


@pytest.mark.parametrize('raw',[0,-1,True,'1 arbitrary prose'])
def test_canonical_quantity_hint_cannot_invent_a_positive_original_sale(tmp_path,raw):
    sales=[dict(order_id='O1',ordered_at='2038-04-02',item_id='A',item_name='Aster',qty=raw,qty__num=1,amount=100)]
    sem,_=build(tmp_path,[event()],sales=sales)
    assert cap(sem).get('status')=='error'


def test_original_positive_quantity_may_include_its_explicit_recorded_unit(tmp_path):
    sales=[dict(order_id='O1',ordered_at='2038-04-02',item_id='A',item_name='Aster',qty='1 kg',unit='kg',amount=100)]
    sem,_=build(tmp_path,[event()],sales=sales)
    assert value(sem)==10


def test_name_only_delivery_alias_requires_unique_parent_item_and_preserves_code_conflicts(tmp_path):
    sem,_=build(tmp_path,[{k:v for k,v in event(item_name='ASTER').items() if k!='item_id'}])
    assert value(sem)==10
    sem,_=build(tmp_path,[event(item_name='Birch')])
    assert cap(sem).get('status')=='error'


def test_declared_empty_log_with_known_catalog_unit_is_zero(tmp_path):
    columns=list(event())
    catalog=[dict(item_id='A',item_name='Aster',base_unit='kg')]
    sem,_=build(tmp_path,pd.DataFrame(columns=columns),catalog=catalog)
    assert cap(sem).get('status')=='empty'
    assert value(sem)==0


def test_catalog_item_never_sold_or_delivered_has_a_proven_zero_scope(tmp_path):
    catalog=[dict(item_id=k,item_name=n,base_unit='kg') for k,n in [('A','Aster'),('C','Cedar')]]
    sem,_=build(tmp_path,[event()],catalog=catalog)
    assert value(sem,where=[{'field':'item','value':'Cedar'}])==0


def test_explicit_item_codes_disambiguate_shared_labels_but_bare_label_does_not(tmp_path):
    sales=[dict(order_id='O1',ordered_at='2038-04-02',item_id=k,item_name='Twin',qty=1,amount=100) for k in ('A','B')]
    sem,_=build(tmp_path,[event(item_name='Twin'),event(item='B',item_name='Twin',qty=6)],sales=sales)
    assert value(sem)==16
    assert value(sem,where=[{'field':'item','value':'A'}])==10
    with pytest.raises(schema.PlanError):value(sem,where=[{'field':'item','value':'Twin'}])
    example=tool_contracts.tool_cards({'delivered_qty'},extended_tools=True,profile=sem.profile)['delivered_qty']['example']
    example['period']={'kind':'month','month':'2038-04'}
    assert evaluate(example,sem,NameIndex.from_semantic(sem),'2038-05-15',None)['answer']==10


def test_exact_literal_export_duplicate_deduplicates_but_distinct_batches_do_not(tmp_path):
    sem,_=build(tmp_path,[event(),event(),event(batch='B2')])
    assert value(sem)==20


def test_disabled_profiles_and_compact_legacy_do_not_advertise_unavailable_operation(tmp_path):
    from src.plan.prompt import dsl_text
    sem,_=build(tmp_path)
    assert 'delivered_qty' in dsl_text({'delivered_qty'},extended_tools=True,profile=sem.profile)
    assert 'delivered_qty' not in dsl_text({'delivered_qty'},extended_tools=True)
    assert 'delivered_qty' in tool_contracts.compact_text('Physical quantity',{'delivered_qty'},extended_tools=True,profile=sem.profile)
    assert 'delivered_qty' not in tool_contracts.compact_text('Physical quantity',{'delivered_qty'},extended_tools=True)


@pytest.mark.parametrize('docs',['legacy','compact'])
def test_unselected_delivery_capability_does_not_change_existing_measure_messages(tmp_path,docs):
    import copy
    from src.plan.prompt import build_messages
    sem,_=build(tmp_path)
    control=copy.copy(sem);control.profile=copy.deepcopy(sem.profile)
    control.profile['capabilities'].pop('delivery_lines',None)
    control.profile['measures']=[m for m in control.profile['measures'] if m!='delivered_qty']
    def messages(context):
        return build_messages('Count orders','2038-05-15',context,{'order_count'},[],[],
                              extended_tools=True,tool_docs=docs)
    assert messages(sem)==messages(control)


def test_yearless_event_date_cannot_borrow_a_year_from_an_unproved_canonical_hint(tmp_path):
    def mutate(src, readme):
        src.tables['delivery']['delivery_date__date']=pd.Timestamp('2038-04-05')
    sem,_=build(tmp_path,[event(day='05/04')],mutate_source=mutate)
    assert cap(sem).get('status')=='error'


def test_yearless_placement_requires_the_source_sheet_year_not_a_hint(tmp_path):
    sales=[dict(order_id='O1',ordered_at='02/04',item_id='A',item_name='Aster',qty=1,amount=100)]
    def mutate(src, readme): src.tables['sales']['ordered_at__date']=pd.Timestamp('2038-04-02')
    sem,_=build(tmp_path,[event()],sales=sales,mutate_source=mutate)
    assert cap(sem).get('status')=='error'


def test_xlsx_serial_original_order_date_requires_matching_declared_sheet_year(tmp_path):
    sales=[dict(order_id='O1',ordered_at='50497',item_id='A',item_name='Aster',qty=1,amount=100)]
    def mutate(src, readme):
        src.tables['sales']['ordered_at__date']=pd.Timestamp('2038-04-02')
        src.tables['sales']['_sheet']='Sales-2038'
        readme['files']=[p.replace('sales.csv','sales.xlsx') for p in readme['files']]
        for c in readme['columns']: c['file']=c['file'].replace('sales.csv','sales.xlsx')
        m=src.meta['tables'][0];m['source']='sales.xlsx';m['sheet']='Sales-2038'
        m['source_identities']=[dict(declared='sales.xlsx',extracted='sales.xlsx',identity='sales.xlsx',transform='direct')]
    sem,_=build(tmp_path,[event()],sales=sales,mutate_source=mutate)
    assert value(sem)==10
