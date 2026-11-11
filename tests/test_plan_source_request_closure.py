"""Fictional requests and raw inventories; no competition rows or model calls."""
import pytest

from src.plan.source_facts import requested_source_facts, verify_source_fact


BASE = '''# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Thành tiền**: thành tiền sau giảm
'''
ROW = {"Mã đơn": "O7", "Tên khách": "Mira", "Thành tiền": 70}


def cert(tiny_source, question, fact, *, row=None, readme=BASE, extra=None):
    db = tiny_source("fictional_request", "sales.csv", [ROW if row is None else row], readme, extra=extra)
    return verify_source_fact(question, fact, db_path=db, readme_text=readme, profile={})


@pytest.mark.parametrize("question,fact", [
    ("Nhân viên nào có tay nghề cao nhất?", "staff_rating"),
    ("Ai là người lành nghề nhất trong đội nhân viên?", "staff_rating"),
    ("Thợ nào giỏi nghề nhất?", "staff_rating"),
    ("Người thành thạo nhất trong số thợ là ai?", "staff_rating"),
    ("Doanh thu các đơn trả bằng COD là bao nhiêu?", "payment_method"),
    ("Đơn thanh toán bằng ví điện tử có doanh thu bao nhiêu?", "payment_method"),
    ("Các đơn trả bằng tiền mặt và chuyển khoản mua bao nhiêu tiền?", "payment_method"),
    ("Dùng số liệu để tìm thợ lành nghề nhất?", "staff_rating"),
    ("Dùng báo cáo để so sánh các đơn trả bằng tiền mặt?", "payment_method"),
    ("Không xét khách nữ, tổng doanh thu các khách còn lại là bao nhiêu?", "customer_gender"),
    ("Không xét các đơn hủy vì giao trễ, tổng doanh thu còn lại là bao nhiêu?", "cancellation_reason"),
    ("Doanh thu đơn trả bằng COD trên 1.000,5 đồng là bao nhiêu?", "payment_method"),
])
def test_requested_attribute_is_bound_to_existing_fact(tiny_source, question, fact):
    assert requested_source_facts(question) == [fact]
    result = cert(tiny_source, question, fact)
    assert result["decision"] == "absent", result
    assert all(question[e["start"]:e["end"]] == e["text"] for e in result["question_evidence"])


@pytest.mark.parametrize("question", [
    "Hãy cho biết nhân viên nào đã gửi báo cáo và thân thiện nhất.",
    "Trong số nhân viên đã gửi báo cáo, hãy chỉ ra ai thân thiện nhất.",
    "Thợ lành nghề nhất đã gửi báo cáo là ai.",
    "Nhân viên thân thiện nhất đã gửi báo cáo. Doanh thu của nhân viên đó là bao nhiêu?",
    "Nhân viên thân thiện nhất đã gửi báo cáo. Hãy cho biết doanh thu của người đó.",
])
def test_relative_or_compound_rating_candidate_withholds_complete_request_proof(tiny_source, question):
    # A candidate may need ratings; the first bounded binder does not prove these
    # relative/reporting/compound frames and cannot authorize absence from them.
    assert requested_source_facts(question) == ["staff_rating"]
    result = cert(tiny_source, question, "staff_rating")
    assert result["decision"] == "unbound" and result.get("question_matches") is False


@pytest.mark.parametrize("question", [
    "Không cần biết nhân viên nào tay nghề cao nhất, chỉ hỏi doanh thu?",
    "Nhân viên lành nghề hỏi tổng doanh thu?",
    "Theo báo cáo nhân viên tay nghề cao nhất, tổng doanh thu?",
    "Ghi chú: đơn trả bằng COD; tổng doanh thu là bao nhiêu?",
    "Không hỏi các đơn trả bằng COD, chỉ hỏi tổng doanh thu?",
    "Sản phẩm COD bán bao nhiêu tiền?",
    "Ví điện tử có bao nhiêu sản phẩm?",
    "Không xét việc trả bằng tiền mặt, tổng doanh thu tháng này là bao nhiêu?",
    "Đừng so sánh thợ lành nghề nhất; chỉ tính tổng doanh thu tháng này.",
    "Nhân viên lành nghề nhất vừa gửi báo cáo. Tổng doanh thu tháng này là bao nhiêu?",
    "Tôi đã chọn thợ lành nghề nhất để gửi báo cáo. Tổng doanh thu tháng này là bao nhiêu?",
    "Các đơn trả bằng COD đã được kiểm tra. Tổng doanh thu tháng này là bao nhiêu?",
])
def test_incidental_or_negated_language_does_not_request_a_fact(question):
    assert requested_source_facts(question) == []


