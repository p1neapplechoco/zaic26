"""The serving grammar must preserve the selected source-field boundary."""
import json

from jsonschema import Draft202012Validator
import pytest

from src.plan import schema
from src.plan.json_schema import build_decoder_json_schema, decoder_ordered_plan


@pytest.mark.parametrize("measure,field", [("instalments_matured", "customer"),
                                            ("warrantied_devices", "item")])
@pytest.mark.parametrize("fact_checks", [False, True])
@pytest.mark.parametrize("fields", [{"staff"}, set()])
def test_native_phone_counts_reject_filters_outside_selected_source_fields(measure, field, fact_checks, fields):
    xgrammar = pytest.importorskip("xgrammar")
    from xgrammar.testing import _is_grammar_accept_string

    value = build_decoder_json_schema(schema.MEASURES - {"cash_in", "new_members"},
                                     extended_tools=True, fields=fields, source_fact_checks=fact_checks)
    validator = Draft202012Validator(value)
    grammar = xgrammar.Grammar.from_json_schema(value, any_order=False)
    plan = {"type": "number", "measure": measure,
            "period": {"kind": "until", "date": "2030-03-12"}}
    for where, expected in [(None, True), ([], True),
                            ([{"field": field, "value": "Synthetic candidate"}], False),
                            ([{"field": "staff", "value": "Synthetic candidate"}], False)]:
        leaf = {**plan, "where": where}
        for candidate in (leaf, {"type": "list", "items": [leaf]}):
            encoded = decoder_ordered_plan(candidate, extended_tools=True)
            assert validator.is_valid(encoded) is expected
            assert _is_grammar_accept_string(grammar, json.dumps(encoded)) is expected


@pytest.mark.parametrize("measure,field", [("instalments_matured", "customer"),
                                            ("warrantied_devices", "item")])
def test_native_phone_counts_preserve_selected_source_filters(measure, field):
    xgrammar = pytest.importorskip("xgrammar")
    from xgrammar.testing import _is_grammar_accept_string

    value = build_decoder_json_schema(schema.MEASURES - {"cash_in", "new_members"},
                                     extended_tools=True, fields={field})
    grammar = xgrammar.Grammar.from_json_schema(value, any_order=False)
    plan = {"type": "number", "measure": measure,
            "where": [{"field": field, "value": "Synthetic candidate"}],
            "period": {"kind": "until", "date": "2030-03-12"}}
    encoded = decoder_ordered_plan(plan, extended_tools=True)
    assert Draft202012Validator(value).is_valid(encoded)
    assert _is_grammar_accept_string(grammar, json.dumps(encoded))
