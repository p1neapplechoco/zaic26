"""Synthetic auxiliary integration cases; no benchmark question fixtures."""
from test_plan_attributes_debt import build, ev, sale
from src.plan.names import NameIndex
from src.plan.schema import PlanError
import pytest


def test_shared_display_name_preserves_distinct_coded_attributes(tmp_path):
    sem = build(tmp_path, {
        "sales": [sale("O1", "A", 100), sale("O2", "B", 200)],
        "catalogue": [dict(item_id="A", item_name="Shared label", size="S"),
                      dict(item_id="B", item_name="Shared label", size="L")],
    })
    assert ev(sem, where=[dict(field="size", value="S")])["answer"] == 100
    assert ev(sem, where=[dict(field="size", value="L")])["answer"] == 200
    with pytest.raises(PlanError, match="ambiguous"):
        NameIndex.from_semantic(sem).resolve("item", "Shared label")


@pytest.mark.parametrize("blank", ["", "  "])
def test_whitespace_rx_is_unknown_not_malformed(tmp_path, blank):
    sem = build(tmp_path, {
        "sales": [sale("O1", "A", 100), sale("O2", "B", 200)],
        "catalogue": [dict(item_id="A", rx=blank), dict(item_id="B", rx=True)],
    }, complete=True)
    assert ev(sem, where=[dict(field="rx", value=False)])["answer"] == 100


def test_unsold_recorded_catalogue_code_resolves(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A")],
                           "catalogue": [dict(item_id="B", item_name="Unsold label", size="S")]})
    assert NameIndex.from_semantic(sem).resolve("item", "B") == ["B"]

import datetime as dt
import duckdb
import pandas as pd
from test_plan_attributes_debt import Source
from src.plan.semantic import _build, write_tables, make_profile, Semantic
from src.plan.engine import evaluate
from src.plan.compiler import ExecError, Query, run


def aux(tmp_path, tables, conventions=(), conversions=()):
    src = Source(tables)
    roles = {t: {c: c for c in f if not c.startswith('_')} for t, f in src.tables.items()}
    readme = dict(unit_conversions=list(conversions), conventions=[{'text': x} for x in conventions], columns=[], files=[])
    res = _build(src, readme, roles)
    path = tmp_path / 'aux.duckdb'
    labels = lambda d, k: pd.DataFrame(d.items(), columns=[k, 'label'])
    kw = {k: res[k] for k in ('payments', 'imports', 'unit_factors', 'deliveries', 'item_attributes', 'order_terms')}
    write_tables(path, res['orders'], res['lines'], labels(res['item_labels'], 'ik'), labels(res['cust_labels'], 'ckey'),
                 relations=res['relations'], **kw)
    con = duckdb.connect(str(path), read_only=True)
    profile = make_profile(con, res['has_status'], res['has_customers'], res['no_items'], dt.date(2026,1,1), dt.date(2026,6,30),
                           ticket_ledger=bool(res['capabilities']['repair_tickets']['status'] == 'available'),
                           delivery_recorded=res['delivery_recorded'], capabilities=res['capabilities'],
                           payments_recorded=res['payments_recorded'])
    con.close()
    profile['source_errors'] = res['source_errors']
    return Semantic('generic', path, 'ok', roles, res['checks'], dt.date(2026,1,1), dt.date(2026,6,30),
                    res['coded_items'], res['coded_customers'], res['has_customers'], res['no_items'], profile)


def answer(sem, measure, *, day='2026-06-15', **kw):
    p = dict(type='number', measure=measure, period={'kind':'month','month':'2026-06'})
    p.update(kw)
    return evaluate(p, sem, NameIndex.from_semantic(sem), day, None)


def test_extras_preserve_goods_grain_and_positive_magnitudes(tmp_path):
    sem = aux(tmp_path, {'sales':[sale('O1','A',100,ship_fee=5),
        dict(order_id='O1',item_name='Voucher',amount=-10), dict(order_id='O1',item_name='Phí ship',amount=5)]})
    assert answer(sem,'revenue')['answer'] == 100
    assert answer(sem,'voucher_total')['answer'] == 10
    assert answer(sem,'ship_total')['answer'] == 5


