"""Hand-derived source-to-fact fixtures; no model, business data, or answer fixtures."""
import importlib
import math
import random

import pandas as pd
import pytest


class Source:
    def __init__(self, frames):
        self.frames = frames
        self.columns = {t: list(f.columns) for t, f in frames.items()}
        self.raw = self.columns
        self.rows = {t: len(f) for t, f in frames.items()}

    def data(self, table):
        return self.frames[table].copy()


def build(tables=None, roles=None, orders=None, readme=None, catalog=None, meta=None):
    module = importlib.import_module('src.plan.semantic_relations')
    frames = {t: pd.DataFrame(rows) for t, rows in (tables or {}).items()}
    roles = roles or {t: {c: c for c in f.columns if not c.startswith('_')} for t, f in frames.items()}
    orders = pd.DataFrame(orders or [dict(order_id='O1', d='2026-01-31', order_total=100, staff='an', counted=True),
                                    dict(order_id='O2', d='2026-03-01', order_total=200, staff='binh', counted=True)])
    lines = pd.DataFrame([dict(order_id='O1', ik='P', item_name='Phone 4G 128GB', unit='piece', qty_base=1),
                          dict(order_id='O2', ik='Q', item_name='Other', unit='piece', qty_base=1)])
    cat = {'name': {('id', 'P'): 'Phone 4G 128GB', ('id', 'Q'): 'Other'}, 'aliases': {},
           'fac': {}, 'base': {('id', 'P'): 'piece', ('id', 'Q'): 'piece'}}
    cat.update(catalog or {})
    source = Source(frames)
    source.meta = meta or {}
    return module.build_relations(source, roles, readme or {'conventions': [], 'columns': [], 'files': []},
                                  orders, lines, {'P': 'Phone 4G 128GB', 'Q': 'Other'}, True, cat)


def status(result, relation):
    return result.capabilities[relation]['status']


def test_absent_relations_have_fixed_zero_row_schemas():
    result = build()
    module = importlib.import_module('src.plan.semantic_relations')
    assert set(result.frames) == set(module.RELATION_SCHEMA)
    assert all(status(result, name) == 'absent' for name in result.frames)
    assert all(list(frame) == [c for c, _ in module.RELATION_SCHEMA[name]] for name, frame in result.frames.items())


def test_extras_keep_signed_money_and_reconcile_repeated_header_shipping():
    r = build({'sales': [dict(order_id='O1', item_name='Phone', qty=1, amount=100, ship_fee=5),
                         dict(order_id=None, item_name='Voucher', qty=None, amount=-10, ship_fee=5),
                         dict(order_id=None, item_name='Phí ship', qty=None, amount=5, ship_fee=5)]})
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'][['order_id', 'kind', 'signed_amount']].to_dict('records') == [
        dict(order_id='O1', kind='voucher', signed_amount=-10), dict(order_id='O1', kind='shipping', signed_amount=5)]


def test_conflicting_shipping_representations_fail_instead_of_double_counting():
    r = build({'sales': [dict(order_id='O1', item_name='Phí ship', amount=7, ship_fee=5)]})
    assert status(r, 'invoice_extras') == 'error'


def test_jobs_deduplicate_synonyms_without_repeating_ticket_money():
    r = build({'tickets': [dict(order_id='O1', plate='59A-12345', model='Wave', warranty=False,
                               job='Thay nhớt máy; thay dầu máy; thay nhớt láp; vá săm', order_total=100)]})
    assert status(r, 'repair_tickets') == 'available'
    assert r.frames['repair_tickets'].iloc[0]['warranty'] == False
    assert set(r.frames['repair_jobs'].job_key) == {'engine_oil', 'gear_oil', 'tube_patch'}
    assert 'order_total' not in r.frames['repair_jobs']
    assert len(r.frames['repair_tickets']) == 1


def test_zero_money_does_not_create_warranty_evidence():
    r = build({'tickets': [dict(order_id='O1', plate='59A-12345', job='Thay bình', order_total=0)]})
    assert pd.isna(r.frames['repair_tickets'].iloc[0]['warranty'])
    assert status(r, 'repair_tickets.warranty') == 'error'


def test_staff_percent_and_explicit_alias_resolve_once():
    r = build({'staff': [dict(staff='Nguyễn An', staff_aliases='An', commission_pct='10%')]})
    assert r.frames['staff_rates'].to_dict('records') == [dict(staff='an', commission_pct=10)]


def test_colliding_staff_alias_is_error():
    r = build({'staff': [dict(staff='Nguyễn An', staff_aliases='An', commission_pct=10),
                         dict(staff='Trần An', staff_aliases='An', commission_pct=20)]})
    assert status(r, 'staff_rates') == 'error'


def test_incoming_tradein_is_not_a_sold_device_or_a_second_header_offset():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1; S2', tradein=20),
                         dict(order_id='O1', item_id='Q', imei=None, tradein=20)],
               'trade': [dict(order_id='O1', tradein=20, incoming_imei='IN1')]})
    assert r.frames['devices'].imei.tolist() == ['S1', 'S2']
    assert r.frames['tradeins'][['amount', 'incoming_imei']].to_dict('records') == [dict(amount=20, incoming_imei='IN1')]


def test_warranty_events_survive_equal_looking_repeated_visits_and_link_old_sale():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1')],
               'warranty': [dict(warranty_received_at='2026-04-01', imei='S1'),
                            dict(warranty_received_at='2026-04-01', imei='S1')]})
    assert status(r, 'warranty_events') == 'available'
    assert r.frames['warranty_events'].ik.tolist() == ['P', 'P']
    assert r.frames['warranty_events'].event_key.nunique() == 2
    assert r.frames['warranty_events'].model_line.tolist() == ['Phone 4G', 'Phone 4G']


def test_unmatched_warranty_imei_is_error_not_a_dropped_event():
    r = build({'warranty': [dict(warranty_received_at='2026-04-01', imei='UNKNOWN')]})
    assert status(r, 'warranty_events') == 'error'


def test_documented_spaced_slash_separates_sold_imeis_for_warranty_linkage():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1 / S2')],
               'warranty': [dict(warranty_received_at='2026-04-01', imei='S2')]})
    assert r.frames['devices'].imei.tolist() == ['S1', 'S2']
    assert status(r, 'warranty_events') == 'available'
    assert r.frames['warranty_events'].imei.tolist() == ['S2']


def test_spaced_slash_repeated_sold_imei_remains_an_identity_error():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1 / S1')]})
    assert status(r, 'devices') == 'error'


