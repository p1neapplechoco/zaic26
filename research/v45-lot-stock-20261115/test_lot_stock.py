"""Hand-computed fictional inventory fixtures; no business data or model calls."""
from copy import deepcopy
from datetime import date

import duckdb
import pytest

from lot_stock import certify_lot_stock, lot_stock_sql


END = date(2031, 3, 31)
BASE_RETURNS = {'base_return_tables': ['allocations']}


@pytest.fixture
def inventory():
    con = duckdb.connect(':memory:')
    con.execute('CREATE TABLE lots(lot_key VARCHAR, ik VARCHAR, import_id VARCHAR, received_date DATE, expiry DATE, qty_base DOUBLE)')
    con.execute('CREATE TABLE lot_sales(allocation_key VARCHAR, order_id VARCHAR, lot_key VARCHAR, qty_base DOUBLE, returned_qty_base DOUBLE, returned_at DATE)')
    con.execute('CREATE TABLE orders(order_id VARCHAR, d DATE, status VARCHAR)')
    con.execute('CREATE TABLE lines(order_id VARCHAR, ik VARCHAR, qty DOUBLE, qty_base DOUBLE, service BOOLEAN, i_base_unit VARCHAR)')
    con.execute('CREATE TABLE item_labels(ik VARCHAR, label VARCHAR)')
    con.execute('CREATE TABLE unit_factors(ik VARCHAR, unit VARCHAR, factor DOUBLE)')
    con.execute("INSERT INTO lots VALUES ('old','A','R1','2031-01-01','2031-01-31',20), ('new','A','R2','2031-03-01','2032-01-01',12), ('other','B','R3','2031-02-01','2032-01-01',8)")
    con.execute("INSERT INTO orders VALUES ('sale','2031-02-10','returned'), ('later','2031-03-20','normal'), ('cancel','2031-03-21','cancelled')")
    con.execute("INSERT INTO lines VALUES ('sale','A',9,9,false,'piece'), ('later','A',2,2,false,'piece'), ('cancel','A',99,99,false,'piece')")
    con.execute("INSERT INTO lot_sales VALUES ('x','sale','old',9,3,NULL), ('y','later','new',2,0,NULL)")
    con.execute("INSERT INTO item_labels VALUES ('A','Amber'), ('B','Blue')")
    con.execute("INSERT INTO unit_factors VALUES ('A','piece',1), ('A','pack',4), ('A','case',12), ('B','piece',1)")
    caps = {
        'lots': dict(status='available', sources=[dict(table='receipts', source_id=['receipts.csv'], columns={r:r for r in ['import_id','lot_id','item_id','qty_base','expiry']})]),
        'lot_sales': dict(status='available', sources=[dict(table='allocations', source_id=['allocations.csv'], columns={r:r for r in ['order_id','lot_id','qty_base','returned_qty']})]),
        'lot_sales.return_timing': dict(status='error', reason='partial_values'),
    }
    yield con, caps
    con.close()


def stock(con, caps, top=END):
    certificate = certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)
    sql, params = lot_stock_sql(certificate, top, END)
    return con.execute(sql + ' ORDER BY ik', params).fetchall()


def test_end_balance_keeps_expired_inventory_partial_returns_and_unsold_lots(inventory):
    con, caps = inventory
    # Amber = 20 + 12 - 9 + 3 - 2; Blue has never sold. Cancelled 99 consumes zero.
    assert stock(con, caps) == [('A', 24.0), ('B', 8.0)]
    certificate = certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)
    assert certificate['status'] == 'available'
    assert certificate['scope'] == 'recorded_lot_universe'
    assert 'unrecorded' in certificate['coverage_boundary']


def test_package_levels_remain_existing_recorded_factors(inventory):
    con, caps = inventory
    balance = stock(con, caps)[0][1]
    assert divmod(balance, con.execute("SELECT factor FROM unit_factors WHERE ik='A' AND unit='pack'").fetchone()[0]) == (6, 0)
    assert divmod(balance, con.execute("SELECT factor FROM unit_factors WHERE ik='A' AND unit='case'").fetchone()[0]) == (2, 0)