def repair(tmp_path):
    return aux(tmp_path, {'tickets':[
        dict(order_id='O1',ordered_at='2026-06-01',vehicle='Wave 59A-12345',plate='59A-12345',model='Wave',job='Thay nhớt máy; thay nhớt láp',warranty=False,staff='An',order_total=100),
        dict(order_id='O2',ordered_at='2026-06-02',vehicle='Wave 59A-12345',plate='59A-12345',model='Wave',job='Thay nhớt máy',warranty=False,staff='An',order_total=200),
        dict(order_id='O3',ordered_at='2026-06-03',vehicle='Wave 59B-56789',plate='59B-56789',model='Wave',job='Thay nhớt máy',warranty=True,staff='An',order_total=0)],
        'rates':[dict(staff='An',commission_pct=10)]})


def test_repair_jobs_never_multiply_money_and_commission(tmp_path):
    sem = repair(tmp_path)
    assert answer(sem,'revenue')['answer'] == 300
    assert answer(sem,'revenue',where=[dict(field='job',value='engine_oil'),dict(field='job',value='gear_oil')])['answer'] == 100
    assert answer(sem,'commission')['answer'] == 30
    assert answer(sem,'order_count',type='table',by='job')['answer']['rows'] == [['engine_oil',2],['gear_oil',1]]
    with pytest.raises((ExecError,PlanError),match='job'):
        answer(sem,'revenue',type='table',by='job')


@pytest.mark.parametrize('alias,key,count', [('thay dầu láp', 'gear_oil', 1), ('thay dầu máy', 'engine_oil', 2)])
def test_known_job_alias_resolves_without_that_spelling_in_source(tmp_path, alias, key, count):
    sem = repair(tmp_path)
    assert NameIndex.from_semantic(sem).resolve('job', alias) == [key]
    assert answer(sem, 'order_count', where=[dict(field='job', value=alias)])['answer'] == count


def test_known_job_alias_cannot_create_an_unrecorded_job(tmp_path):
    sem = repair(tmp_path)
    with pytest.raises(PlanError, match='job not found'):
        NameIndex.from_semantic(sem).resolve('job', 'vá săm')


def test_repair_plate_warranty_and_paying_denominator(tmp_path):
    sem = repair(tmp_path)
    assert answer(sem,'plate_count')['answer'] == 2
    assert answer(sem,'repeat_plates')['answer'] == 1
    assert answer(sem,'order_count')['answer'] == 3
    assert answer(sem,'avg_order_value')['answer'] == 150
    assert answer(sem,'warranty_rate',type='percent')['answer'] == 50
    assert answer(sem,'active_days',where=[dict(field='staff',value='An')])['answer'] == 3


def instalments(tmp_path):
    return aux(tmp_path, {'sales':[sale('O1','A',310,day='2026-01-01',payment_method='debt',customer_id='C1'),
                                             sale('O2','B',100,day='2026-01-01',payment_method='debt',customer_id='C2')],
        'contracts':[dict(order_id='O1',upfront=10,term_count=3,monthly_amount=100,due_day=15)],
        'repayments':[dict(order_id='O1',payment_id='R1',instalment_paid_at='2026-02-01',instalment_pay_amount=20),
                      dict(order_id='O1',payment_id='R1',instalment_paid_at='2026-02-01',instalment_pay_amount=20),
                      dict(order_id='O1',payment_id='R2',instalment_paid_at='2026-03-01',instalment_pay_amount=30)],
        'ordinary':[dict(order_id='O2',payment_id='P1',paid_at='2026-02-01',pay_amount=10)]})


def test_instalment_principal_due_overdue_and_general_debt(tmp_path):
    sem = instalments(tmp_path)
    kw = dict(day='2026-02-15',period={'kind':'until','date':'2026-02-15'})
    assert answer(sem,'instalments_left',**kw)['answer'] == 280
    assert answer(sem,'instalments_due',**kw)['answer'] == 80
    assert answer(sem,'instalments_overdue',**kw)['answer'] == 0
    assert answer(sem,'debt_left',**kw)['answer'] == 370
    assert answer(sem,'debt_collected',**kw)['answer'] == 30
    assert answer(sem,'instalments_overdue',day='2026-02-16',period={'kind':'until','date':'2026-02-16'})['answer'] == 80


