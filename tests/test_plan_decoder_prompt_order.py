"""Prompt plan examples must belong to the actual serving grammar, including order."""
import hashlib
import json
import re
from types import SimpleNamespace

import pytest

from src.plan import schema
from src.plan.json_schema import build_decoder_json_schema
from src.plan.prompt import build_messages


# All these plans intentionally arrive with keys in a non-decoder order.
NESTED = {"items": [
    {"compare": {"vs": {"year": 2026, "month": 3, "kind": "month"}, "kind": "pct_change"},
     "having": {"value": 0, "op": "gt"}, "pick": {"output": "value", "k": 1, "order": "desc"},
     "by": "staff", "period": {"to": "2026-06-30", "from": "2026-06-01", "kind": "range"},
     "where": [{"value": ["A", "B"], "op": "in", "field": "staff"}],
     "args": {"sold_before": False, "per_day": False}, "measure": "revenue", "type": "percent"},
    {"items": [{"compare": {"other": {
        "period": {"year": 2026, "q": 1, "kind": "quarter"},
        "where": [{"value": "X", "field": "item"}],
        "args": {"sold_before": False, "per_day": False}, "measure": "revenue", "type": "number"}, "kind": "gt"},
        "where": [{"value": "X", "field": "item"}], "period": {"kind": "this_month"},
        "args": {"sold_before": False, "per_day": False}, "measure": "revenue", "type": "boolean"}], "type": "list"},
    {"compare": {"periods": [{"month": "2026-01", "kind": "month"}, {"month": "2026-02", "kind": "month"}],
                 "direction": "increasing", "kind": "trend"},
     "measure": "revenue", "type": "boolean"},
], "type": "list"}


def messages(*, structured=True, fact_checks=False, tool_docs="compact"):
    enabled = schema.MEASURES - {"cash_in", "new_members"}
    sem = SimpleNamespace(no_items=False, profile={"fields": sorted(schema.FIELDS), "measures": sorted(enabled)})
    examples = [{"question": "Synthetic ordered business queries", "as_of_date": "2026-06-16", "plan": NESTED}]
    return build_messages("q", "2026-06-16", sem, enabled, [], examples,
                          structured_output=structured, source_fact_checks=fact_checks,
                          tool_docs=tool_docs, extended_tools=True, fields=schema.FIELDS)


@pytest.fixture(scope="module", params=[False, True], ids=["facts-off", "facts-on"])
def native_grammar(request):
    xgrammar = pytest.importorskip("xgrammar")
    from xgrammar.testing import _is_grammar_accept_string
    value = build_decoder_json_schema(schema.MEASURES - {"cash_in", "new_members"}, extended_tools=True,
                                      fields=schema.FIELDS, source_fact_checks=request.param)
    grammar = xgrammar.Grammar.from_json_schema(value, any_order=False)
    return request.param, lambda text: _is_grammar_accept_string(grammar, text)


def compact_examples(system):
    cards = json.loads(system.split("## Tool cards\n", 1)[1].split("\n\n", 1)[0])
    return {measure: card["example"] for measure, card in cards.items()}


def test_all_compact_plan_examples_belong_to_native_decoder_grammar(native_grammar):
    fact_checks, accepts = native_grammar
    plans = compact_examples(messages(fact_checks=fact_checks)[0]["content"])
    assert len(plans) >= 40
    rejected = [name for name, plan in plans.items() if not accepts(json.dumps(plan, ensure_ascii=False))]
    assert rejected == [], f"native serving grammar rejects advertised plan examples: {rejected}"


@pytest.mark.parametrize("tool_docs", ["legacy", "compact"])
def test_worked_nested_plans_preserve_content_and_belong_to_native_grammar(native_grammar, tool_docs):
    fact_checks, accepts = native_grammar
    content = messages(fact_checks=fact_checks, tool_docs=tool_docs)[1]["content"]
    encoded, = re.findall(r"```json\n(.*?)\n```", content, re.S)
    assert json.loads(encoded) == NESTED
    schema.validate(json.loads(encoded))
    assert accepts(encoded), "worked example teaches an object order the native decoder rejects"


def test_native_grammar_enforces_where_period_by_pick_having_order(native_grammar):
    _, accepts = native_grammar
    plan = {"type":"number", "measure":"revenue", "where":[{"field":"staff","value":"A"}],
            "period":{"kind":"this_month"}, "by":"staff", "pick":{"k":1,"output":"count"},
            "having":{"op":"gt","value":0}}
    assert accepts(json.dumps(plan))
    for first, second in [("where","period"), ("period","by"), ("pick","having")]:
        keys = list(plan)
        left, right = keys.index(first), keys.index(second)
        keys[left], keys[right] = keys[right], keys[left]
        assert not accepts(json.dumps({key: plan[key] for key in keys})), (first,second)
    assert not accepts(json.dumps(plan,sort_keys=True))
    assert not accepts('{"type":"number"}')
    assert not accepts('{"type":"number","measure":"revenue","type":"number"}')


def test_structured_compact_examples_have_identical_semantics_to_nonstructured():
    plain = compact_examples(messages(structured=False)[0]["content"])
    structured = compact_examples(messages()[0]["content"])
    assert plain == structured


# Phone follow-on adds schedule counts, sale-cohort devices and recorded visit
# ranking to extended contracts. The complete core surface is frozen separately.
# Both snapshots include the reviewed per_day argument restrictions; the V47
# permission audit preserves every other byte. Compact documents total/group grain,
# half-open age cuts and one enabled ordered-numeric example.
@pytest.mark.parametrize("tool_docs,expected", [
    ("legacy", "ba243f05e296d65f6bcd3d81bd334ed21a12b239dd71894bc7d376dc23087424"),
    ("compact", "9d223d39b18e0700f272c1c8fd7788dc17f6e9cc7a2b54720bbd7d410b93a967"),
])
def test_nonstructured_prompt_bytes_remain_frozen(tool_docs, expected):
    actual = hashlib.sha256(json.dumps(messages(structured=False,tool_docs=tool_docs),ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    assert actual == expected
