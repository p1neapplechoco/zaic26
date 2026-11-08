"""Source bindings retain physical paths and reject silent README ledger loss."""
import unicodedata

import pytest

from src.agent.data_layer import load_meta
from src.plan.semantic import build_semantic


@pytest.mark.parametrize("encoding", ["NFD", "cp437", "cp850"])
def test_source_identity_and_bound_roles_survive_cache_and_semantic_build(tiny_source, tmp_path, encoding):
    declared = "Danh sách hàng hóa.csv"
    extracted = unicodedata.normalize("NFD", declared) if encoding == "NFD" else declared.encode("utf-8").decode(encoding)
    readme = f"""# Shop
## Cột trong `{declared}`
- **Code**: mã đơn
- **When**: ngày bán
- **Product**: tên hàng
- **Count**: số lượng
- **Value**: thành tiền sau giảm
- **Category**: nhóm hàng
"""
    db = tiny_source("shop", extracted, [{"Code": "A", "When": "01/06/2026", "Product": "Tea",
        "Count": "1", "Value": "123", "Category": "Drink"}], readme)
    meta = load_meta(db)
    identity = meta["source_identities"][0]
    assert identity["extracted"] == extracted and identity["declared"] == declared
    assert identity["identity"] == declared and identity["transform"]
    table = next(t for t in meta["tables"] if t["name"] != "calendar")
    assert table["source"] == extracted and table["source_identities"] == [identity]
    sem = build_semantic("shop", db, readme, tmp_path / "semantic", llm=None)
    assert sem.status == "ok"
    binding = next(b for b in sem.profile["source_bindings"] if b["table"] == table["name"])
    assert binding["source_identities"] == [identity]
    assert binding["roles"]["Category"] == "item_group"


SALES_README = """# Shop
## Cột trong `Sales.csv`
- **Code**: mã đơn
- **When**: ngày bán
- **Product**: tên hàng
- **Count**: số lượng
- **Price**: đơn giá
- **Value**: thành tiền sau giảm
"""


def _sales_with_missing(tiny_source, tmp_path, filename, columns):
    readme = SALES_README + f"\n## Cột trong `{filename}`\n" + columns
    rows = [{"Code": "A", "When": "01/06/2026", "Product": "Tea", "Count": "1", "Price": "123", "Value": "123"}]
    db = tiny_source("shop", "Sales.csv", rows, readme)
    return build_semantic("shop", db, readme, tmp_path / "semantic", llm=None)


def _answer(sem, measure="revenue", where=None):
    from src.plan.engine import evaluate
    from src.plan.names import NameIndex
    return evaluate({"type": "number", "measure": measure, "where": where or [],
                     "period": {"kind": "month", "month": "2026-06"}}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)


def test_unmatched_delivery_keeps_healthy_sales_and_raises_scoped_execution_error(tiny_source, tmp_path):
    from src.plan.compiler import ExecError, Unanswerable

    sem = _sales_with_missing(tiny_source, tmp_path, "Deliveries.csv",
        "- **Order**: mã đơn\n- **Date**: ngày giao\n- **Batch**: đợt giao 1 2 3\n- **Volume**: số lượng\n")
    assert sem.status == "ok" and all(c["passed"] for c in sem.checks)
    assert _answer(sem)["answer"] == 123 and _answer(sem, "order_count")["answer"] == 1
    assert sem.profile["unmatched_declared_sources"] == ["Deliveries.csv"]
    assert any(e["source"] == "Deliveries.csv" for e in sem.profile["source_errors"])
    with pytest.raises(ExecError, match="Deliveries.csv") as exc:
        _answer(sem, "delivery_batches")
    assert not isinstance(exc.value, Unanswerable)


