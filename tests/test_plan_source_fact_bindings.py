"""Source completeness cannot repair a false question binding; synthetic cases."""
import pytest

from src.plan.source_facts import requested_source_facts, verify_source_fact


BASE = '''# Synthetic shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
'''
ROW = {'Mã đơn': 'O1', 'Tên khách': 'Mira', 'Tên hàng': 'Blend A',
       'Số lượng': 3, 'Thành tiền': 120}


def certificate(tiny_source, question, fact, *, item='Blend A', readme=BASE, extra=None):
    db = tiny_source('binding_shop', 'sales.csv', [{**ROW, 'Tên hàng': item}], readme, extra=extra)
    return verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})


@pytest.mark.parametrize('question', [
    'Bán bao nhiêu hộp thuốc Bổ Bà Bầu?',
    'Doanh thu Bổ Bà Bầu tháng này?',
])
def test_pregnancy_words_inside_a_sales_item_do_not_request_suitability(question):
    assert 'medical_suitability' not in requested_source_facts(question)


@pytest.mark.parametrize('question', [
    'Thuốc nào phù hợp cho bà bầu?',
    'Bà bầu dùng Thuốc A được không?',
    'Thuốc A có an toàn cho phụ nữ mang thai không?',
])
def test_actual_suitability_and_safety_questions_keep_the_medical_requirement(question):
    assert 'medical_suitability' in requested_source_facts(question)


@pytest.mark.parametrize('question', [
    'Nhân viên bán hàng hỏi tổng doanh thu tháng này?',
    'Nhân viên phụ trách muốn biết tổng doanh thu tháng này?',
])
def test_an_actor_asking_about_revenue_does_not_require_the_actor_attribute(question):
    assert 'staff' not in requested_source_facts(question)


@pytest.mark.parametrize('question', [
    'Nhân viên bán hàng?',
    'Doanh thu theo nhân viên bán hàng?',
])
def test_standalone_and_explicit_staff_grouping_still_require_staff(question):
    assert 'staff' in requested_source_facts(question)


@pytest.mark.parametrize('question', [
    'Doanh thu nhóm khách nữ?',
    'Doanh thu nhóm khách hàng nam?',
])
def test_demographic_customer_cohorts_do_not_also_require_a_catalogue_customer_group(question):
    assert requested_source_facts(question) == ['customer_gender']


def test_a_literal_medical_product_cannot_get_an_absence_certificate(tiny_source):
    result = certificate(tiny_source, 'Bán bao nhiêu hộp thuốc Bổ Bà Bầu?',
                         'medical_suitability', item='Bổ Bà Bầu')
    assert result['decision'] in {'unbound', 'unknown'}, result


def test_an_incidental_staff_actor_cannot_get_an_absence_certificate(tiny_source):
    result = certificate(tiny_source, 'Nhân viên bán hàng hỏi tổng doanh thu tháng này?', 'staff')
    assert result['decision'] in {'unbound', 'unknown'}, result


@pytest.mark.parametrize('question', [
    'Bán sản phẩm Nhóm Trà được bao nhiêu tiền?',
    'Tháng này Nhóm Trà bán được bao nhiêu tiền?',
])
def test_a_source_item_name_containing_group_words_cannot_certify_missing_group(tiny_source, question):
    result = certificate(tiny_source, question, 'item_group', item='Nhóm Trà')
    assert result['decision'] in {'unbound', 'unknown'}, result


def test_a_source_item_code_containing_group_words_cannot_certify_missing_group(tiny_source):
    readme = BASE + '''## Cột trong `catalogue.csv`
- **Mã SKU**: mã hàng
- **Tên sản phẩm**: tên hàng
'''
    result = certificate(tiny_source, 'Mã Nhóm Trà bán được bao nhiêu tiền?', 'item_group',
        readme=readme, extra={'catalogue.csv': [{'Mã SKU': 'Nhóm Trà', 'Tên sản phẩm': 'Blend A'}]})
    assert result['decision'] in {'unbound', 'unknown'}, result


def test_real_clinical_predicate_outside_the_product_name_still_certifies_absence(tiny_source):
    result = certificate(tiny_source, 'Thuốc Bổ Bà Bầu có an toàn cho bà bầu không?',
                         'medical_suitability', item='Bổ Bà Bầu')
    assert result['decision'] == 'absent', result


