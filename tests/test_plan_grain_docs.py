"""Compact grain examples execute on fictional data and respect enabled surfaces."""
import datetime as dt
import json

from jsonschema import Draft202012Validator
import pytest

from src.plan import schema
from src.plan.engine import evaluate
from src.plan.json_schema import build_decoder_json_schema, build_plan_json_schema, validate_surface
from src.plan.names import NameIndex
from src.plan.tool_contracts import compact_text
from test_plan_attributes_debt import build, sale


HEADING = "## Ordered numeric amount example\n"


def docs(enabled=None, fields=None, *, extended=True, structured=False):
    enabled = {"debt_left", "revenue", "qty"} if enabled is None else enabled
    fields = {"debt_age", "item"} if fields is None else fields
    profile = {"fields": sorted(fields), "measures": sorted(enabled)}
    text = compact_text("Fictional amount and age queries", enabled, set(), extended_tools=extended,
                        fields=fields, profile=profile, structured_output=structured)
    return text, enabled, fields, profile


def amount_example(text):
    assert HEADING in text, "compact docs need an executable ordered numeric age example"
    section = text.split(HEADING, 1)[1].split("\n\n", 1)[0]
    description, encoded = section.rsplit("\n", 1)
    assert "0–6" in description and "over 6" in description
    return json.loads(encoded)


def advertised(text):
    plans = json.loads(text.split("## Typed plan examples\n", 1)[1].split("\n\n", 1)[0])
    plans += [v["example"] for v in json.loads(text.split("## Tool cards\n", 1)[1].split("\n\n", 1)[0]).values()]
    if HEADING in text:
        plans.append(amount_example(text))
    return plans


@pytest.mark.parametrize("structured", [False, True])
def test_advertised_age_example_preserves_inclusive_boundary_and_requested_order(tmp_path, structured):
    text, _, _, _ = docs(structured=structured)
    plan = amount_example(text)
    as_of = dt.date(2030, 7, 31)
    sem = build(tmp_path, {"sales": [sale("F" + str(i), "Fictional", amount,
        day=(as_of - dt.timedelta(days=age)).isoformat(), payment_method="debt", paid=0)
        for i, (age, amount) in enumerate([(0, 5), (6, 10), (7, 20)])]})
    sem.data_min, sem.data_end = dt.date(2030, 1, 1), as_of
    names = NameIndex.from_semantic(sem)
    assert evaluate(plan, sem, names, as_of.isoformat(), None) == {"type": "list", "answer": [15, 20]}
    # Grouped results remain available and sort by measure value, not group order.
    grouped = {"type": "table", "measure": "debt_left", "args": {"age_buckets": [0, 7]},
               "by": "debt_age_bucket", "pick": {"output": "table"}}
    assert evaluate(grouped, sem, names, as_of.isoformat(), None) == {"type": "table", "answer": {
        "columns": ["debt_age_bucket", "debt_left"], "rows": [["[7,inf)", 20], ["[0,7)", 15]]}}
    assert evaluate({"type": "number", "measure": "debt_left"}, sem, names,
                    as_of.isoformat(), None) == {"type": "number", "answer": 35}


def test_one_requested_quantity_total_across_items_remains_scalar(tmp_path):
    text, _, _, _ = docs()
    assert "One requested total across all selected items remains scalar" in text
    rows = [sale("F1", "Aster", 10), sale("F2", "Birch", 20), sale("F3", "Cedar", 30)]
    for row, qty in zip(rows, (2, 5, 11)):
        row["qty"] = qty
    sem = build(tmp_path, {"sales": rows})
    names = NameIndex.from_semantic(sem)
    plan = {"type": "number", "measure": "qty", "period": {"kind": "month", "month": "2026-06"}, "where": [
        {"field": "item", "op": "in", "value": ["Aster", "Birch"]}]}
    assert evaluate(plan, sem, names, "2026-06-30", None) == {"type": "number", "answer": 7}


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("enabled,fields", [
    ({"debt_left", "revenue", "qty"}, {"debt_age", "item"}),
    ({"debt_left"}, {"debt_age"}),
    ({"debt_left", "revenue"}, {"item"}),
    ({"revenue", "qty"}, {"debt_age", "item"}),
    (schema.MEASURES, schema.FIELDS),
])
def test_all_advertised_plans_respect_enabled_tools_fields_and_surface(extended, structured, enabled, fields):
    text, _, _, profile = docs(enabled, fields, extended=extended, structured=structured)
    available = extended and "debt_left" in enabled and "debt_age" in fields
    assert (HEADING in text) is available
    validator = Draft202012Validator(build_plan_json_schema(enabled, set(), fields=fields,
        profile=profile, extended_tools=extended))
    for plan in advertised(text):
        schema.validate(plan, enabled, set(), fields)
        validate_surface(plan, extended, profile=profile)
        validator.validate(plan)


@pytest.mark.parametrize("facts", [False, True])
@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("enabled,fields", [
    ({"debt_left", "revenue", "qty"}, {"debt_age", "item"}),
    ({"debt_left"}, {"debt_age"}),
    ({"debt_left", "revenue"}, {"item"}),
    ({"revenue", "qty"}, {"debt_age", "item"}),
    (schema.MEASURES, schema.FIELDS),
])
def test_every_advertised_structured_plan_belongs_to_actual_native_grammar(facts, extended, enabled, fields):
    xgrammar = pytest.importorskip("xgrammar")
    from xgrammar.testing import _is_grammar_accept_string
    text, _, _, profile = docs(enabled, fields, extended=extended, structured=True)
    decoder = build_decoder_json_schema(enabled, set(), fields=fields, profile=profile,
        extended_tools=extended, source_fact_checks=facts)
    grammar = xgrammar.Grammar.from_json_schema(decoder, any_order=False)
    for plan in advertised(text):
        assert _is_grammar_accept_string(grammar, json.dumps(plan, ensure_ascii=False)), plan
