"""Recorded order terms count orders independently of outstanding balances."""
import datetime as dt
import importlib
import importlib.util
from dataclasses import replace

import pandas as pd
import pytest

from src.plan.compiler import ExecError, Unanswerable, run
from src.plan.names import NameIndex
from src.plan.semantic import Semantic, make_profile, write_tables


AS_OF = dt.date(2028, 4, 12)
FUTURE = [{"field": "due_date", "op": "gt", "value": AS_OF.isoformat()}]
CREDIT = {"field": "payment_method", "value": "debt"}


@pytest.fixture
def term_sem(tmp_path):
    def make(*, unknown_credit=False, raw_payment_method=False):
        rows = [
            ("A", "2028-04-01", "completed", True, True, 100, 100, "2028-04-13"),
            ("B", "2028-04-02", "completed", True, True, 100, 20, "2028-04-14"),
            ("C", "2028-04-11", "shipping", True, True, 100, 0, "2028-05-01"),
            ("D", "2028-04-01", "cancelled", False, True, 100, 0, "2028-04-15"),
            ("E", "2028-04-01", "returned", False, True, 100, 0, "2028-04-16"),
            ("F", "2028-04-13", "completed", True, True, 100, 0, "2028-04-30"),
            ("G", "2028-04-04", "completed", True, None, 100, 0, None),
            ("H", "2028-04-02", "completed", True, False, 100, 100, "2028-04-20"),
            ("J", "2028-04-11", "completed", True, True, 100, 100, "2028-04-12"),
        ]
        orders = pd.DataFrame(rows, columns=["order_id", "d", "status", "counted", "debt", "order_total", "paid", "due_date"])
        if unknown_credit:
            orders.loc[orders.order_id == "B", "debt"] = None
        orders["d"] = pd.to_datetime(orders["d"])
        orders["walk_in"] = True
        if raw_payment_method:
            orders["payment_method"] = orders["pmc"] = orders["debt"].map({True: "debt", False: "cash"})
        terms = orders[["order_id", "due_date"]].copy()
        terms["due_date"] = pd.to_datetime(terms["due_date"])
        terms["source"] = "declared credit terms"
        # An identical repeated term and two line items must still count A once.
        terms = pd.concat([terms, terms[terms.order_id == "A"]], ignore_index=True)
        lines = pd.DataFrame([("A", "p1", "Product", 1), ("A", "p1", "Product", 2),
                              ("B", "p1", "Product", 1)], columns=["order_id", "ik", "item_name", "qty_base"])
        lines = lines.merge(orders.drop(columns="due_date"), on="order_id")
        labels = pd.DataFrame([("p1", "Product")], columns=["ik", "label"])
        path = tmp_path / f"terms-{unknown_credit}-{raw_payment_method}.duckdb"
        write_tables(path, orders.drop(columns="due_date"), lines, labels,
                     pd.DataFrame(columns=["ckey", "label"]), order_terms=terms)
        import duckdb
        with duckdb.connect(str(path), read_only=True) as con:
            profile = make_profile(con, True, False, False, dt.date(2028, 4, 1), dt.date(2028, 4, 30))
        sem = Semantic(biz="synthetic_terms", path=path, status="ok", roles={}, checks=[],
                       data_min=dt.date(2028, 4, 1), data_end=dt.date(2028, 4, 30), coded_items=True,
                       coded_customers=False, has_customers=False, no_items=False, profile=profile)
        return sem
    return make


def terms_module():
    assert importlib.util.find_spec("src.plan.order_terms") is not None, "order-term cohort compiler missing"
    return importlib.import_module("src.plan.order_terms")


def count(sem, where, *, period=(None, AS_OF), by=None):
    helper = terms_module()
    names = NameIndex.from_semantic(sem)
    query = helper.compile_order_terms_count({}, where, period, by, sem, names, AS_OF)
    return run(sem, query), query


def test_paid_orders_and_partial_orders_are_counted_without_a_debt_balance(term_sem):
    rows, query = count(term_sem(), FUTURE + [CREDIT])
    assert rows == [(3,)]  # A is fully paid; B is partly paid; C is shipping.
    assert "payments" not in query.sql and "owed" not in query.sql and "paid" not in query.sql


def test_due_dates_do_not_implicitly_require_credit_when_question_does_not(term_sem):
    assert count(term_sem(), FUTURE)[0] == [(4,)]  # H has a recorded term, but is not credit.


