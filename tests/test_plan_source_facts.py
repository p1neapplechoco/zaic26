"""Source certificates require real readable raw inventory, not model assertions."""
import importlib

import pytest

BASE = '''# Shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Thành tiền**: thành tiền sau giảm
'''
ROWS = [{"Mã đơn": "A", "Tên khách": "Mira", "Thành tiền": "10"}]


def verify(question, fact, **kwargs):
    # An assertion (rather than collection failure) records the missing feature in RED.
    module = importlib.import_module("src.plan.source_facts")
    return module.verify_source_fact(question, fact, **kwargs)


@pytest.mark.parametrize("fact,label", [
    ("customer_address", "địa chỉ khách hàng"), ("customer_gender", "giới tính khách hàng"),
    ("customer_group", "nhóm khách hàng"), ("payment_method", "hình thức thanh toán"),
    ("staff", "nhân viên bán hàng"), ("staff_rating", "đánh giá nhân viên"),
    ("cancellation_reason", "lý do hủy đơn"),
])
def test_explicit_absence_requires_independent_question_binding(tiny_source, fact, label):
    readme = BASE + f"\nDữ liệu không ghi {label}.\n"
    db = tiny_source("facts", "sales.csv", ROWS, readme)
    result = verify(f"Cho biết {label}?", fact, db_path=db, readme_text=readme, profile={})
    assert result["decision"] == "absent"
    assert result["question_evidence"] and result["source_evidence"]
    assert verify("Tổng doanh thu?", fact, db_path=db, readme_text=readme, profile={})["decision"] == "unbound"


@pytest.mark.parametrize("column,value", [("Địa chỉ", "12 Main"), ("customer_address", "12 Main")])
def test_recorded_field_contradicts_explicit_absence(tiny_source, column, value):
    readme = BASE + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("facts", "sales.csv", [{**ROWS[0], column: value}], readme)
    result = verify("Địa chỉ khách hàng?", "customer_address", db_path=db, readme_text=readme, profile={"fields": []})
    assert result["decision"] == "present"


@pytest.mark.parametrize("change", ["omission", "free_text", "undeclared_column", "missing_source", "source_error", "missing_db", "stale_readme"])
def test_incomplete_or_unproven_sources_stay_unknown(tiny_source, change):
    readme = BASE + ("" if change == "omission" else "\nDữ liệu không ghi địa chỉ khách hàng.\n")
    if change == "missing_source":
        readme += "\n## Cột trong `customers.csv`\n- **Địa chỉ**: địa chỉ\n"
    rows = [{**ROWS[0], **({"Ghi chú": "khách sống ở 12 Main"} if change == "free_text" else
                              {"mystery": "12 Main"} if change == "undeclared_column" else {})}]
    db = tiny_source("facts", "sales.csv", rows, readme)
    profile = {"source_errors": [{"error": "unreadable"}]} if change == "source_error" else {}
    if change == "missing_db":
        db = db.with_name("missing.duckdb")
    if change == "stale_readme":
        readme += "\nChanged source contract.\n"
    result = verify("Địa chỉ khách hàng?", "customer_address", db_path=db, readme_text=readme, profile=profile)
    assert result["decision"] == "unknown"


def test_negated_fact_in_question_is_not_a_request(tiny_source):
    readme = BASE + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("facts", "sales.csv", ROWS, readme)
    assert verify("Không cần địa chỉ khách hàng, cho biết doanh thu.", "customer_address",
                  db_path=db, readme_text=readme, profile={})["decision"] == "unbound"


@pytest.mark.parametrize("question", ["Địa chỉ khách hàng không quan trọng, doanh thu là bao nhiêu?",
                                     "Ghi chú nhắc đến địa chỉ khách hàng; cho biết doanh thu."])
def test_incidental_fact_mention_does_not_establish_requested_fact(tiny_source, question):
    readme = BASE + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("facts", "sales.csv", ROWS, readme)
    assert verify(question, "customer_address", db_path=db, readme_text=readme, profile={})["decision"] == "unbound"


@pytest.mark.parametrize("column", ["_customer_address", "customer__address"])
def test_unusual_raw_column_names_cannot_be_hidden_from_presence_check(tiny_source, column):
    readme = BASE + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("facts", "sales.csv", [{**ROWS[0], column: "12 Main"}], readme)
    assert verify("Địa chỉ khách hàng?", "customer_address", db_path=db, readme_text=readme, profile={})["decision"] != "absent"


@pytest.mark.parametrize("fact,label", [
    ("customer_address", "địa chỉ khách hàng"), ("customer_gender", "giới tính khách hàng"),
    ("customer_group", "nhóm khách hàng"), ("payment_method", "hình thức thanh toán"),
    ("staff", "nhân viên bán hàng"), ("staff_rating", "đánh giá nhân viên"),
    ("cancellation_reason", "lý do hủy đơn"),
])
def test_fact_documented_inside_another_column_blocks_global_absence(tiny_source, fact, label):
    readme = BASE.replace("**Tên khách**: tên khách", f"**Tên khách**: tên khách và {label}, ghi chung")
    readme += f"\nDữ liệu không ghi {label}.\n"
    db = tiny_source("facts", "sales.csv", [{**ROWS[0], "Tên khách": "Mira, 12 Main St"}], readme)
    result = verify(f"Cho biết {label}?", fact, db_path=db, readme_text=readme, profile={})
    assert result["decision"] in {"unknown", "present"}


def test_documented_open_text_inside_named_column_blocks_absence(tiny_source):
    readme = BASE.replace("**Tên khách**: tên khách", "**Tên khách**: tên khách và thông tin khác, ghi chung")
    readme += "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("facts", "sales.csv", [{**ROWS[0], "Tên khách": "Mira, 12 Main St"}], readme)
    assert verify("Địa chỉ khách hàng?", "customer_address", db_path=db, readme_text=readme, profile={})["decision"] == "unknown"


@pytest.mark.parametrize("column", ["customer_name", "Khách hàng"])
def test_recognized_but_undocumented_raw_column_cannot_prove_absence(tiny_source, column):
    readme = BASE.replace("- **Tên khách**: tên khách\n", "") + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    row = {key: value for key, value in ROWS[0].items() if key != "Tên khách"}
    db = tiny_source("facts", "sales.csv", [{**row, column: "Mira, 12 Main St"}], readme)
    assert verify("Địa chỉ khách hàng?", "customer_address", db_path=db, readme_text=readme, profile={})["decision"] == "unknown"