def test_instalments_monthly_dates_upfront_and_receipts_remain_separate():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15)],
               'receipts': [dict(order_id='O1', payment_id='R1', instalment_paid_at='2026-02-01', instalment_pay_amount=5),
                            dict(order_id='O1', payment_id='R2', instalment_paid_at='2026-05-01', instalment_pay_amount=25)]})
    assert r.frames['instalment_schedules'].due_date.astype(str).tolist() == ['2026-02-15', '2026-03-15', '2026-04-15']
    assert r.frames['instalment_schedules'].amount.tolist() == [30, 30, 30]
    assert r.frames['obligations'][['principal', 'initial_paid']].to_dict('records') == [dict(principal=90, initial_paid=10)]
    assert r.frames['instalment_payments'].amount.tolist() == [5, 25]
    assert r.frames['instalment_payments'].kind.tolist() == ['instalment', 'instalment']


@pytest.mark.parametrize('changes', [dict(due_day=31), dict(monthly_amount=31), dict(term_count=2.5), dict(upfront=None)])
def test_ambiguous_or_partial_contract_is_error(changes):
    row = dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15)
    row.update(changes)
    r = build({'contracts': [row]})
    assert status(r, 'instalment_schedules') == 'error'


def test_explicit_month_end_convention_allows_january_31_contract():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=31)]},
              readme={'conventions': [{'text': 'Ngày đến hạn vượt số ngày trong tháng thì lấy ngày cuối tháng.'}], 'columns': []})
    assert r.frames['instalment_schedules'].due_date.astype(str).tolist() == ['2026-02-28', '2026-03-31', '2026-04-30']


def test_current_debt_snapshot_is_not_original_principal():
    r = build({'summary': [dict(order_id='O1', debt_left=70)]})
    assert status(r, 'obligations') == 'absent'


def test_lot_cost_conversion_and_returns_keep_actual_date():
    r = build({'imports': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                               expiry='2026-07-01', qty=2, import_unit='box', import_price=40)],
               'allocations': [dict(order_id='O1', item_id='P', lot_id='L1', qty_base=3, returned_qty=1, returned_at='2026-02-15')]},
              catalog={'fac': {(('id', 'P'), 'box'): 4}})
    lot = r.frames['lots'].iloc[0]
    assert (lot.qty_base, lot.unit_cost_base) == (8, 10)
    allocation = r.frames['lot_sales'].iloc[0]
    assert (allocation.qty_base, allocation.returned_qty_base, str(allocation.returned_at)) == (3, 1, '2026-02-15')
    assert allocation.lot_key == lot.lot_key


def test_missing_lot_cost_and_return_date_do_not_invent_values():
    r = build({'imports': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', item_id='P', lot_id='L1', qty_base=3, returned_qty=1)]})
    assert status(r, 'lots') == 'available'
    assert status(r, 'lots.cost') == 'error'
    assert status(r, 'lot_sales.return_timing') == 'error'
    assert pd.isna(r.frames['lots'].iloc[0].unit_cost_base)
    assert pd.isna(r.frames['lot_sales'].iloc[0].returned_at)


def test_price_history_preserves_opening_decrease_and_repeated_increase():
    r = build({'prices': [dict(item_id='P', price_from='2026-01-01', new_price=100, old_price=None),
                         dict(item_id='P', price_from='2026-02-01', new_price=90, old_price=100),
                         dict(item_id='P', price_from='2026-03-01', new_price=110, old_price=90)]})
    assert r.frames['price_history'].price_base.tolist() == [100, 90, 110]
    assert status(r, 'price_history') == 'available'


def test_conflicting_same_date_price_is_error():
    r = build({'prices': [dict(item_id='P', price_from='2026-01-01', new_price=100),
                         dict(item_id='P', price_from='2026-01-01', new_price=120)]})
    assert status(r, 'price_history') == 'error'


def test_monthly_expenses_include_equipment_and_equal_events():
    r = build({'expenses': [dict(expense_month='2026-03', expense_amount=10, expense_group='operating'),
                           dict(expense_month='2026-03', expense_amount=20, expense_group='equipment'),
                           dict(expense_month='2026-03', expense_amount=20, expense_group='equipment')]})
    assert r.frames['expenses'].amount.sum() == 50
    assert r.frames['expenses'].expense_key.nunique() == 3
    assert r.frames['expenses'].month.astype(str).tolist() == ['2026-03-01'] * 3
    assert r.frames['expenses'].d.isna().all()


def test_readable_empty_expenses_and_partial_values_are_distinct():
    r = build({'expenses': []}, roles={'expenses': {'expense_date': 'expense_date', 'expense_amount': 'expense_amount'}})
    assert status(r, 'expenses') == 'empty'
    r = build({'expenses': [dict(expense_date='2026-03-01', expense_amount=None)]})
    assert status(r, 'expenses') == 'error'


def test_source_sheet_row_identity_preserves_identical_expenses():
    rows = [dict(expense_month='2026-03', expense_amount=10, _source='book.xlsx', _sheet=sheet, _row=1) for sheet in ['a', 'b']]
    r = build({'expenses': rows})
    assert r.frames['expenses'].expense_key.nunique() == 2
    assert r.frames['expenses'].expense_key.tolist() == build({'expenses': rows}).frames['expenses'].expense_key.tolist()


def test_unmatched_order_is_error():
    r = build({'trade': [dict(order_id='UNKNOWN', tradein=20)]})
    assert status(r, 'tradeins') == 'error'


def test_iso_import_date_is_not_day_month_swapped_by_existing_resolver():
    r = build({'imports': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-02-01', expiry='2026-07-01', qty_base=8)]})
    assert str(r.frames['lots'].iloc[0].received_date) == '2026-02-01'


def test_declared_unbound_expense_source_is_error():
    r = build(readme={'columns': [{'file': 'costs.xlsx', 'sheet': None, 'column': 'expense_amount',
                                  'description': 'expense amount'}], 'conventions': [], 'files': ['costs.xlsx']})
    assert status(r, 'expenses') == 'error'
    assert r.capabilities['expenses']['reason'] == 'unbound_declared_source'


def test_price_old_value_must_match_previous_recorded_price():
    r = build({'prices': [dict(item_id='P', price_from='2026-01-01', new_price=100, old_price=None),
                         dict(item_id='P', price_from='2026-02-01', new_price=110, old_price=80)]})
    assert status(r, 'price_history') == 'error'


def test_unmatched_incomplete_roles_cannot_make_empty_capability():
    r = build({'expenses': []}, roles={'expenses': {'category': 'expense_group'}})
    assert status(r, 'expenses') == 'error'
    assert r.capabilities['expenses']['reason'] == 'missing_roles'


def test_monthly_receipt_number_reset_does_not_delete_equal_events():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15)],
               'receipts': [dict(order_id='O1', payment_id='1', instalment_paid_at='2026-02-01', instalment_pay_amount=5,
                                 _source='receipts.xlsx', _sheet='jan'),
                            dict(order_id='O1', payment_id='1', instalment_paid_at='2026-02-01', instalment_pay_amount=5,
                                 _source='receipts.xlsx', _sheet='feb')]})
    assert len(r.frames['instalment_payments']) == 2
    assert r.frames['instalment_payments'].payment_key.nunique() == 2


