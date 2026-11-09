"""Structural decoding keeps syntax closed; semantic validation remains mandatory."""
import pytest
from jsonschema import Draft202012Validator

from src.plan import json_schema, schema


def decoder(**kwargs):
    assert hasattr(json_schema, "build_decoder_json_schema"), "missing serving-compatible decoder builder"
    value = json_schema.build_decoder_json_schema({"revenue", "qty", "debt_left", "price_effect", "expiring_lots"}, extended_tools=True, **kwargs)
    Draft202012Validator.check_schema(value)
    return Draft202012Validator(value)


def test_decoder_has_no_backend_unsupported_keywords():
    value = decoder().schema
    def walk(node):
        if isinstance(node, dict):
            assert not (set(node) & {"if", "then", "else", "allOf", "uniqueItems"})
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(value)


@pytest.mark.parametrize("bad", [{}, {"type":"number"}, {"measure":"revenue"},
    {"type":"number", "measure":"revenue", "sql":"select 1"},
    {"type":"number", "measure":"revenue", "args":{"unit":"box"}},
    {"type":"number", "measure":"revenue", "args":{"sql":"x"}},
    {"type":"list", "items":[]}, {"type":"list", "items":[{"type":"number"}]},
    {"type":"number", "measure":"revenue", "period":{"kind":"day"}},
    {"type":"number", "measure":"revenue", "where":[{"field":"staff", "op":"in", "value":"A"}]},
    {"type":"table", "measure":"revenue"},
    {"type":"unsupported", "extra":True},
])
def test_decoder_rejects_missing_required_or_unknown_keys(bad):
    assert not decoder().is_valid(bad)


@pytest.mark.parametrize("plan", [
    {"type":"number", "measure":"revenue"},
    {"type":"percent", "measure":"revenue", "compare":{"kind":"share"}},
    {"type":"date", "measure":"revenue", "by":"day", "pick":{"k":1,"output":"key"}},
    {"type":"string", "measure":"revenue", "by":"staff", "pick":{"k":1,"output":"key"}},
    {"type":"list", "measure":"revenue", "by":"staff", "pick":{"k":3,"output":"key"}},
    {"type":"table", "measure":"revenue", "by":"staff", "pick":{"output":"table"}},
    {"type":"boolean", "measure":"revenue", "compare":{"kind":"gt", "other":{"type":"number", "measure":"revenue"}}},
    {"type":"list", "items":[{"type":"list", "items":[{"type":"number", "measure":"revenue"}]}]},
    {"type":"unsupported", "reason":"cannot express"},
])
def test_decoder_covers_all_output_types_and_recursive_ordered_lists(plan):
    assert decoder().is_valid(plan)
    schema.validate(plan)


def test_runtime_still_rejects_duplicate_age_edges_and_invalid_measure_combinations():
    buckets = {"type":"table", "measure":"debt_left", "by":"debt_age_bucket", "args":{"age_buckets":[0,7,7]}}
    wrong_output = {"type":"number", "measure":"price_effect", "args":{"n":3,"date":"2026-06-01"}, "where":[{"field":"item","value":"X"}]}
    for plan in [buckets, wrong_output]:
        with pytest.raises(schema.PlanError):
            schema.validate(plan)
    assert not decoder().is_valid({"type":"number","measure":"price_effect","args":{"n":101,"date":"2026-06-01"}})
    assert decoder().is_valid({"type":"number","measure":"expiring_lots","args":{"n":365}})


def test_fact_schema_enabled_only_at_root_and_enum_is_closed():
    request = {"type":"unanswerable", "fact":"customer_address"}
    assert not decoder().is_valid(request)
    checked = decoder(source_fact_checks=True)
    assert checked.is_valid(request)
    assert not checked.is_valid({**request,"fact":"invented"})
    assert not checked.is_valid({**request,"reason":"model says missing"})
    assert not checked.is_valid({"type":"list","items":[request]})
    semantic = Draft202012Validator(json_schema.build_plan_json_schema({"revenue"}, source_fact_checks=True))
    assert semantic.is_valid(request) and not semantic.is_valid({"type":"list","items":[request]})


def test_decoder_respects_selected_core_fields_comparisons_and_profile():
    value = json_schema.build_decoder_json_schema({"revenue", "price_effect"}, {"diff"}, fields={"staff"},
                                                 profile={"size_basis":"catalogue"})
    validator = Draft202012Validator(value)
    assert validator.is_valid({"type":"number", "measure":"revenue", "where":[{"field":"staff", "value":"A"}]})
    for plan in [
        {"type":"number", "measure":"price_effect"},
        {"type":"number", "measure":"revenue", "where":[{"field":"item", "value":"X"}]},
        {"type":"table", "measure":"revenue", "by":"item"},
        {"type":"percent", "measure":"revenue", "compare":{"kind":"share"}},
    ]:
        assert not validator.is_valid(plan)