def test_undated_return_blocks_history_but_not_end(inventory):
    con, caps = inventory
    with pytest.raises(ValueError, match='historical'):
        stock(con, caps, date(2031, 2, 28))
    assert stock(con, caps) == [('A', 24.0), ('B', 8.0)]


def test_dated_return_replay_uses_sale_and_return_dates_independently(inventory):
    con, caps = inventory
    con.execute("UPDATE lot_sales SET returned_at='2031-03-15' WHERE allocation_key='x'")
    caps['lot_sales.return_timing']['status'] = 'available'
    assert stock(con, caps, date(2031, 2, 28)) == [('A', 11.0), ('B', 8.0)]
    assert stock(con, caps, date(2031, 3, 16)) == [('A', 26.0), ('B', 8.0)]


@pytest.mark.parametrize('sql', [
    "INSERT INTO lots SELECT * FROM lots WHERE lot_key='old'",
    "UPDATE lots SET qty_base=-1 WHERE lot_key='old'",
    "UPDATE lots SET qty_base='NaN' WHERE lot_key='old'",
    "UPDATE lots SET qty_base='Infinity' WHERE lot_key='old'",
    "UPDATE lots SET received_date=NULL WHERE lot_key='old'",
    "UPDATE lots SET ik='unknown' WHERE lot_key='old'",
    "UPDATE lot_sales SET lot_key='missing' WHERE allocation_key='x'",
    "UPDATE lot_sales SET order_id='missing' WHERE allocation_key='x'",
    "UPDATE lot_sales SET qty_base=NULL WHERE allocation_key='x'",
    "UPDATE lot_sales SET qty_base=10 WHERE allocation_key='x'",
    "DELETE FROM lot_sales WHERE allocation_key='x'",
    "UPDATE lot_sales SET returned_qty_base=10 WHERE allocation_key='x'",
    "UPDATE lot_sales SET returned_qty_base=-1 WHERE allocation_key='x'",
    "UPDATE lot_sales SET returned_qty_base=NULL WHERE allocation_key='x'",
    "UPDATE lot_sales SET returned_at='2031-02-01' WHERE allocation_key='x'",
    "UPDATE orders SET d='2030-12-01' WHERE order_id='sale'",
    "UPDATE lines SET qty_base=NULL WHERE order_id='sale'",
    "UPDATE lines SET qty_base='NaN' WHERE order_id='sale'",
    "UPDATE lots SET qty_base=5 WHERE lot_key='old'",
    "INSERT INTO item_labels VALUES ('C','Cyan')",
    "DELETE FROM unit_factors WHERE ik='B'",
    "INSERT INTO unit_factors VALUES ('A','piece',2)",
    "UPDATE unit_factors SET factor='NaN' WHERE unit='case'",
    "INSERT INTO lot_sales VALUES ('z','cancel','old',1,0,NULL)",
])
def test_incomplete_or_impossible_recorded_universe_is_unavailable(inventory, sql):
    con, caps = inventory
    con.execute(sql)
    certificate = certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)
    assert certificate['status'] == 'error'
    with pytest.raises(ValueError):
        lot_stock_sql(certificate, END, END)


@pytest.mark.parametrize('family,change', [
    ('lots', dict(status='error')), ('lot_sales', dict(status='absent')),
    ('lots', dict(sources=[])), ('lot_sales', dict(sources=[])),
])
def test_missing_or_unusable_provenance_never_becomes_zero(inventory, family, change):
    con, caps = inventory
    caps = deepcopy(caps)
    caps[family].update(change)
    assert certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)['status'] != 'available'


def test_no_lot_source_stays_absent(inventory):
    con, _ = inventory
    assert certify_lot_stock(con, {}, END)['status'] == 'absent'


def test_missing_authoritative_end_date_is_unavailable(inventory):
    con, caps = inventory
    assert certify_lot_stock(con, caps, None)['status'] == 'error'


def test_zero_remaining_lot_is_retained(inventory):
    con, caps = inventory
    con.execute("UPDATE lots SET qty_base=6 WHERE lot_key='old'")
    con.execute("UPDATE lots SET qty_base=2 WHERE lot_key='new'")
    assert stock(con, caps) == [('A', 0.0), ('B', 8.0)]


