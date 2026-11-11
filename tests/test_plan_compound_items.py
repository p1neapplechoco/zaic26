"""Fictional source-declared compound rows conserve money, quantity roles and order identity."""
import pandas as pd
import pytest

from src.plan.semantic import _build
from test_plan_attributes_debt import Source, sale


def contract(item='item_name', amount='amount'):
    return {'title': 'Topping', 'text': (
        f'topping có thể ghi chung ô với món ở cột **{item}**, nối bằng " + ", '
        'tên topping không kèm chữ "Topping"; số đứng trước tên topping là số phần '
        '(không ghi số là 1 phần), tiền topping ghi trong ngoặc và đã cộng vào '
        f'**{amount}** của dòng đó. Số lượng, giá và đơn vị của dòng là của món.'), 'items': []}


def build_rows(rows, convention=True, source_name='sales'):
    source = Source({source_name: rows})
    roles = {source_name: {c: c for c in source.tables[source_name]}}
    readme = {'columns': [], 'files': [], 'unit_conversions': [],
              'conventions': [contract()] if convention is True else ([convention] if convention else [])}
    return _build(source, readme, roles)


def compound(order='O1', **extra):
    row = sale(order, 'Iced Cocoa (M) + 2 Cream (6,000) + Pearl (4,000)',
               amount=50000, day='2041-08-02', unit='cup', unit_price=20000, status_raw='completed')
    row.pop('item_id')
    row['qty'] = 2
    row.update(extra)
    return row


def test_main_quantity_and_topping_portions_are_separate_and_money_is_conserved():
    result = build_rows([compound()])
    lines = result['lines']
    assert lines.item_name.tolist() == ['Iced Cocoa (M)', 'Cream', 'Pearl']
    assert lines.qty.tolist() == [2, 2, 1]
    assert lines.unit.tolist() == ['cup', 'phần', 'phần']
    assert lines.unit_price.tolist() == [20000, 3000, 4000]
    assert lines.amount.tolist() == [40000, 6000, 4000]
    assert lines.amount.sum() == 50000
    assert len(result['orders']) == lines.order_id.nunique() == 1
    assert lines.counted.tolist() == [True, True, True]
    assert lines.source_item_name.tolist() == [compound()['item_name']] * 3
    assert lines.source_line.tolist() == ['sales|0'] * 3
    assert lines.component_index.tolist() == [0, 1, 2]


def test_returned_component_row_excludes_the_whole_order_without_multiplying_orders():
    rows = [compound(), compound('O2', status_raw='returned')]
    result = build_rows(rows)
    assert result['orders'].counted.tolist() == [True, False]
    assert result['lines'].groupby('order_id').counted.first().tolist() == [True, False]
    assert result['lines'].loc[result['lines'].counted, 'amount'].sum() == 50000


@pytest.mark.parametrize('convention', [False, {**contract(), 'text': contract()['text'].replace('đã cộng vào', 'chưa cộng vào')},
                                        contract(item='another_column'), contract(amount='another_amount')])
def test_literal_plus_name_is_preserved_without_complete_bound_source_contract(convention):
    row = compound(item_name='Bread + Butter')
    result = build_rows([row], convention)
    assert result['lines'].item_name.tolist() == ['Bread + Butter']
    assert result['lines'].qty.tolist() == [2]
    assert result['lines'].amount.tolist() == [50000]


@pytest.mark.parametrize('name', [
    'Iced Cocoa (M) + unknown garnish',
    'Iced Cocoa (M) +   (6000)',
    'Iced Cocoa (M) + 2   (6000)',
    'Iced Cocoa (M) + 0 Cream (6000)',
    'Iced Cocoa (M) + -2 Cream (6000)',
    'Iced Cocoa (M) + 1.5 Cream (6000)',
    'Iced Cocoa (M) + 1/2 Cream (6000)',
    'Iced Cocoa (M) + 1⁄2 Cream (6000)',
    'Iced Cocoa (M) + 1٫5 Cream (6000)',
    'Iced Cocoa (M) + -.5 Cream (6000)',
    'Iced Cocoa (M) + .5 Cream (6000)',
    'Iced Cocoa (M) + 1 / 2 Cream (6000)',
    'Iced Cocoa (M) + ½ Cream (6000)',
    'Iced Cocoa (M) + Cream (-6000)',
    'Iced Cocoa (M) + Cream (NaN)',
    'Iced Cocoa (M) + Cream (500 ly)',
    '+ Cream (6000)',
    'Iced Cocoa (M) + Cream (60000)',
    'Iced Cocoa (M) + ',
])
def test_asserted_but_invalid_compound_contract_fails_instead_of_dropping_a_component(name):
    with pytest.raises(ValueError, match='compound'):
        build_rows([compound(item_name=name)])


def test_main_discount_does_not_get_copied_to_toppings_or_change_recorded_main_unit():
    result = build_rows([compound(amount=47000, line_discount=3000, cost=12000)])
    lines = result['lines']
    assert lines.amount.tolist() == [37000, 6000, 4000]
    assert lines.qty_base.tolist() == [2, 2, 1]
    assert pd.isna(lines.loc[1, 'cost']) and pd.isna(lines.loc[2, 'cost'])


def test_expanded_lineage_survives_the_persisted_semantic_boundary(tmp_path):
    import duckdb
    from src.plan.semantic import write_tables
    result = build_rows([compound()])
    labels = lambda values, key: pd.DataFrame(values.items(), columns=[key, 'label'])
    path = tmp_path / 'compound.duckdb'
    write_tables(path, result['orders'], result['lines'],
                 labels(result['item_labels'], 'ik'), labels(result['cust_labels'], 'ckey'))
    with duckdb.connect(str(path), read_only=True) as connection:
        assert connection.execute('SELECT source_line, component_index, source_item_name FROM lines '
                                  'ORDER BY component_index').fetchall() == [
            ('sales|0', 0, compound()['item_name']),
            ('sales|0', 1, compound()['item_name']),
            ('sales|0', 2, compound()['item_name'])]


@pytest.mark.parametrize('money', ['6.000đ', '6000 VND', '6k'])
def test_declared_topping_money_uses_the_existing_currency_parser(money):
    result = build_rows([compound(item_name=f'Iced Cocoa (M) + 2 Cream ({money})')])
    assert result['lines'].amount.tolist() == [44000, 6000]
    assert result['lines'].qty.tolist() == [2, 2]


def test_digit_in_a_name_is_not_invented_as_a_portion_count():
    result = build_rows([compound(item_name='Iced Cocoa (M) + 3D Foam (6000)')])
    assert result['lines'].item_name.tolist() == ['Iced Cocoa (M)', '3D Foam']
    assert result['lines'].qty.tolist() == [2, 1]