def test_warranty_true_false_and_blank_remain_distinct():
    r = build({'tickets': [dict(order_id='O1', job='repair', warranty=True),
                          dict(order_id='O2', job='repair', warranty=None)]},
              orders=[dict(order_id='O1', d='2026-01-31', order_total=0, staff='an', counted=True),
                      dict(order_id='O2', d='2026-03-01', order_total=200, staff='binh', counted=True)])
    assert r.frames['repair_tickets'].warranty.tolist()[0] == True
    assert pd.isna(r.frames['repair_tickets'].warranty.tolist()[1])
    assert status(r, 'repair_tickets.warranty') == 'error'


def test_returned_order_without_recorded_returns_is_unknown_outflow():
    r = build({'imports': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', item_id='P', lot_id='L1', qty_base=3)]},
              orders=[dict(order_id='O1', d='2026-01-31', order_total=100, status='returned')])
    assert status(r, 'lot_sales') == 'error'


def test_partial_missing_lot_date_error_does_not_disable_expenses():
    r = build({'imports': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at=None, expiry='2026-07-01', qty_base=8)],
               'expenses': [dict(expense_month='2026-03', expense_amount=10)]})
    assert status(r, 'lots') == 'error'
    assert status(r, 'expenses') == 'available'


def test_explicit_zero_commission_is_valid_but_blank_is_error():
    r = build({'staff': [dict(staff='an', commission_pct=0)]})
    assert r.frames['staff_rates'].commission_pct.tolist() == [0]
    r = build({'staff': [dict(staff='an', commission_pct=None)]})
    assert status(r, 'staff_rates') == 'error'


def test_ordinary_receipts_are_not_reclassified_as_instalments():
    r = build({'cash': [dict(order_id='O1', payment_id='R1', paid_at='2026-02-01', pay_amount=5)]})
    assert status(r, 'instalment_payments') == 'absent'


def test_price_history_unknown_item_name_is_not_a_new_item_identity():
    r = build({'prices': [dict(item_name='Unknown item', price_from='2026-01-01', new_price=100)]})
    assert status(r, 'price_history') == 'error'


def test_synthetic_ticket_ids_retain_equal_looking_rows_across_sheets():
    r = build({'tickets': [dict(vehicle='Wave 59A-12345', job='Thay nhớt máy', note='', order_total=100, _sheet='jan'),
                          dict(vehicle='Wave 59A-12345', job='Thay nhớt máy', note='', order_total=100, _sheet='feb')]},
              orders=[dict(order_id='tickets|0', d='2026-01-01', order_total=100),
                      dict(order_id='tickets|1', d='2026-02-01', order_total=100)])
    assert r.frames['repair_tickets'].order_id.tolist() == ['tickets|0', 'tickets|1']
    assert r.frames['repair_tickets'].plate.tolist() == ['59A-12345', '59A-12345']


def test_combined_contract_receipt_ledger_does_not_regenerate_schedules():
    r = build({'ledger': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15,
                               instalment_paid_at='2026-02-01', instalment_pay_amount=5),
                         dict(order_id='O1', upfront=None, term_count=None, monthly_amount=None, due_day=None,
                               instalment_paid_at='2026-03-01', instalment_pay_amount=25)]})
    assert status(r, 'instalment_schedules') == 'available'
    assert len(r.frames['instalment_schedules']) == 3
    assert len(r.frames['obligations']) == 1
    assert r.frames['instalment_payments'].amount.tolist() == [5, 25]


def test_contract_without_any_later_receipts_is_a_readable_empty_receipt_ledger():
    r = build({'ledger': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15,
                               instalment_paid_at=None, instalment_pay_amount=None)]})
    assert status(r, 'instalment_payments') == 'empty'


def test_separate_import_headers_and_itemless_allocations_resolve_unique_lot():
    r = build({'headers': [dict(import_id='I1', imported_at='2026-01-01')],
               'lots': [dict(import_id='I1', item_id='P', lot_id='L1', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', lot_id='L1', qty_base=3, returned_qty=0)]})
    assert status(r, 'lots') == 'available'
    assert status(r, 'lot_sales') == 'available'
    assert r.frames['lot_sales'].lot_key.tolist() == r.frames['lots'].lot_key.tolist()


def test_declared_staff_call_names_require_unique_full_name_suffix():
    r = build({'staff': [dict(staff='Nguyễn An', commission_pct=10)]},
              readme={'columns': [], 'conventions': [], 'intro': 'Sổ ghi thợ theo tên gọi.'})
    assert r.frames['staff_rates'].to_dict('records') == [dict(staff='an', commission_pct=10)]


def test_separate_header_and_extra_source_shipping_are_one_economic_fee():
    r = build({'headers': [dict(order_id='O1', ship_fee=5)],
               'extras': [dict(order_id='O1', item_name='Phí ship', amount=5)]})
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'].signed_amount.tolist() == [5]


def test_missing_repayment_order_is_not_filled_from_previous_event():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15)],
               'receipts': [dict(order_id='O1', instalment_paid_at='2026-02-01', instalment_pay_amount=5),
                            dict(order_id=None, instalment_paid_at='2026-03-01', instalment_pay_amount=5)]})
    assert status(r, 'instalment_payments') == 'error'


def test_explicit_blank_warranty_is_not_overridden_by_blank_note():
    r = build({'tickets': [dict(order_id='O1', job='repair', warranty=None, note='')]})
    assert pd.isna(r.frames['repair_tickets'].iloc[0].warranty)


def test_two_tradein_devices_reconcile_to_one_invoice_header_offset():
    r = build({'sales': [dict(order_id='O1', tradein=30)],
               'trade': [dict(order_id='O1', tradein=10, incoming_imei='IN1'),
                         dict(order_id='O1', tradein=20, incoming_imei='IN2')]})
    assert status(r, 'tradeins') == 'available'
    assert r.frames['tradeins'].amount.tolist() == [10, 20]
    assert r.frames['tradeins'].incoming_imei.tolist() == ['IN1', 'IN2']


def test_contract_total_must_reconcile_to_sales_order_payable():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15, order_total=200)]})
    assert status(r, 'obligations') == 'error'


def test_lot_allocation_cannot_precede_receipt():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-02-01', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', lot_id='L1', qty_base=3, returned_qty=0)]})
    assert status(r, 'lot_sales') == 'error'


