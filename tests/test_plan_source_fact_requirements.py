"""Required source facts are distinct from the executor's advertised tools."""
import pytest

from src.plan import source_facts


BASE = '''# Synthetic shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Thành tiền**: thành tiền sau giảm
'''
ROWS = [{"Mã đơn": "O1", "Tên khách": "Mira", "Thành tiền": 20}]


@pytest.mark.parametrize('question,fact', [
    ('Tháng này khách nữ mua bao nhiêu tiền?', 'customer_gender'),
    ('Khách ở đường Hoa Lan mua bao nhiêu tiền?', 'customer_address'),
    ('Nhóm bánh bán được bao nhiêu tiền?', 'item_group'),
    ('Doanh thu bán tại quầy với qua điện thoại là bao nhiêu?', 'channel'),
    ('Cửa hàng đông khách nhất mấy giờ?', 'order_time'),
    ('Có mấy đơn bị huỷ vì giao trễ?', 'cancellation_reason'),
    ('Có mấy đơn trả lại vì mua nhầm?', 'return_reason'),
    ('Nhân viên nào phục vụ thân thiện nhất?', 'staff_rating'),
    ('Khách trung thực nhất là ai?', 'customer_rating'),
    ('Nhà cung cấp uy tín nhất là ai?', 'supplier_rating'),
    ('Sản phẩm nào ngon nhất?', 'item_rating'),
])
def test_original_predicate_requires_fact_even_without_corresponding_tool(question, fact):
    assert fact in source_facts.requested_source_facts(question)


def test_complete_closed_inventory_can_certify_missing_predicate(tiny_source):
    db = tiny_source('closed_fact', 'sales.csv', ROWS, BASE)
    cert = source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=BASE, profile={'fields': [], 'capabilities': {'lots.cost': {'status': 'error'}}})
    assert cert['decision'] == 'absent'
    assert cert['question_evidence'] and cert['source_evidence']


def test_blank_recorded_gender_has_no_usable_fact_values(tiny_source):
    readme = BASE + '- **Giới tính**: giới tính khách hàng\n'
    rows = [{**ROWS[0], 'Giới tính': None}, {**ROWS[0], 'Mã đơn': 'O2', 'Giới tính': '   '}]
    db = tiny_source('blank_gender', 'sales.csv', rows, readme)
    cert = source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=readme, profile={})
    assert cert['decision'] == 'absent'
    assert cert['source_state'] == 'recorded_but_all_blank'


def test_nonempty_raw_address_is_present_despite_profile_omission(tiny_source):
    readme = BASE + '- **Địa chỉ**: địa chỉ khách hàng\n'
    db = tiny_source('real_address', 'sales.csv', [{**ROWS[0], 'Địa chỉ': '8 Hoa Lan'}], readme)
    cert = source_facts.verify_source_fact('Khách ở đường Hoa Lan mua bao nhiêu tiền?', 'customer_address',
        db_path=db, readme_text=readme, profile={'fields': []})
    assert cert['decision'] == 'present'


def test_literal_hour_column_blocks_source_absence_even_if_tool_omits_it(tiny_source):
    readme = BASE + '- **Giờ**: giờ đặt đơn\n'
    db = tiny_source('real_hour', 'sales.csv', [{**ROWS[0], 'Giờ': '10:30'}], readme)
    assert source_facts.verify_source_fact('Cửa hàng đông khách nhất mấy giờ?', 'order_time',
        db_path=db, readme_text=readme, profile={'fields': []})['decision'] == 'present'


def test_blank_gender_cannot_hide_gender_documented_in_another_nonempty_field(tiny_source):
    readme = BASE.replace('**Tên khách**: tên khách', '**Tên khách**: tên khách và giới tính khách hàng')
    readme += '- **Giới tính**: giới tính khách hàng\n'
    db = tiny_source('mixed_gender', 'sales.csv', [{**ROWS[0], 'Tên khách': 'Mira, female', 'Giới tính': None}], readme)
    assert source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=readme, profile={})['decision'] == 'unknown'


@pytest.mark.parametrize('change', ['missing_source', 'opaque_note', 'unmapped_column'])
def test_incomplete_or_opaque_inventory_cannot_certify_missing_predicate(tiny_source, change):
    readme = BASE
    extra = {}
    if change == 'missing_source':
        readme += '## Cột trong `customers.csv`\n- **Giới tính**: giới tính khách hàng\n'
    elif change == 'opaque_note':
        readme += '- **Ghi chú**: ghi chú\n'
        extra = {'Ghi chú': 'information outside the declared schema'}
    else:
        extra = {'mystery': 'possibly another representation of the fact'}
    db = tiny_source('open_fact', 'sales.csv', [{**ROWS[0], **extra}], readme)
    assert source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=readme, profile={})['decision'] == 'unknown'


