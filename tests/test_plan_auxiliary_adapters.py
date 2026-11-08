"""Synthetic source-contract regressions for the final auxiliary adapter wave."""
import pandas as pd
import pytest

from test_plan_attributes_debt import Source, sale
from src.plan.readme import parse_readme
from src.plan.roles import column_roles
from src.plan.semantic import _build, _resolve


AUXILIARY_DATES = ["price_from", "expense_date", "warranty_received_at", "returned_at", "expiry",
                   "registered_at", "promo_from", "promo_to"]


@pytest.mark.parametrize("role", AUXILIARY_DATES)
def test_auxiliary_dates_use_source_parsed_date_and_ignore_order_enrichment(role):
    frame = pd.DataFrame({"When": ["46000", "01/04/2026"],
                          "When__date": pd.to_datetime(["2025-12-09", "2026-04-01"]),
                          "When__date__order": pd.to_datetime(["2020-01-01", "2020-01-01"]),
                          "When__order": ["unrelated order value", "unrelated order value"]})
    parsed = _resolve(frame, {"When": role})[role]
    assert list(parsed) == [pd.Timestamp("2025-12-09"), pd.Timestamp("2026-04-01")]


@pytest.mark.parametrize("role", AUXILIARY_DATES)
def test_auxiliary_date_raw_fallback_rejects_serials_without_a_declared_epoch(role):
    frame = pd.DataFrame({"When": ["46000", 46001, "01/04/2026", "2026-04-01"],
                          "When__date__order": pd.to_datetime(["2020-01-01"] * 4)})
    parsed = _resolve(frame, {"When": role})[role]
    assert parsed.iloc[:2].isna().all()
    assert list(parsed.iloc[2:]) == [pd.Timestamp("2026-04-01"), pd.Timestamp("2026-04-01")]


REFERENCE_README = """# Shop
## Quy ước
- **Đơn**: các dòng cùng **STT** là một đơn.
- **Sổ nợ**: **Ghi chú** ghi số thứ tự đơn ở sổ bán. Các lần trả sau ghi **Đã trả**, **Ngày trả**.
"""


def _ordinary_debt(note, readme_text=REFERENCE_README, order="1"):
    readme = parse_readme(readme_text)
    src = Source({"sales": [sale(order, "A", 100, day="2026-01-01")],
                  "ordinary": [{"Ghi chú": note, "Nợ": 70, "Đã trả": 10, "Ngày trả": "01/02/2026"},
                               {"Ghi chú": note, "Nợ": None, "Đã trả": 20, "Ngày trả": "01/03/2026"}]})
    roles = column_roles(readme, src.raw, {})
    return _build(src, readme, roles)


def test_declared_ordinal_note_joins_obligations_and_every_ordinary_receipt():
    result = _ordinary_debt("STT 1")
    assert result["capabilities"]["obligations"]["status"] == "available"
    assert result["relations"]["obligations"][["order_id", "principal"]].to_dict("records") == [
        {"order_id": "1", "principal": 70}]
    assert result["payments"][["order_id", "amount"]].to_dict("records") == [
        {"order_id": "1", "amount": 10}, {"order_id": "1", "amount": 20}]
    assert not any(e["family"] == "payments" for e in result["source_errors"])


@pytest.mark.parametrize("note", ["memo STT 1", "STT:1", "STT 1 extra", "STT 001", "STT 2"])
def test_ordinal_note_does_not_extract_numbers_or_guess_other_orders(note):
    result = _ordinary_debt(note)
    assert result["capabilities"]["obligations"]["status"] == "error"
    assert any(e["family"] == "payments" for e in result["source_errors"])
    assert result["orders"]["order_total"].sum() == 100
    assert all(check["passed"] for check in result["checks"])


def test_ordinal_note_preserves_an_exact_canonical_id():
    result = _ordinary_debt("STT 1", order="STT 1")
    assert result["capabilities"]["obligations"]["status"] == "available"
    assert list(result["payments"]["order_id"]) == ["STT 1", "STT 1"]


@pytest.mark.parametrize("missing", ["debt_reference", "sales_ordinal"])
def test_ordinal_note_requires_both_declared_relationships(missing):
    text = REFERENCE_README
    if missing == "debt_reference":
        text = text.replace("**Ghi chú** ghi số thứ tự đơn ở sổ bán.", "**Ghi chú** ghi nội dung thu tiền.")
    else:
        text = text.replace("**STT**", "**Mã đơn**")
    parsed = _resolve(pd.DataFrame({"Ghi chú": ["STT 1"], "Nợ": [70]}),
                      {"Ghi chú": "order_id", "Nợ": "initial_debt"},
                      readme=parse_readme(text), order_ids=["1"])
    assert list(parsed["order_id"]) == ["STT 1"]


def test_ordinal_adapter_does_not_normalize_sales_order_ids():
    parsed = _resolve(pd.DataFrame({"Ghi chú": ["STT 1"], "SL": [1]}),
                      {"Ghi chú": "order_id", "SL": "qty"},
                      readme=parse_readme(REFERENCE_README), order_ids=["1"])
    assert list(parsed["order_id"]) == ["STT 1"]


def test_ordinal_adapter_preserves_exact_ids_before_trying_the_prefix():
    parsed = _resolve(pd.DataFrame({"Ghi chú": ["STT 1", "STT 001"], "Nợ": [70, 70]}),
                      {"Ghi chú": "order_id", "Nợ": "initial_debt"},
                      readme=parse_readme(REFERENCE_README), order_ids=["STT 1", "1", "001"])
    assert list(parsed["order_id"]) == ["STT 1", "001"]


def test_ordinal_adapter_rejects_duplicate_canonical_identity():
    with pytest.raises(ValueError, match="not unique"):
        _resolve(pd.DataFrame({"Ghi chú": ["STT 1"], "Nợ": [70]}),
                 {"Ghi chú": "order_id", "Nợ": "initial_debt"},
                 readme=parse_readme(REFERENCE_README), order_ids=["1", "1"])
