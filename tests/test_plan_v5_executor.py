"""Behavioral regressions for temporal contracts and narrow v5 tools."""
import datetime as dt
from pathlib import Path

import pytest

from src.plan import periods, schema
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.rules import enabled_measures
from tests.test_plan_auxiliary import answer, aux, lots
from tests.test_plan_attributes_debt import sale


def test_explicit_integer_month_year_is_not_reinferred():
    assert periods.resolve({"kind": "month", "month": 3, "year": 2025}, "2026-06-16") == (
        dt.date(2025, 3, 1), dt.date(2025, 3, 31))


@pytest.mark.parametrize("period", [
    {"kind": "month", "month": "2025-03", "year": 2026},
    {"kind": "range", "from": "2026-06-10", "to": "2026-06-01"},
    {"kind": "last_n_days", "n": 0},
    {"kind": "last_n_days", "n": -1},
    {"kind": "last_n_days", "n": True},
    {"kind": "quarter", "q": 5, "year": 2026},
])
def test_invalid_periods_are_repairable_errors(period):
    with pytest.raises(schema.PlanError):
        periods.resolve(period, "2026-06-16")


@pytest.mark.parametrize("horizon", [120, 180])
def test_expiry_horizon_longer_than_price_effect_window_executes(tmp_path, horizon):
    sem = lots(tmp_path)
    assert answer(sem, "expiring_lots", args={"n": horizon}, period=None)["answer"] == 2
    assert answer(sem, "expiring_value", args={"n": horizon}, period=None)["answer"] == 26
    with pytest.raises(schema.PlanError, match="args.n"):
        schema.validate({"type": "percent", "measure": "price_effect", "args": {"date": "2026-06-01", "n": horizon},
                         "where": [{"field": "item", "value": "A"}]})


def test_expiry_date_overflow_remains_a_bounded_error(tmp_path):
    sem = lots(tmp_path)
    with pytest.raises((schema.PlanError, ExecError), match="horizon|date range|args.n"):
        answer(sem, "expiring_lots", args={"n": 10**30}, period=None)


def test_per_measure_argument_properties_keep_runtime_and_decoder_consistent():
    from src.plan.schema import argument_properties

    assert argument_properties("price_effect")["n"]["maximum"] == 100
    assert "maximum" not in argument_properties("expiring_lots")["n"]
    copied = argument_properties("expiring_lots")
    copied["n"]["minimum"] = -5
    assert argument_properties("expiring_lots")["n"]["minimum"] == 1


def _customer_days_sem(tmp_path):
    return aux(tmp_path, {"sales": [
        sale("A1", "I", day="2026-06-01", customer_id="C1", customer_name="An"),
        sale("A2", "I", day="2026-06-01", customer_id="C1", customer_name="An"),
        sale("A3", "I", day="2026-06-02", customer_id="C1", customer_name="An"),
        sale("A4", "I", day="2026-06-03", customer_id="C1", customer_name="An", status_raw="cancelled"),
        sale("A5", "I", day="2026-06-04", customer_id="C1", customer_name="An", status_raw="returned"),
        sale("B1", "I", day="2026-06-01", customer_id="C2", customer_name="Bình"),
        sale("B2", "I", day="2026-06-03", customer_id="C2", customer_name="Bình"),
        sale("W1", "I", day="2026-06-05", customer_name="Khách lẻ"),
    ]})


def test_customer_purchase_days_count_dates_not_orders_or_lines(tmp_path):
    sem = _customer_days_sem(tmp_path)
    result = answer(sem, "customer_purchase_days", type="table", by="customer")
    assert result["answer"]["rows"] == [["An", 2], ["Bình", 2]]
    assert answer(sem, "customer_purchase_days", type="string", by="customer",
                  pick={"k": 1, "output": "key"})["answer"] == "An"
    assert answer(sem, "customer_purchase_days", where=[{"field": "customer", "value": "C1"}])["answer"] == 2


def test_customer_purchase_days_require_customer_scope(tmp_path):
    sem = _customer_days_sem(tmp_path)
    with pytest.raises((schema.PlanError, ExecError), match="customer"):
        answer(sem, "customer_purchase_days")
    with pytest.raises((schema.PlanError, ExecError), match="customer|group"):
        answer(sem, "customer_purchase_days", type="table", by="staff")


def test_customer_purchase_days_do_not_reuse_staff_active_day_rules(tmp_path):
    sem = _customer_days_sem(tmp_path)
    with pytest.raises((schema.PlanError, ExecError), match="active_days|customer"):
        answer(sem, "active_days", by="customer", type="table")


def test_customer_loyalty_requires_approved_rule_row():
    public = Path("data/public_test/rulebook.md").read_text()
    assert "customer_purchase_days" in enabled_measures(public)
    edited = public.replace("**nhiều ngày có mua nhất**", "**nhiều đơn nhất**")
    assert edited != public
    assert "customer_purchase_days" not in enabled_measures(edited)
    train = Path("data/train/rulebook.md").read_text()
    assert "customer_purchase_days" not in enabled_measures(train)


def test_area_is_not_an_executable_filter_surface():
    from src.plan.json_schema import surface_fields

    assert "area" not in surface_fields(extended_tools=True)
