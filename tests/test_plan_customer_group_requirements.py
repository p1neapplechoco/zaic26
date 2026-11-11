"""Synthetic customer/group word-order binding; no benchmark questions or labels."""
import pytest

from src.plan.source_facts import requested_source_facts, verify_source_fact


BASE = '''# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Tên hàng**: tên hàng
- **Thành tiền**: thành tiền sau giảm
'''
ROW = {'Mã đơn': 'F1', 'Tên khách': 'Mira', 'Tên hàng': 'Blend A', 'Thành tiền': 20}


@pytest.mark.parametrize('phrase', [
    'khách nhóm Gắn bó', 'khách hàng nhóm Gắn bó',
    'khách thuộc nhóm Đối tác', 'khách hàng thuộc nhóm Đối tác',
    'nhóm khách Gắn bó', 'nhóm khách hàng Gắn bó',
])
def test_customer_group_word_orders_bind_only_customer_group(phrase):
    assert requested_source_facts(f'Doanh thu {phrase} là bao nhiêu?') == ['customer_group']


@pytest.mark.parametrize('question', [
    'Khách nhóm Gắn bó mua nhóm bánh bao nhiêu tiền?',
    'Nhóm bánh được khách hàng thuộc nhóm Đối tác mua bao nhiêu tiền?',
])
def test_separate_product_group_clause_survives_customer_span_exclusion(question):
    assert requested_source_facts(question) == ['customer_group', 'item_group']


@pytest.mark.parametrize('question', [
    'Không cần khách nhóm Gắn bó, chỉ hỏi tổng doanh thu?',
    'Nhân viên không hỏi khách thuộc nhóm Đối tác, chỉ hỏi tổng doanh thu?',
    'Ghi chú: khách nhóm Gắn bó; tổng doanh thu bao nhiêu?',
    'Theo khách thuộc nhóm Đối tác, tổng doanh thu bao nhiêu?',
    'Khách nhóm Gắn bó hỏi tổng doanh thu bao nhiêu?',
    'Khách thuộc nhóm có từ 2 đơn mua bao nhiêu tiền?',
    'Khách hàng nhóm tuổi nợ 0–7 ngày còn nợ bao nhiêu?',
    'Khách thuộc nhóm nợ trên 100 đồng còn nợ bao nhiêu?',
    'Khách thuộc nhóm tuổi từ 20 đến 30 mua bao nhiêu tiền?',
    'Khách nhóm theo số lần mua có doanh thu bao nhiêu?',
    'Khách nhóm nữ mua bao nhiêu tiền?',
    'Khách hàng thuộc nhóm nam mua bao nhiêu tiền?',
])
def test_negated_incidental_demographic_and_derived_groups_remain_unbound(question):
    assert requested_source_facts(question) == []


@pytest.mark.parametrize('prefix', [
    'Ghi chú: đang đối soát; ', 'Theo báo cáo tổng hợp, ', 'Nhân viên hỏi ',
])
def test_actual_requirement_after_incidental_prefix_keeps_original_offsets(tiny_source, prefix):
    question = prefix + 'doanh thu khách thuộc nhóm Đối tác bao nhiêu?'
    db = tiny_source('fictional_group_prefix', 'sales.csv', [ROW], BASE)
    cert = verify_source_fact(question, 'customer_group', db_path=db, readme_text=BASE, profile={})
    assert cert['decision'] == 'absent'
    assert cert['question_evidence'][0]['text'] == 'khách thuộc nhóm'
    for span in cert['question_evidence']:
        assert question[span['start']:span['end']] == span['text']


@pytest.mark.parametrize('column,literal,description', [
    ('Tên hàng', 'Khách nhóm Gắn bó', None),
    ('Tên khách', 'Nhóm Gắn bó', None),
    ('Nhóm hàng', 'Khách thuộc nhóm Đối tác', 'nhóm hàng'),
])
def test_literal_source_names_cannot_prove_missing_customer_group(tiny_source, column, literal, description):
    readme = BASE + (f'- **{column}**: {description}\n' if description else '')
    row = {**ROW, column: literal}
    question = f'Khách {literal} mua bao nhiêu tiền?' if column == 'Tên khách' else f'Doanh thu {literal} bao nhiêu?'
    db = tiny_source('fictional_group_literal', 'sales.csv', [row], readme)
    cert = verify_source_fact(question, 'customer_group', db_path=db, readme_text=readme, profile={})
    assert cert['decision'] in {'unbound', 'unknown'}


@pytest.mark.parametrize('source_state', ['present', 'absent', 'opaque', 'mixed_name'])
def test_question_role_does_not_override_raw_source_evidence(tiny_source, source_state):
    readme, row = BASE, dict(ROW)
    if source_state == 'present':
        readme += '- **Nhóm khách**: nhóm khách\n'
        row['Nhóm khách'] = 'Đối tác'
    elif source_state == 'opaque':
        readme += '- **Ghi chú**: ghi chú tự do\n'
        row['Ghi chú'] = 'possibly another fact representation'
    elif source_state == 'mixed_name':
        readme = BASE.replace('**Tên khách**: tên khách', '**Tên khách**: tên khách và nhóm khách, ghi chung')
        row['Tên khách'] = 'Mira / Đối tác'
    db = tiny_source('fictional_group_evidence', 'sales.csv', [row], readme)
    cert = verify_source_fact('Doanh thu khách thuộc nhóm Đối tác bao nhiêu?', 'customer_group',
                            db_path=db, readme_text=readme, profile={'fields': []})
    assert cert['decision'] == {'opaque': 'unknown', 'mixed_name': 'unknown'}.get(source_state, source_state)


def test_calculable_debt_cohort_cannot_be_replaced_with_customer_group_absence(tiny_source):
    readme = BASE + '- **Còn nợ**: còn nợ\n'
    db = tiny_source('fictional_debt_cohort', 'sales.csv', [{**ROW, 'Còn nợ': 150}], readme)
    cert = verify_source_fact('Khách thuộc nhóm nợ trên 100 đồng còn nợ bao nhiêu?', 'customer_group',
                            db_path=db, readme_text=readme, profile={})
    assert cert['decision'] in {'unbound', 'unknown'}


@pytest.mark.parametrize('question,expected', [
    ('Doanh thu nhóm bánh bao nhiêu?', ['item_group']),
    ('Nhóm khách nữ mua bao nhiêu tiền?', ['customer_gender']),
    ('Tổng doanh thu bao nhiêu?', []),
    ('Khách ở đường Hoa Lan mua bao nhiêu tiền?', ['customer_address']),
    ('Có mấy đơn bị huỷ vì giao trễ?', ['cancellation_reason']),
    ('Doanh thu nhóm khách Tuổi trẻ bao nhiêu?', ['customer_group']),
    ('Doanh thu khách nhóm Nợ tốt bao nhiêu?', ['customer_group']),
])
def test_unrelated_existing_requirement_behavior_is_unchanged(question, expected):
    assert requested_source_facts(question) == expected