def test_actual_missing_group_requirement_without_an_item_name_collision_remains_absent(tiny_source):
    result = certificate(tiny_source, 'Trong nhóm trà, mặt hàng nào bán nhiều nhất?', 'item_group')
    assert result['decision'] == 'absent', result


@pytest.mark.parametrize('question,fact', [
    ('Không hỏi giới tính khách hàng, chỉ hỏi tổng doanh thu?', 'customer_gender'),
    ('Nhân viên không hỏi địa chỉ khách hàng, chỉ hỏi tổng doanh thu?', 'customer_address'),
    ('Không muốn hỏi giới tính khách hàng, chỉ hỏi tổng doanh thu?', 'customer_gender'),
    ('Không cần hỏi địa chỉ khách hàng, chỉ hỏi tổng doanh thu?', 'customer_address'),
    ('Chẳng hỏi giới tính khách hàng, chỉ hỏi tổng doanh thu?', 'customer_gender'),
])
def test_reporter_mask_cannot_turn_a_negated_attribute_into_a_requirement(tiny_source, question, fact):
    assert fact not in requested_source_facts(question)
    result = certificate(tiny_source, question, fact)
    assert result['decision'] in {'unbound', 'unknown'}, result


@pytest.mark.parametrize('column,description,value,question,fact', [
    ('Tên khách', 'tên khách', 'Nữ',
     'Khách Nữ mua bao nhiêu tiền?', 'customer_gender'),
    ('Nhà cung cấp', 'nhà cung cấp', 'Uy Tín',
     'Nhà cung cấp Uy Tín nhập bao nhiêu tiền?', 'supplier_rating'),
    ('Người bán', 'nhân viên bán hàng', 'Thân Thiện Nhất',
     'Nhân viên Thân Thiện Nhất bán bao nhiêu tiền?', 'staff_rating'),
])
def test_declared_customer_supplier_and_staff_literals_remain_ambiguous(
        tiny_source, column, description, value, question, fact):
    readme = BASE if column == 'Tên khách' else BASE + f'- **{column}**: {description}\n'
    db = tiny_source('identity_literal', 'sales.csv', [{**ROW, column: value}], readme)
    result = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert result['decision'] in {'unknown', 'unbound'}, result


@pytest.mark.parametrize('question,fact,group', [
    ('Doanh thu nhóm khách Đường Lâm?', 'customer_address', 'Đường Lâm'),
    ('Nhóm khách có từ 1 đơn trở lên mua bao nhiêu tiền?', 'customer_group', None),
    ('Nhóm sản phẩm bán từ 2 hộp trở lên có doanh thu bao nhiêu?', 'item_group', None),
    ('Khách ở mức chi tiêu trên 100 đồng mua bao nhiêu tiền?', 'customer_address', None),
    ('Theo nhân viên bán hàng, tổng doanh thu tháng này là bao nhiêu?', 'staff', None),
])
def test_derived_cohorts_and_reporter_clauses_do_not_require_unrelated_fields(tiny_source, question, fact, group):
    readme = BASE
    row = ROW
    if group:
        readme += '- **Nhóm khách**: nhóm khách\n'
        row = {**ROW, 'Nhóm khách': group}
    db = tiny_source('binding_review', 'sales.csv', [row], readme)
    result = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert result['decision'] in {'unknown', 'unbound'}, result


@pytest.mark.parametrize('fact,phrase', [
    ('customer_address', 'địa chỉ khách hàng'),
    ('customer_gender', 'giới tính khách hàng'),
    ('customer_group', 'nhóm khách hàng'),
    ('payment_method', 'hình thức thanh toán'),
    ('staff', 'theo nhân viên bán hàng'),
    ('staff_rating', 'nhân viên thân thiện nhất'),
    ('cancellation_reason', 'lý do huỷ đơn'),
    ('return_reason', 'lý do trả hàng'),
    ('item_group', 'nhóm bánh'),
    ('channel', 'bán tại quầy'),
    ('order_time', 'giờ nào'),
    ('customer_rating', 'khách trung thực nhất'),
    ('supplier_rating', 'nhà cung cấp uy tín'),
    ('item_rating', 'sản phẩm ngon nhất'),
    ('medical_suitability', 'phù hợp cho bà bầu'),
])
def test_explicit_note_is_not_the_business_question(tiny_source, fact, phrase):
    db = tiny_source('incidental_review', 'sales.csv', [
        {'Mã đơn': 'O1', 'Tên khách': 'Mira', 'Tên hàng': 'Blend A', 'Số lượng': 3, 'Thành tiền': 120}
    ], BASE)
    result = verify_source_fact('Ghi chú: ' + phrase + '; tổng doanh thu là bao nhiêu?', fact,
        db_path=db, readme_text=BASE, profile={})
    assert result['decision'] in {'unknown', 'unbound'}, result


