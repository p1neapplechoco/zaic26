"""Fictional source inventories: only fully classified raw values prove absence."""
import pytest

from src.plan.source_facts import verify_source_fact


BASE = '''# Fictional stationer
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Tên hàng**: tên hàng
- **Thành tiền**: thành tiền sau giảm
'''
ROW = {"Mã đơn": "R7", "Tên khách": "Vela", "Tên hàng": "Giấy Sao", "Thành tiền": 170000}
DEBT_DESCRIPTION = "ghi chú thanh toán của đơn: khách còn nợ, đã đưa hoặc còn thiếu bao nhiêu"


def certificate(tiny_source, question, fact, *, notes=None, description=DEBT_DESCRIPTION, rows=None):
    readme = BASE
    if notes is not None:
        readme += f"- **Ghi chú**: {description}\n"
        rows = [{**ROW, "Mã đơn": f"R{i}", "Ghi chú": note} for i, note in enumerate(notes)]
    db = tiny_source("fictional_absence", "sales.csv", rows or [ROW], readme)
    return verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})


@pytest.mark.parametrize("question,fact", [
    ("Khách nữ mua bao nhiêu tiền?", "customer_gender"),
    ("Nhân viên nào thân thiện nhất?", "staff_rating"),
    ("Khách trung thực nhất là ai?", "customer_rating"),
    ("Có mấy đơn trả lại vì giao sai?", "return_reason"),
])
def test_complete_payment_clauses_close_a_declared_debt_note_domain(tiny_source, question, fact):
    # Fails if classified debt notes still make the complete inventory opaque.
    result = certificate(tiny_source, question, fact, notes=[
        "ghi nợ 47k, đã trả đủ", "nợ 91 nghìn, khách ck đủ rồi",
        "khách đưa trước 15.000đ, còn thiếu 32.000đ", "ck 11k, thiếu lại 36k",
        "đưa trước 22k, còn lại ghi sổ", "trả 19k, nợ 28k",
        "chưa trả, ghi nợ 47k", "nợ cả đơn", "ghi sổ, khách trả hết rồi",
    ])
    assert result["decision"] == "absent", result
    assert any(e["source"] == "closed_note_domain" and "debt" in e["contract"]
               for e in result["source_evidence"])


@pytest.mark.parametrize("note", [
    "nợ 47k, nhân viên rất thân thiện", "nợ 47k, khách nữ",
    "khách ck đủ rồi; địa chỉ 18 Hoa Sao", "nợ 47k, hủy vì giao sai",
    "ghi nợ 47k, khách đánh giá giấy tốt", "không nợ 47k",
    "ghi nợ -47k", "ghi nợ NaNk", "nợ 47k, đã trả đủ nhưng khách khó tính",
    "nợ 47k,", "nợ 47k; ;đã trả đủ", "nợ 47.12.3k", "nợ " + "9" * 400 + "k",
])
def test_one_unclassified_or_negated_clause_keeps_debt_notes_open(tiny_source, note):
    result = certificate(tiny_source, "Nhân viên nào thân thiện nhất?", "staff_rating",
                         notes=["ghi nợ 23k, đã trả đủ", note])
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("description", ["ghi chú tự do", "ghi chú", "mã khách và thông tin khác"])
def test_payment_looking_text_cannot_supply_its_own_source_contract(tiny_source, description):
    result = certificate(tiny_source, "Khách nữ mua bao nhiêu tiền?", "customer_gender",
                         notes=["ghi nợ 47k, đã trả đủ"], description=description)
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("question,fact,column,description,value", [
    ("Khách nữ mua bao nhiêu tiền?", "customer_gender", "Giới tính", "giới tính khách hàng", "Nữ"),
    ("Trong số khách hàng, ai khó tính nhất?", "customer_rating", "Đánh giá khách hàng",
     "đánh giá khách hàng", 4),
    ("Thuốc A có an toàn cho bà bầu không?", "medical_suitability", "Chỉ định thai kỳ",
     "chỉ định thai kỳ", "theo chỉ định bác sĩ"),
])
def test_closed_debt_notes_cannot_hide_a_recorded_attribute(
        tiny_source, question, fact, column, description, value):
    readme = BASE + f"- **Ghi chú**: {DEBT_DESCRIPTION}\n- **{column}**: {description}\n"
    db = tiny_source("recorded_absence_guard", "sales.csv", [
        {**ROW, "Ghi chú": "ghi nợ 47k, đã trả đủ", column: value}], readme)
    result = verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={"fields": []})
    assert result["decision"] == "present", result


