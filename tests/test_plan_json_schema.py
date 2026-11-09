"""Use the already installed system JSON Schema validator, no runtime dependency."""
import json
import subprocess

import pytest


def schema_accepts(plans, enabled=None, comparisons=None, *, extended_tools=False, profile=None):
    from src.plan.json_schema import build_plan_json_schema
    schema = build_plan_json_schema(enabled or {"revenue", "qty", "import_qty"}, comparisons, extended_tools=extended_tools, profile=profile)
    code = '''import json,sys
from jsonschema import Draft202012Validator
s,plans=json.load(sys.stdin)
Draft202012Validator.check_schema(s)
v=Draft202012Validator(s)
print(json.dumps([not list(v.iter_errors(p)) for p in plans]))'''
    proc = subprocess.run(["python", "-c", code], input=json.dumps([schema, plans]), text=True, capture_output=True)
    if proc.returncode and "No module named 'jsonschema'" in proc.stderr:
        pytest.skip("no already-installed JSON Schema validator available")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_recursive_schema_covers_periods_comparisons_and_null_defaults():
    periods=[{"kind":"day","date":"2026-01-02"},{"kind":"range","from":"2026-01-01","to":"2026-01-03"},
             {"kind":"month","month":3},{"kind":"month","month":"2026-03"}, {"kind":"quarter","q":2},
             {"kind":"year","year":2026}, {"kind":"tet","year":2026},{"kind":"last_n_days","n":3},
             {"kind":"until","date":"2026-01-03"}]
    periods += [{"kind":k} for k in ["all","today","yesterday","this_week","last_week","this_month","last_month","ytd"]]
    base={"type":"number","measure":"revenue"}
    plans=[base | {"period":p} for p in periods]
    plans += [base | {"period":None,"by":None,"pick":None,"compare":None,"having":None,"where":None}]
    filters=[{"field":"staff","op":"in","value":["A","B"]},{"field":"walk_in","value":True},
             {"field":"order_revenue","op":"gte","value":3}]
    plans += [base | {"where":filters,"args":{"per_day":True,"sold_before":False}}]
    plans += [base | {"compare":{"kind":kind,"vs":{"kind":"last_month"}}} for kind in ["diff","pct_change"]]
    plans += [{"type":"percent","measure":"revenue","compare":{"kind":"share","denom_where":filters}},
              {"type":"percent","measure":"revenue","compare":{"kind":"pct_vs","where":filters}},
              {"type":"boolean","measure":"revenue","compare":{"kind":"trend","direction":"increasing","periods":periods[:2]}},
              {"type":"boolean","measure":"revenue","compare":{"kind":"gt","other":base}}]
    plans += [{"type":"list","items":[{"type":"list","items":[base,base]}]},
              {"type":"table","measure":"revenue","by":"staff","pick":{"output":"table"}},
              {"type":"list","measure":"revenue","by":"staff","pick":{"output":"value","k":3}},
              {"type":"number","measure":"qty","by":"item","having":{"op":"gt","value":2},"pick":{"output":"count"}},
              {"type":"unsupported","reason":"unexpressible"}]
    assert schema_accepts(plans)==[True]*len(plans)


@pytest.mark.parametrize("bad", [
    {"type":"unanswerable"}, {"type":"list","items":[{"type":"unanswerable"}]},
    {"type":"list","items":[]}, {"type":"number","measure":"revenue","period":{"kind":"day"}},
    {"type":"number","measure":"revenue","where":[{"field":"staff","op":"in","value":"A"}]},
    {"type":"number","measure":"revenue","args":{"sql":"select secret"}},
    {"type":"boolean","measure":"revenue","compare":{"kind":"gt","other":{"type":"list","items":[]}}},
    {"type":"boolean","measure":"revenue","compare":{"kind":"trend","direction":"increasing","periods":[{"kind":"today"}]}},
])
def test_schema_excludes_invalid_nested_syntax_and_unanswerable(bad):
    assert schema_accepts([bad])==[False]


def test_schema_uses_enabled_unrecorded_measure_and_comparison_catalog():
    from src.plan.json_schema import build_plan_json_schema
    from src.plan import schema
    result=build_plan_json_schema({"debt_left"},{"diff"})
    assert schema_accepts([{"type":"number","measure":"debt_left"}],{"debt_left"})==[True]
    assert schema_accepts([{"type":"percent","measure":"revenue","compare":{"kind":"share"}}], comparisons={"diff"})==[False]
    assert set(result["$defs"]["filter"]["properties"]["field"]["enum"]) <= schema.FIELDS


def test_schema_enforces_output_shapes_and_live_measure_arguments():
    assert schema_accepts([
        {"type":"table","measure":"revenue"},
        {"type":"number","measure":"revenue","by":"staff","pick":{"k":3,"output":"value"}},
        {"type":"number","measure":"revenue","args":{"unit":"pack"}},
        {"type":"list","measure":"revenue","by":"staff","pick":{"output":"table"}},
    ])==[False,False,False,False]
    from src.plan.json_schema import build_plan_json_schema
    core=build_plan_json_schema({"debt_left"})
    extended=build_plan_json_schema({"debt_left"},extended_tools=True)
    assert "age_buckets" not in core["$defs"]["args"]["properties"]
    assert "age_buckets" in extended["$defs"]["args"]["properties"]
    assert "target_price" not in extended["$defs"]["args"]["properties"]