def test_multiline_import_identity_is_filled_within_source_sheet_only():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01', qty_base=8),
                       dict(import_id=None, item_id='P', lot_id='L2', imported_at=None, expiry='2026-08-01', qty_base=4)]})
    assert status(r, 'lots') == 'available'
    assert r.frames['lots'].import_id.tolist() == ['I1', 'I1']


def test_partial_plate_values_disable_plate_filter_capability():
    r = build({'tickets': [dict(order_id='O1', plate='59A-12345', job='repair', warranty=False),
                          dict(order_id='O2', plate=None, job='repair', warranty=False)]})
    assert status(r, 'repair_tickets.plate') == 'error'
    assert status(r, 'repair_tickets') == 'available'


def test_expense_read_failure_is_local_error():
    module = importlib.import_module('src.plan.semantic_relations')
    class Unreadable(Source):
        def data(self, table):
            raise OSError('synthetic unreadable ledger')
    r = module.build_relations(Unreadable({}), {'costs': {'d': 'expense_date', 'a': 'expense_amount'}},
                               {}, pd.DataFrame(columns=['order_id']), pd.DataFrame(), {}, True, {})
    assert status(r, 'expenses') == 'error'
    assert status(r, 'devices') == 'absent'


@pytest.mark.parametrize(('relation', 'bindings'), [
    ('invoice_extras', ['order_id', 'ship_fee']),
    ('repair_tickets', ['order_id', 'job', 'warranty']),
    ('repair_jobs', ['order_id', 'job']),
    ('staff_rates', ['staff', 'commission_pct']),
    ('devices', ['order_id', 'item_id', 'imei']),
    ('warranty_events', ['imei', 'warranty_received_at']),
    ('obligations', ['order_id', 'initial_debt']),
    ('instalment_schedules', ['order_id', 'upfront', 'term_count', 'monthly_amount', 'due_day']),
    ('instalment_payments', ['order_id', 'instalment_paid_at', 'instalment_pay_amount']),
    ('tradeins', ['order_id', 'tradein']),
    ('lots', ['import_id', 'item_id', 'lot_id', 'imported_at', 'expiry', 'qty_base']),
    ('lot_sales', ['order_id', 'lot_id', 'qty_base']),
    ('price_history', ['item_id', 'price_from', 'new_price']),
    ('expenses', ['expense_amount', 'expense_month']),
])
def test_bound_readable_empty_family_is_empty_not_absent(relation, bindings):
    r = build({'ledger': []}, roles={'ledger': {c: c for c in bindings}})
    assert status(r, relation) == 'empty'


def test_conflicting_recorded_receipt_identity_is_error():
    r = build({'contracts': [dict(order_id='O1', upfront=10, term_count=3, monthly_amount=30, due_day=15)],
               'receipts': [dict(order_id='O1', payment_id='R1', instalment_paid_at='2026-02-01', instalment_pay_amount=5),
                            dict(order_id='O1', payment_id='R1', instalment_paid_at='2026-02-01', instalment_pay_amount=6)]})
    assert status(r, 'instalment_payments') == 'error'


def test_reused_sold_imei_cannot_be_arbitrarily_chosen_for_warranty():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1'), dict(order_id='O2', item_id='P', imei='S1')],
               'warranty': [dict(imei='S1', warranty_received_at='2026-04-01')]})
    assert status(r, 'warranty_events') == 'error'
    assert r.capabilities['warranty_events']['reason'] == 'ambiguous_key'


def test_declared_missing_second_lot_source_invalidates_allocation_coverage():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', lot_id='L1', qty_base=3, returned_qty=0)]},
              readme={'columns': [{'file': 'missing.xlsx', 'sheet': None, 'column': 'lot_id', 'description': ''}], 'conventions': []})
    assert status(r, 'lots') == 'error'
    assert status(r, 'lot_sales') == 'error'


def test_invalid_price_chain_has_failing_health_check():
    r = build({'prices': [dict(item_id='P', price_from='2026-01-01', new_price=100),
                         dict(item_id='P', price_from='2026-02-01', new_price=110, old_price=80)]})
    assert any(c['name'] == 'price_history' and c['passed'] is False for c in r.checks)


def test_cancelled_import_does_not_create_physical_lot_stock():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                            import_status='Huỷ', expiry='2026-07-01', qty_base=8)]})
    assert status(r, 'lots') == 'empty'
    assert r.frames['lots'].empty


def test_warranty_note_with_paid_ticket_is_conflicting_evidence():
    r = build({'tickets': [dict(order_id='O1', job='repair', note='Bảo hành', order_total=100)]})
    assert status(r, 'repair_tickets') == 'error'


def test_unclassified_discount_extra_is_not_silently_discarded():
    r = build({'sales': [dict(order_id='O1', item_name='Giảm giá', amount=-5)]})
    assert status(r, 'invoice_extras') == 'error'


@pytest.mark.parametrize('second_date', ['2026-01-01', '2026-01-02'])
def test_import_cancellation_and_dates_are_scoped_to_original_source(second_date):
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                            import_status='Huỷ', expiry='2026-07-01', qty_base=8, _source='supplier-a.xlsx'),
                       dict(import_id='I1', item_id='P', lot_id='L2', imported_at=second_date,
                            import_status='completed', expiry='2026-07-01', qty_base=4, _source='supplier-b.xlsx')]})
    assert status(r, 'lots') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]
    assert r.frames['lots'].received_date.astype(str).tolist() == [second_date]


def test_same_lot_and_import_codes_in_independent_sources_are_distinct():
    rows = [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01',
                 qty_base=4, _source=source) for source in ['a.xlsx', 'b.xlsx']]
    r = build({'lots': rows, 'allocation': [dict(order_id='O1', lot_id='L1', qty_base=1, returned_qty=0)]})
    assert status(r, 'lots') == 'available'
    assert r.frames['lots'].lot_key.nunique() == 2
    assert r.frames['lots'].qty_base.sum() == 8
    assert status(r, 'lot_sales') == 'error'
    assert r.capabilities['lot_sales']['reason'] == 'ambiguous_key'


def test_allocation_source_scope_resolves_reused_lot_code():
    rows = [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01',
                 qty_base=4, _source=source) for source in ['a.xlsx', 'b.xlsx']]
    r = build({'lots': rows, 'allocation': [dict(order_id='O1', lot_id='L1', qty_base=1, returned_qty=0, _source='b.xlsx')]})
    assert status(r, 'lot_sales') == 'available'
    assert r.frames['lot_sales'].lot_key.iloc[0] == r.frames['lots'].lot_key.iloc[1]