@pytest.mark.parametrize('question', [
    'Không cần địa chỉ khách hàng, doanh thu bao nhiêu?',
    'Ghi chú nhắc đến địa chỉ khách hàng; cho biết doanh thu.',
    'Địa chỉ khách hàng không quan trọng, doanh thu là bao nhiêu?',
])
def test_incidental_and_negated_attributes_do_not_create_required_facts(question):
    assert source_facts.requested_source_facts(question) == []


def test_new_inventory_evidence_is_cached_but_question_binding_is_not(tiny_source):
    db = tiny_source('fact_cache', 'sales.csv', ROWS, BASE)
    first = source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=BASE, profile={})
    assert first['decision'] == 'absent'
    second = source_facts.verify_source_fact('Tổng doanh thu?', 'customer_gender',
        db_path=db, readme_text=BASE, profile={})
    assert second['decision'] == 'unbound'


@pytest.mark.parametrize('note', ['Huỷ', 'cancel', 'đang giao', 'chưa giao'])
def test_every_note_value_can_close_a_readme_declared_status_note_field(tiny_source, note):
    readme = BASE + '- **Ghi chú**: ghi chú trạng thái đơn huỷ hoặc đang giao\n'
    db = tiny_source('closed_status_note', 'sales.csv', [{**ROWS[0], 'Ghi chú': note}], readme)
    cert = source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=readme, profile={})
    assert cert['decision'] == 'absent'
    assert any(e['source'] == 'closed_note_domain' for e in cert['source_evidence'])


@pytest.mark.parametrize('note,description', [
    ('Huỷ vì khách nam gọi nhầm', 'ghi chú trạng thái đơn huỷ hoặc đang giao'),
    ('Huỷ', 'ghi chú tự do'),
])
def test_status_fragment_and_unbound_note_contract_do_not_close_free_text(tiny_source, note, description):
    readme = BASE + f'- **Ghi chú**: {description}\n'
    db = tiny_source('open_status_note', 'sales.csv', [{**ROWS[0], 'Ghi chú': note}], readme)
    assert source_facts.verify_source_fact('Khách nữ mua bao nhiêu tiền?', 'customer_gender',
        db_path=db, readme_text=readme, profile={})['decision'] == 'unknown'


def test_staff_friendliness_request_does_not_require_customer_ratings():
    assert source_facts.requested_source_facts('Nhân viên nào phục vụ khách thân thiện nhất?') == ['staff_rating']


def test_debt_age_groups_do_not_require_a_product_group_field():
    assert source_facts.requested_source_facts('Chia nợ theo nhóm tuổi nợ 0–7 ngày, mỗi nhóm bao nhiêu tiền?') == []


@pytest.mark.parametrize('question', [
    'Doanh thu đơn trả ví điện tử tháng trước bao nhiêu?',
    'Doanh thu don tra vi dien tu thang truoc bao nhieu?',
    'Đơn trả vi điện tử bán được bao nhiêu?',
    'Các đơn trả VÍ có doanh thu bao nhiêu?',
    'Tổng doanh thu đơn trả VietQR?',
])
def test_wallet_tender_does_not_require_return_cause(question):
    assert 'return_reason' not in source_facts.requested_source_facts(question)


@pytest.mark.parametrize('question', [
    'Có mấy món trả vì giao sai?',
    'Co may don tra lai vi mua nham?',
    'Có mấy thiết bị trả vì điện tử bị lỗi?',
    'Cho biết lý do trả hàng.',
    'Tháng trước, nguyên nhân trả hàng phổ biến nhất là gì?',
])
def test_explicit_return_cause_still_requires_source_fact(question):
    assert 'return_reason' in source_facts.requested_source_facts(question)


def test_real_return_cause_after_wallet_tender_keeps_its_own_evidence(tiny_source):
    db = tiny_source('wallet_and_return', 'sales.csv', ROWS, BASE)
    question = 'Trong các đơn trả ví điện tử, có bao nhiêu đơn trả hàng vì giao sai?'
    cert = source_facts.verify_source_fact(question, 'return_reason', db_path=db, readme_text=BASE, profile={})
    assert cert['decision'] == 'absent'
    evidence, = cert['question_evidence']
    assert evidence['text'] == question[evidence['start']:evidence['end']] == 'trả hàng vì'