def test_empty_bound_receipts_support_historical_zero_replay(tmp_path):
    sem = aux(tmp_path, {'sales':[sale('O1','A',100,payment_method='debt')],
                         'ordinary':pd.DataFrame(columns=['order_id','paid_at','pay_amount'])})
    assert answer(sem,'debt_left')['answer'] == 100
    assert answer(sem,'debt_collected')['answer'] == 0


def test_phone_warranty_events_use_receipt_period_and_sold_devices(tmp_path):
    sem = aux(tmp_path, {'sales':[sale('O1','A',100,day='2026-01-01',imei='S1'),sale('O2','A',100,imei='S2')],
                        'catalogue':[dict(item_id='A',item_name='Phone',brand='Acme',model_line='Four')],
                        'warranty':[dict(warranty_received_at='2026-06-01',imei='S1'),dict(warranty_received_at='2026-06-02',imei='S1')]})
    assert answer(sem,'warranty_events')['answer'] == 2
    assert answer(sem,'warranty_rate',type='percent',where=[dict(field='brand',value='Acme')])['answer'] == 200


def test_tradein_and_customer_payable_count_once(tmp_path):
    a = sale('O1','A',100,tradein=20,imei='S1'); a['order_total']=130
    b = sale('O1','B',50,tradein=20); b['order_total']=130
    sem = aux(tmp_path, {'sales':[a,b], 'trade':[dict(order_id='O1',tradein=20,incoming_imei='INCOMING')]})
    assert answer(sem,'tradein_total')['answer'] == 20
    assert answer(sem,'customer_pays')['answer'] == 130
    assert answer(sem,'revenue')['answer'] == 150
    assert run(sem,Query('SELECT imei FROM devices',[])) == [('S1',)]


def lots(tmp_path, cost=True, returned_at='2026-06-16'):
    return aux(tmp_path, {'sales':[sale('O1','A',100,day='2026-06-01',status_raw='returned')],
        'lots':[dict(import_id='I1',item_id='A',lot_id='L1',imported_at='2026-01-01',expiry='2026-06-15',qty_base=10,**({'import_price':2,'qty':10} if cost else {})),
                dict(import_id='I2',item_id='A',lot_id='L2',imported_at='2026-01-01',expiry='2026-06-20',qty_base=4,**({'import_price':3,'qty':4} if cost else {}))],
        'allocations':[dict(order_id='O1',item_id='A',lot_id='L1',qty_base=3,returned_qty=3,returned_at=returned_at)]})


def test_expiry_lot_item_counts_value_and_return_timing(tmp_path):
    sem=lots(tmp_path)
    kw=dict(args={'n':5},period=None)
    assert answer(sem,'expiring_lots',**kw)['answer']==2
    assert answer(sem,'expiring_items',**kw)['answer']==1
    assert answer(sem,'expiring_items',type='list',**kw)['answer']==['A']
    assert answer(sem,'expiring_value',**kw)['answer']==26
    assert answer(sem,'nearest_expiry',type='date',period=None,where=[dict(field='item',value='A')])['answer']=='2026-06-15'


def test_missing_lot_cost_only_blocks_value_and_return_timing_blocks_history(tmp_path):
    sem=lots(tmp_path,cost=False)
    assert answer(sem,'expiring_lots',args={'n':5},period=None)['answer']==2
    with pytest.raises(ExecError,match='cost'):
        answer(sem,'expiring_value',args={'n':5},period=None)
    sem=lots(tmp_path,returned_at=None)
    with pytest.raises(ExecError,match='return'):
        answer(sem,'expiring_lots',args={'n':5},period=None)


def test_monthly_expenses_are_subtracted_once(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,cost=20),sale('O2','B',50,cost=30)],
                     'expenses':[dict(expense_month='2026-06',expense_amount=10),dict(expense_month='2026-06',expense_amount=20)]})
    assert answer(sem,'net_profit')['answer']==70
    with pytest.raises((ExecError,PlanError),match='net_profit'):
        answer(sem,'net_profit',where=[dict(field='item',value='A')])