def test_missing_import_scope_does_not_choose_one_of_two_headers():
    r = build({'headers': [dict(import_id='I1', imported_at='2026-01-01', _source='a.xlsx'),
                          dict(import_id='I1', imported_at='2026-01-02', _source='b.xlsx')],
               'lots': [dict(import_id='I1', item_id='P', lot_id='L1', expiry='2026-07-01', qty_base=4)]})
    assert status(r, 'lots') == 'error'
    assert r.capabilities['lots']['reason'] == 'ambiguous_key'


@pytest.mark.parametrize('second_amount, expected', [(10, 'available'), (20, 'error')])
def test_same_recorded_expense_event_identity_deduplicates_or_rejects_conflict(second_amount, expected):
    r = build({'expenses': [dict(expense_month='2026-03', expense_amount=amount,
                                _source='costs.xlsx', _sheet='mar', _row=1) for amount in [10, second_amount]]})
    assert status(r, 'expenses') == expected
    if expected == 'available':
        assert r.frames['expenses'].amount.tolist() == [10]


@pytest.mark.parametrize('second_amount, expected', [(-10, 'available'), (-20, 'error')])
def test_same_extra_source_identity_is_one_fact_or_conflict(second_amount, expected):
    r = build({'extras': [dict(order_id='O1', item_name='Voucher', amount=amount, _row=7)
                         for amount in [-10, second_amount]]})
    assert status(r, 'invoice_extras') == expected
    if expected == 'available':
        assert r.frames['invoice_extras'].signed_amount.tolist() == [-10]


def test_same_warranty_event_identity_is_not_two_visits():
    r = build({'sales': [dict(order_id='O1', item_id='P', imei='S1')],
               'warranty': [dict(warranty_received_at='2026-04-01', imei='S1', _row=1)] * 2})
    assert status(r, 'warranty_events') == 'available'
    assert len(r.frames['warranty_events']) == 1


def test_same_allocation_event_identity_cannot_have_conflicting_quantity():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01', qty_base=8)],
               'allocations': [dict(order_id='O1', lot_id='L1', qty_base=qty, returned_qty=0, _row=1) for qty in [1, 2]]})
    assert status(r, 'lot_sales') == 'error'


def test_separate_plate_model_source_records_ticket_without_inventing_jobs_or_warranty():
    r = build({'tickets': [dict(order_id='O1', plate='59A-12345', model='Wave')]})
    assert status(r, 'repair_tickets') == 'available'
    assert r.frames['repair_tickets'].plate.tolist() == ['59A-12345']
    assert r.frames['repair_tickets'].model.tolist() == ['Wave']
    assert status(r, 'repair_jobs') == 'absent'
    assert status(r, 'repair_tickets.warranty') == 'error'
    assert pd.isna(r.frames['repair_tickets'].warranty.iloc[0])


@pytest.mark.parametrize('note', ['', 'Thay phụ tùng'])
def test_nonclassifying_note_leaves_warranty_unknown_without_complete_marker_convention(note):
    r = build({'tickets': [dict(order_id='O1', job='repair', note=note)]})
    assert pd.isna(r.frames['repair_tickets'].warranty.iloc[0])
    assert status(r, 'repair_tickets.warranty') == 'error'


def test_complete_warranty_note_convention_authorizes_unmarked_ticket_false():
    r = build({'tickets': [dict(order_id='O1', job='repair', note='')]},
              readme={'conventions': [{'text': 'Mọi phiếu bảo hành đều ghi chú bảo hành.'}]})
    assert r.frames['repair_tickets'].warranty.iloc[0] == False
    assert status(r, 'repair_tickets.warranty') == 'available'


def test_same_workbook_import_header_cancellation_applies_across_header_and_detail_sheets():
    r = build({'headers': [dict(import_id='I1', imported_at='2026-01-01', import_status='Huỷ',
                               _source='imports.xlsx', _sheet='headers')],
               'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01', expiry='2026-07-01',
                            qty_base=4, _source='imports.xlsx', _sheet='details')]})
    assert status(r, 'lots') == 'empty'


def test_reused_import_code_across_sheets_keeps_uncancelled_stock():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                            import_status='Huỷ', expiry='2026-07-01', qty_base=8, _source='imports.xlsx', _sheet='jan'),
                       dict(import_id='I1', item_id='P', lot_id='L2', imported_at='2026-01-02',
                            import_status='completed', expiry='2026-07-01', qty_base=4, _source='imports.xlsx', _sheet='feb')]})
    assert status(r, 'lots') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]


def test_cancelled_lot_reference_cannot_fall_through_to_other_sources_active_lot():
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                            import_status='Huỷ', expiry='2026-07-01', qty_base=8, _source='a.xlsx'),
                       dict(import_id='I1', item_id='P', lot_id='L1', imported_at='2026-01-01',
                            import_status='completed', expiry='2026-07-01', qty_base=4, _source='b.xlsx')],
               'allocations': [dict(order_id='O1', lot_id='L1', qty_base=1, returned_qty=0, _source='a.xlsx')]})
    assert status(r, 'lots') == 'available'
    assert status(r, 'lot_sales') == 'error'


def test_conflicting_explicit_tradein_source_row_cannot_create_two_offsets():
    r = build({'trade': [dict(order_id='O1', tradein=10, incoming_imei='IN1', _row=1),
                         dict(order_id='O1', tradein=20, incoming_imei='IN2', _row=1)]})
    assert status(r, 'tradeins') == 'error'


@pytest.mark.parametrize('other_status', ['completed', 'Huỷ'])
@pytest.mark.parametrize('other_source, other_sheet', [('b.xlsx', ''), ('a.xlsx', 'feb')])
def test_missing_lot_receipt_never_inherits_other_lot_sources_date_or_cancellation(other_status, other_source, other_sheet):
    r = build({'lots': [dict(import_id='I1', item_id='P', lot_id='L1', imported_at=None,
                            expiry='2026-07-01', qty_base=8, _source='a.xlsx', _sheet='jan'),
                       dict(import_id='I1', item_id='P', lot_id='L2', imported_at='2026-01-01',
                            import_status=other_status, expiry='2026-07-01', qty_base=4,
                            _source=other_source, _sheet=other_sheet)]})
    assert status(r, 'lots') == 'error'
    assert r.capabilities['lots']['reason'] == 'partial_values'
    assert not any(row.import_id == 'I1' and row.qty_base == 8 for row in r.frames['lots'].itertuples())


def test_zero_sum_shipping_events_remain_events_when_header_is_zero():
    r = build({'sales': [dict(order_id='O1', item_name='Phí ship', amount=5, ship_fee=0),
                        dict(order_id='O1', item_name='Phí ship', amount=-5, ship_fee=0)]})
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'].signed_amount.tolist() == [5, -5]
    assert r.frames['invoice_extras'].extra_key.nunique() == 2