@pytest.mark.parametrize("predicate,expected", [
    ({"field": "due_date", "op": "eq", "value": "2028-04-12"}, 1),
    ({"field": "due_date", "op": "gte", "value": "2028-04-12"}, 4),
    ({"field": "days_overdue", "op": "lt", "value": 0}, 3),
    ({"field": "days_overdue", "op": "eq", "value": 0}, 1),
    ({"field": "days_overdue", "op": "gt", "value": 0}, 0),
])
def test_inclusive_boundaries_and_missing_due_dates_follow_predicate(predicate, expected, term_sem):
    assert count(term_sem(), [predicate, CREDIT])[0] == [(expected,)]


def test_order_period_is_separate_from_due_date_and_overdue_anchor(term_sem):
    where = [{"field": "days_overdue", "op": "lt", "value": 0}, CREDIT]
    assert count(term_sem(), where, period=(dt.date(2028, 4, 1), dt.date(2028, 4, 1)))[0] == [(1,)]


def test_item_filter_and_repeated_terms_do_not_multiply_order_count(term_sem):
    where = FUTURE + [CREDIT, {"field": "item", "value": "Product"}]
    assert count(term_sem(), where)[0] == [(2,)]


def test_explicit_status_can_select_cancelled_orders_without_changing_default(term_sem):
    where = FUTURE + [CREDIT, {"field": "status", "value": "cancelled"}]
    assert count(term_sem(), where)[0] == [(1,)]


def test_recorded_payment_method_uses_the_original_payment_class(term_sem):
    sem = term_sem(raw_payment_method=True)
    assert count(sem, FUTURE + [{"field": "payment_method", "value": "cash"}])[0] == [(1,)]


def test_unknown_credit_cannot_be_silently_interpreted_as_no_credit(term_sem):
    with pytest.raises(ExecError, match="credit|debt"):
        count(term_sem(unknown_credit=True), FUTURE + [CREDIT])


def test_unrecorded_payment_classes_still_require_payment_source(term_sem):
    with pytest.raises((ExecError, Unanswerable), match="payment_method"):
        count(term_sem(), FUTURE + [{"field": "payment_method", "value": "cash"}])


def test_missing_due_date_source_is_unanswerable_not_zero(term_sem):
    sem = term_sem()
    sem = replace(sem, profile={**sem.profile, "fields": [f for f in sem.profile["fields"] if f not in {"due_date", "days_overdue"}]})
    with pytest.raises(Unanswerable, match="due_date"):
        count(sem, FUTURE)


def test_conflicting_term_source_prevents_counting_even_without_balance_source(term_sem):
    sem = term_sem()
    sem = replace(sem, profile={**sem.profile, "source_errors": [{"source": "terms", "error": "conflicting dates",
                       "critical": False, "fields": ["due_date", "days_overdue"], "measures": []}]})
    with pytest.raises(ExecError, match="conflicting"):
        count(sem, FUTURE)


@pytest.mark.parametrize("measure,where,expected", [
    ("order_count", FUTURE, True),
    ("order_count", [{"field": "days_overdue", "op": "lt", "value": 0}], True),
    ("order_count", FUTURE + [{"field": "debt_age", "op": "gt", "value": 1}], False),
    ("debt_left", FUTURE, False),
    ("revenue", FUTURE, False),
    ("order_count", [CREDIT], False),
])
def test_extension_dispatch_is_limited_to_order_term_predicates(measure, where, expected):
    assert terms_module().is_order_terms_count(measure, where) is expected


def test_order_term_count_is_reachable_through_the_plan_executor(term_sem):
    from src.plan.engine import evaluate
    from src.plan.json_schema import validate_surface
    from src.plan.schema import validate

    sem = term_sem()
    plan = {"type": "number", "measure": "order_count", "period": {"kind": "all"}, "where": FUTURE + [CREDIT]}
    validate(plan)
    validate_surface(plan, True, profile=sem.profile)
    assert evaluate(plan, sem, NameIndex.from_semantic(sem), AS_OF.isoformat(), None) == {"type": "number", "answer": 3}
    with pytest.raises(ValueError, match="disabled filter"):
        validate_surface(plan, False, profile=sem.profile)


@pytest.mark.parametrize("measure,where", [
    ("revenue", FUTURE), ("qty", FUTURE), ("status_count", FUTURE),
    ("order_count", [{"field": "debt_age", "op": "gt", "value": 1}]),
])
def test_other_measures_and_debt_age_keep_their_existing_state_guards(measure, where):
    from src.plan.schema import validate

    with pytest.raises(ValueError, match="debt"):
        validate({"type": "number", "measure": measure, "where": where})
