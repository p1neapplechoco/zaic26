"""Independent order-payable and sold-unit averages with source-grain guards."""
import pytest

from src.plan.compiler import ExecError
from src.plan.json_schema import validate_surface
from src.plan.schema import PlanError, validate
from src.plan.tool_contracts import tool_cards
from test_plan_attributes_debt import sale
from test_plan_auxiliary import answer, aux
from test_plan_json_schema import schema_accepts


def test_payable_average_uses_one_total_per_counted_order_and_grouped_rounding(tmp_path):
    rows = [sale("A", "Phone", 200) | dict(qty=2, order_total=150, staff="An"),
            sale("A", "Cable", 20) | dict(order_total=150, staff="An"),
            sale("B", "Phone", 80) | dict(order_total=71, staff="An"),
            sale("C", "Case", 99) | dict(order_total=81, staff="Bình"),
            sale("R", "Case", 1000) | dict(status_raw="returned", staff="An"),
            sale("X", "Case", 2000) | dict(status_raw="cancelled", staff="An")]
    sem = aux(tmp_path, {"sales": rows})
    assert answer(sem, "avg_customer_pays")["answer"] == 101
    assert answer(sem, "avg_customer_pays", type="table", by="staff")["answer"]["rows"] == [["An", 111], ["Bình", 81]]
    assert answer(sem, "avg_customer_pays", where=[dict(field="staff", value="An")])["answer"] == 111
    # Existing revenue/order behavior remains a separate measure.
    assert answer(sem, "avg_order_value")["answer"] == 133


def test_payable_average_cannot_allocate_order_total_to_items(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 100)]})
    with pytest.raises(ExecError, match="filter|group|item"):
        answer(sem, "avg_customer_pays", where=[dict(field="item", value="Phone")])


def test_payable_average_missing_and_empty_sources_fail_closed(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 100) | dict(order_total=None)]})
    assert answer(sem, "avg_customer_pays")["type"] == "unanswerable"


def test_payable_average_partial_totals_and_zero_denominator_are_errors(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 100), sale("B", "Phone", 50) | dict(order_total=None)]})
    with pytest.raises(ExecError, match="payable|total"):
        answer(sem, "avg_customer_pays")
    with pytest.raises(ExecError, match="zero|no orders|empty"):
        answer(sem, "avg_customer_pays", period={"kind": "day", "date": "2026-06-10"})


def test_unit_average_weights_base_quantities_not_orders_or_price_labels(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 301) | dict(qty=2, qty_base=2, unit="cup"),
                                   sale("B", "Tea", 100) | dict(qty=1, qty_base=1, unit="cup"),
                                   sale("R", "Tea", 900) | dict(status_raw="returned", qty=10, unit="cup")]})
    assert answer(sem, "avg_unit_revenue")["answer"] == 134
    assert answer(sem, "avg_order_value")["answer"] == 201


def test_unit_average_rejects_mixed_units_but_keeps_separate_item_groups(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Rice", 101) | dict(qty=2, unit="kg"),
                                   sale("B", "Oil", 202) | dict(qty=4, unit="litre")]})
    with pytest.raises(ExecError, match="unit|compatible"):
        answer(sem, "avg_unit_revenue")
    assert answer(sem, "avg_unit_revenue", type="table", by="item")["answer"]["rows"] == [["Oil", 51], ["Rice", 51]]


def test_unit_average_uses_converted_base_quantity_for_large_units(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 600) | dict(qty=2, unit="box"),
                                   sale("B", "Tea", 200) | dict(qty=2, unit="cup")],
                         "catalogue": [dict(item_id="Tea", item_name="Tea", base_unit="cup", big_unit="box", factor=3)]})
    assert answer(sem, "avg_unit_revenue")["answer"] == 100


@pytest.mark.parametrize("quantity", [None, 0, -1])
def test_unit_average_requires_positive_recorded_quantities(tmp_path, quantity):
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 100) | dict(qty=quantity, qty_base=quantity, unit="cup"),
                                   sale("B", "Tea", 50) | dict(qty=1, unit="cup")]})
    with pytest.raises(ExecError, match="quantity|quantities"):
        answer(sem, "avg_unit_revenue")


def test_unit_average_rejects_missing_revenue_and_empty_period(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 100) | dict(qty=1, unit="cup"),
                                   sale("B", "Tea", 50) | dict(amount=None, unit="cup")]})
    with pytest.raises(ExecError, match="revenue|amount"):
        answer(sem, "avg_unit_revenue")
    with pytest.raises(ExecError, match="zero|no sale|empty"):
        answer(sem, "avg_unit_revenue", period={"kind": "day", "date": "2026-06-10"})


def test_unit_average_requires_a_quantity_source_and_excludes_service_fees(tmp_path):
    (tmp_path / "absent").mkdir()
    absent = aux(tmp_path / "absent", {"sales": [sale("A", "Tea", 100) | dict(qty=None)]})
    assert answer(absent, "avg_unit_revenue")["type"] == "unanswerable"
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 100) | dict(qty=2, unit="cup"),
                                   sale("A", "Phí phục vụ", 30) | dict(qty=None)]})
    assert answer(sem, "avg_unit_revenue")["answer"] == 50


@pytest.mark.parametrize("measure, dependency", [("avg_customer_pays", "customer_pays"),
                                                 ("avg_unit_revenue", "revenue")])
def test_average_inherits_its_source_dependency_error(tmp_path, measure, dependency):
    sem = aux(tmp_path, {"sales": [sale("A", "Tea", 100) | dict(unit="cup")]})
    sem.profile["source_errors"] = [dict(source="Unreadable book", measures=[dependency], fields=[], critical=False, error="not bound")]
    with pytest.raises(ExecError, match="Unreadable book"):
        answer(sem, measure)


def test_unknown_unit_device_cohort_reconciles_exact_selected_items(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Device One", 301) | dict(qty=2, imei="S1 / S2", item_group="devices"),
                                   sale("A", "Case", 20) | dict(item_group="accessories"),
                                   sale("B", "Device Two", 100) | dict(qty=1, imei="S3", item_group="devices")]})
    assert answer(sem, "avg_unit_revenue", where=[dict(field="item_group", value="devices")])["answer"] == 134
    with pytest.raises(ExecError, match="unit|device|quantity"):
        answer(sem, "avg_unit_revenue")


def test_unknown_multi_item_quantities_need_complete_device_witnesses(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Device One", 301) | dict(qty=2, imei="S1"),
                                   sale("B", "Device Two", 100) | dict(qty=1, imei="S3")]})
    with pytest.raises(ExecError, match="unit|device|quantity"):
        answer(sem, "avg_unit_revenue")


def test_average_contracts_are_extended_only_and_take_no_unimplemented_args():
    names = {"avg_customer_pays", "avg_unit_revenue"}
    plans = [dict(type="number", measure=m, period={"kind": "this_month"}) for m in sorted(names)]
    for plan in plans:
        validate(plan)
        validate_surface(plan, True)
        with pytest.raises(PlanError, match="disabled"):
            validate_surface(plan, False)
        with pytest.raises(PlanError, match="args"):
            validate(plan | dict(args={"per_day": True}))
    assert schema_accepts(plans, names, extended_tools=True) == [True, True]
    assert schema_accepts(plans, names | {"revenue"}) == [False, False]
    cards = tool_cards(names, extended_tools=True)
    assert set(cards) == names
    assert all(not card["arguments"] for card in cards.values())
    assert "order" in cards["avg_customer_pays"]["summary"]
    assert "quantity" in cards["avg_unit_revenue"]["summary"]