def test_zero_sum_events_do_not_match_nonzero_header():
    r = build({'sales': [dict(order_id='O1', item_name='Phí ship', amount=5, ship_fee=1),
                        dict(order_id='O1', item_name='Phí ship', amount=-5, ship_fee=1)]})
    assert status(r, 'invoice_extras') == 'error'


def test_signed_extra_kinds_reconcile_independently_before_header_only_fees():
    r = build({'sales': [dict(order_id='O1', item_name='Voucher', amount=-10, voucher_amount=-10, ship_fee=5),
                        dict(order_id='O1', item_name='Dùng 1 điểm', amount=-2, points_amount=-2, ship_fee=5),
                        dict(order_id='O1', item_name='Phí ship', amount=5, ship_fee=5),
                        dict(order_id='O2', item_name='Other', qty=1, amount=200, ship_fee=0)]})
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'][['order_id', 'kind', 'signed_amount']].to_dict('records') == [
        dict(order_id='O1', kind='voucher', signed_amount=-10),
        dict(order_id='O1', kind='points', signed_amount=-2),
        dict(order_id='O1', kind='shipping', signed_amount=5),
        dict(order_id='O2', kind='shipping', signed_amount=0),
    ]


def test_many_zero_headers_and_repeated_header_event_pairs_keep_exact_grain():
    orders, rows = [], []
    for i in range(1000):
        oid = f'ORDER{i}'
        orders.append(dict(order_id=oid, d='2026-01-01', order_total=100))
        rows.append(dict(order_id=oid, item_name='Phone', qty=1, amount=100, ship_fee=0 if i % 2 == 0 else 5))
        if i % 2:
            rows.append(dict(order_id=oid, item_name='Phí ship', qty=None, amount=5, ship_fee=5))
    r = build({'sales': rows}, orders=orders)
    extras = r.frames['invoice_extras']
    assert status(r, 'invoice_extras') == 'available'
    assert len(extras) == 1000
    assert extras.extra_key.nunique() == 1000
    assert extras.signed_amount.sum() == 2500
    assert extras.order_id.tolist() == [f'ORDER{i}' for i in range(1, 1000, 2)] + [f'ORDER{i}' for i in range(0, 1000, 2)]


# Verified metadata is structural evidence; rows below are hand-derived synthetic facts.
def source_metadata(table, source='db.sqlite', sheet=None):
    return dict(name=table, source=source, sheet=sheet,
                source_identities=[dict(extracted=source, declared=source, identity=source, transform='exact')])


def test_declared_single_sheet_uses_verified_metadata_when_row_sheet_is_missing():
    r = build({'sales': [dict(order_id='O1', item_name='Voucher', amount=-10)]},
              meta={'tables': [source_metadata('sales', 'Sales.xlsx', 'Sales')]},
              readme={'columns': [dict(file='Sales.xlsx', sheet='Sales', column='item_name'),
                                  dict(file='Sales.xlsx', sheet='Sales', column='amount')]})
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'].signed_amount.tolist() == [-10]


@pytest.mark.parametrize('boundary', ['wrong_row_sheet', 'wrong_row_source', 'wrong_meta_sheet', 'sheet_union',
                                      'source_union', 'unverified', 'missing_source'])
def test_single_sheet_fallback_never_overrides_missing_or_ambiguous_identity(boundary):
    row = dict(order_id='O1', item_name='Voucher', amount=-10)
    metadata = source_metadata('sales', 'Sales.xlsx', 'Sales')
    declared = 'Sales.xlsx'
    if boundary == 'wrong_row_sheet':
        row['_sheet'] = 'Other'
    elif boundary == 'wrong_row_source':
        row['_source'] = 'Other.xlsx'
    elif boundary == 'wrong_meta_sheet':
        metadata['sheet'] = 'Other'
    elif boundary == 'sheet_union':
        metadata['sheet'] = '2 sheets unioned, column _sheet'
    elif boundary == 'source_union':
        metadata['source'] = '2 files unioned (column _source): Sales.xlsx, Other.xlsx'
        metadata['source_identities'] += source_metadata('unused', 'Other.xlsx')['source_identities']
    elif boundary == 'unverified':
        metadata['source_identities'] = []
    else:
        declared = 'Missing.xlsx'
    r = build({'sales': [row]}, meta={'tables': [metadata]},
              readme={'columns': [dict(file=declared, sheet='Sales', column='item_name'),
                                  dict(file=declared, sheet='Sales', column='amount')]})
    assert status(r, 'invoice_extras') == 'error'
    assert r.capabilities['invoice_extras']['reason'] == 'unbound_declared_source'


def duplicate_lot_sources(detail=None, ledger=None, convention='Lot IDs do not repeat.', sources=None, sheets=None):
    lot = dict(import_id='I1', item_id='P', lot_id='L1', expiry='2026-12-01', qty_base=4)
    tables = {'receipts': [dict(import_id='I1', imported_at='2026-01-01')],
              'details': [{**lot, **(detail or {})}], 'lot_book': [{**lot, **(ledger or {})}],
              'allocations': [dict(order_id='O1', lot_id='L1', qty_base=1, returned_qty=0)]}
    metadata = {'tables': [source_metadata(t, (sources or {}).get(t, 'db.sqlite'),
                                          (sheets or {}).get(t, f'table {t}')) for t in tables]}
    return tables, metadata, {'conventions': [dict(text=convention)]}


@pytest.mark.parametrize('convention', ['Lot IDs do not repeat.', '`MaLo` không lặp.', '**Mã lô** là duy nhất.',
    'Mỗi dòng nhập là một lô, số lô không trùng. Một dòng bán có thể lấy từ nhiều lô.'])
def test_verified_sqlite_unique_lot_representations_deduplicate_before_allocation(convention):
    tables, meta, readme = duplicate_lot_sources(convention=convention)
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == status(r, 'lot_sales') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]
    assert r.frames['lot_sales'].lot_key.tolist() == r.frames['lots'].lot_key.tolist()
    assert r.frames['lot_sales'].qty_base.tolist() == [1]
    assert status(r, 'lots.cost') == 'error'


@pytest.mark.parametrize('conflict', [dict(qty_base=5), dict(expiry='2026-11-01'),
                                      dict(imported_at='2026-01-02'), dict(item_id='Q'),
                                      dict(import_id='I2', imported_at='2026-01-02')])
def test_verified_unique_lot_conflicting_structural_facts_fail(conflict):
    tables, meta, readme = duplicate_lot_sources(ledger=conflict)
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == status(r, 'lot_sales') == 'error'
    assert r.capabilities['lots']['reason'] == 'conflicting_values'