@pytest.mark.parametrize("role", ["nhân viên", "thợ"])
def test_customer_evaluation_does_not_change_subject_when_staff_is_mentioned(role):
    assert requested_source_facts("Khách hàng nào thân thiện nhất với " + role + "?") == ["customer_rating"]


def test_exclusion_does_not_mask_a_genuine_attribute_request_in_the_next_clause():
    assert requested_source_facts("Không xét việc trả bằng tiền mặt; khách nữ mua bao nhiêu tiền?") == ["customer_gender"]


@pytest.mark.parametrize("column,value,question,fact", [
    ("Tên hàng", "Trả Bằng COD", "Sản phẩm Trả Bằng COD bán bao nhiêu tiền?", "payment_method"),
    ("Người bán", "Tay Nghề Cao Nhất", "Nhân viên Tay Nghề Cao Nhất bán bao nhiêu tiền?", "staff_rating"),
])
def test_literal_source_names_cannot_become_absence_requests(tiny_source, column, value, question, fact):
    description = "tên hàng" if column == "Tên hàng" else "nhân viên bán hàng"
    result = cert(tiny_source, question, fact, row={**ROW, column: value},
                  readme=BASE + f"- **{column}**: {description}\n")
    assert result["decision"] in {"unbound", "unknown"}, result


@pytest.mark.parametrize("date", ["2026-02-04", "2026-02-04T12:30:00"])
def test_typed_header_roles_close_columns_when_free_form_names_are_documented(tiny_source, date):
    readme = "# Fictional POS\n## Cột trong `sales.csv`\n- **Khách hàng**: tên khách\n"
    result = cert(tiny_source, "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address",
                  row={"Mã hóa đơn": "O7", "Khách hàng": "Mira", "Thành tiền": 70,
                       "Thời gian": date, "Trạng thái": "Hoàn thành", "Điện thoại": "0901234567"}, readme=readme)
    assert result["decision"] == "absent", result
    assert any(e["source"] == "closed_column_contract" for e in result["source_evidence"])


def test_catalogue_metadata_is_validated_before_closing_an_inventory(tiny_source):
    readme = BASE + "## Cột trong `catalogue.csv`\n- **Tên hàng**: tên hàng\n"
    catalogue = {"Mã hàng": "P7", "Tên hàng": "Blend A", "Mã barcode": "8931234567890",
                 "Tồn lớn nhất": 80, "Tồn nhỏ nhất": 0, "Loại hàng hóa": "Hàng hóa",
                 "Được bán trực tiếp": 1, "Đang kinh doanh": True}
    result = cert(tiny_source, "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address",
                  readme=readme, extra={"catalogue.csv": [catalogue]})
    assert result["decision"] == "absent", result


@pytest.mark.parametrize("kind", ["Cá nhân", "Doanh nghiệp"])
def test_legal_customer_type_and_numeric_points_do_not_supply_a_loyalty_group(tiny_source, kind):
    readme = BASE + "## Cột trong `customers.csv`\n- **Tên khách hàng**: tên khách\n"
    customer = {"Mã khách hàng": "C7", "Tên khách hàng": "Mira", "Loại hình khách": kind,
                "Tổng điểm": 12, "Điểm tích lũy": 4, "Ngày sinh": "1995-05-02", "Mã số thuế": "0123456789"}
    result = cert(tiny_source, "Doanh thu nhóm khách thân thiết?", "customer_group",
                  readme=readme, extra={"customers.csv": [customer]})
    assert result["decision"] == "absent", result


@pytest.mark.parametrize("field,value", [
    ("Mã barcode", "8 Hoa Mộc"), ("Tồn lớn nhất", "đánh giá 5 sao"),
    ("Được bán trực tiếp", "tuỳ ý"), ("Loại hàng hóa", "tay nghề cao"),
])
def test_mislabeled_catalogue_values_keep_the_source_unknown(tiny_source, field, value):
    readme = BASE + "## Cột trong `catalogue.csv`\n- **Tên hàng**: tên hàng\n"
    result = cert(tiny_source, "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address",
                  readme=readme, extra={"catalogue.csv": [{"Mã hàng": "P7", "Tên hàng": "Blend A", field: value}]})
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("field,value", [
    ("Loại hình khách", "thân thiết"), ("Ngày sinh", "địa chỉ 8 Hoa Mộc"),
    ("Tổng điểm", "nhân viên giỏi"), ("Tổng điểm", "12đ"), ("Mã số thuế", "một ghi chú khác"),
])
def test_customer_metadata_cannot_hide_other_attributes(tiny_source, field, value):
    readme = BASE + "## Cột trong `customers.csv`\n- **Tên khách hàng**: tên khách\n"
    result = cert(tiny_source, "Doanh thu nhóm khách thân thiết?", "customer_group",
                  readme=readme, extra={"customers.csv": [{"Mã khách hàng": "C7", "Tên khách hàng": "Mira", field: value}]})
    assert result["decision"] == "unknown", result


