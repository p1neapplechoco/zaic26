"""Checked native-unit annotations never convert or silently narrow a selection."""
import datetime as dt

import duckdb
import pandas as pd
import pytest

from src.plan.compiler import ExecError, Unanswerable, compile_value, run
from src.plan.engine import evaluate
from src.plan.json_schema import validate_surface
from src.plan.names import NameIndex
from src.plan.schema import PlanError, validate
from src.plan.semantic import Semantic, make_profile, write_tables
from test_plan_json_schema import schema_accepts


D = dt.date
P = [{"field": "item", "value": "P"}]


def receipt(**changes):
    return dict(import_id="I1", d=D(2026, 6, 10), cancelled=False, supplier="Supplier",
                ik="P", item_name="Product", qty=2, qty_base=8, import_amount=80,
                import_unit="hộp", unit_key="hop") | changes


@pytest.fixture
def unit_case(tmp_path):
    def make(imports=None, stock=None, ledger=None, factors=None):
        orders = pd.DataFrame([dict(order_id="O1", d=D(2026, 6, 20), counted=True, status="completed")])
        lines = pd.DataFrame([dict(order_id="O1", d=D(2026, 6, 20), counted=True, status="completed",
                                   ik="P", item_name="Product", i_group="Group", qty=2, qty_base=2,
                                   unit="piece", i_base_unit="piece", amount=100, service=False)])
        items = pd.DataFrame([("P", "Product"), ("Q", "Other"), ("U", "Unsold")], columns=["ik", "label"])
        factors = factors if factors is not None else [("P", "piece", 1), ("P", "hop", 4), ("Q", "piece", 1)]
        path = tmp_path / "units.duckdb"
        write_tables(path, orders, lines, items, pd.DataFrame(columns=["ckey", "label"]),
                     imports=pd.DataFrame([receipt()] if imports is None else imports),
                     stock_now=pd.DataFrame([("P", 10), ("Q", 20)] if stock is None else stock, columns=["ik", "stock"]),
                     stock_ledger=pd.DataFrame([] if ledger is None else ledger, columns=["ik", "at", "stock", "seq"]),
                     unit_factors=pd.DataFrame(factors, columns=["ik", "unit", "factor"]))
        with duckdb.connect(str(path), read_only=True) as con:
            profile = make_profile(con, True, False, False, D(2026, 1, 1), D(2026, 6, 30))
        return Semantic("units", path, "ok", {}, [], D(2026, 1, 1), D(2026, 6, 30),
                        True, False, False, False, profile)
    return make


def values(sem, measure, args, *, where=None, by=None, start=D(2026, 6, 1), end=D(2026, 6, 30), as_of=D(2026, 6, 30)):
    query = compile_value(measure, args, where or [], (start, end), by, sem, NameIndex.from_semantic(sem), as_of)
    return run(sem, query)


def test_average_annotation_checks_native_unit_without_converting(unit_case):
    sem = unit_case()
    assert values(sem, "avg_import_price", {"unit": " HỘP "}) == [(40,)]


@pytest.mark.parametrize("unit", ["piece", "unknown"])
def test_average_annotation_rejects_conversion_or_unknown_unit(unit_case, unit):
    with pytest.raises(ExecError, match="unit"):
        values(unit_case(), "avg_import_price", {"unit": unit})


@pytest.mark.parametrize("recorded", [None, "", "   "])
def test_average_annotation_requires_known_nonblank_native_unit(unit_case, recorded):
    with pytest.raises(ExecError, match="unit"):
        values(unit_case(imports=[receipt(unit_key=recorded)]), "avg_import_price", {"unit": "hộp"})


def test_average_annotation_uses_only_contributing_filtered_rows(unit_case):
    rows = [receipt(), receipt(import_id="cancelled", unit_key="piece", cancelled=True),
            receipt(import_id="past", unit_key="piece", d=D(2026, 5, 31)),
            receipt(import_id="future", unit_key="piece", d=D(2026, 6, 25)),
            receipt(import_id="no_qty", unit_key="piece", qty=None),
            receipt(import_id="no_amount", import_amount=None),
            receipt(import_id="other_supplier", unit_key="piece", supplier="Other supplier"),
            receipt(import_id="other_item", unit_key="piece", ik="Q", item_name="Other")]
    sem = unit_case(imports=rows)
    assert values(sem, "avg_import_price", {"unit": "hop"},
                  where=P + [{"field": "supplier", "value": "Supplier"}], as_of=D(2026, 6, 15)) == [(40,)]


def test_average_annotation_checks_every_group_and_selected_item(unit_case):
    sem = unit_case(imports=[receipt(), receipt(import_id="I2", ik="Q", item_name="Other", unit_key="piece")])
    assert values(sem, "avg_import_price", {"unit": "hop"}, where=P, by="item") == [("P", 40)]
    for by in (None, "item", "supplier"):
        with pytest.raises(ExecError, match="unit"):
            values(sem, "avg_import_price", {"unit": "hop"}, by=by)


@pytest.mark.parametrize("by,changes,want", [
    ("supplier", {"ik": "Q", "supplier": None}, "Supplier"),
    ("item", {"ik": None}, "P"),
])
def test_average_annotation_ignores_rows_excluded_by_null_group_keys(unit_case, by, changes, want):
    sem = unit_case(imports=[receipt(), receipt(import_id="I2", unit_key="piece", **changes)])
    assert values(sem, "avg_import_price", {"unit": "hop"}, by=by) == [(want, 40)]


def test_average_preserves_mixed_native_unit_rejection(unit_case):
    sem = unit_case(imports=[receipt(), receipt(import_id="I2", unit_key="piece")])
    with pytest.raises(ExecError, match="several units"):
        values(sem, "avg_import_price", {"unit": "hop"})


