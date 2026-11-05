from pathlib import Path

from src.plan.rules import MEASURE_RULES, changed_refs, enabled_measures
from src.plan.schema import MVP_MEASURES

TRAIN = Path("data/train/rulebook.md").read_text(encoding="utf-8")


def test_train_rulebook_enables_all_mvp():
    assert enabled_measures(TRAIN) == MVP_MEASURES


def test_edited_row_disables_dependents():
    edited = TRAIN.replace("đơn **không huỷ** và **không trả hàng**", "đơn **không huỷ**")
    assert "revenue" not in enabled_measures(edited)
    assert "cancel_rate" in enabled_measures(edited)
    assert any("Đơn tính vào doanh thu" in r for r in changed_refs(edited))


def test_measure_rules_cover_exactly_mvp_measures():
    assert set(MEASURE_RULES) == MVP_MEASURES


def test_edited_global_row_disables_every_measure():
    edited = TRAIN.replace("| Ngày không ghi năm | năm của sheet chứa dòng đó |", "| Ngày không ghi năm | năm hiện tại |")
    assert edited != TRAIN
    assert enabled_measures(edited) == set()


def test_public_changed_rows_listed():
    pub = Path("data/public_test/rulebook.md").read_text(encoding="utf-8")
    assert any("Đơn thuộc kỳ nào" in r for r in changed_refs(pub))
