"""Fictional2033 threshold-group shares use existing runtime operations."""
from copy import deepcopy
import datetime as dt
import json

import duckdb
from jsonschema import Draft202012Validator
import pytest

from src.plan import engine, schema
from src.plan.json_schema import build_decoder_json_schema, build_plan_json_schema, validate_surface
from src.plan.names import NameIndex
from src.plan.tool_contracts import compact_text
from test_plan_attributes_debt import sale
from test_plan_auxiliary import aux


HEADING = "## Customer order-count threshold share example\n"
PLAN = {"type": "percent", "measure": "order_count",
        "period": {"kind": "month", "month": "2033-04"},
        "by": "customer", "pick": {"output": "share"},
        "having": {"op": "gte", "value": 5}}


def docs(enabled=None, fields=None, *, comparisons=None, extended=True, structured=True, profile=None):
    enabled = {"order_count", "customer_count", "revenue"} if enabled is None else enabled
    fields = {"customer", "item"} if fields is None else fields
    profile = {"fields": sorted(fields), "measures": sorted(enabled)} if profile is None else profile
    text = compact_text("Fictional2033 customer-order analysis", enabled, comparisons,
        extended_tools=extended, fields=fields, profile=profile, structured_output=structured)
    return text, enabled, fields, profile


def section(text):
    assert HEADING in text, "compact docs need a valid purchasing-group threshold-share example"
    return text.split(HEADING, 1)[1].split("\n\n", 1)[0]


def emitted_plan(text):
    return json.loads(section(text).rsplit("\n", 1)[1])


@pytest.mark.parametrize("structured", [False, True])
def test_worked_example_uses_order_frequency_and_initial_group_denominator(structured):
    text, _, _, _ = docs(structured=structured)
    assert emitted_plan(text) == PLAN
    explanation = section(text)
    assert "before having" in explanation
    assert "customer_count" in explanation and "distinct customers" in explanation
    assert "compare.share" in explanation and "within-group" in explanation
    assert "empty" in explanation and "error" in explanation
    assert "compare" not in emitted_plan(text)


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("enabled,fields,available", [
    ({"order_count"}, {"customer"}, True),
    ({"order_count", "revenue"}, {"customer", "item"}, True),
    ({"order_count", "customer_count"}, {"customer"}, True),
    ({"revenue", "customer_count"}, {"customer"}, False),
    ({"order_count"}, {"item"}, False),
    ({"revenue"}, {"item"}, False),
])
def test_example_and_negative_explanations_respect_selected_toolset(extended, structured, enabled, fields, available):
    text, _, _, profile = docs(enabled, fields, extended=extended, structured=structured, comparisons=set())
    assert (HEADING in text) is available
    if "order_count" not in enabled:
        assert "order_count" not in text
    if "customer_count" not in enabled:
        assert "customer_count" not in text
    if available:
        assert "compare.share" not in section(text)
        plan = emitted_plan(text)
        schema.validate(plan, enabled, set(), fields)
        validate_surface(plan, extended, profile=profile)
        Draft202012Validator(build_plan_json_schema(enabled, set(), fields=fields,
            profile=profile, extended_tools=extended)).validate(plan)


def test_missing_customer_source_field_withholds_example():
    profile = {"fields": ["item"], "measures": ["order_count"]}
    text, _, _, _ = docs({"order_count"}, {"customer", "item"}, profile=profile)
    assert HEADING not in text


def test_unavailable_source_measure_withholds_example_and_negative_contrast():
    profile = {"fields": ["customer"], "measures": ["revenue"]}
    text, _, _, _ = docs({"order_count", "revenue"}, {"customer"}, profile=profile)
    assert HEADING not in text


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("facts", [False, True])
@pytest.mark.parametrize("comparisons", [set(), {"share"}])
def test_emitted_structured_example_belongs_to_actual_native_grammar(extended, facts, comparisons):
    import xgrammar
    from xgrammar.testing import _is_grammar_accept_string
    text, enabled, fields, profile = docs(comparisons=comparisons, extended=extended)
    plan = emitted_plan(text)
    decoder = build_decoder_json_schema(enabled, comparisons, fields=fields,
        profile=profile, extended_tools=extended, source_fact_checks=facts)
    grammar = xgrammar.Grammar.from_json_schema(decoder, any_order=False)
    assert _is_grammar_accept_string(grammar, json.dumps(plan, ensure_ascii=False))


