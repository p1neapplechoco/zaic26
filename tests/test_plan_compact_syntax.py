"""Synthetic contract examples must teach actual typed plans, not index shapes."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator

from src.plan import schema
from src.plan.json_schema import build_plan_json_schema, validate_surface
from src.plan.prompt import build_messages


def system(*, comparisons=None, fields=None, enabled=None, structured=False):
    enabled = {"revenue", "order_count"} if enabled is None else enabled
    fields = {"customer", "item", "staff"} if fields is None else fields
    sem = SimpleNamespace(no_items=False, profile={"fields": sorted(fields), "measures": sorted(enabled)})
    return build_messages("Synthetic format check", "2030-03-31", sem, enabled, [], [],
        tool_docs="compact", extended_tools=True, fields=fields, comparisons=comparisons,
        structured_output=structured)[0]["content"]


def syntax_plans(text):
    return json.loads(text.split("## Typed plan examples\n", 1)[1].split("\n\n", 1)[0])


def test_compact_guidance_distinguishes_definitions_from_emitted_object_shapes():
    text = system()
    assert "Syntax indices below are definitions, not emitted plan objects." in text
    assert 'period always has "kind"' in text
    assert 'compare always has "kind"' in text
    assert "where is an array of filter objects" in text
    assert "one root plan object" in text
    assert "no ordered_answers wrapper" in text
    assert "Follow separate unsupported/source-fact instructions when applicable." in text
    definitions = json.loads(text.split("## Syntax\n", 1)[1].split("\n\n", 1)[0])
    assert "period_definitions" in definitions and "compare_definitions" in definitions
    assert "period" not in definitions and "compare" not in definitions


@pytest.mark.parametrize("structured", [False, True])
def test_actual_examples_have_root_list_typed_period_trend_and_pct_change(structured):
    plans = syntax_plans(system(structured=structured))
    assert len(plans) == 5
    ordered, = [p for p in plans if "items" in p]
    assert ordered["type"] == "list" and len(ordered["items"]) == 2
    assert {p["period"]["kind"] for p in ordered["items"]} == {"day", "range"}
    trend, = [p for p in plans if p.get("compare", {}).get("kind") == "trend"]
    assert trend["type"] == "boolean" and "period" not in trend
    assert [p["kind"] for p in trend["compare"]["periods"]] == ["month"] * 3
    percent, = [p for p in plans if p.get("compare", {}).get("kind") == "pct_change"]
    assert percent["type"] == "percent" and percent["compare"]["vs"]["kind"] == "month"
    for plan in plans:
        schema.validate(plan, {"revenue", "order_count"})
        validate_surface(plan, True)
        Draft202012Validator(build_plan_json_schema({"revenue", "order_count"}, extended_tools=True)).validate(plan)


@pytest.mark.parametrize("comparisons", [set(), {"share"}, {"pct_change"}, {"trend"}])
@pytest.mark.parametrize("fields", [set(), {"item"}, {"customer"}])
def test_examples_preserve_disabled_comparisons_fields_and_tools(comparisons, fields):
    text = system(comparisons=comparisons, fields=fields, enabled={"order_count"})
    plans = syntax_plans(text)
    validator = Draft202012Validator(build_plan_json_schema({"order_count"}, comparisons,
        extended_tools=True, fields=fields))
    for plan in plans:
        schema.validate(plan, {"order_count"}, comparisons, fields)
        validate_surface(plan, True)
        validator.validate(plan)
    assert '"measure":"revenue"' not in text
    assert "trend" not in text if "trend" not in comparisons else True
    assert "pct_change" not in text if "pct_change" not in comparisons else True


def test_examples_do_not_invent_generic_measure_when_only_special_tools_enabled():
    assert syntax_plans(system(enabled={"stock"})) == []


def test_keyed_kind_and_wrong_root_or_filter_shapes_remain_invalid():
    plans = syntax_plans(system())
    for good in plans:
        if "compare" in good:
            bad = deepcopy(good)
            kind = bad["compare"].pop("kind")
            bad["compare"] = {kind: bad["compare"]}
        elif "items" in good:
            bad = {"ordered_answers": good["items"]}
        else:
            bad = deepcopy(good)
            bad["where"] = {"field": "customer", "value": "Aster"}
        with pytest.raises(schema.PlanError):
            schema.validate(bad)


def test_structured_examples_preserve_semantics_and_required_decoder_order():
    from src.plan.json_schema import decoder_ordered_plan
    plain = syntax_plans(system())
    structured = syntax_plans(system(structured=True))
    assert plain == structured
    for plan in structured:
        assert json.dumps(plan) == json.dumps(decoder_ordered_plan(plan, extended_tools=True))


def test_examples_execute_against_fictional_2030_source(tmp_path):
    import datetime as dt
    import pandas as pd
    from src.agent.data_layer import connect_ro
    from src.plan.engine import evaluate
    from src.plan.names import NameIndex
    from src.plan.semantic import Semantic, make_profile, write_tables

    orders = pd.DataFrame([(str(i), pd.Timestamp(date), 9, "completed", True, False, "aster")
        for i, date in enumerate(("2030-01-03", "2030-02-03", "2030-03-03"))],
        columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
    lines = pd.DataFrame([(str(i), "aurora", "Aurora", "piece", 1, amount, amount, False)
        for i, amount in enumerate((10, 20, 30))],
        columns=["order_id", "ik", "item_name", "unit", "qty", "unit_price", "amount", "service"])
    lines = lines.merge(orders, on="order_id")
    lines["qty_base"], lines["i_base_unit"] = lines["qty"], lines["unit"]
    path = tmp_path / "fictional_2030.sem.duckdb"
    write_tables(path, orders, lines, pd.DataFrame([("aurora", "Aurora")], columns=["ik", "label"]),
        pd.DataFrame([("aster", "Aster")], columns=["ckey", "label"]))
    start, end = dt.date(2030, 1, 1), dt.date(2030, 3, 31)
    con = connect_ro(path)
    try:
        profile = make_profile(con, has_status=True, has_customers=True, no_items=False, data_min=start, data_end=end)
    finally:
        con.close()
    sem = Semantic("fictional_2030", path, "ok", {}, [], start, end, False, False, True, False, profile)
    names = NameIndex.from_semantic(sem)
    results = [evaluate(plan, sem, names, "2030-03-31", None) for plan in syntax_plans(system())]
    assert results == [{"type": "number", "answer": 30}, {"type": "list", "answer": [10, 20]},
        {"type": "percent", "answer": 50.0}, {"type": "boolean", "answer": True},
        {"type": "list", "answer": ["Aurora"]}]
