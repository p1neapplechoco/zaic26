"""Original-request proof for registrations; source-only, fictional identities."""
import pytest
from src.plan.source_facts import requested_source_facts,verify_source_fact

QUESTION='Tháng 6/2034 có bao nhiêu khách đăng ký thành viên mới?'


def make_source(tiny_source,rows,*,negative=False,opaque=False,missing=False):
    text='''# Fictional member source
## File
- `Members.csv` (csv)
'''+('- `Missing.csv` (csv)\n' if missing else '')+'''## Cột trong `Members.csv`
- **customer_id**: mã khách
- **customer_name**: tên khách
- **registered_at**: ngày đăng ký thành viên
'''+(' - **Note**: thông tin khác tự do\n' if opaque else '')
    if negative:text+='\nDữ liệu không ghi ngày đăng ký thành viên.\n'
    db=tiny_source('registration_proof','Members.csv',rows,text)
    return db,text


def certificate(db,text):return verify_source_fact(QUESTION,'member_registration',db_path=db,readme_text=text,profile={})


@pytest.mark.parametrize('text',[
    QUESTION,'Có bao nhiêu khách thành viên mới trong tháng này?',
])
def test_explicit_registration_requirement_binds_original_request(text):
    assert 'member_registration' in requested_source_facts(text)


@pytest.mark.parametrize('text',[
    'Có bao nhiêu khách mới mua lần đầu?',
    'Không hỏi ngày đăng ký thành viên.',
    'Có bao nhiêu thuốc mới đăng ký?',
    'Ngày đăng ký thành viên là gì?',
])
def test_other_new_customers_products_or_negated_facts_are_not_registrations(text):
    assert 'member_registration' not in requested_source_facts(text)


def test_raw_registration_field_overrides_negative_claim(tiny_source):
    db,text=make_source(tiny_source,[dict(customer_id='M1',registered_at='2034-06-02')],negative=True)
    assert certificate(db,text)['decision']=='present'


@pytest.mark.parametrize('negative',[False,True])
def test_all_blank_recorded_dates_never_certify_absence(tiny_source,negative):
    db,text=make_source(tiny_source,[dict(customer_id='M1',registered_at=None)],negative=negative)
    assert certificate(db,text)['decision']=='unknown'


def test_explicit_global_nonrecording_needs_complete_closed_inventory(tiny_source):
    db,text=make_source(tiny_source,[dict(customer_id='M1')],negative=True)
    cert=certificate(db,text)
    assert cert['decision']=='absent',cert
    assert cert['reason']=='explicit_global_absence_with_complete_readable_inventory'


def test_missing_field_without_explicit_global_negative_stays_unknown(tiny_source):
    db,text=make_source(tiny_source,[dict(customer_id='M1')])
    assert certificate(db,text)['decision']=='unknown'


@pytest.mark.parametrize('mode',['opaque','missing'])
def test_incomplete_or_opaque_source_blocks_registration_absence(tiny_source,mode):
    row=dict(customer_id='M1')
    if mode=='opaque':row['Note']='Aster might have another ledger.'
    db,text=make_source(tiny_source,[row],negative=True,**{mode:True})
    assert certificate(db,text)['decision']=='unknown'


def test_fact_mention_inside_literal_identity_is_not_an_absence_request(tiny_source):
    db,text=make_source(tiny_source,[dict(customer_id='M1',customer_name='Khách thành viên mới')],negative=True)
    cert=verify_source_fact('Doanh thu của khách Khách thành viên mới là bao nhiêu?','member_registration',db_path=db,readme_text=text,profile={})
    assert cert['decision']=='unbound',cert


@pytest.mark.parametrize('question',[
    'Có bao nhiêu khách đăng ký nhận ưu đãi?',
    'Thành viên đăng ký chương trình nào?',
    'Khách đăng ký dịch vụ nào?',
])
def test_other_registration_targets_are_not_member_registration_dates(question):
    assert 'member_registration' not in requested_source_facts(question)


def test_documented_new_member_indicator_blocks_date_absence_even_under_coarse_role(tiny_source):
    text='''# Fictional indicator
## File
- `Members.csv` (csv)
## Cột trong `Members.csv`
- **customer_id**: mã khách
- **active**: cờ thành viên mới trong tháng
Dữ liệu không ghi ngày đăng ký thành viên.
'''
    db=tiny_source('newness_indicator','Members.csv',[dict(customer_id='M1',active=True)],text)
    assert verify_source_fact(QUESTION,'member_registration',db_path=db,readme_text=text,profile={})['decision']!='absent'


@pytest.mark.parametrize('question',[
    'Có bao nhiêu khách thành viên mới năm trước? Giờ tính doanh thu tháng này?',
    'Sếp hỏi: "Có bao nhiêu khách thành viên mới?". Giờ cho tôi doanh thu.',
    'Hãy giải thích cụm từ "bao nhiêu thành viên mới".',
    'Năm trước sếp hỏi số thành viên mới nhưng tôi muốn biết doanh thu.',
])
def test_old_questions_quoted_meta_and_contrast_are_not_current_registration_requests(question):
    assert 'member_registration' not in requested_source_facts(question)


@pytest.mark.parametrize('question',[
    'Máy Thành viên mới giá bao nhiêu?',
    'Sổ Thành viên mới ở đâu?',
])
def test_folded_machine_or_book_nouns_are_not_count_quantifiers(question):
    assert 'member_registration' not in requested_source_facts(question)


@pytest.mark.parametrize('question',[
    'Cho biết tổng số thành viên mới trong tháng này.',
    'Số lượng thành viên mới trong tháng này là bao nhiêu?',
])
def test_explicit_multiword_count_phrases_bind_registration_population(question):
    assert 'member_registration' in requested_source_facts(question)


@pytest.mark.parametrize('question',[
    'Số lượng thành viên mới là tên cột nào?',
    'Tổng số thành viên mới được cập nhật ở đâu?',
    'Vì sao tổng số thành viên mới thay đổi?',
    'Có phải tổng số thành viên mới lớn hơn 300?',
    'Có bao nhiêu khách thành viên mới, doanh thu tháng này bao nhiêu?',
    'Đếm tổng số thành viên mới rồi tính doanh thu.',
])
def test_first_count_surface_withholds_meta_location_causal_yesno_and_compound_requests(question):
    assert 'member_registration' not in requested_source_facts(question)


@pytest.mark.parametrize('question',[
    'Số lượng thành viên mới là tên cột nào?',
    'Tổng số thành viên mới được cập nhật ở đâu?',
])
def test_nonpopulation_request_never_receives_registration_absence_certificate(tiny_source,question):
    db,text=make_source(tiny_source,[dict(customer_id='M1')],negative=True)
    cert=verify_source_fact(question,'member_registration',db_path=db,readme_text=text,profile={})
    assert cert['decision']=='unbound',cert


@pytest.mark.parametrize('question',[
    'Đếm tổng số thành viên mới trong tháng này.',
    'Tháng 6 năm 2034, có bao nhiêu khách đăng ký thành viên mới?',
    'Trong tháng này, số lượng thành viên mới là bao nhiêu?',
])
def test_single_count_directives_and_cardinals_with_bounded_temporal_residue_bind(question):
    assert 'member_registration' in requested_source_facts(question)