@pytest.mark.parametrize('contract', [
    {'unrepresented_movements': ['opening balance']},
    {'unrepresented_movements': ['disposal']},
    {'missing_declared_sources': ['adjustments.csv']},
])
def test_affirmative_unrepresented_inventory_source_blocks_fallback(inventory, contract):
    con, caps = inventory
    assert certify_lot_stock(con, caps, END, source_contract={**BASE_RETURNS, **contract})['status'] == 'error'


def test_ordinary_opening_receipts_are_not_an_unrepresented_movement(inventory):
    con, caps = inventory
    assert certify_lot_stock(con, caps, END, source_contract={**BASE_RETURNS, 'unrepresented_movements': []})['status'] == 'available'


@pytest.mark.parametrize('family,role', [('lots','import_id'), ('lots','lot_id'), ('lots','qty_base'), ('lot_sales','returned_qty'), ('lot_sales','lot_id')])
def test_missing_required_provenance_role_blocks_certification(inventory, family, role):
    con, caps = inventory
    del caps[family]['sources'][0]['columns'][role]
    assert certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)['status'] == 'error'


def test_nonfinite_item_balance_from_finite_lot_inputs_is_unavailable(inventory):
    con, caps = inventory
    con.execute("UPDATE lots SET qty_base=1e308 WHERE ik='A'")
    assert certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)['status'] == 'error'


def test_a_historical_negative_lot_cannot_hide_behind_later_return(inventory):
    con, caps = inventory
    con.execute("UPDATE lots SET qty_base=6 WHERE lot_key='old'")
    con.execute("UPDATE lot_sales SET returned_at='2031-03-15' WHERE allocation_key='x'")
    certificate = certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)
    sql, params = lot_stock_sql(certificate, date(2031, 2, 28), END)
    with pytest.raises(duckdb.Error, match='negative recorded lot balance'):
        con.execute(sql, params).fetchall()


def test_unborn_recorded_item_is_zero_at_historical_cutoff(inventory):
    con, caps = inventory
    con.execute("UPDATE lot_sales SET returned_at='2031-03-15' WHERE allocation_key='x'")
    assert stock(con, caps, date(2030, 12, 31)) == [('A', 0.0), ('B', 0.0)]


def test_recorded_base_labels_use_existing_generic_text_normalization(inventory):
    con, caps = inventory
    con.execute("UPDATE lines SET i_base_unit='  Pièce  '")
    assert stock(con, caps) == [('A', 24.0), ('B', 8.0)]


def test_unitless_source_quantity_requires_explicit_base_quantity_contract(inventory):
    con, caps = inventory
    for family in ('lots', 'lot_sales'):
        columns = caps[family]['sources'][0]['columns']
        columns['qty'] = columns.pop('qty_base')
    assert certify_lot_stock(con, caps, END, source_contract=BASE_RETURNS)['status'] == 'error'
    assert certify_lot_stock(con, caps, END, source_contract={**BASE_RETURNS, 
        'base_quantity_tables': ['receipts', 'allocations']})['status'] == 'available'
    assert certify_lot_stock(con, caps, END, source_contract={**BASE_RETURNS, 
        'base_quantity_tables': ['receipts']})['status'] == 'error'


def test_base_quantity_contract_cannot_authorize_table_by_substring(inventory):
    con, caps = inventory
    columns = caps['lots']['sources'][0]['columns']
    columns['qty'] = columns.pop('qty_base')
    assert certify_lot_stock(con, caps, END, source_contract={**BASE_RETURNS, 
        'base_quantity_tables': 'other_receipts'})['status'] == 'error'


def quantity_declarations():
    from src.plan.readme import parse_readme
    from lot_stock import derive_base_quantity_tables
    text = '''## Cột trong `receipts.csv`
- **Số lượng**: số lượng nhập đơn vị cơ bản
## Cột trong `allocations.csv`
- **Số lượng**: số lượng bán lấy từ lô đơn vị cơ bản
'''
    meta = {'tables': [dict(name=t, source=t+'.csv', source_identities=[dict(
        identity=t+'.csv', declared=t+'.csv', extracted=t+'.csv', transform='identity')])
        for t in ('receipts','allocations')]}
    caps = {family: dict(sources=[dict(table=t, source_id=[t+'.csv'], columns={'qty':'Số lượng'})])
            for family,t in [('lots','receipts'), ('lot_sales','allocations')]}
    return derive_base_quantity_tables, parse_readme, text, meta, caps


