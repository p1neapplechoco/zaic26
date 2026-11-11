"""Planner-facing contracts must describe plans the executable surface accepts."""
import json
from types import SimpleNamespace

import pytest

from src.plan import json_schema, schema
from src.plan.prompt import build_messages


def sem(profile=None):
    return SimpleNamespace(profile=profile or {"fields": ["item", "staff", "customer"], "measures": []}, no_items=False)


def test_compact_cards_are_enabled_and_argument_examples_validate():
    from src.plan import tool_contracts
    cards = tool_contracts.tool_cards({"revenue", "price_effect", "expiring_lots", "delivery_orders", "cash_in", "new_members"}, extended_tools=True)
    assert set(cards) == {"revenue", "price_effect", "expiring_lots", "delivery_orders", "new_members"}
    assert set(cards["price_effect"]["arguments"]) == {"date", "target_price", "n"}
    assert cards["price_effect"]["arguments"]["n"]["maximum"] == 100
    assert "maximum" not in cards["expiring_lots"]["arguments"]["n"] or cards["expiring_lots"]["arguments"]["n"]["maximum"] > 100
    for name, card in cards.items():
        assert card["required_facts"] and card["limits"] and card["output"]
        schema.validate(card["example"], set(cards))
        json_schema.validate_surface(card["example"], True)
        assert card["example"]["measure"] == name


def test_compact_surface_omits_area_and_selects_relevant_cards_with_recall_index():
    messages = build_messages("Doanh thu tháng này?", "2026-06-16", sem(),
                              {"revenue", "stock", "debt_left"}, [], [], tool_docs="compact", extended_tools=True)
    system = messages[0]["content"]
    index = json.loads(system.split("## Tool index\n", 1)[1].split("\n\n", 1)[0])
    cards = json.loads(system.split("## Tool cards\n", 1)[1].split("\n\n", 1)[0])
    assert set(index) == {"revenue", "stock", "debt_left"}
    assert set(cards) == {"revenue"}
    assert '"area"' not in system
    fallback = build_messages("q", "2026-06-16", sem(), set(index), [], [], tool_docs="compact", extended_tools=True)[0]["content"]
    fallback_cards = json.loads(fallback.split("## Tool cards\n", 1)[1].split("\n\n", 1)[0])
    assert set(fallback_cards) == set(index)


def test_fact_request_is_opt_in_bounded_and_disallows_nested_requests():
    enabled = {"revenue"}
    normal = build_messages("Địa chỉ khách?", "2026-06-16", sem(), enabled, [], [], tool_docs="compact")[0]["content"]
    assert '"type":"unanswerable"' not in normal
    checked = build_messages("Địa chỉ khách?", "2026-06-16", sem(), enabled, [], [],
                             tool_docs="compact", source_fact_checks=True)[0]["content"]
    assert '"type":"unanswerable","fact":' in checked
    assert "customer_address" in checked and "independently" in checked and "top level" in checked
    assert "Never write an `unanswerable` plan" not in checked
    with pytest.raises(ValueError, match="tool_docs"):
        build_messages("q", "2026-06-16", sem(), enabled, [], [], tool_docs="unknown")


def test_every_live_card_example_passes_runtime_and_semantic_schema():
    from jsonschema import Draft202012Validator
    from src.plan.tool_contracts import tool_cards
    cards = tool_cards(schema.MEASURES, extended_tools=True)
    validator = Draft202012Validator(json_schema.build_plan_json_schema(set(cards), extended_tools=True))
    for measure, card in cards.items():
        schema.validate(card["example"], set(cards))
        json_schema.validate_surface(card["example"], True)
        assert validator.is_valid(card["example"]), measure


def test_price_date_card_requires_history_even_for_explicit_event_date():
    from src.plan.tool_contracts import tool_cards
    cards = tool_cards({"price_change_date", "price_effect"}, extended_tools=True)
    date_card = cards["price_change_date"]
    assert date_card["required_facts"] == ["price_history"]
    assert "explicit date does not need price history" not in " ".join(date_card["limits"])
    assert not any("price_effect" in limit or "n 1..100" in limit for limit in date_card["limits"])
    assert any("explicit date does not need price history" in limit for limit in cards["price_effect"]["limits"])


def test_nearest_expiry_card_has_no_horizon_argument_or_limit():
    from src.plan.tool_contracts import tool_cards
    cards = tool_cards({"nearest_expiry", "expiring_lots"}, extended_tools=True)
    nearest = cards["nearest_expiry"]
    assert nearest["arguments"] == {}
    assert not any("D+n" in limit or "n positive" in limit for limit in nearest["limits"])
    assert any("no upper horizon" in limit for limit in nearest["limits"])
    assert any("D+n" in limit for limit in cards["expiring_lots"]["limits"])


@pytest.mark.parametrize("measure, argument, limit", [
    ("price_effect", "target_price", "date OR target_price"),
    ("delivery_orders", "min_batches", "period selects order cohort"),
])
def test_legacy_extended_prompt_exposes_executable_operation_contracts(measure, argument, limit):
    system = build_messages("q", "2026-06-16", sem(), {measure}, [], [],
                            comparisons={"diff"}, extended_tools=True)[0]["content"]
    contracts = json.loads(system.split('## Executable tool contracts\n', 1)[1].split('\n', 1)[0])
    assert set(contracts) == {measure}
    assert argument in contracts[measure]['arguments']
    assert any(limit in text for text in contracts[measure]['limits'])
    assert "## Parser side" not in system


def test_legacy_cross_measure_diff_needs_both_operands_and_comparison_permission():
    from src.plan.prompt import dsl_text
    assert 'other:numeric leaf' in dsl_text({'import_qty', 'qty'}, {'diff'}, extended_tools=True)
    assert 'other:numeric leaf' not in dsl_text({'import_qty'}, {'diff'}, extended_tools=True)
    assert 'other:numeric leaf' not in dsl_text({'import_qty', 'qty'}, {'share'}, extended_tools=True)


def test_core_prompt_keeps_its_pre_extension_contract():
    system = build_messages("q", "2026-06-16", sem(), {"price_effect"}, [], [])[0]["content"]
    assert "exactly one `date`/`target_price`" not in system
    assert "## Auxiliary relations" not in system


def test_legacy_extended_subset_omits_disabled_operation_contracts():
    from src.plan.prompt import dsl_text
    text = dsl_text({'revenue'}, {'share'}, extended_tools=True)
    assert 'target_price' not in text
    assert '`delivery_orders`' not in text
    assert 'kind: diff, other:' not in text