def test_expense_absent_empty_and_error_states(tmp_path):
    sales=[sale('O1','A',100,cost=20)]
    sem=aux(tmp_path,{'sales':sales})
    assert answer(sem,'net_profit')['type']=='unanswerable'
    sem=aux(tmp_path,{'sales':sales,'expenses':pd.DataFrame(columns=['expense_month','expense_amount'])})
    assert answer(sem,'net_profit')['answer']==80
    sem=aux(tmp_path,{'sales':sales,'expenses':[dict(expense_month='2026-06',expense_amount='bad')]})
    assert answer(sem,'revenue')['answer']==100
    with pytest.raises(ExecError,match='expense'):
        answer(sem,'net_profit')


def test_price_increase_date_and_effect_includes_event_day(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,day='2026-06-09'),sale('O2','A',100,day='2026-06-10'),sale('O3','A',100,day='2026-06-10')],
        'prices':[dict(item_id='A',price_from=d,new_price=p) for d,p in [('2026-01-01',100),('2026-06-10',110),('2026-06-11',100),('2026-06-12',110)]]})
    kw=dict(period=None,where=[dict(field='item',value='A')])
    assert answer(sem,'price_change_date',type='date',args={'target_price':110},**kw)['answer']=='2026-06-10'
    assert answer(sem,'price_effect',type='percent',args={'target_price':110,'n':1},**kw)['answer']==100
    with pytest.raises(ExecError,match='future|window'):
        answer(sem,'price_effect',type='percent',args={'date':'2026-06-12','n':10},**kw)


def test_import_minus_sales_uses_common_unit(tmp_path):
    sem=aux(tmp_path,{'sales':[dict(**sale('O1','A',60),unit='piece',qty_base=6)],
        'imports':[dict(import_id='I1',item_id='A',imported_at='2026-06-01',qty=2,import_unit='box',import_amount=80)],
        'cat':[dict(item_id='A',base_unit='piece',big_unit='box',factor=4)]})
    w=[dict(field='item',value='A')]
    other=dict(type='number',measure='qty',args={'unit':'piece'},where=w,period={'kind':'month','month':'2026-06'})
    assert answer(sem,'import_qty',args={'unit':'piece'},where=w,compare={'kind':'diff','other':other})['answer']==2
    with pytest.raises(PlanError):
        answer(sem,'import_qty',args={'unit':'box'},where=w,compare={'kind':'diff','other':other})


def test_delivery_order_cohort_counts_distinct_batches_asof(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A'),sale('O2','A',status_raw='returned')],
        'delivery':[dict(order_id=o,delivery_batch=b,delivery_date=d) for o,b,d in
                    [('O1','1','2026-06-02'),('O2','1','2026-06-02'),('O2','1','2026-06-02'),('O2','2','2026-06-10'),('O2','3','2026-06-20')]]})
    assert answer(sem,'delivery_orders',args={'min_batches':2})['answer']==1
    assert answer(sem,'delivery_orders',args={'min_batches':3})['answer']==0
    assert answer(sem,'delivery_orders',args={'min_batches':2},type='list')['answer']==['O2']


def test_grouped_extras_and_commission_keep_order_grain(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,ship_fee=5),sale('O2','B',200,ship_fee=7)]})
    assert answer(sem,'ship_total',type='table',by='day')['answer']['rows']==[['2026-06-01',12]]
    sem=repair(tmp_path)
    assert answer(sem,'commission',type='table',by='staff')['answer']['rows']==[['An',30]]


def test_reviewed_extended_rules_are_narrow_and_public_price_stays_off():
    from pathlib import Path
    from src.plan.rules import enabled_measures, enabled_fields
    public=Path('data/public_test/rulebook.md').read_text()
    expected={'voucher_total','points_total','ship_total','commission','plate_count','repeat_plates','warranty_rate','tradein_total','customer_pays','instalments_due','instalments_left','instalments_overdue','expiring_value','expiring_lots','expiring_items','nearest_expiry','net_profit','price_effect','price_change_date','delivery_orders','warranty_events'}
    assert expected <= enabled_measures(public)
    assert 'unit_price' not in enabled_measures(public)
    changed=public.replace('trả **số dương**','trả **số âm**')
    assert 'voucher_total' not in enabled_measures(changed)
    changed=public.replace('Phiếu bảo hành** **không** tính','Phiếu bảo hành** **có** tính')
    assert 'job' not in enabled_fields(changed, {'ticket_ledger':True})