@pytest.mark.parametrize('question,fact', [
    ('Đơn O1 giao mất bao nhiêu giờ?', 'order_time'),
    ('Thời gian từ đặt hàng đến giao hàng trung bình bao nhiêu giờ?', 'order_time'),
    ('Đơn O1 giao hàng lúc mấy giờ?', 'order_time'),
    ('Theo báo cáo hình thức thanh toán, tổng doanh thu tháng này là bao nhiêu?', 'payment_method'),
    ('Theo báo cáo kênh bán, tổng doanh thu tháng này là bao nhiêu?', 'channel'),
    ('Nhân viên bán tại quầy hỏi tổng doanh thu tháng này là bao nhiêu?', 'channel'),
])
def test_duration_and_reporter_context_cannot_certify_unrelated_missing_field(tiny_source, question, fact):
    readme = BASE + '- **Ngày bán**: ngày bán\n- **Ngày giao**: ngày giao\n'
    db = tiny_source('duration_review', 'sales.csv', [
        {'Mã đơn': 'O1', 'Tên khách': 'Mira', 'Tên hàng': 'Blend A', 'Số lượng': 3,
         'Thành tiền': 120, 'Ngày bán': '2026-01-01 10:00:00', 'Ngày giao': '2026-01-01 12:00:00'}
    ], readme)
    result = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})
    assert result['decision'] in {'unknown', 'unbound'}, result


@pytest.mark.parametrize('question', [
    'Theo báo cáo tổng hợp, khách nữ mua bao nhiêu tiền?',
    'Ghi chú: báo cáo đang cập nhật; khách nữ mua bao nhiêu tiền?',
    'Nhân viên bán tại quầy hỏi khách nữ mua bao nhiêu tiền?',
])
def test_genuine_request_after_a_reporter_note_or_actor_keeps_original_offsets(tiny_source, question):
    assert 'customer_gender' in requested_source_facts(question)
    result = certificate(tiny_source, question, 'customer_gender')
    assert result['decision'] == 'absent', result
    assert result['question_evidence']
    for span in result['question_evidence']:
        assert question[span['start']:span['end']] == span['text']
        assert span['text'].lower() == 'khách nữ'


def test_actual_customer_group_with_a_street_word_remains_recorded(tiny_source):
    readme = BASE + '- **Nhóm khách**: nhóm khách\n'
    db = tiny_source('recorded_group', 'sales.csv', [{**ROW, 'Nhóm khách': 'Đường Lâm'}], readme)
    result = verify_source_fact('Doanh thu nhóm khách Đường Lâm?', 'customer_group',
        db_path=db, readme_text=readme, profile={})
    assert result['decision'] == 'present', result


def test_actual_order_clock_question_with_a_recorded_hour_remains_present(tiny_source):
    readme = BASE + '- **Giờ**: giờ đặt đơn\n'
    db = tiny_source('recorded_order_hour', 'sales.csv', [{**ROW, 'Giờ': '10:00'}], readme)
    result = verify_source_fact('Đơn O1 đặt lúc mấy giờ?', 'order_time',
        db_path=db, readme_text=readme, profile={})
    assert result['decision'] == 'present', result


def test_raw_order_datetime_cannot_certify_a_missing_order_clock(tiny_source):
    readme = BASE + '- **Ngày bán**: ngày bán\n'
    db = tiny_source('raw_order_datetime', 'sales.csv', [
        {**ROW, 'Ngày bán': '2026-01-01 10:00:00'}
    ], readme)
    result = verify_source_fact('Khách thường mua lúc mấy giờ?', 'order_time',
        db_path=db, readme_text=readme, profile={})
    assert result['decision'] == 'unknown', result
    assert result['reason'] == 'raw_order_date_may_include_clock_values'