def test_average_preserves_broader_native_guard_for_unpriced_mixed_rows(unit_case):
    sem = unit_case(imports=[receipt(), receipt(import_id="I2", unit_key="piece", import_amount=None)])
    with pytest.raises(ExecError, match="several units"):
        values(sem, "avg_import_price", {"unit": "hop"})


def test_average_empty_selection_retains_no_value(unit_case):
    sem = unit_case()
    assert values(sem, "avg_import_price", {"unit": "unknown"}, where=[{"field": "item", "value": "U"}]) == [(None,)]


def test_stock_base_annotation_preserves_native_sum_and_grouping(unit_case):
    sem = unit_case()
    assert values(sem, "stock", {"base_unit": " PIECE "}) == [(30,)]
    assert sorted(values(sem, "stock", {"base_unit": "piece"}, by="item")) == [("P", 10), ("Q", 20)]


def test_stock_base_annotation_uses_the_actual_grouped_item_scope(unit_case):
    sem = unit_case(stock=[("P", 10), (None, 20)])
    assert values(sem, "stock", {"base_unit": "piece"}, by="item") == [("P", 10)]
    with pytest.raises(ExecError, match="base unit"):
        values(sem, "stock", {"base_unit": "piece"})


@pytest.mark.parametrize("unit", ["hộp", "unknown"])
def test_stock_base_annotation_rejects_nonbase_or_unknown_unit(unit_case, unit):
    with pytest.raises(ExecError, match="base unit"):
        values(unit_case(), "stock", {"base_unit": unit}, where=P)


@pytest.mark.parametrize("factor", [None, 0, 2])
def test_stock_base_annotation_rejects_missing_or_contradictory_factor(unit_case, factor):
    sem = unit_case(factors=[("P", "piece", 1), ("P", "piece", factor)])
    with pytest.raises(ExecError, match="base unit"):
        values(sem, "stock", {"base_unit": "piece"}, where=P)


def test_stock_base_annotation_checks_only_selected_items_and_item_groups(unit_case):
    sem = unit_case(factors=[("P", "piece", 1)])
    assert values(sem, "stock", {"base_unit": "piece"}, where=P) == [(10,)]
    assert values(sem, "stock", {"base_unit": "piece"}, where=[{"field": "item_group", "value": "Group"}]) == [(10,)]
    with pytest.raises(ExecError, match="base unit"):
        values(sem, "stock", {"base_unit": "piece"})


def test_stock_base_annotation_includes_unsold_stock_items(unit_case):
    sem = unit_case(stock=[("P", 10), ("U", 3)], factors=[("P", "piece", 1)])
    with pytest.raises(ExecError, match="base unit"):
        values(sem, "stock", {"base_unit": "piece"}, by="item")


def test_stock_base_annotation_empty_scope_keeps_zero(unit_case):
    assert values(unit_case(), "stock", {"base_unit": "unknown"}, where=[{"field": "item", "value": "U"}]) == [(0,)]


def test_stock_base_annotation_uses_only_ledger_items_present_at_the_cutoff(unit_case):
    sem = unit_case(stock=[], ledger=[("P", D(2026, 6, 5), 7, 0), ("Q", D(2026, 6, 25), 20, 1)],
                    factors=[("P", "piece", 1)])
    assert values(sem, "stock", {"base_unit": "piece"}, end=D(2026, 6, 10)) == [(7,)]
    with pytest.raises(ExecError, match="base unit"):
        values(sem, "stock", {"base_unit": "piece"})


def test_stock_base_annotation_uses_the_replayed_relation(unit_case):
    sem = unit_case(stock=[("P", 10)])
    # At June 5: end stock10 + later sale2 - later import8 =4 pieces.
    assert values(sem, "stock", {"base_unit": "piece"}, end=D(2026, 6, 5)) == [(4,)]


def test_stock_availability_precedes_base_unit_assertion(unit_case):
    sem = unit_case(stock=[], factors=[])
    with pytest.raises(Unanswerable, match="does not record stock"):
        values(sem, "stock", {"base_unit": "unknown"})
    sem.profile["stock_unreadable"] = True
    with pytest.raises(ExecError, match="unreadable"):
        values(sem, "stock", {"base_unit": "unknown"})


@pytest.mark.parametrize("extended", [False, True])
def test_annotation_keys_agree_across_procedural_surface_and_json_schema(extended):
    plans = [{"type": "number", "measure": "avg_import_price", "args": {"unit": "hộp"}},
             {"type": "number", "measure": "stock", "args": {"base_unit": "piece"}}]
    for plan in plans:
        validate(plan)
        validate_surface(plan, extended)
    assert schema_accepts(plans, {"avg_import_price", "stock"}, extended_tools=extended) == [True, True]
    bad = [{"type": "number", "measure": "avg_import_price", "args": {"base_unit": "piece"}},
           {"type": "number", "measure": "stock", "args": {"unit": "piece"}},
           {"type": "number", "measure": "debt_left", "args": {"debt_age": 30}}]
    for plan in bad:
        with pytest.raises(PlanError):
            validate(plan)
        with pytest.raises(PlanError):
            validate_surface(plan, extended)
    assert schema_accepts(bad, {"avg_import_price", "stock", "debt_left"}, extended_tools=extended) == [False] * 3


def test_typed_stock_unanswerable_survives_annotation_validation(unit_case):
    sem = unit_case(stock=[])
    plan = {"type": "number", "measure": "stock", "args": {"base_unit": "piece"}}
    assert evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-30", None)["type"] == "unanswerable"


def test_qty_base_unit_keeps_its_existing_item_filter_behavior(unit_case):
    sem = unit_case()
    assert values(sem, "qty", {"base_unit": "piece"}) == [(2,)]
