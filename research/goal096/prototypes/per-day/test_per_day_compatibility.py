"""Isolated prototype: per-day scaling is not a snapshot or pooled-ratio operation."""
import datetime as dt
import json
from pathlib import Path

import duckdb
from jsonschema import Draft202012Validator
import pandas as pd
import pytest

from src.plan import engine, json_schema, schema
from src.plan.names import NameIndex
from src.plan.semantic import Semantic, make_profile, write_tables


assert Path(schema.__file__).resolve().is_relative_to(Path(__file__).resolve().parent)

SNAPSHOTS = {"stock", "stock_big", "stock_value", "debt_left", "debt_age",
             "instalments_due", "instalments_left", "instalments_overdue", "overdue_customers"}
RATIOS = {"avg_order_value", "avg_import_price", "cancel_rate"}
INCOMPATIBLE = sorted(SNAPSHOTS | RATIOS)
PERIOD = {"kind": "range", "from": "2026-06-01", "to": "2026-06-04"}


def scaled(measure, **changes):
    return {"type": "list" if measure == "stock_big" else "number", "measure": measure,
            "args": {"per_day": True}, "period": PERIOD, **changes}


@pytest.mark.parametrize("measure", INCOMPATIBLE)
def test_runtime_schema_rejects_unsupported_scaling(measure):
    with pytest.raises(schema.PlanError, match="per_day"):
        schema.validate(scaled(measure))


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("builder", [json_schema.build_plan_json_schema, json_schema.build_decoder_json_schema])
@pytest.mark.parametrize("measure", INCOMPATIBLE)
def test_semantic_and_native_decoder_surfaces_reject_unsupported_scaling(measure, builder, extended):
    if not extended and measure not in json_schema.CORE_MEASURES:
        pytest.skip("measure exists only on extended surface")
    contract = builder({measure}, set(), extended_tools=extended)
    assert not Draft202012Validator(contract).is_valid(scaled(measure))
    with pytest.raises(schema.PlanError):
        json_schema.validate_surface(scaled(measure), extended_tools=extended)


@pytest.fixture
def source(tmp_path):
    orders = pd.DataFrame([
        {"order_id": "A", "d": dt.date(2026, 6, 1), "status": "completed", "counted": True,
         "walk_in": False, "ckey": "nova", "pmc": "debt", "payment_method": "debt", "market": False,
         "debt": True, "order_total": 100, "paid": 50, "debt_left": 50},
        {"order_id": "B", "d": dt.date(2026, 6, 3), "status": "completed", "counted": True,
         "walk_in": False, "ckey": "orion", "pmc": "cash", "payment_method": "cash", "market": False,
         "debt": False, "order_total": 300, "paid": 300, "debt_left": 0},
        {"order_id": "C", "d": dt.date(2026, 6, 4), "status": "cancelled", "counted": False,
         "walk_in": False, "ckey": "orion", "pmc": "cash", "payment_method": "cash", "market": False,
         "debt": False, "order_total": 999, "paid": 0, "debt_left": 0},
    ])
    lines = pd.DataFrame([{"order_id": order, "ik": "p", "item_name": "Fictional product", "service": False,
                           "i_base_unit": "piece", "unit": "piece", "qty": qty, "qty_base": qty,
                           "amount": amount, "cost": 5}
                          for order, qty, amount in [("A", 2, 100), ("B", 6, 300), ("C", 99, 999)]])
    lines = lines.merge(orders, on="order_id")
    path = tmp_path / "source.duckdb"
    write_tables(path, orders, lines, pd.DataFrame([("p", "Fictional product")], columns=["ik", "label"]),
                 pd.DataFrame([("nova", "Nova"), ("orion", "Orion")], columns=["ckey", "label"]),
                 stock_now=pd.DataFrame([("p", 10)], columns=["ik", "stock"]),
                 item_cost=pd.DataFrame([("p", 5)], columns=["ik", "cost"]),
                 unit_factors=pd.DataFrame([("p", "piece", 1), ("p", "box", 10)], columns=["ik", "unit", "factor"]))
    with duckdb.connect(str(path), read_only=True) as con:
        profile = make_profile(con, True, True, False, dt.date(2026, 6, 1), dt.date(2026, 6, 4))
    sem = Semantic("fictional", path, "ok", {}, [], dt.date(2026, 6, 1), dt.date(2026, 6, 4),
                   True, True, True, False, profile)
    return sem, NameIndex.from_semantic(sem)


@pytest.mark.parametrize("measure", ["stock", "stock_value", "debt_left", "debt_age", "avg_order_value", "cancel_rate"])
def test_native_engine_rejects_scaling_instead_of_changing_the_source_value(source, measure):
    sem, names = source
    with pytest.raises(schema.PlanError, match="per_day"):
        engine.evaluate(scaled(measure), sem, names, "2026-06-04", None)


@pytest.mark.parametrize("measure,want", [("revenue", 100), ("order_count", 0.5), ("qty", 2)])
def test_additive_daily_means_keep_no_order_days_in_the_denominator(source, measure, want):
    sem, names = source
    plan = scaled(measure)
    assert engine.evaluate(plan, sem, names, "2026-06-04", None) == {"type": "number", "answer": want}
    for extended in (False, True):
        for builder in (json_schema.build_plan_json_schema, json_schema.build_decoder_json_schema):
            assert Draft202012Validator(builder({measure}, set(), extended_tools=extended)).is_valid(plan)


@pytest.mark.parametrize("measure,want", [("stock", 10), ("stock_value", 50), ("debt_left", 50),
                                        ("debt_age", 3), ("avg_order_value", 200)])
def test_unscaled_source_values_remain_available(source, measure, want):
    sem, names = source
    plan = {**scaled(measure), "args": {}}
    assert engine.evaluate(plan, sem, names, "2026-06-04", None) == {"type": "number", "answer": want}


@pytest.mark.parametrize("extended", [False, True])
def test_pinned_native_grammar_blocks_incompatible_modifier_and_retains_daily_flows(extended):
    xgrammar = pytest.importorskip("xgrammar")
    from xgrammar.testing import _is_grammar_accept_string

    enabled = set(INCOMPATIBLE) | {"revenue", "order_count", "qty"}
    grammar = xgrammar.Grammar.from_json_schema(
        json_schema.build_decoder_json_schema(enabled, set(), extended_tools=extended), any_order=False)
    for measure in INCOMPATIBLE:
        if extended or measure in json_schema.CORE_MEASURES:
            assert not _is_grammar_accept_string(grammar, json.dumps(scaled(measure)))
    for measure in ("revenue", "order_count", "qty"):
        assert _is_grammar_accept_string(grammar, json.dumps(scaled(measure)))