@pytest.mark.parametrize('boundary', ['no_contract', 'negative_contract', 'unverified', 'other_database',
                                      'independent_workbooks', 'different_row_sheets', 'different_row_sources'])
def test_unique_lot_reconciliation_does_not_merge_independent_or_unproven_scopes(boundary):
    tables, meta, readme = duplicate_lot_sources(detail=dict(imported_at='2026-01-01'),
                                               ledger=dict(imported_at='2026-01-01'))
    if boundary == 'no_contract':
        readme = {}
    elif boundary == 'negative_contract':
        readme = {'conventions': [dict(text='Lot IDs are not unique.')]}
    elif boundary == 'unverified':
        for table in meta['tables']:
            table['source_identities'] = []
    elif boundary == 'other_database':
        meta['tables'][2] = source_metadata('lot_book', 'other.sqlite', 'table lot_book')
    elif boundary == 'independent_workbooks':
        meta['tables'][1] = source_metadata('details', 'A.xlsx', 'Imports')
        meta['tables'][2] = source_metadata('lot_book', 'B.xlsx', 'Imports')
    elif boundary == 'different_row_sheets':
        tables['details'][0]['_sheet'] = 'Book A'
        tables['lot_book'][0]['_sheet'] = 'Book B'
    else:
        tables['details'][0]['_source'] = 'A.xlsx'
        tables['lot_book'][0]['_source'] = 'B.xlsx'
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4, 4]
    assert r.frames['lots'].lot_key.nunique() == 2
    if boundary == 'other_database':
        assert status(r, 'lot_sales') == 'available'
        assert r.frames['lot_sales'].lot_key.iloc[0] == r.frames['lots'].lot_key.iloc[0]
    else:
        assert status(r, 'lot_sales') == 'error'
        assert r.capabilities['lot_sales']['reason'] == 'ambiguous_key'


def test_unique_lot_duplicate_known_costs_use_the_recorded_import_unit():
    tables, meta, readme = duplicate_lot_sources(detail=dict(import_price=40, import_unit='pack'),
                                               ledger=dict(import_price=10, import_unit='piece'))
    r = build(tables, meta=meta, readme=readme, catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots') == status(r, 'lots.cost') == 'available'
    assert r.frames['lots'].unit_cost_base.tolist() == [10]
    assert r.frames['lots'].qty_base.tolist() == [4]


def test_unique_lot_duplicate_absent_cost_can_use_another_proven_cost():
    tables, meta, readme = duplicate_lot_sources(detail=dict(import_price=40, import_unit='pack'))
    r = build(tables, meta=meta, readme=readme, catalog={'fac': {(('id', 'P'), 'pack'): 4}})
    assert status(r, 'lots') == status(r, 'lots.cost') == 'available'
    assert r.frames['lots'].unit_cost_base.tolist() == [10]


@pytest.mark.parametrize('known_unit', [None, 'piece'])
def test_unique_lot_unproven_price_basis_keeps_cost_unknown_without_poisoning_quantity(known_unit):
    detail = dict(import_price=10)
    if known_unit:
        detail['import_unit'] = known_unit
    tables, meta, readme = duplicate_lot_sources(detail=detail, ledger=dict(import_price=10))
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == status(r, 'lot_sales') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]
    assert pd.isna(r.frames['lots'].unit_cost_base.iloc[0])
    assert status(r, 'lots.cost') == 'error'


def test_unique_lot_two_explicit_unequal_known_costs_are_conflicting():
    tables, meta, readme = duplicate_lot_sources(detail=dict(import_price=10, import_unit='piece'),
                                               ledger=dict(import_price=20, import_unit='piece'))
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == status(r, 'lot_sales') == 'error'
    assert r.capabilities['lots']['reason'] == 'conflicting_values'



def test_unique_lot_unknown_conversion_is_cost_only_error_with_recorded_base_quantity():
    tables, meta, readme = duplicate_lot_sources(detail=dict(import_price=10, import_unit='piece'),
                                               ledger=dict(import_price=40, import_unit='unknown_unit'))
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'lots') == status(r, 'lot_sales') == 'available'
    assert r.frames['lots'].qty_base.tolist() == [4]
    assert status(r, 'lots.cost') == 'error'
    assert pd.isna(r.frames['lots'].unit_cost_base.iloc[0])


def compound_union(source='Sales1.xlsx / Sales', sheet=None, declaration='Sales<n>.xlsx', extra_rows=None):
    identities = []
    for filename in ['Sales1.xlsx', 'Sales2.xlsx']:
        identity = source_metadata('unused', filename)['source_identities'][0]
        identity['declared'] = declaration
        identities.append(identity)
    meta = {'tables': [dict(name='sales', source='2 files unioned (column _source): Sales1.xlsx, Sales2.xlsx',
                           sheet=None, source_identities=identities)]}
    row = dict(order_id='O1', item_name='Voucher', amount=-10, _source=source)
    if sheet is not None:
        row['_sheet'] = sheet
    tables = {'sales': [row] + (extra_rows or [])}
    readme = {'columns': [dict(file=declaration, sheet='Sales', column='item_name'),
                          dict(file=declaration, sheet='Sales', column='amount')]}
    return tables, meta, readme


def test_compound_union_sheet_binding_preserves_event_and_order_identity():
    tables, meta, readme = compound_union()
    orders = [dict(order_id='Sales1.xlsx / Sales|O1', d='2026-01-01', order_total=100)]
    baseline = build(tables, meta=meta, orders=orders)
    actual = build(tables, meta=meta, readme=readme, orders=orders)
    assert status(actual, 'invoice_extras') == 'available'
    pd.testing.assert_frame_equal(actual.frames['invoice_extras'], baseline.frames['invoice_extras'])
    assert actual.frames['invoice_extras'].order_id.tolist() == ['Sales1.xlsx / Sales|O1']


@pytest.mark.parametrize('source,sheet', [
    ('Sales1.xlsx/Sales', None), ('Sales1.xlsx /Sales', None),
    ('Sales1.xlsx / Other', None), ('Unknown.xlsx / Sales', None),
    ('Sales1.xlsx / Sales / Other', None), ('Sales1.xlsx / Sales', 'Other'),
    ('Sales1.xlsx / Other', 'Sales'), ('Sales1.xlsx / 4 sheets unioned', 'Sales'),
    ('Sales1.xlsx / 4 sheets unioned, column _sheet', None)])
def test_compound_union_requires_exact_verified_source_and_sheet(source, sheet):
    tables, meta, readme = compound_union(source, sheet)
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'invoice_extras') == 'error'
    assert r.capabilities['invoice_extras']['reason'] == 'unbound_declared_source'


