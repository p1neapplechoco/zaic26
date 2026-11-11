import json
from pathlib import Path

import pytest

from src.plan import rules
from src.plan.rules import MEASURE_RULES, changed_refs, enabled_measures, freeze, hashes, parse_rulebook
from src.plan.schema import ENABLED_MEASURES

IMPORT = {"import_total", "import_qty", "avg_import_price", "import_count"}

TRAIN = Path("data/train/rulebook.md").read_text(encoding="utf-8")
# the "Nhà cung cấp chính" row exists only in the public rulebook
TRAIN_EXTENDED = {"delivered_qty", "delivery_orders", "expiring_items", "expiring_lots", "expiring_value", "nearest_expiry", "net_profit", "price_effect", "price_change_date", "avg_unit_revenue"}
TRAIN_ENABLED = ENABLED_MEASURES - {"import_count"} | TRAIN_EXTENDED


def test_train_rulebook_enables_all_enabled_measures():
    assert enabled_measures(TRAIN) == TRAIN_ENABLED


def test_edited_row_disables_dependents():
    edited = TRAIN.replace("đơn **không huỷ** và **không trả hàng**", "đơn **không huỷ**")
    assert "revenue" not in enabled_measures(edited)
    assert "cancel_rate" in enabled_measures(edited)
    assert any("Đơn tính vào doanh thu" in r for r in changed_refs(edited))


def test_measure_rules_cover_exactly_enabled_measures():
    from src.plan.compiler_relations import EXTENDED
    assert set(MEASURE_RULES) == ENABLED_MEASURES | EXTENDED


def test_edited_gross_profit_row_disables_only_gross_profit():
    edited = TRAIN.replace("Không tự tính lại giá vốn từ phiếu nhập hay từ lô", "Tính lại giá vốn từ phiếu nhập")
    assert edited != TRAIN
    assert enabled_measures(edited) == TRAIN_ENABLED - {"gross_profit", "net_profit"}
    assert any("Lãi gộp" in r for r in changed_refs(edited))


def test_edited_debt_age_row_disables_only_debt_age():
    edited = TRAIN.replace("không từ hạn thanh toán", "hoặc từ hạn thanh toán")
    assert edited != TRAIN
    assert enabled_measures(edited) == TRAIN_ENABLED - {"debt_age"}
    assert changed_refs(edited) == ["4. Công nợ", "4. Công nợ :: Tuổi nợ"]


def test_import_measures_read_the_import_rows():
    total, avg = "5. Kho, nhập hàng, giá vốn :: Tiền nhập hàng trong kỳ", "5. Kho, nhập hàng, giá vốn :: Giá nhập bình quân một mặt hàng trong tháng"
    assert total in MEASURE_RULES["import_total"] and avg in MEASURE_RULES["avg_import_price"]
    assert "5. Kho, nhập hàng, giá vốn :: Nhà cung cấp chính" in MEASURE_RULES["import_count"]
    assert {total, "10. Từ ngữ :: Đơn vị cơ bản, đơn vị lớn"} <= set(MEASURE_RULES["import_qty"])
    assert not any("Đơn thuộc kỳ nào" in r for m in IMPORT for r in MEASURE_RULES[m])


def test_edited_import_total_row_disables_the_measures_that_read_it():
    edited = TRAIN.replace("Phiếu, dòng ghi **nhập đầu kỳ** là phiếu nhập như mọi phiếu khác", "Phiếu **nhập đầu kỳ** không tính")
    assert edited != TRAIN
    # import_qty reads the row too (it converts the slips of the same period)
    assert enabled_measures(edited) == TRAIN_ENABLED - {"import_total", "import_qty"}


def test_edited_avg_import_price_row_disables_only_avg_import_price():
    edited = TRAIN.replace("theo đơn vị nhập, các phiếu có ngày phiếu trong tháng", "theo đơn vị cơ bản, các phiếu có ngày phiếu trong tháng")
    assert edited != TRAIN
    assert enabled_measures(edited) == TRAIN_ENABLED - {"avg_import_price"}


def test_stock_measures_read_the_stock_rows():
    day = "2. Thời gian :: Đến hết ngày X, tính đến hôm nay"
    for m, row in (("stock", "Mặt hàng hết hàng cuối ngày"), ("stock_big", "Tồn theo đơn vị lớn"), ("stock_value", "Giá trị hàng tồn kho")):
        assert {day, f"5. Kho, nhập hàng, giá vốn :: {row}"} <= set(MEASURE_RULES[m])


def test_edited_stock_value_row_disables_only_stock_value():
    edited = TRAIN.replace("chỉ tính hàng còn tồn", "tính cả hàng tồn âm")
    assert edited != TRAIN
    assert enabled_measures(edited) == TRAIN_ENABLED - {"stock_value"}
    assert any("Giá trị hàng tồn kho" in r for r in changed_refs(edited))


