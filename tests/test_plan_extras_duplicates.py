"""Rulebook §8: identical source cells within an invoice count once."""
import pytest

from test_plan_relation_builders import build, status
from test_plan_auxiliary import answer, aux
from test_plan_attributes_debt import sale


@pytest.mark.parametrize('label,amount,kind', [
    ('Voucher', -11, 'voucher'), ('Dùng 3 điểm', -13, 'points'), ('Phí ship', 7, 'shipping'),
])
def test_exact_invoice_extra_duplicates_keep_first_physical_event(label, amount, kind):
    row = dict(order_id='O1', item_name=label, amount=amount)
    result = build({'sales': [{**row, '_row': 3}, {**row, '_row': 4}]})
    assert status(result, 'invoice_extras') == 'available'
    events = result.frames['invoice_extras']
    assert events[['order_id', 'kind', 'signed_amount']].to_dict('records') == [
        dict(order_id='O1', kind=kind, signed_amount=amount)]
    first_key = result.capabilities['invoice_extras']['sources'][0]['row_keys'][0]
    assert events.extra_key.tolist() == [first_key]



def test_same_confirmed_invoice_duplicate_across_sources_keeps_first_event():
    row = dict(order_id='O1', item_name='Voucher', amount=-11)
    result = build({'first': [row], 'second': [dict(reversed(list(row.items())))]})
    assert status(result, 'invoice_extras') == 'available'
    events = result.frames['invoice_extras']
    assert events.signed_amount.tolist() == [-11]
    first_key = result.capabilities['invoice_extras']['sources'][0]['row_keys'][0]
    assert events.extra_key.tolist() == [first_key]

def test_equal_extra_amounts_with_different_unprojected_source_cells_both_count():
    rows = [dict(Invoice='O1', Label='Voucher', Money=-11, Reason='first campaign'),
            dict(Invoice='O1', Label='Voucher', Money=-11, Reason='second campaign')]
    roles = {'sales': {'Invoice': 'order_id', 'Label': 'item_name', 'Money': 'amount'}}
    result = build({'sales': rows}, roles=roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_original_amount_cells_are_compared_before_numeric_projection():
    result = build({'sales': [dict(order_id='O1', item_name='Voucher', amount='-11'),
                              dict(order_id='O1', item_name='Voucher', amount='-11.00')]})
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_identical_invoice_rows_ignore_importer_derived_columns():
    row = dict(order_id='O1', item_name='Voucher', amount=-11)
    roles = {'sales': {'order_id': 'order_id', 'item_name': 'item_name', 'amount': 'amount'}}
    result = build({'sales': [{**row, 'amount__num': -11, '_row': 3},
                              {**row, 'amount__num': -11.0, '_row': 4}]}, roles=roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11]


def test_equal_extra_amounts_on_distinct_invoices_both_count():
    row = dict(item_name='Voucher', amount=-11)
    result = build({'sales': [dict(order_id='O1', **row), dict(order_id='O2', **row)]})
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].order_id.tolist() == ['O1', 'O2']
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_same_printed_invoice_number_in_distinct_normalized_invoices_both_counts():
    row = dict(order_id='O1', item_name='Voucher', amount=-11)
    result = build({'sales': [{**row, '_source': 'a.xlsx'}, {**row, '_source': 'b.xlsx'}]},
                   orders=[dict(order_id='a.xlsx|O1'), dict(order_id='b.xlsx|O1')])
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].order_id.tolist() == ['a.xlsx|O1', 'b.xlsx|O1']


@pytest.mark.parametrize('blank', [None, '', '  '])
def test_blank_original_invoice_rows_are_not_collapsed_after_inheritance(blank):
    row = dict(order_id=blank, item_name='Voucher', amount=-11)
    result = build({'sales': [dict(order_id='O1', item_name='Phone', qty=1, amount=100), row, row]})
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].order_id.tolist() == ['O1', 'O1']
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_unknown_original_invoice_still_reports_unmatched_foreign_key():
    row = dict(order_id='MISSING', item_name='Voucher', amount=-11)
    result = build({'sales': [row, row]})
    assert status(result, 'invoice_extras') == 'error'
    assert result.capabilities['invoice_extras']['reason'] == 'unmatched_foreign_key'