def test_multi_hop_catalogue_units_and_conflicting_cycle_are_scoped(tmp_path):
    tables={'sales':[dict(**sale('O1','A',100),unit='crate')],
            'cat':[dict(item_id='A',base_unit='box',big_unit='crate',factor=3),dict(item_id='A',base_unit='piece',big_unit='box',factor=4)]}
    sem=aux(tmp_path,tables)
    assert answer(sem,'qty',args={'unit':'piece'})['answer']==12
    tables['cat'].append(dict(item_id='A',base_unit='piece',big_unit='crate',factor=11))
    sem=aux(tmp_path,tables)
    assert answer(sem,'revenue')['answer']==100
    with pytest.raises(ExecError,match='conversion|cycle'):
        answer(sem,'qty')


def test_declared_phone_ledger_role_signatures():
    from src.plan.readme import parse_readme
    from src.plan.roles import column_roles
    readme=parse_readme('''## Quy ước
- **Sổ nợ**: **Nợ** là số còn nợ sau khi trả lúc mua. Các lần khách trả sau đó ghi ở **Đã trả**, **Ngày trả**. **Ghi chú** ghi số thứ tự đơn ở sổ bán.
- **Sổ góp**: **Trả trước** là tiền trả lúc mua, còn lại chia đều **Số kỳ** kỳ, mỗi kỳ **Góp/tháng**. Hạn vào ngày **Hạn góp (ngày)**. Mỗi lần khách góp ghi **Ngày góp**, **Đã góp**, dòng có **STT**.
- **Sổ bảo hành**: mỗi lần mang máy tới một dòng (**Ngày nhận**), theo **IMEI**.
- **Thu máy cũ**: **Giá thu** trừ vào đơn **Trừ vào (STT sổ bán)**.
''')
    headers={'contract':['STT','Trả trước','Số kỳ','Góp/tháng','Hạn góp (ngày)','Ngày góp','Đã góp'],
             'ordinary':['Ghi chú','Nợ','Đã trả','Ngày trả'], 'warranty':['Ngày nhận','IMEI'],
             'trade':['Giá thu','Trừ vào (STT sổ bán)','IMEI']}
    roles=column_roles(readme,headers,{t:t+'.xlsx' for t in headers})
    assert set(roles['contract'].values())=={'order_id','upfront','term_count','monthly_amount','due_day','instalment_paid_at','instalment_pay_amount'}
    assert set(roles['ordinary'].values())=={'order_id','initial_debt','pay_amount','paid_at'}
    assert roles['warranty']['Ngày nhận']=='warranty_received_at'
    assert roles['trade']['IMEI']=='incoming_imei'


def test_original_ordinary_debt_with_mixed_receipt_rows(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,day='2026-01-01')],
        'ordinary':[dict(order_id='O1',initial_debt=70,paid_at='2026-02-01',pay_amount=10),
                    dict(order_id='O1',initial_debt=None,paid_at='2026-03-01',pay_amount=20)]})
    assert answer(sem,'debt_left',day='2026-02-15',period={'kind':'until','date':'2026-02-15'})['answer']==60
    assert answer(sem,'debt_collected',day='2026-02-15',period={'kind':'until','date':'2026-02-15'})['answer']==10


def test_same_day_explicit_instalment_receipt_is_not_upfront(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',310,day='2026-01-01',payment_method='debt')],
        'contracts':[dict(order_id='O1',upfront=10,term_count=3,monthly_amount=100,due_day=15)],
        'repayments':[dict(order_id='O1',instalment_paid_at='2026-01-01',instalment_pay_amount=20)]})
    kw=dict(day='2026-02-15',period={'kind':'until','date':'2026-02-15'})
    assert answer(sem,'instalments_left',**kw)['answer']==280
    assert answer(sem,'instalments_due',**kw)['answer']==80
    assert answer(sem,'debt_left',**kw)['answer']==280
    assert answer(sem,'debt_collected',**kw)['answer']==20


