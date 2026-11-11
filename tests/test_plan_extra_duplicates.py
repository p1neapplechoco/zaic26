"""Invoice export duplicates use every literal cell and a source-scoped order."""
from types import SimpleNamespace

import pandas as pd
import pytest

from src.plan.semantic_relations import _Builder


def load_extras(records, *, order_ids=('O1',), index=None):
    raw = pd.DataFrame(records, index=index)
    roles = {column: column for column in ('order_id', 'item_name', 'amount', 'qty') if column in raw}
    source = SimpleNamespace(meta={}, raw={'events': [c for c in raw if not c.startswith('_')]},
                             data=lambda _: raw)
    builder = _Builder(source, {'events': roles}, {'intro': '', 'conventions': []},
                       pd.DataFrame({'order_id': list(order_ids)}),
                       pd.DataFrame(columns=['ik', 'item_name', 'i_base_unit']), {}, False, {'name': {}})
    rows = builder.load('events')
    return builder.extras('events', rows), rows


@pytest.mark.parametrize('label,amount,kind', [('Voucher', -10, 'voucher'),
                                               ('Dùng 2 điểm', -200, 'points'),
                                               ('Phí ship', 25, 'shipping')])
def test_identical_invoice_extra_rows_keep_first_provenance(label, amount, kind):
    row = dict(order_id='O1', item_name=label, amount=amount)
    facts, original = load_extras([row, row])
    assert len(original) == 2  # Other families still see the full source ledger.
    assert facts == [dict(extra_key=original[0]['_row_key'], order_id='O1', kind=kind, signed_amount=amount)]


@pytest.mark.parametrize('difference', ['order', 'book', 'sheet', 'unbound_note', 'label'])
def test_equal_value_extras_with_different_literal_identity_are_preserved(difference):
    first = dict(order_id='O1', item_name='Voucher', amount=-10)
    second = dict(first)
    if difference == 'order':
        second['order_id'] = 'O2'
    elif difference == 'book':
        first['_source'], second['_source'] = 'A.csv', 'B.csv'
    elif difference == 'sheet':
        first['_sheet'], second['_sheet'] = 'A', 'B'
    elif difference == 'unbound_note':
        first['event_note'], second['event_note'] = 'first redemption', 'second redemption'
    else:
        first['item_name'], second['item_name'] = 'Voucher A', 'Voucher B'
    facts, _ = load_extras([first, second], order_ids=('O1', 'O2'))
    assert len(facts) == 2 and sum(abs(fact['signed_amount']) for fact in facts) == 20


def test_identical_non_invoice_ledger_rows_are_separate_events():
    row = dict(item_name='Voucher', amount=-10)
    facts, _ = load_extras([row, row], order_ids=('events|0', 'events|1'))
    assert [fact['order_id'] for fact in facts] == ['events|0', 'events|1']


def test_invoice_identity_is_filled_before_duplicate_comparison():
    records = [dict(order_id='O1', item_name='Goods', qty=1, amount=100),
               dict(order_id='O1', item_name='Voucher', amount=-10),
               dict(order_id=None, item_name='Voucher', amount=-10)]
    facts, original = load_extras(records)
    assert len(facts) == 1 and facts[0]['extra_key'] == original[1]['_row_key']


def test_duplicate_indices_do_not_invent_a_literal_row_alignment():
    row = dict(order_id='O1', item_name='Voucher', amount=-10)
    facts, _ = load_extras([row, row], index=[0, 0])
    assert len(facts) == 2


def test_separate_equal_value_receipts_are_preserved(tmp_path):
    from test_plan_auxiliary import aux
    from test_plan_attributes_debt import sale
    sem = aux(tmp_path, {'sales': [sale('O1', 'Goods', 100)],
                         'payments': [dict(payment_id='P1', order_id='O1', paid_at='2026-06-01', pay_amount=10),
                                      dict(payment_id='P2', order_id='O1', paid_at='2026-06-01', pay_amount=10)]})
    with sem.connect() as connection:
        assert connection.execute('SELECT count(*), sum(amount) FROM payments').fetchone() == (2, 20)