def test_compound_union_other_file_sheet_cannot_prove_declared_file_sheet():
    tables, meta, readme = compound_union('Sales1.xlsx / Other', declaration='Sales1.xlsx',
        extra_rows=[dict(order_id='O2', item_name='Voucher', amount=-5, _source='Sales2.xlsx / Sales', _sheet='Sales')])
    meta['tables'][0]['source_identities'][1]['declared'] = 'Sales2.xlsx'
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'invoice_extras') == 'error'
    assert r.capabilities['invoice_extras']['reason'] == 'unbound_declared_source'


@pytest.mark.parametrize('ambiguous', [False, True])
def test_compound_union_filename_with_separator_needs_unique_interpretation(ambiguous):
    tables, meta, readme = compound_union('Archive / Sales1.xlsx / Sales')
    identities = meta['tables'][0]['source_identities']
    identities[0].update(extracted='Archive / Sales1.xlsx', identity='Archive / Sales1.xlsx', declared='Archive / Sales<n>.xlsx')
    for column in readme['columns']:
        column['file'] = 'Archive / Sales<n>.xlsx'
    if ambiguous:
        identities[1].update(extracted='Archive', identity='Archive', declared='Archive')
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'invoice_extras') == ('error' if ambiguous else 'available')


def reconciliation_builder(records, header_keys):
    from src.plan.semantic_relations import _Builder, RELATION_SCHEMA
    b = _Builder(Source({}), {}, {}, pd.DataFrame(columns=['order_id']),
                 pd.DataFrame(columns=['ik', 'item_name', 'i_base_unit']), {}, True, {})
    b.frames['invoice_extras'] = pd.DataFrame(records, columns=[c for c, _ in RELATION_SCHEMA['invoice_extras']])
    b.caps['invoice_extras'] = dict(status='available' if records else 'empty', valid_rows=len(records))
    b.extra_header_keys = header_keys
    return b


def frozen_pandas_reconciliation(frame, header_keys):
    """Compatibility oracle for the pre-optimization numeric/order behavior."""
    records = []
    for _, group in frame.groupby(['order_id', 'kind'], sort=False):
        header = group[group.extra_key.isin(header_keys)]
        events = group[~group.extra_key.isin(header_keys)]
        values = header.signed_amount.unique()
        if len(values) > 1 or (len(values) and len(events) and not math.isclose(
                values[0], events.signed_amount.sum(), rel_tol=0, abs_tol=1e-8)):
            return 'error', frame
        records.extend((events if len(events) else header.iloc[:1]).to_dict('records'))
    return 'available' if len(frame) else 'empty', pd.DataFrame(records, columns=frame.columns)


@pytest.mark.parametrize('seed', range(6))
def test_reconcile_extras_matches_frozen_numeric_and_order_behavior(seed):
    rng = random.Random(seed)
    records, headers = [], set()
    amounts = [[1e16, 1, -1e16, 1, 1, 1, 1, 1], [0.1, 0.2, -0.3], [3.5, -3.5], []]
    amounts += [[rng.choice([1e12, -1e12, 0.1, -0.1, 0, 3.25]) for _ in range(9)] for _ in range(4)]
    for n, values in enumerate(amounts):
        oid, kind = f'O{n}', ['shipping', 'voucher', 'points'][n % 3]
        for j, amount in enumerate(values):
            records.append(dict(extra_key=f'E{n}-{j}', order_id=oid, kind=kind, signed_amount=float(amount)))
        total = float(pd.Series(values, dtype=float).sum())
        if seed == 1 and n == 2:
            total += 1
        for j in range(2):
            key = f'H{n}-{j}'
            headers.add(key)
            amount = total + (1 if seed == 2 and n == 1 and j == 1 else 0)
            records.append(dict(extra_key=key, order_id=oid, kind=kind, signed_amount=amount))
    rng.shuffle(records)
    if seed not in {1, 2}:
        # Successful randomized cases use the actual shuffled event reduction
        # order; the other seeds deliberately retain header/sum conflicts.
        for n in range(len(amounts)):
            values = [r['signed_amount'] for r in records if r['order_id'] == f'O{n}' and r['extra_key'] not in headers]
            total = float(pd.Series(values, dtype=float).sum())
            for record in records:
                if record['order_id'] == f'O{n}' and record['extra_key'] in headers:
                    record['signed_amount'] = total
    b = reconciliation_builder(records, headers)
    before = b.frames['invoice_extras'].copy()
    expected_status, expected = frozen_pandas_reconciliation(before, headers)
    assert expected_status == ('error' if seed in {1, 2} else 'available')
    b.reconcile_extras()
    assert b.caps['invoice_extras']['status'] == expected_status
    pd.testing.assert_frame_equal(b.frames['invoice_extras'], expected)
    if expected_status != 'error':
        assert b.caps['invoice_extras']['valid_rows'] == len(expected)


def test_reconcile_extras_header_membership_does_not_rescan_global_set_per_order():
    class CountedHeaders(set):
        iterations = 0
        def __iter__(self):
            self.iterations += 1
            return super().__iter__()
    headers = CountedHeaders(f'H{i}' for i in range(32))
    records = [dict(extra_key=f'H{i}', order_id=f'O{i}', kind='shipping', signed_amount=float(i % 5)) for i in range(32)]
    b = reconciliation_builder(records, headers)
    b.reconcile_extras()
    assert b.caps['invoice_extras']['status'] == 'available'
    assert b.frames['invoice_extras'].signed_amount.tolist() == [float(i % 5) for i in range(32)]
    assert headers.iterations <= 2



def test_compound_union_uses_explicit_row_sheet_over_union_descriptor():
    tables, meta, readme = compound_union('Sales1.xlsx / 2 sheets unioned, column _sheet', sheet='Sales')
    r = build(tables, meta=meta, readme=readme)
    assert status(r, 'invoice_extras') == 'available'
    assert r.frames['invoice_extras'].signed_amount.tolist() == [-10]



@pytest.mark.parametrize('header,event,expected', [(0.0, 1e-9, 'available'),
    (0.0, 2e-8, 'error'), (0.0, -2e-8, 'error'), (1e12, 1e12 + 1, 'error')])
def test_reconcile_extras_keeps_absolute_tolerance_without_relative_slack(header, event, expected):
    records = [dict(extra_key='H', order_id='O', kind='shipping', signed_amount=header),
               dict(extra_key='E', order_id='O', kind='shipping', signed_amount=event)]
    b = reconciliation_builder(records, {'H'})
    b.reconcile_extras()
    assert b.caps['invoice_extras']['status'] == expected
    assert b.frames['invoice_extras'].extra_key.tolist() == (['E'] if expected == 'available' else ['H', 'E'])
