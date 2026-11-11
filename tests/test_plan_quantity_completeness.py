"""Incomplete physical sale quantities cannot become totals, shares or rankings."""
import duckdb
import pytest

from src.plan import engine, intent
from src.plan.compiler import ExecError
from src.plan.names import NameIndex
from src.plan.semantic import build_semantic
from test_plan_quantity_unit_roles import ASOF, unit_shop


def quantity(args, **changes):
    return {"type": "number", "measure": "qty", "period": {"kind": "yesterday"},
            "args": args, **changes}


@pytest.mark.parametrize("args", [{}, {"base_unit": "ly"}, {"unit": "ly"}])
@pytest.mark.parametrize("value", ["NULL", "'NaN'::DOUBLE", "'Infinity'::DOUBLE"])
def test_incomplete_selected_base_quantity_cannot_be_summed(unit_shop, args, value):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute(f"UPDATE lines SET qty=NULL, qty_base={value} WHERE ik='A'")
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(quantity(args), sem, names, ASOF, None)


@pytest.mark.parametrize("changes", [
    {"type": "table", "by": "item"},
    {"type": "string", "by": "item", "pick": {"k": 1, "output": "key"}},
    {"type": "percent", "where": [{"field": "item", "value": "Birch"}],
     "compare": {"kind": "share"}},
])
def test_incomplete_group_or_share_denominator_cannot_rank_or_report_share(unit_shop, changes):
    sem, names = unit_shop()
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=NULL, qty_base=NULL WHERE ik='A'")
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(quantity({"base_unit": "ly"}, **changes), sem, names, ASOF, None)


@pytest.mark.parametrize("args", [{}, {"base_unit": "ly"}, {"unit": "ly"}])
def test_missing_native_quantity_preserves_independently_recorded_base_quantity(unit_shop, args):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=NULL WHERE ik='A'")
    plan = quantity(args, where=[{"field": "item", "value": "Aster"}])
    assert engine.evaluate(plan, sem, names, ASOF, None) == {"type": "number", "answer": 2}


@pytest.mark.parametrize("args", [{}, {"base_unit": "ly"}, {"unit": "ly"}])
@pytest.mark.parametrize("value,want", [(0, 5), (-2, 3)])
def test_finite_zero_and_negative_quantities_remain_valid(unit_shop, args, value, want):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=?,qty_base=? WHERE ik='A'", [value, value])
    plan = quantity(args, where=[{"field": "item", "op": "in", "value": ["Aster", "Birch"]}])
    assert engine.evaluate(plan, sem, names, ASOF, None) == {"type": "number", "answer": want}


@pytest.mark.parametrize("args", [{}, {"base_unit": "ly"}, {"unit": "ly"}])
def test_missing_quantities_outside_selected_scope_preserve_complete_and_empty_totals(unit_shop, args):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=NULL,qty_base=NULL WHERE ik='C'")
    filtered = quantity(args, where=[{"field": "item", "op": "in", "value": ["Aster", "Birch"]}])
    assert engine.evaluate(filtered, sem, names, ASOF, None) == {"type": "number", "answer": 7}
    empty = quantity(args, period={"kind": "day", "date": "2038-03-03"})
    assert engine.evaluate(empty, sem, names, ASOF, None) == {"type": "number", "answer": 0}


@pytest.mark.parametrize("factor", ["NULL", "0", "-1", "'NaN'::DOUBLE", "'Infinity'::DOUBLE"])
def test_requested_conversion_rejects_unusable_recorded_factor(unit_shop, factor):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute(f"UPDATE unit_factors SET factor={factor} WHERE ik='A' AND unit='ly'")
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(quantity({"unit": "ly"}), sem, names, ASOF, None)


@pytest.mark.parametrize("args", [{"base_unit": "ly"}, {"unit": "ly"}])
def test_finite_rows_with_nonfinite_total_cannot_escape_quantity_guard(unit_shop, args):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=1e308,qty_base=1e308 WHERE ik IN ('A','B')")
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(quantity(args), sem, names, ASOF, None)


def test_finite_conversion_operands_with_nonfinite_quotient_cannot_escape_guard(unit_shop):
    sem, names = unit_shop(alternate=True)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE lines SET qty=1e308,qty_base=1e308 WHERE ik='A'")
        con.execute("UPDATE unit_factors SET factor=0.1 WHERE ik='A' AND unit='ly'")
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(quantity({"unit": "ly"}), sem, names, ASOF, None)


def raw_quantity_case(tiny_source, tmp_path, *, blank_quantity=False, mixed_spelling=False):
    readme = '''# Fictional drinks
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Đơn vị tính**: đơn vị tính
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
## Cột trong `catalog.csv`
- **Mã hàng**: mã hàng
- **Tên hàng**: tên hàng
- **Đơn vị cơ bản**: đơn vị cơ bản
## Quy ước
- Dữ liệu có đến hết 05/03/2026.
'''
    cohort_unit, other_unit = ("cái", "ly") if mixed_spelling else ("ly", "cái")
    rows = [{"Mã đơn": r, "Ngày bán": "04/03/2026", "Mã hàng": k, "Tên hàng": n,
             "Đơn vị tính": u, "Số lượng": q, "Thành tiền": a}
            for r, k, n, u, q, a in [("R1", "A", "Aster", cohort_unit, None if blank_quantity else 2, 20),
                                     ("R2", "B", "Birch", cohort_unit, 5, 50),
                                     ("R3", "C", "Cedar", other_unit, 11, 110)]]
    catalog = [{"Mã hàng": k, "Tên hàng": n, "Đơn vị cơ bản": u}
               for k, n, u in [("A", "Aster", cohort_unit), ("B", "Birch", cohort_unit), ("C", "Cedar", other_unit)]
               if not (mixed_spelling and k == "A")]
    db = tiny_source("blank_quantity", "sales.csv", rows, readme, {"catalog.csv": catalog})
    sem = build_semantic("blank_quantity", db, readme, tmp_path / "semantic")
    names = NameIndex.from_semantic(sem)
    question = f"Hôm qua bán được bao nhiêu {cohort_unit}, tính tất cả mặt hàng bán theo {cohort_unit}?"
    contract = intent.question_evidence(question, names, sem.profile, as_of="2026-03-05")
    plan = intent.source_plan(question, names, contract)
    assert sem.status == "ok" and plan is not None
    return sem, names, plan


def test_raw_blank_quantity_cannot_produce_partial_deterministic_cohort_total(tiny_source, tmp_path):
    sem, names, plan = raw_quantity_case(tiny_source, tmp_path, blank_quantity=True)
    with pytest.raises(ExecError, match="base quantities"):
        engine.evaluate(plan, sem, names, "2026-03-05", None)


def test_raw_native_and_canonical_base_unit_spellings_preserve_entire_proven_cohort(tiny_source, tmp_path):
    sem, names, plan = raw_quantity_case(tiny_source, tmp_path, mixed_spelling=True)
    assert engine.evaluate(plan, sem, names, "2026-03-05", None) == {"type": "number", "answer": 7}