@pytest.mark.parametrize("question", [
    "Tháng 4/2041, trong các khách hàng, ai khó tính nhất?",
    "Trong số khách hàng, người nào trung thực nhất?",
    "Ai thân thiện nhất trong số khách hàng?",
])
def test_reversed_customer_cohort_question_keeps_complete_original_rating_proof(tiny_source, question):
    result = certificate(tiny_source, question, "customer_rating")
    assert result["decision"] == "absent", result
    assert result.get("question_matches") is True
    for key in ("question_evidence", "request_evidence"):
        assert result[key]
        assert all(question[e["start"]:e["end"]] == e["text"] for e in result[key])


@pytest.mark.parametrize("question", [
    '"Trong các khách hàng, ai khó tính nhất" là tên báo cáo nào?',
    "Trong các khách hàng, ai khó tính nhất tính theo doanh thu?",
    "Trong các khách hàng, ai khó tính nhất và mua bao nhiêu tiền?",
    "Trong các khách hàng đã gửi báo cáo, ai khó tính nhất?",
    "Không hỏi trong các khách hàng ai khó tính nhất, chỉ tính doanh thu?",
    "Ghi chú: trong các khách hàng, ai khó tính nhất; tổng doanh thu bao nhiêu?",
])
def test_reversed_rating_metadata_quantitative_definitions_and_other_requests_stay_unbound(tiny_source, question):
    result = certificate(tiny_source, question, "customer_rating")
    assert result["decision"] in {"unknown", "unbound"}, result
    assert result.get("question_matches") is not True


def test_reversed_customer_rating_cannot_mask_a_literal_source_name(tiny_source):
    result = certificate(tiny_source, "Trong các khách hàng, ai Khó Tính Nhất?", "customer_rating",
                         rows=[{**ROW, "Tên khách": "Khó Tính Nhất"}])
    assert result["decision"] in {"unknown", "unbound"}, result
    assert result.get("question_matches") is not True


@pytest.mark.parametrize("name,question,want", [
    ("Trà", "Có mấy đơn khách trả lại vì giao sai?", "absent"),
    ("Trả", "Có mấy đơn khách trả lại vì giao sai?", "unbound"),
    ("Trà", "Co may don khach tra lai vi giao sai?", "unbound"),
    ("Khach Trà", "Có mấy đơn khách trả lại vì giao sai?", "absent"),
    ("Khách Tra", "Có mấy đơn khách trả lại vì giao sai?", "unbound"),
])
def test_explicit_conflicting_diacritics_do_not_prove_literal_item_identity(tiny_source, name, question, want):
    result = certificate(tiny_source, question, "return_reason", rows=[{**ROW, "Tên hàng": name}])
    assert result["decision"] == want, result


@pytest.mark.parametrize("name,question,want", [
    ("Nú", "Khách nữ mua bao nhiêu tiền?", "absent"),
    ("Nữ", "Khách nữ mua bao nhiêu tiền?", "unbound"),
    ("Nữ", "Khach nu mua bao nhieu tien?", "unbound"),
    ("Nu", "Khách nữ mua bao nhiêu tiền?", "unbound"),
])
def test_gender_words_preserve_exact_and_ascii_customer_identity_safeguards(tiny_source, name, question, want):
    result = certificate(tiny_source, question, "customer_gender", rows=[{**ROW, "Tên khách": name}])
    assert result["decision"] == want, result


@pytest.mark.parametrize("creator", ["operator_41", "admin.7"])
def test_creator_account_identifiers_close_known_export_metadata(tiny_source, creator):
    result = certificate(tiny_source, "Khách thân thiện nhất tháng 4/2041 là ai?", "customer_rating",
                         rows=[{**ROW, "Người tạo": creator}])
    assert result["decision"] == "absent", result
    assert any(e["source"] == "closed_column_contract" and e["role"] == "creator"
               for e in result["source_evidence"])


@pytest.mark.parametrize("creator", ["khách nữ", "đánh giá 5 sao", "operator_41, khách khó tính"])
def test_mixed_creator_metadata_keeps_the_inventory_open(tiny_source, creator):
    result = certificate(tiny_source, "Khách thân thiện nhất là ai?", "customer_rating",
                         rows=[{**ROW, "Người tạo": creator}])
    assert result["decision"] == "unknown", result