@pytest.fixture
def purchasing_groups(tmp_path):
    rows = [sale(f"FA{i}", "FixtureItem", day=f"2033-04-{i:02}",
                 customer_name="Fixture Buyer A", channel="web" if i <= 2 else "counter") for i in range(1, 6)]
    rows += [sale(f"FB{i}", "FixtureItem", day=f"2033-04-{10+i:02}",
                  customer_name="Fixture Buyer B", channel="web" if i == 1 else "counter") for i in range(1, 3)]
    rows += [sale("F_OLD", "FixtureItem", day="2033-03-04", customer_name="Fixture Older Buyer"),
             sale("F_CANCEL", "FixtureItem", day="2033-04-18", customer_name="Fixture Cancelled Buyer", status_raw="cancelled"),
             sale("F_RETURN", "FixtureItem", day="2033-04-19", customer_name="Fixture Returned Buyer", status_raw="returned")]
    sem = aux(tmp_path, {"sales": rows})
    sem.data_min, sem.data_end = dt.date(2033, 1, 1), dt.date(2033, 6, 30)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("INSERT INTO cust_labels VALUES (?, ?)", ["fixture dormant", "Fixture Dormant"])
    names = NameIndex.from_semantic(sem)
    assert names.resolve("customer", "Fixture Dormant") == ["fixture dormant"]
    return sem, names


def run(plan, source):
    sem, names = source
    return engine.evaluate(plan, sem, names, "2033-06-30", None)


def test_existing_runtime_denominator_is_purchasing_groups_before_threshold(purchasing_groups):
    assert run(PLAN, purchasing_groups) == {"type": "percent", "answer": 50.0}
    # These are different supported measures, not an alternative spelling.
    customers = {**PLAN, "measure": "customer_count"}
    assert run(customers, purchasing_groups) == {"type": "percent", "answer": 0.0}


def test_existing_runtime_separates_zero_qualifiers_from_empty_cohort(purchasing_groups):
    none_qualify = {**PLAN, "having": {"op": "gte", "value": 17}}
    assert run(none_qualify, purchasing_groups) == {"type": "percent", "answer": 0.0}
    empty_period = {**PLAN, "period": {"kind": "month", "month": "2033-05"}}
    with pytest.raises(engine.ExecError, match="share of no groups"):
        run(empty_period, purchasing_groups)


def test_existing_scalar_and_within_group_ratios_keep_their_own_denominators(purchasing_groups):
    scalar = {"type": "percent", "measure": "order_count", "period": PLAN["period"],
              "where": [{"field": "channel", "value": "web"}], "compare": {"kind": "share"}}
    assert run(scalar, purchasing_groups) == {"type": "percent", "answer": 42.86}
    grouped = {**scalar, "type": "table", "by": "customer", "pick": {"output": "table"},
               "compare": {"kind": "share", "denom_where": [{"field": "channel", "value": "counter"}]}}
    assert run(grouped, purchasing_groups)["answer"]["rows"] == [["Fixture Buyer B", 100.0], ["Fixture Buyer A", 66.67]]


@pytest.mark.parametrize("structured", [False, True])
def test_advertised_worked_plan_executes_on_fictional2033_source(purchasing_groups, structured):
    text, _, _, _ = docs(structured=structured)
    assert run(emitted_plan(text), purchasing_groups) == {"type": "percent", "answer": 50.0}


@pytest.mark.parametrize("denominator", ["missing", None, []])
@pytest.mark.parametrize("having", [False, True])
def test_diagnostic_explains_operator_choice_without_changing_guard_or_plan(monkeypatch, denominator, having):
    compare = {"kind": "share"}
    if denominator != "missing": compare["denom_where"] = denominator
    plan = {"type": "table", "measure": "revenue", "by": "staff", "compare": compare}
    if having: plan["having"] = {"op": "gte", "value": 7777}
    original = deepcopy(plan)
    def forbidden(*args, **kwargs):
        raise AssertionError("missing-denominator guard must run before any value query")
    monkeypatch.setattr(engine, "_value", forbidden)
    with pytest.raises(engine.ExecError) as error:
        engine._compare_by(None, plan, compare, None)
    message = str(error.value)
    assert message.startswith("share per group needs denom_where")
    assert "within-group" in message
    assert ("pick.output=share" in message) is having
    assert plan == original