def test_schema_constrains_rule_authorized_filter_and_grouping_fields():
    from src.plan.json_schema import build_plan_json_schema
    result=build_plan_json_schema({"revenue"}, fields={"staff"}, extended_tools=True)
    assert result["$defs"]["filter"]["properties"]["field"]["enum"]==["staff"]
    assert "item" not in result["$defs"]["aggregate"]["properties"]["by"]["anyOf"][0]["enum"]
    assert "staff" in result["$defs"]["aggregate"]["properties"]["by"]["anyOf"][0]["enum"]


@pytest.mark.parametrize("selector", ["by","pick","having","compare"])
def test_gt_numeric_other_accepts_only_null_optional_selectors(selector):
    from src.plan.schema import validate
    other={"type":"number","measure":"revenue",selector:None}
    plan={"type":"boolean","measure":"revenue","compare":{"kind":"gt","other":other}}
    validate(plan,{"revenue"})
    nested={"type":"list","items":[{"type":"list","items":[plan]}]}
    assert schema_accepts([plan,nested])==[True,True]
    nonnull={"by":"staff","pick":{"k":1},"having":{"op":"gt","value":1},
             "compare":{"kind":"diff"}}[selector]
    invalid={"type":"boolean","measure":"revenue","compare":{"kind":"gt","other":other|{selector:nonnull}}}
    assert schema_accepts([invalid])==[False]


@pytest.mark.parametrize("field", ["rx","ingredient","brand","model_line","tradein","job","model","plate","warranty"])
def test_source_only_rejects_previously_unimplemented_filter_placeholders(field):
    from src.plan.json_schema import validate_surface
    from src.plan.schema import PlanError
    plan={"type":"number","measure":"revenue","where":[{"field":field,"value":True if field in {"rx","warranty","tradein"} else "X"}]}
    with pytest.raises(PlanError):
        validate_surface(plan)
    validate_surface(plan,True)
    assert schema_accepts([plan])==[False]
    assert schema_accepts([plan],extended_tools=True)==[True]


@pytest.mark.parametrize("by", ["brand","model_line","plate","model"])
def test_source_only_rejects_previously_unimplemented_grouping_placeholders(by):
    from src.plan.json_schema import validate_surface
    from src.plan.schema import PlanError
    plan={"type":"table","measure":"revenue","by":by}
    with pytest.raises(PlanError):
        validate_surface(plan)
    validate_surface(plan,True)
    assert schema_accepts([plan])==[False]
    assert schema_accepts([plan],extended_tools=True)==[True]


def test_source_only_size_requires_cafe_profile_and_qty_unit_stays_extended():
    from src.plan.json_schema import build_plan_json_schema,validate_surface
    from src.plan.schema import PlanError
    size={"type":"number","measure":"revenue","where":[{"field":"size","value":"M"}]}
    validate_surface(size,profile={"size_basis":"cafe_suffix"})
    with pytest.raises(PlanError):
        validate_surface(size)
    with pytest.raises(PlanError):
        validate_surface(size,profile={"size_basis":"catalogue"})
    core=build_plan_json_schema({"revenue"},profile={"size_basis":"catalogue"})
    cafe=build_plan_json_schema({"revenue"},profile={"size_basis":"cafe_suffix"})
    assert "size" not in core["$defs"]["filter"]["properties"]["field"]["enum"]
    assert "size" in cafe["$defs"]["filter"]["properties"]["field"]["enum"]
    with pytest.raises(PlanError):
        validate_surface({"type":"number","measure":"qty","args":{"unit":"pack"}})


def test_extended_diff_other_is_distinct_from_legacy_period_diff():
    from src.plan.json_schema import build_plan_json_schema,validate_surface
    from src.plan.schema import PlanError,validate
    where=[{"field":"item","value":"X"}]
    other={"type":"number","measure":"qty","args":{"unit":"piece"},"where":where}
    plan={"type":"number","measure":"import_qty","args":{"unit":"piece"},"where":where,
          "compare":{"kind":"diff","other":other}}
    validate(plan,{"import_qty","qty"})
    validate_surface(plan,True)
    with pytest.raises(PlanError):
        validate_surface(plan)
    payloads=[plan,{"type":"list","items":[plan]},
              {**plan,"compare":{"kind":"diff","other":{**other,"by":"item"}}},
              {**plan,"compare":{"kind":"diff","other":other,"vs":"previous"}}]
    assert schema_accepts(payloads,{"import_qty","qty"},extended_tools=True)==[True,True,False,False]
    legacy={"type":"number","measure":"revenue","compare":{"kind":"diff","vs":"previous"}}
    assert schema_accepts([plan,legacy])==[False,True]


def test_area_is_unimplemented_on_both_surfaces():
    from src.plan.json_schema import validate_surface
    from src.plan.schema import PlanError
    plan={"type":"number","measure":"revenue","where":[{"field":"area","value":"Upstairs"}]}
    for extended in (False,True):
        with pytest.raises(PlanError):
            validate_surface(plan,extended)
        assert schema_accepts([plan],extended_tools=extended)==[False]
