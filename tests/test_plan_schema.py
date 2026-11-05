import pytest
from src.plan.schema import validate, PlanError

def test_valid_mvp_plan():
    p = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-03"}}
    assert validate(p) is p

def test_unsupported_and_unanswerable_are_valid():
    validate({"type": "unsupported", "reason": "x"})
    validate({"type": "unanswerable", "reason": "x"})

@pytest.mark.parametrize("plan,msg", [
    ({"type": "number", "measure": "nope"}, "unknown measure"),
    ({"type": "number", "measure": "revenue", "period": {"kind": "month"}}, "misses"),
    ({"type": "number", "measure": "revenue", "where": [{"field": "item", "op": "in", "value": "a"}]}, "list"),
    ({"type": "string", "measure": "revenue", "pick": {"k": 1}}, "pick needs by"),
    ({"type": "percent", "measure": "revenue", "compare": {"kind": "trend"}}, "compare"),
])
def test_invalid_plans(plan, msg):
    with pytest.raises(PlanError, match=msg):
        validate(plan)

@pytest.mark.parametrize("plan", [
    {"type": "number", "measure": "revenue", "by": ["item"]},
    {"type": "number", "measure": ["revenue"]},
    {"type": ["number"]},
    {"type": "number", "measure": "revenue", "where": [{"field": ["item"], "value": "a"}]},
    {"type": "number", "measure": "revenue", "where": [{"field": "item", "op": ["eq"], "value": "a"}]},
    {"type": "number", "measure": "revenue", "period": {"kind": ["day"]}},
    {"type": "number", "measure": "revenue", "by": "item", "pick": {"order": ["asc"]}},
    {"type": "number", "measure": "revenue", "by": "item", "pick": {"output": {"a": 1}}},
    {"type": "percent", "measure": "revenue", "compare": {"kind": ["diff"]}},
    {"type": "percent", "measure": "revenue", "compare": {"kind": "diff", "vs": ["previous"]}},
])
def test_wrong_shape_values_raise_plan_error(plan):
    with pytest.raises(PlanError):
        validate(plan)

def test_disabled_measure():
    with pytest.raises(PlanError, match="not available"):
        validate({"type": "number", "measure": "qty", "period": {"kind": "today"}}, enabled={"revenue"})