@pytest.mark.parametrize("filename,columns,measure,where", [
    ("Imports.csv", "- **Slip**: mã phiếu nhập\n- **Date**: ngày nhập\n- **Product**: tên hàng\n- **Value**: tiền nhập của cả dòng\n", "import_total", []),
    ("Payments.csv", "- **Receipt**: mã phiếu thu\n- **Date**: thời điểm thu\n- **Value**: số tiền\n", "debt_left", []),
    ("Stock.csv", "- **Product**: tên hàng\n- **Balance**: tồn kho (đơn vị cơ bản)\n", "stock", []),
    ("Catalog.csv", "- **Product**: tên hàng\n- **Cost**: giá vốn\n", "gross_profit", []),
    ("Catalog.csv", "- **Product**: tên hàng\n- **Category**: nhóm hàng\n", "revenue", [{"field": "item_group", "value": "Drink"}]),
])
def test_missing_optional_source_blocks_only_dependent_capability(tiny_source, tmp_path, filename, columns, measure, where):
    from src.plan.compiler import ExecError, Unanswerable

    sem = _sales_with_missing(tiny_source, tmp_path, filename, columns)
    assert sem.status == "ok" and all(c["passed"] for c in sem.checks)
    assert _answer(sem)["answer"] == 123
    with pytest.raises(ExecError, match=filename) as exc:
        _answer(sem, measure, where)
    assert not isinstance(exc.value, Unanswerable)


def test_missing_declared_sales_still_fails_shared_preparation(tiny_source, tmp_path):
    sem = _sales_with_missing(tiny_source, tmp_path, "OtherSales.csv",
                             "- **Order**: mã đơn\n- **Date**: ngày bán\n- **Value**: thành tiền sau giảm\n")
    assert sem.status == "norm_fail"
    assert any(not c["passed"] and "OtherSales.csv" in c["detail"] for c in sem.checks)


def test_only_readme_file_sections_declare_source_paths(tiny_source):
    readme = """# Shop
## File
- `Sales.csv` (csv)
## Quy ước
- `Value` is the original amount; do not round it.
"""
    db = tiny_source("shop", "Sales.csv", [{"Value": "123"}], readme)
    assert load_meta(db)["unmatched_declared_sources"] == []


@pytest.mark.parametrize("role", ["ordered_at", "paid_at", "imported_at", "delivery_date"])
def test_raw_iso_dates_keep_year_month_day_and_slash_dates_remain_day_first(role):
    import pandas as pd
    from src.plan.semantic import _series

    raw = pd.DataFrame({"When": ["2026-04-01", "01/04/2026", "2026-04-01 12:34:56", "", None]})
    parsed = _series(raw, "When", role)
    assert list(parsed.iloc[:3]) == [pd.Timestamp("2026-04-01"), pd.Timestamp("2026-04-01"), pd.Timestamp("2026-04-01 12:34:56")]
    assert parsed.iloc[3:].isna().all()


@pytest.mark.parametrize("auxiliary", ["- **Delivered**: ngày giao\n", "- **Receipt**: mã phiếu thu\n", "- **Balance**: tồn kho (đơn vị cơ bản)\n", "- **Slip**: mã phiếu nhập\n"])
def test_missing_mixed_sales_remains_critical_before_optional_roles(tiny_source, tmp_path, auxiliary):
    from src.plan.compiler import ExecError

    sem = _sales_with_missing(tiny_source, tmp_path, "OtherSales.csv",
        "- **Order**: mã đơn\n- **Date**: ngày bán\n- **Product**: tên hàng\n- **Volume**: số lượng\n- **Value**: thành tiền sau giảm\n" + auxiliary)
    assert sem.status == "norm_fail"
    assert any(not c["passed"] and "OtherSales.csv" in c["detail"] for c in sem.checks)
    with pytest.raises(ExecError, match="OtherSales.csv"):
        _answer(sem)


def test_missing_optional_mixed_source_keeps_union_of_dependencies(tiny_source, tmp_path):
    from src.plan.compiler import ExecError, Unanswerable

    sem = _sales_with_missing(tiny_source, tmp_path, "Auxiliary.csv",
        "- **Product**: tên hàng\n- **Balance**: tồn kho (đơn vị cơ bản)\n- **Category**: nhóm hàng\n"
        "- **Cost**: giá vốn\n- **Delivered**: ngày giao\n- **Batch**: đợt giao 1 2 3\n")
    assert sem.status == "ok" and _answer(sem)["answer"] == 123
    for measure, where in [("delivery_batches", []), ("stock", []), ("gross_profit", []),
                            ("revenue", [{"field": "item_group", "value": "Drink"}])]:
        with pytest.raises(ExecError, match="Auxiliary.csv") as exc:
            _answer(sem, measure, where)
        assert not isinstance(exc.value, Unanswerable)