def test_every_metadata_value_must_satisfy_the_contract(tiny_source):
    readme = BASE + "## Cột trong `customers.csv`\n- **Tên khách hàng**: tên khách\n"
    result = cert(tiny_source, "Doanh thu nhóm khách thân thiết?", "customer_group", readme=readme,
                  extra={"customers.csv": [
                      {"Mã khách hàng": "C7", "Tên khách hàng": "Mira", "Loại hình khách": "Cá nhân"},
                      {"Mã khách hàng": "C8", "Tên khách hàng": "Aster", "Loại hình khách": "thân thiết"},
                  ]})
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("field,value", [("mystery", 5), ("Ghi chú", "có thể ghi thuộc tính khác")])
def test_known_roles_do_not_close_a_populated_mystery_or_free_text_column(tiny_source, field, value):
    readme = "# Fictional POS\n## Cột trong `sales.csv`\n- **Khách hàng**: tên khách\n"
    result = cert(tiny_source, "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address",
                  row={"Mã hóa đơn": "O7", "Khách hàng": "Mira", "Thành tiền": 70, field: value}, readme=readme)
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("question,fact,column,value", [
    ("Nhân viên nào tay nghề cao nhất?", "staff_rating", "Tay nghề", 4),
    ("Đơn trả bằng COD có doanh thu bao nhiêu?", "payment_method", "Phương thức thanh toán", "COD"),
    ("Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address", "Địa chỉ", "8 Hoa Mộc"),
])
def test_a_recorded_requested_fact_overrides_any_absence_claim(tiny_source, question, fact, column, value):
    result = cert(tiny_source, question, fact, row={**ROW, column: value})
    assert result["decision"] == "present", result


@pytest.mark.parametrize("value", ["Hủy vì giao trễ", "Mira; địa chỉ 8 Hoa Mộc"])
def test_a_known_role_does_not_close_mixed_content(tiny_source, value):
    readme = "# Fictional POS\n## File\n- `sales.csv` (csv)\n"
    column = "Trạng thái" if value.startswith("Hủy") else "Khách hàng"
    result = cert(tiny_source, "Có mấy đơn hủy vì giao trễ?", "cancellation_reason",
                  row={"Mã hóa đơn": "O7", "Khách hàng": "Mira", "Thành tiền": 70, column: value}, readme=readme)
    assert result["decision"] == "unknown", result


@pytest.mark.parametrize("column,value,question,fact", [
    ("Khách hàng", "Mira (nữ)", "Khách nữ mua bao nhiêu tiền?", "customer_gender"),
    ("Khách hàng", "Mira (đường Hoa Mộc)", "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address"),
    ("Người bán", "Mira (thân thiện nhất)", "Nhân viên nào thân thiện nhất?", "staff_rating"),
    ("Khách hàng", "Mira - nữ", "Khách nữ mua bao nhiêu tiền?", "customer_gender"),
    ("Khách hàng", "Mira - đường Hoa Mộc", "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address"),
    ("Người bán", "Mira - thân thiện nhất", "Nhân viên nào thân thiện nhất?", "staff_rating"),
    ("Kênh bán", "hủy vì giao trễ", "Có mấy đơn hủy vì giao trễ?", "cancellation_reason"),
    ("Thời gian", "2026-02-04; địa chỉ 8 Hoa Mộc", "Khách ở đường Hoa Mộc mua bao nhiêu tiền?", "customer_address"),
    ("Thời gian", "2026-02-04 hủy vì giao trễ", "Có mấy đơn hủy vì giao trễ?", "cancellation_reason"),
])
def test_role_headers_cannot_close_annotations_or_date_suffixes(tiny_source, column, value, question, fact):
    readme = "# Fictional POS\n## Cột trong `sales.csv`\n- **Mã hóa đơn**: mã đơn\n- **Thành tiền**: thành tiền sau giảm\n"
    if column != "Khách hàng":
        readme += "- **Khách hàng**: tên khách\n"
    result = cert(tiny_source, question, fact,
                  row={"Mã hóa đơn": "O7", "Khách hàng": "Mira", "Thành tiền": 70, column: value}, readme=readme)
    assert result["decision"] == "unknown", result


def test_an_undocumented_free_form_name_stays_unknown_even_without_punctuation(tiny_source):
    readme = "# Fictional POS\n## File\n- `sales.csv` (csv)\n"
    result = cert(tiny_source, "Khách nữ mua bao nhiêu tiền?", "customer_gender",
                  row={"Mã hóa đơn": "O7", "Khách hàng": "Mira nữ", "Thành tiền": 70}, readme=readme)
    assert result["decision"] == "unknown", result