def test_debt_excludes_cancelled_cod_market_and_future_receipts(tmp_path):
    sales=[sale('O1','A',100,day='2026-01-01',payment_method='debt'),
           sale('O2','A',100,day='2026-01-01',payment_method='cod'),
           sale('O3','A',100,day='2026-01-01',payment_method='debt',status_raw='cancelled'),
           sale('O4','A',100,day='2026-01-01',payment_method='debt',channel='Shopee')]
    sem=aux(tmp_path,{'sales':sales,'p':[dict(order_id='O1',paid_at='2026-03-01',pay_amount=70)]})
    assert answer(sem,'debt_left',day='2026-02-15',period={'kind':'until','date':'2026-02-15'})['answer']==100


def test_partial_order_payable_never_disappears_from_debt(tmp_path):
    missing=sale('O2','B',200,day='2026-01-01',payment_method='debt');missing['order_total']=None
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,day='2026-01-01',payment_method='debt'),missing],
        'p':[dict(order_id='O1',paid_at='2026-02-01',pay_amount=10)]})
    with pytest.raises(ExecError,match='total|principal|payable'):
        answer(sem,'debt_left')


def test_declared_missing_auxiliary_error_is_scoped_before_absence():
    from src.plan.readme import parse_readme
    from src.plan.semantic import _missing_source_errors
    readme=parse_readme('''## Cột trong `expense.csv`
- **expense_month**: tháng chi phí
- **expense_amount**: số tiền chi
''')
    errors=_missing_source_errors(readme,['expense.csv'])
    assert errors and not errors[0]['critical']
    assert 'net_profit' in errors[0]['measures']
    readme=parse_readme('''## File
- `SoNo.xlsx` (xlsx)
## Quy ước
- **Sổ nợ**: Nợ là số còn nợ sau lúc mua. Các lần trả ghi Ngày trả và Đã trả.
- **Sổ góp**: Trả trước, Số kỳ và Góp/tháng; Ngày góp và Đã góp.
- **Sổ bảo hành**: Ngày nhận và IMEI.
''')
    errors=_missing_source_errors(readme,['SoNo.xlsx'])
    assert not errors[0]['critical']
    assert {'debt_left','instalments_left','warranty_rate'} <= set(errors[0]['measures'])


def test_invoice_extras_error_does_not_block_sales(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,ship_fee=5),dict(order_id='O1',item_name='Phí ship',amount=7)]})
    assert answer(sem,'revenue')['answer']==100
    with pytest.raises(ExecError,match='invoice_extras'):
        answer(sem,'ship_total')


def test_instalment_ordinary_overlap_is_error_not_double_collection(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',110,day='2026-01-01',payment_method='debt')],
        'contract':[dict(order_id='O1',upfront=10,term_count=1,monthly_amount=100,due_day=15)],
        'p':[dict(order_id='O1',paid_at='2026-02-01',pay_amount=20,payment_id='R')],
        'i':[dict(order_id='O1',instalment_paid_at='2026-02-01',instalment_pay_amount=20,payment_id='R')]})
    assert answer(sem,'revenue',period={'kind':'all'})['answer']==110
    with pytest.raises(ExecError,match='overlap'):
        answer(sem,'debt_collected',period={'kind':'all'})


def test_date_and_string_values_do_not_pass_through_numeric_formatter(tmp_path):
    sem=lots(tmp_path)
    assert answer(sem,'nearest_expiry',type='date',period=None,where=[dict(field='item',value='A')])=={'type':'date','answer':'2026-06-15'}


def test_repeat_plate_listing_preserves_paying_ticket_count(tmp_path):
    sem=repair(tmp_path)
    assert answer(sem,'repeat_plates',type='list',by='plate',pick={'output':'key'})['answer']==['59A-12345']
    assert answer(sem,'repeat_plates',type='table',by='plate')['answer']['rows']==[['59A-12345',2]]


