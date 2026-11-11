"""Executable fictional2030 examples distinguish one ranked result from items."""
from copy import deepcopy
import datetime as dt
import json

from jsonschema import Draft202012Validator
import pandas as pd
import pytest

from src.agent.data_layer import connect_ro
from src.plan import schema
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.json_schema import build_plan_json_schema, decoder_ordered_plan, validate_surface
from src.plan.names import NameIndex
from src.plan.semantic import Semantic, make_profile, write_tables
from src.plan.tool_contracts import compact_text


def documentation(enabled=None, fields=None, *, extended=True, structured=False):
    enabled = {"revenue", "order_count"} if enabled is None else enabled
    fields = {"item", "customer", "staff"} if fields is None else fields
    profile = {"fields": sorted(fields), "measures": sorted(enabled)}
    return compact_text("Fictional top two groups", enabled, set(), fields=fields,
        profile=profile, extended_tools=extended, structured_output=structured)


def typed_plans(text):
    return json.loads(text.split("## Typed plan examples\n", 1)[1].split("\n\n", 1)[0])


def ranked_example(text):
    plans = [p for p in typed_plans(text) if p.get("type") == "list" and p.get("measure")
             and p.get("by") and (p.get("pick") or {}).get("k", 0) > 1]
    assert len(plans) == 1, "compact documentation must advertise one actual direct grouped top-k plan"
    return plans[0]


@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("enabled,fields,measure,group", [
    ({"revenue", "order_count"}, {"item"}, "revenue", "item"),
    ({"order_count"}, {"item"}, "order_count", "item"),
    ({"order_count"}, {"customer"}, "order_count", "customer"),
    ({"revenue"}, {"staff"}, "revenue", "staff"),
    ({"revenue"}, set(), "revenue", "day"),
])
def test_grouped_example_uses_only_enabled_measure_and_group_fields(structured, extended, enabled, fields, measure, group):
    text = documentation(enabled, fields, extended=extended, structured=structured)
    plan = ranked_example(text)
    assert plan == {"type": "list", "measure": measure,
        "period": {"kind": "month", "month": "2030-03"}, "by": group,
        "pick": {"order": "desc", "k": 2, "output": "key"}}
    assert "items" not in plan
    profile = {"fields": sorted(fields), "measures": sorted(enabled)}
    validator = Draft202012Validator(build_plan_json_schema(enabled, set(), fields=fields,
        profile=profile, extended_tools=extended))
    for advertised in typed_plans(text):
        schema.validate(advertised, enabled, set(), fields)
        validate_surface(advertised, extended, profile=profile)
        validator.validate(advertised)
        if structured:
            assert json.dumps(advertised) == json.dumps(decoder_ordered_plan(advertised, extended_tools=extended))


def test_special_tool_only_surface_does_not_invent_a_grouped_generic_measure():
    assert typed_plans(documentation({"stock"}, {"item"})) == []


@pytest.mark.parametrize("bad", [
    {"type": "string", "measure": "revenue", "by": "item", "pick": {"k": 2, "output": "key"}},
    {"type": "list", "items": [
        {"type": "string", "measure": "revenue", "by": "item", "pick": {"k": 2, "output": "key"}}]},
    {"ordered_answers": [
        {"type": "number", "measure": "revenue"}]},
])
def test_observed_scalar_topk_and_mixed_wrapper_shapes_remain_invalid(bad):
    with pytest.raises(schema.PlanError):
        schema.validate(bad)
    assert not Draft202012Validator(build_plan_json_schema({"revenue"}, extended_tools=True)).is_valid(bad)


def test_single_winner_string_key_with_k_one_remains_valid():
    plan = {"type": "string", "measure": "revenue", "by": "item", "pick": {"k": 1, "output": "key"}}
    schema.validate(plan)
    Draft202012Validator(build_plan_json_schema({"revenue"}, extended_tools=True)).validate(plan)


def test_advertised_grouped_plan_executes_as_flat_topk_not_independent_answers(tmp_path):
    orders = pd.DataFrame([(str(i), pd.Timestamp(f"2030-03-0{i + 1}"), 9, "completed", True, False, "aster")
        for i in range(4)], columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
    items = (("aurora", "Aurora", 10), ("boreal", "Boreal", 40),
             ("cygnus", "Cygnus", 30), ("draco", "Draco", 20))
    lines = pd.DataFrame([(str(i), key, label, "piece", 1, amount, amount, False)
        for i, (key, label, amount) in enumerate(items)],
        columns=["order_id", "ik", "item_name", "unit", "qty", "unit_price", "amount", "service"])
    lines = lines.merge(orders, on="order_id")
    lines["qty_base"], lines["i_base_unit"] = lines["qty"], lines["unit"]
    path = tmp_path / "fictional_ranked_2030.duckdb"
    write_tables(path, orders, lines, pd.DataFrame([(key, label) for key, label, _ in items], columns=["ik", "label"]),
        pd.DataFrame([("aster", "Aster")], columns=["ckey", "label"]))
    start, end = dt.date(2030, 3, 1), dt.date(2030, 3, 31)
    con = connect_ro(path)
    try:
        profile = make_profile(con, has_status=True, has_customers=True, no_items=False, data_min=start, data_end=end)
    finally:
        con.close()
    sem = Semantic("fictional_ranked_2030", path, "ok", {}, [], start, end, False, False, True, False, profile)
    names = NameIndex.from_semantic(sem)
    plan = ranked_example(documentation())
    assert evaluate(plan, sem, names, "2030-03-31", None) == {"type": "list", "answer": ["Boreal", "Cygnus"]}
    winner = {**deepcopy(plan), "type": "string", "pick": {"k": 1, "output": "key", "order": "desc"}}
    assert evaluate(winner, sem, names, "2030-03-31", None) == {"type": "string", "answer": "Boreal"}
    ordered = {"type": "list", "items": [
        {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2030-03"}}, winner]}
    assert evaluate(ordered, sem, names, "2030-03-31", None) == {"type": "list", "answer": [100, "Boreal"]}
    # This wrapper is structurally legal, but the nested result fails the flat
    # answer contract. Grammar acceptance alone cannot detect that question drift.
    wrapper = {"type": "list", "items": [plan]}
    schema.validate(wrapper)
    with pytest.raises(ExecError, match="list elements must be numbers or non-empty names"):
        evaluate(wrapper, sem, names, "2030-03-31", None)
    table = {**deepcopy(plan), "type": "table", "pick": {"k": 2, "order": "desc", "output": "table"}}
    assert evaluate(table, sem, names, "2030-03-31", None) == {"type": "table", "answer": {
        "columns": ["item", "revenue"], "rows": [["Boreal", 40], ["Cygnus", 30]]}}
    with pytest.raises(ExecError, match="list elements must be numbers or non-empty names"):
        evaluate({"type": "list", "items": [table]}, sem, names, "2030-03-31", None)