def test_formal_base_quantity_descriptions_are_source_scoped():
    derive, parse, text, meta, caps = quantity_declarations()
    assert derive(parse(text), meta, caps) == ['allocations', 'receipts']
    assert derive(parse(text.split('## Cột trong `allocations.csv`')[0]), meta, caps) == ['receipts']


@pytest.mark.parametrize('description', [
    'số lượng theo đơn vị bán', 'số lượng không phải đơn vị cơ bản',
    'số lượng chưa quy đổi sang đơn vị cơ bản',
])
def test_formal_nonbase_or_negated_quantity_is_not_a_base_contract(description):
    derive, parse, text, meta, caps = quantity_declarations()
    text = text.replace('số lượng bán lấy từ lô đơn vị cơ bản', description)
    assert derive(parse(text), meta, caps) == ['receipts']


def test_duplicate_conflicting_formal_quantity_declarations_are_unavailable():
    derive, parse, text, meta, caps = quantity_declarations()
    readme = parse(text)
    readme['columns'].append(dict(file='allocations.csv', sheet=None, column='Số lượng', description='số lượng theo hộp'))
    assert derive(readme, meta, caps) == ['receipts']


def test_base_quantity_description_for_another_column_does_not_authorize_qty():
    derive, parse, text, meta, caps = quantity_declarations()
    text = text.replace('**Số lượng**: số lượng bán', '**Số lượng quy đổi**: số lượng bán')
    assert derive(parse(text), meta, caps) == ['receipts']


def test_base_quantity_contract_requires_verified_metadata_identity():
    derive, parse, text, meta, caps = quantity_declarations()
    meta['tables'][1]['source_identities'] = []
    assert derive(parse(text), meta, caps) == ['receipts']


def test_positive_returns_require_independent_base_unit_proof(inventory):
    con, caps = inventory
    assert certify_lot_stock(con, caps, END, source_contract={
        'base_quantity_tables': ['receipts', 'allocations']})['status'] == 'error'
    assert certify_lot_stock(con, caps, END, source_contract={
        'base_return_tables': ['receipts']})['status'] == 'error'
    assert certify_lot_stock(con, caps, END, source_contract={
        'base_return_tables': ['allocations']})['status'] == 'available'


def test_zero_returns_do_not_need_unit_assumption(inventory):
    con, caps = inventory
    con.execute('UPDATE lot_sales SET returned_qty_base=0')
    assert certify_lot_stock(con, caps, END)['status'] == 'available'


def test_formal_return_base_proof_is_separate_from_gross_quantity():
    from lot_stock import derive_base_return_tables
    derive_qty, parse, text, meta, caps = quantity_declarations()
    caps['lot_sales']['sources'][0]['columns']['returned_qty'] = 'Trả lại'
    assert derive_base_return_tables(parse(text), meta, caps) == []
    text += '- **Trả lại**: số lượng trả lại lô đơn vị cơ bản\n'
    assert derive_base_return_tables(parse(text), meta, caps) == ['allocations']
    assert derive_qty(parse(text), meta, caps) == ['allocations', 'receipts']
    assert derive_base_return_tables(parse(text.replace('số lượng trả lại lô đơn vị cơ bản', 'số lượng trả theo hộp')), meta, caps) == []


def test_formal_base_return_description_cannot_authorize_foreign_table():
    from lot_stock import derive_base_return_tables
    _, parse, text, meta, caps = quantity_declarations()
    caps['lot_sales']['sources'][0]['columns']['returned_qty'] = 'Trả lại'
    text = text.replace('## Cột trong `allocations.csv`',
                        '- **Trả lại**: số lượng trả lại lô đơn vị cơ bản\n## Cột trong `allocations.csv`')
    assert derive_base_return_tables(parse(text), meta, caps) == []