def test_price_event_requires_real_increase_and_complete_pre_window(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100)],'prices':[dict(item_id='A',price_from='2026-01-01',new_price=100)]})
    assert answer(sem,'price_change_date',type='date',period=None,args={'target_price':100},where=[dict(field='item',value='A')])['type']=='unanswerable'


def test_core_debt_flag_only_for_declared_auxiliary_obligations(tmp_path):
    sem=instalments(tmp_path)
    assert sem.profile['extended_debt'] is True
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,payment_method='debt')],
        'p':pd.DataFrame(columns=['order_id','paid_at','pay_amount'])})
    assert sem.profile['extended_debt'] is False


def test_active_days_rejects_customer_loyalty_semantics(tmp_path):
    sem=repair(tmp_path)
    with pytest.raises((ExecError,PlanError),match='active_days'):
        answer(sem,'active_days',type='table',by='customer')


def test_explicit_price_effect_date_works_without_price_history(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,day='2026-06-09'),sale('O2','A',100,day='2026-06-10'),sale('O3','A',100,day='2026-06-10')]})
    kw=dict(type='percent',period=None,where=[dict(field='item',value='A')])
    assert answer(sem,'price_effect',args={'date':'2026-06-10','n':1},**kw)['answer']==100
    assert answer(sem,'price_effect',args={'target_price':110,'n':1},**kw)['type']=='unanswerable'


def test_declared_unbound_obligation_sets_final_extended_debt_flag(tiny_source,tmp_path):
    from src.plan.semantic import build_semantic
    readme='''# Synthetic shop
## File
- `sales.csv` (csv)
- `SoNo.xlsx` (xlsx)
## Cột trong `sales.csv`
- **order_id**: mã đơn
- **ordered_at**: ngày bán
- **item_name**: tên hàng
- **qty**: số lượng
- **amount**: thành tiền sau giảm
- **order_total**: tổng tiền đơn
## Quy ước
- **Sổ nợ**: Nợ là số còn nợ sau lúc mua; Đã trả và Ngày trả là từng lần trả.
- **Sổ góp**: Trả trước, Số kỳ và Góp/tháng; Ngày góp và Đã góp.
'''
    db=tiny_source('aux_unbound','sales.csv',[sale('O1','A')],readme)
    sem=build_semantic('aux_unbound',db,readme,tmp_path/'semantic')
    assert sem.status=='ok'
    assert sem.profile['capabilities']['obligations']['status']=='error'
    assert sem.profile['extended_debt'] is True


def test_price_effect_empty_post_window_is_minus_one_hundred(tmp_path):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,day='2026-06-09')]})
    assert answer(sem,'price_effect',type='percent',period=None,args={'date':'2026-06-10','n':1},where=[dict(field='item',value='A')])['answer']==-100


def test_cross_measure_difference_rejects_rate_vs_total():
    with pytest.raises(PlanError,match='common unit|args'):
        from src.plan.schema import validate
        validate(dict(type='number',measure='import_qty',args={'unit':'piece'},compare={'kind':'diff','other':
            dict(type='number',measure='qty',args={'unit':'piece','per_day':True})}))


def test_commission_vehicle_groups_keep_ticket_grain(tmp_path):
    sem=repair(tmp_path)
    assert answer(sem,'commission',type='table',by='model')['answer']['rows']==[['Wave',30]]
    assert answer(sem,'commission',type='table',by='plate')['answer']['rows']==[['59A-12345',30],['59B-56789',0]]


def test_quantity_common_unit_composes_with_attribute_group(tmp_path):
    sem=aux(tmp_path,{'sales':[dict(**sale('O1','A',100),unit='piece')],
        'cat':[dict(item_id='A',brand='Acme',base_unit='piece')]})
    assert answer(sem,'qty',args={'unit':'piece'},type='table',by='brand')['answer']['rows']==[['Acme',1]]


@pytest.mark.parametrize('values',[[True,False],[False,True]])
def test_tradein_boolean_membership_includes_both_states(tmp_path,values):
    sem=aux(tmp_path,{'sales':[sale('O1','A',100,tradein=10),sale('O2','B',50,tradein=0)]})
    assert answer(sem,'revenue',where=[dict(field='tradein',op='in',value=values)])['answer']==150