def test_debt_measures_read_the_debt_rows():
    assert "4. Công nợ :: Nợ một đơn tại ngày X" in MEASURE_RULES["debt_left"]
    assert "2. Thời gian :: Đến hết ngày X, tính đến hôm nay" in MEASURE_RULES["debt_age"]
    assert "4. Công nợ :: Nợ thêm, trả nợ, thu nợ trong kỳ" in MEASURE_RULES["debt_added"]
    assert "4. Công nợ :: Nợ thêm, trả nợ, thu nợ trong kỳ" in MEASURE_RULES["debt_collected"]


def test_edited_global_row_disables_every_measure():
    edited = TRAIN.replace("| Ngày không ghi năm | năm của sheet chứa dòng đó |", "| Ngày không ghi năm | năm hiện tại |")
    assert edited != TRAIN
    assert enabled_measures(edited) == set()


NEW_ROWS = {
    "8. Cách ghi trong file": ("| Cách ghi | Hiểu là |\n|---|---|\n", "| Cột Ghi chú có chữ nợ | đơn ghi nợ |\n"),
    "10. Từ ngữ": ("| Từ | Nghĩa |\n|---|---|\n", "| Thùng | luôn là 24 đơn vị cơ bản |\n"),
}


def _with_new_row(section):
    head, row = NEW_ROWS[section]
    assert TRAIN.count(head) == 1
    return TRAIN.replace(head, head + row), f"{section} :: {row.split('|')[1].strip()}"


@pytest.mark.parametrize("section", sorted(NEW_ROWS))
def test_new_unreviewed_normaliser_row_disables_every_measure(section):
    text, ref = _with_new_row(section)
    assert enabled_measures(text) == set()
    assert ref in changed_refs(text)


@pytest.mark.parametrize("section", sorted(NEW_ROWS))
def test_new_normaliser_row_listed_compatible_enables_mvp(section, tmp_path, monkeypatch):
    text, ref = _with_new_row(section)
    data = json.loads(rules.HASHES_JSON.read_text(encoding="utf-8"))
    data["compatible"].append({"ref": ref, "hash": hashes(parse_rulebook(text))[ref], "reason": "test"})
    (tmp_path / "h.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(rules, "HASHES_JSON", tmp_path / "h.json")
    assert enabled_measures(text) == TRAIN_ENABLED
    assert ref not in changed_refs(text)


def test_freeze_keeps_reviewed_compatible_entries(tmp_path):
    out = tmp_path / "h.json"
    out.write_text(rules.HASHES_JSON.read_text(encoding="utf-8"), encoding="utf-8")
    before = json.loads(out.read_text(encoding="utf-8"))
    freeze(Path("data/train/rulebook.md"), out)
    after = json.loads(out.read_text(encoding="utf-8"))
    assert before["compatible"] and after["compatible"] == before["compatible"]
    assert after["train"] == hashes(parse_rulebook(TRAIN))


PUB_PATH = Path("data/public_test/rulebook.md")
PUB = PUB_PATH.read_text(encoding="utf-8") if PUB_PATH.exists() else ""
PERIOD_ROW = "theo **ngày đặt**, không theo ngày giao hay ngày thu tiền. Đơn trả hàng sau kỳ"
needs_public = pytest.mark.skipif(not PUB, reason="data/public_test is missing")


@needs_public
def test_public_changed_rows_listed():
    changed = changed_refs(PUB)
    assert not any("Sổ không có cột trạng thái" in r for r in changed)
    assert not any("Đơn thuộc kỳ nào" in r for r in changed)


@needs_public
def test_public_rulebook_enables_reviewed_measures():
    # the public rulebook has no "Giá nhập bình quân" and no "Tồn theo đơn vị lớn" row, so those measures stay off
    from src.plan.compiler_relations import EXTENDED
    assert enabled_measures(PUB) == (ENABLED_MEASURES | EXTENDED) - {"avg_import_price", "stock_big", "unit_price"}
    assert "import_count" in enabled_measures(PUB) and "import_count" not in enabled_measures(TRAIN)


@needs_public
def test_further_edit_of_reviewed_row_disables_dependents():
    edited = PUB.replace(PERIOD_ROW, "theo **ngày giao**. Đơn trả hàng sau kỳ")
    assert edited != PUB
    # Debt/state dates and catalog registrations do not use the original-sale
    # cohort rule; new_members selects its independently recorded registration date.
    assert enabled_measures(edited) == {"debt_left", "debt_age", "debt_collected", "stock", "stock_value", "delivery_batches", *IMPORT - {"avg_import_price"},
        "active_days", "commission", "plate_count", "repeat_plates", "warranty_rate", "warranty_events", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry",
        "instalments_due", "instalments_left", "instalments_overdue", "instalments_matured", "overdue_customers", "new_members"}
    assert any("Đơn thuộc kỳ nào" in r for r in changed_refs(edited))
