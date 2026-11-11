"""Fictional max-stock metadata cannot conceal an unrecorded source fact."""
import pytest

from src.plan.source_facts import _valid_column_value, verify_source_fact

MAX_STOCK = 'Định mức tồn tối đa'
SALES = '''# Fictional inventory
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Thành tiền**: thành tiền sau giảm
## Cột trong `catalog.csv`
- **Mã hàng hóa**: mã hàng
- **Tên hàng hóa**: tên hàng
'''
FACT_QUESTIONS = [
    ('channel', 'Doanh thu bán tại quầy là bao nhiêu?'),
    ('customer_gender', 'Khách nữ mua bao nhiêu tiền?'),
    ('customer_address', 'Khách đường Phố Mây mua bao nhiêu tiền?'),
    ('item_rating', 'Sản phẩm nào chất lượng tốt nhất?'),
]


def certificate(tiny_source, values, *, fact='customer_gender', question='Khách nữ mua bao nhiêu tiền?',
                readme=SALES, extra_column=None, no_id=False, order_id=False):
    rows = [{'Mã hàng hóa': f'I{i}', 'Tên hàng hóa': f'Mặt hàng {i}', MAX_STOCK: value}
            for i, value in enumerate(values)]
    if no_id:
        for row in rows:row.pop('Mã hàng hóa')
    if order_id:
        for i, row in enumerate(rows):row['Mã đơn'] = f'O{i}'
        readme += '- **Mã đơn**: mã đơn\n'
    if extra_column:
        column, value = extra_column
        for row in rows:row[column] = value
    db = tiny_source('fictional_inventory', 'sales.csv',
                     [{'Mã đơn': 'A', 'Tên khách': 'Mira', 'Thành tiền': 12}], readme,
                     extra={'catalog.csv': rows})
    return verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})


@pytest.mark.parametrize('fact,question', FACT_QUESTIONS)
def test_documented_catalog_integer_max_stock_closes_only_metadata(tiny_source, fact, question):
    # Without this contract, otherwise closed inventory remains opaque for all four facts.
    cert = certificate(tiny_source, [0, 41.0], fact=fact, question=question)
    assert cert['decision'] == 'absent'
    proof = [e for e in cert['source_evidence']
             if e['source'] == 'closed_column_contract' and e['column'] == MAX_STOCK]
    assert len(proof) == 1 and proof[0]['validated_nonblank'] == 2


@pytest.mark.parametrize('value', [-1, '1.5', '17; khách ở Phố Mây', '#N/A', '#VALUE!',
                                  'NaN', 'Infinity', '1e309', '1\x00x', '1\u200b2', True])
def test_one_noninteger_error_or_opaque_max_stock_keeps_absence_unproved(tiny_source, value):
    cert = certificate(tiny_source, [31, value])
    assert cert['decision'] == 'unknown'


def test_blank_only_max_stock_has_no_nonempty_type_proof(tiny_source):
    assert certificate(tiny_source, [None, None])['decision'] == 'unknown'


@pytest.mark.parametrize('change', ['headers_only', 'missing_item_id', 'order_rows', 'wrong_sheet'])
def test_catalog_binding_needs_documented_id_and_name_and_no_order_id(tiny_source, change):
    readme = SALES.replace('- **Mã hàng hóa**: mã hàng\n', '').replace('- **Tên hàng hóa**: tên hàng\n', '') if change == 'headers_only' else SALES
    if change == 'wrong_sheet':
        readme = readme.replace('## Cột trong `catalog.csv`', '## Cột trong `catalog.csv`, sheet `Other`')
    cert = certificate(tiny_source, [17], readme=readme, no_id=change == 'missing_item_id', order_id=change == 'order_rows')
    assert cert['decision'] == 'unknown'
    assert not any(e['source'] == 'closed_column_contract' and e['column'] == MAX_STOCK
                   for e in cert['source_evidence'])


@pytest.mark.parametrize('column,value', [('Ghi chú', 'khách sống ở Phố Mây'),
                                         ('Tra cứu thông tin bổ sung', '#N/A'),
                                         ('Dữ liệu khác', 'nhân viên rất nhiệt tình')])
def test_other_populated_opaque_columns_still_block_absence(tiny_source, column, value):
    assert certificate(tiny_source, [17], extra_column=(column, value))['decision'] == 'unknown'


def test_invalid_value_after_first_inventory_batch_cannot_be_skipped(tiny_source):
    assert certificate(tiny_source, [17] * 4096 + ['ghi chú chưa phân loại'])['decision'] == 'unknown'


@pytest.mark.parametrize('value,valid', [
    ('0', True), ('37', True), ('37.0', True), ('37.000', True), ('9' * 5000, True),
    ('-1', False), ('1.5', False), ('+1', False), (' 1', False), ('1 ', False),
    ('١٧', False), ('１７', False), ('1٢', False), ('17\n', False), ('\t17', False),
    ('1\x002', False), ('17\x1b', False), ('NaN', False), ('inf', False), ('1e309', False),
])
def test_max_stock_grammar_is_ascii_whole_integer_without_numeric_overflow(value, valid):
    assert _valid_column_value('catalog_max_stock_integer', value) is valid