@pytest.mark.parametrize('unbound_invoice', [False, True])
def test_non_invoice_extra_rows_keep_their_synthetic_event_identities(unbound_invoice):
    row = dict(item_name='Phí ship', amount=7)
    if unbound_invoice:
        row['Invoice'] = 'O1'
    roles = {'sales': {'item_name': 'item_name', 'amount': 'amount'}}
    result = build({'sales': [row, row]}, roles=roles,
                   orders=[dict(order_id='sales|0'), dict(order_id='sales|1')])
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].order_id.tolist() == ['sales|0', 'sales|1']
    assert result.frames['invoice_extras'].signed_amount.tolist() == [7, 7]


def test_duplicate_events_are_removed_before_header_reconciliation():
    row = dict(order_id='O1', item_name='Phí ship', amount=7, ship_fee=7)
    result = build({'sales': [row, row]})
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [7]


def test_deduplicated_extras_report_positive_magnitudes_without_changing_goods_revenue(tmp_path):
    voucher = dict(order_id='O1', item_name='Voucher', amount=-11)
    points = dict(order_id='O1', item_name='Dùng 3 điểm', amount=-13)
    shipping = dict(order_id='O1', item_name='Phí ship', amount=7)
    sem = aux(tmp_path, {'sales': [sale('O1', 'A', 101), voucher, voucher, points, points, shipping, shipping]})
    assert answer(sem, 'revenue')['answer'] == 101
    assert answer(sem, 'voucher_total')['answer'] == 11
    assert answer(sem, 'points_total')['answer'] == 13
    assert answer(sem, 'ship_total')['answer'] == 7


def _imported_extras(frame, roles, orders=None):
    from src.agent.canonical import canonicalize
    from src.agent.data_layer import _clean
    imported, _ = canonicalize(_clean(frame))
    return build({'sales': imported.to_dict('records')}, roles={'sales': roles}, orders=orders)


def test_importer_filled_invoice_ids_do_not_prove_original_row_identity():
    import pandas as pd
    rows = [dict(order_id='O001', item_name='Phone', amount=100),
            dict(order_id=None, item_name='Voucher', amount=-11),
            dict(order_id=None, item_name='Voucher', amount=-11)]
    result = _imported_extras(pd.DataFrame(rows), {c: c for c in rows[0]}, orders=[dict(order_id='O001')])
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_importer_trimmed_unprojected_cells_remain_distinct_original_events():
    import pandas as pd
    rows = [dict(order_id='O1', item_name='Voucher', amount=-11, Reason='campaign A'),
            dict(order_id='O1', item_name='Voucher', amount=-11, Reason='campaign A ')]
    roles = {c: c for c in ('order_id', 'item_name', 'amount')}
    result = _imported_extras(pd.DataFrame(rows), roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_importer_numeric_inference_does_not_erase_distinct_ignored_cells():
    import pandas as pd
    rows = [dict(order_id='O1', item_name='Voucher', amount=-11, Reason='1'),
            dict(order_id='O1', item_name='Voucher', amount=-11, Reason=' 1 ')]
    roles = {c: c for c in ('order_id', 'item_name', 'amount')}
    result = _imported_extras(pd.DataFrame(rows), roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_importer_preserves_proof_for_identical_explicit_invoice_rows():
    import pandas as pd
    row = dict(order_id='O1', item_name='Voucher', amount=-11, Reason='campaign A ')
    roles = {c: c for c in ('order_id', 'item_name', 'amount')}
    result = _imported_extras(pd.DataFrame([row, row]), roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11]


def test_importer_preserves_original_cell_types_before_mixed_text_conversion():
    import pandas as pd
    row = dict(order_id='O1', item_name='Voucher', amount=-11)
    frame = pd.DataFrame([{**row, 'Reason': pd.Timestamp('2026-01-01')},
                          {**row, 'Reason': '2026-01-01 00:00:00'}])
    result = _imported_extras(frame, {c: c for c in row})
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -11]


def test_overlapping_source_events_reconcile_local_header_before_global_dedup():
    first = dict(order_id='O1', item_name='Voucher', amount=-11, Reason='A', voucher_amount=None)
    second = dict(first, Reason='B', amount=-13)
    header = dict(order_id='O1', item_name='Phone', amount=100, Reason=None, voucher_amount=-24)
    roles = {t: {c: c for c in ('order_id', 'item_name', 'amount', 'voucher_amount')}
             for t in ('first', 'second')}
    result = build({'first': [first], 'second': [first, second, header]}, roles=roles)
    assert status(result, 'invoice_extras') == 'available'
    assert result.frames['invoice_extras'].signed_amount.tolist() == [-11, -13]
