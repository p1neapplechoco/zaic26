from pathlib import Path

import pytest

from src.plan.engine import ExecError, evaluate
from src.plan.names import NameIndex


def ev(sem, plan): return evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-16", None)


def test_revenue_counts_only_counted_and_not_future(tiny_sem):
    assert ev(tiny_sem, {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}) == {"type": "number", "answer": 50000}


def test_cancel_rate_over_all_orders(tiny_sem):
    assert ev(tiny_sem, {"type": "percent", "measure": "cancel_rate", "period": {"kind": "this_month"}})["answer"] == 50.0


def test_pct_change_this_month_vs_previous(tiny_sem):
    r = ev(tiny_sem, {"type": "percent", "measure": "revenue", "period": {"kind": "this_month"}, "compare": {"kind": "pct_change", "vs": "previous"}})
    assert r == {"type": "percent", "answer": 100.0}   # 50000 vs 25000 (May 1–16)


def test_period_outside_data_is_unanswerable(tiny_sem):
    assert ev(tiny_sem, {"type": "number", "measure": "revenue", "period": {"kind": "year", "year": 2020}})["type"] == "unanswerable"


def test_period_after_today_inside_the_data_is_unanswerable(tiny_sem, import_sem):
    names = NameIndex.from_semantic(tiny_sem)
    for m in ("revenue", "order_count"):   # data runs to 2026-06-30 and has June orders
        r = evaluate({"type": "number", "measure": m, "period": {"kind": "month", "month": "2026-06"}}, tiny_sem, names, "2026-05-31", None)
        assert r["type"] == "unanswerable"
    assert ev(tiny_sem, {"type": "number", "measure": "revenue", "period": {"kind": "day", "date": "2026-06-20"}})["type"] == "unanswerable"
    sem = import_sem("slips")
    late = {"type": "number", "measure": "import_total", "period": {"kind": "range", "from": "2026-06-10", "to": "2026-06-30"}}
    assert evaluate(late, sem, NameIndex.from_semantic(sem), "2026-06-05", None)["type"] == "unanswerable"


def test_ranking_ties_by_key(tiny_sem):
    r = ev(tiny_sem, {"type": "list", "measure": "order_count", "by": "day", "period": {"kind": "all"}, "pick": {"k": 2, "output": "key"}})
    assert r["answer"] == ["2026-05-10", "2026-06-02"]   # one counted order each: tie broken by key


def test_ranking_ties_ignore_float_noise():
    from src.plan.engine import _sort

    v = {"b": 0.1 + 0.2, "a": 0.3, "c": 0.2}   # 0.30000000000000004 vs 0.3
    assert [k for k, _ in _sort(v)] == ["a", "b", "c"]
    assert [k for k, _ in _sort(v, "asc")] == ["c", "a", "b"]


def test_rate_over_no_orders_is_error(tiny_sem):
    with pytest.raises(ExecError):
        ev(tiny_sem, {"type": "percent", "measure": "cancel_rate", "period": {"kind": "day", "date": "2026-06-10"}})


def test_pick_share_of_no_groups_is_error(tiny_sem):
    # min_orders 5 drops the only customer with a counted order
    plan = {"type": "percent", "measure": "avg_order_value", "by": "customer", "period": {"kind": "all"},
            "args": {"min_orders": 5}, "having": {"op": "gte", "value": 1}, "pick": {"output": "share"}}
    with pytest.raises(ExecError, match="share of no groups"):
        ev(tiny_sem, plan)


THIS_MONTH, ALL, MAY = {"kind": "this_month"}, {"kind": "all"}, {"kind": "month", "month": "2026-05"}


def variant(sem, tmp_path, **flags):
    """tiny_sem with its lines changed by `edit(lines)` (if given) and Semantic flags replaced."""
    import dataclasses

    from src.plan.semantic import write_tables

    edit = flags.pop("edit", None)
    path = sem.path
    if edit:
        con = sem.connect()
        try:
            orders, lines, items, custs = (con.execute(f"SELECT * FROM {t}").df() for t in ("orders", "lines", "item_labels", "cust_labels"))
        finally:
            con.close()
        path = tmp_path / "biz_var.sem.duckdb"
        write_tables(path, orders, edit(lines), items, custs)
    return dataclasses.replace(sem, path=path, **flags)


def test_per_day_divides_by_matching_weekdays(tiny_sem):
    plan = {"type": "number", "measure": "revenue", "period": THIS_MONTH, "args": {"per_day": True}}
    assert ev(tiny_sem, plan)["answer"] == 3125   # 50000 / 16 days
    plan["where"] = [{"field": "weekday", "value": 2}]
    assert ev(tiny_sem, plan)["answer"] == 16667   # 50000 / 3 Tuesdays (Jun 2, 9, 16)


def test_min_orders_drops_small_groups(tiny_sem):
    # by item, all time: Cà phê sữa 30000 / 1 order, Bánh mì (15000 + 25000) / 2 orders
    plan = {"type": "table", "measure": "avg_order_value", "by": "item", "period": ALL}
    assert ev(tiny_sem, plan)["answer"]["rows"] == [["Cà phê sữa", 30000], ["Bánh mì", 20000]]
    plan["args"] = {"min_orders": 2}
    assert ev(tiny_sem, plan)["answer"]["rows"] == [["Bánh mì", 20000]]


def test_sold_before_limits_universe_to_earlier_items(tiny_sem):
    # this month: Cà phê sữa 30000, Bánh mì 15000; only Bánh mì sold before June
    plan = {"type": "number", "measure": "revenue", "by": "item", "period": THIS_MONTH,
            "having": {"op": "gte", "value": 10000}, "pick": {"output": "count"}}
    assert ev(tiny_sem, plan)["answer"] == 2
    plan["args"] = {"sold_before": True}
    assert ev(tiny_sem, plan)["answer"] == 1


def test_having_zero_fills_from_catalogue(tiny_sem):
    plan = {"type": "list", "measure": "revenue", "by": "item", "period": MAY, "having": {"op": "eq", "value": 0}}
    assert ev(tiny_sem, plan)["answer"] == ["Cà phê sữa"]   # sells only in June; the service line is not an item


def test_pick_share_of_groups(tiny_sem):
    plan = {"type": "percent", "measure": "revenue", "by": "item", "period": THIS_MONTH,
            "having": {"op": "gte", "value": 20000}, "pick": {"output": "share"}}
    assert ev(tiny_sem, plan)["answer"] == 50.0


def test_compare_diff_and_share(tiny_sem):
    plan = {"type": "number", "measure": "revenue", "period": THIS_MONTH, "compare": {"kind": "diff", "vs": "previous"}}
    assert ev(tiny_sem, plan)["answer"] == 25000   # 50000 - 25000
    plan = {"type": "percent", "measure": "revenue", "period": THIS_MONTH, "where": [{"field": "item", "value": "Cà phê sữa"}],
            "compare": {"kind": "share"}}
    assert ev(tiny_sem, plan)["answer"] == 60.0   # 30000 of 50000


def test_compare_by_item(tiny_sem):
    # this month vs May 1–16: Cà phê sữa 30000 vs none, Bánh mì 15000 vs 25000
    plan = {"type": "table", "measure": "revenue", "by": "item", "period": THIS_MONTH, "compare": {"kind": "diff", "vs": "previous"}}
    assert ev(tiny_sem, plan)["answer"]["rows"] == [["Cà phê sữa", 30000], ["Bánh mì", -10000]]
    plan["compare"]["kind"] = "pct_change"
    assert ev(tiny_sem, plan)["answer"]["rows"] == [["Bánh mì", -40.0]]   # no base for Cà phê sữa


def test_qty_without_conversion_is_error(tiny_sem, tmp_path):
    def drop_e_conversion(lines):
        lines.loc[lines["order_id"] == "E", "qty_base"] = None
        return lines

    sem = variant(tiny_sem, tmp_path, edit=drop_e_conversion)
    assert ev(sem, {"type": "number", "measure": "qty", "period": THIS_MONTH})["answer"] == 3
    with pytest.raises(ExecError, match="base quantities"):
        ev(sem, {"type": "number", "measure": "qty", "period": MAY})


def test_named_filter_never_selling_is_error(tiny_sem):
    plan = {"type": "number", "measure": "revenue", "period": THIS_MONTH, "where": [{"field": "customer", "value": "Lan - 0911111111"}]}
    with pytest.raises(ExecError, match="no sales in any period"):
        ev(tiny_sem, plan)   # her only order was cancelled


@pytest.mark.parametrize("flags, plan", [
    ({"has_customers": False}, {"measure": "revenue", "where": [{"field": "customer", "value": "Anh Tuấn"}]}),
    ({"has_customers": False}, {"measure": "revenue", "by": "customer"}),
    ({"has_customers": False}, {"measure": "customer_count"}),
    ({"no_items": True}, {"measure": "revenue", "where": [{"field": "item", "value": "Bánh mì"}]}),
    ({"no_items": True}, {"measure": "qty"}),
])
def test_customer_and_item_fields_unanswerable_without_them(tiny_sem, tmp_path, flags, plan):
    sem = variant(tiny_sem, tmp_path, **flags)
    assert evaluate({"type": "number", "period": ALL, **plan}, sem, NameIndex.from_semantic(tiny_sem), "2026-06-16", None)["type"] == "unanswerable"


def test_unrecorded_other_field_is_error(tiny_sem):
    with pytest.raises(ExecError):
        ev(tiny_sem, {"type": "number", "measure": "revenue", "period": ALL, "where": [{"field": "channel", "value": "Grab"}]})


def test_where_status_makes_order_count_a_status_count(tiny_sem):
    plan = {"type": "number", "measure": "order_count", "period": ALL}
    assert ev(tiny_sem, plan)["answer"] == 2   # A and E counted; D is after as_of
    plan["where"] = [{"field": "status", "value": "cancelled"}]
    assert ev(tiny_sem, plan)["answer"] == 1   # B


def test_trace_records_every_query(tiny_sem):
    names, trace = NameIndex.from_semantic(tiny_sem), []
    plan = {"type": "number", "measure": "revenue", "period": THIS_MONTH, "where": [{"field": "item", "value": "Cà phê sữa"}]}
    assert evaluate(plan, tiny_sem, names, "2026-06-16", None, trace=trace)["answer"] == 30000
    assert trace and all(set(e) == {"sql", "params", "rows"} for e in trace)
    assert all(not isinstance(p, str) or "select" not in p.lower() for e in trace for p in e["params"])
    assert any(e["rows"] == [[30000.0]] for e in trace)
    trace.clear()
    evaluate({"type": "string", "measure": "revenue", "by": "item", "period": THIS_MONTH}, tiny_sem, names, "2026-06-16", None, trace=trace)
    assert any("item_labels" in e["sql"] for e in trace)   # label queries are traced too
    trace.clear()
    plan = {"type": "number", "measure": "qty", "period": THIS_MONTH, "args": {"base_unit": "ly"}}
    assert evaluate(plan, tiny_sem, names, "2026-06-16", None, trace=trace)["answer"] == 2
    assert any("i_base_unit IS NOT NULL" in e["sql"] for e in trace)   # and the base-unit lookup


def test_invoice_only_shop(train_db, tmp_path):
    from src.plan.semantic import build_semantic

    readme = Path("data/train/data/biz_110/README.md").read_text(encoding="utf-8")
    sem = build_semantic("biz_110", train_db("biz_110"), readme, tmp_path)
    names, as_of = NameIndex.from_semantic(sem), sem.data_end.isoformat()
    month = {"kind": "month", "month": sem.data_min.strftime("%Y-%m")}
    r = evaluate({"type": "number", "measure": "revenue", "period": month}, sem, names, as_of, None)
    assert r["type"] == "number" and r["answer"] > 0
    r = evaluate({"type": "list", "measure": "qty", "by": "item", "period": month}, sem, names, as_of, None)
    assert r["type"] == "unanswerable"


GP = {"type": "number", "measure": "gross_profit", "period": THIS_MONTH}


def test_gross_profit_uses_cost_on_the_sale_line(cost_sem):
    # (30000 - 2*8000) + (15000 - 6000) + (30000 - 1*22000); the cancelled order is out
    assert ev(cost_sem("line"), GP) == {"type": "number", "answer": 31000}


def test_gross_profit_without_sale_line_cost_rejects_catalogue_fallback(cost_sem):
    # Current catalogue costs cannot reconstruct the costs recorded at sale time.
    assert ev(cost_sem("catalog"), GP) == {"type": "unanswerable", "reason": "shop does not record cost"}


def test_gross_profit_with_some_lines_missing_cost_is_error(cost_sem):
    sem = cost_sem("partial")
    with pytest.raises(ExecError, match="some sale lines have no cost"):
        ev(sem, GP)
    assert ev(sem, {**GP, "period": MAY})["answer"] == 19000   # the scope decides: every May line has a cost


def test_gross_profit_without_recorded_cost_is_unanswerable(tiny_sem):
    assert "gross_profit" not in tiny_sem.profile["measures"]
    r = ev(tiny_sem, GP)
    assert r["type"] == "unanswerable" and r["reason"] == "shop does not record cost"


def test_most_profitable_item(cost_sem):
    plan = {"type": "string", "measure": "gross_profit", "by": "item", "period": THIS_MONTH, "pick": {"k": 1, "output": "key"}}
    assert ev(cost_sem("line"), plan) == {"type": "string", "answer": "Bánh mì"}   # 9000 + 8000 vs 14000
    plan = {**plan, "type": "number", "pick": {"k": 1, "output": "value"}}
    assert ev(cost_sem("line"), plan)["answer"] == 17000


def test_gross_profit_can_be_negative(cost_sem, tmp_path):
    plan = {**GP, "period": {"kind": "day", "date": "2026-06-05"}}
    sem = cost_sem("line")
    assert ev(sem, plan)["answer"] == 8000
    low = variant(sem, tmp_path, edit=lambda ln: ln.assign(cost=ln["cost"] * 10))
    assert ev(low, plan)["answer"] == -190000   # 30000 - 220000


def until(d):
    return {"kind": "until", "date": d}


def debt(measure, period=None, **more):
    plan = {"type": "number", "measure": measure, **more}
    if period:
        plan["period"] = period
    return plan


JUNE = {"kind": "month", "month": "2026-06"}


def test_debt_left_at_a_date(debt_sem):
    sem = debt_sem("payments")
    # P1 100000 - 30000, P6 90000 - 40000 (returned, still owing); P2 paid on Jun 4; COD, marketplace, cancelled out; P7 not yet placed
    assert ev(sem, debt("debt_left", until("2026-06-05"))) == {"type": "number", "answer": 120000}
    # P1 20000, P6 50000, walk-in P7 20000
    assert ev(sem, debt("debt_left", until("2026-06-15")))["answer"] == 90000


def test_debt_left_defaults_to_today(debt_sem):
    assert ev(debt_sem("payments"), debt("debt_left"))["answer"] == 90000


def test_debt_left_by_customer_has_no_walk_in_row(debt_sem):
    sem = debt_sem("payments")
    plan = debt("debt_left", until("2026-06-15"), type="table", by="customer")
    assert ev(sem, plan)["answer"]["rows"] == [["Chi", 50000], ["An", 20000]]
    assert ev(sem, {**plan, "type": "number", "pick": {"output": "count"}})["answer"] == 2
    one = debt("debt_left", until("2026-06-15"), where=[{"field": "customer", "value": "An"}])
    assert ev(sem, one)["answer"] == 20000


def test_debt_age_counts_days_from_the_order_date(debt_sem):
    sem = debt_sem("payments")
    assert ev(sem, debt("debt_age", until("2026-06-15"), args={"agg": "max"}))["answer"] == 26   # P6, May 20
    assert ev(sem, debt("debt_age", until("2026-06-15"), args={"agg": "min"}))["answer"] == 9    # P7, Jun 6
    assert ev(sem, debt("debt_age", until("2026-06-05")))["answer"] == 16
    assert ev(sem, debt("debt_age", until("2026-06-06"), args={"agg": "min"}))["answer"] == 0   # placed that day


def test_debt_added_in_a_period(debt_sem):
    sem = debt_sem("payments")
    # debt orders placed in June up to today: P1 100000 - 30000 paid that day, P2 80000, P7 25000 - 5000; P5 cancelled
    assert ev(sem, debt("debt_added", JUNE))["answer"] == 170000
    assert ev(sem, debt("debt_added", MAY))["answer"] == 90000   # P6: its May 25 payment was not on the order day
    plan = debt("debt_added", JUNE, type="table", by="customer")
    assert ev(sem, plan)["answer"]["rows"] == [["Bình", 80000], ["An", 70000]]


def test_debt_collected_in_a_period(debt_sem):
    sem = debt_sem("payments")
    # payments after the order day: P1 Jun 10, P2 Jun 4; P7's same-day payment is paid at purchase; P8 is no debt order
    assert ev(sem, debt("debt_collected", JUNE))["answer"] == 130000
    assert ev(sem, debt("debt_collected", MAY))["answer"] == 40000   # P6, returned
    assert ev(sem, debt("debt_collected", JUNE, where=[{"field": "customer", "value": "An"}]))["answer"] == 50000
    assert ev(sem, debt("debt_collected", {"kind": "range", "from": "2026-06-05", "to": "2026-06-30"}))["answer"] == 50000


def test_debt_without_payments_uses_the_ledger_column_at_the_data_end(debt_sem):
    sem = debt_sem("ledger")
    names = NameIndex.from_semantic(sem)
    r = evaluate(debt("debt_left", until("2026-06-30")), sem, names, "2026-06-30", None)
    assert r["answer"] == 90000   # P1 20000 + P6 50000 + P7 20000; COD, marketplace, cancelled out
    with pytest.raises(ExecError, match="before the last day of data"):
        ev(sem, debt("debt_left", until("2026-06-15")))
    with pytest.raises(ExecError, match="no payments table"):
        ev(sem, debt("debt_collected", JUNE))


@pytest.mark.parametrize("measure", ["debt_left", "debt_added", "debt_collected", "debt_age"])
def test_debt_without_debt_records_is_unanswerable(tiny_sem, measure):
    assert not {"debt_left", "debt_added", "debt_collected", "debt_age"} & set(tiny_sem.profile["measures"])
    r = ev(tiny_sem, debt(measure, JUNE if measure in {"debt_added", "debt_collected"} else until("2026-06-16")))
    assert r["type"] == "unanswerable"


def test_debt_measures_take_no_item_filter(debt_sem):
    with pytest.raises(ExecError, match="item"):
        ev(debt_sem("payments"), debt("debt_left", until("2026-06-15"), where=[{"field": "item", "value": "Bánh mì"}]))


def iev(sem, measure, period=JUNE, type="number", **more):
    plan = {"type": type, "measure": measure, "period": period, **more}
    return evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-30", None)


def test_import_total_sums_each_slip_once_and_drops_cancelled(import_sem):
    sem = import_sem("slips")
    # PN1 1500000 (two lines), PN2 600000, PN4 200000, PN6 260000; PN3 cancelled, PN5 is May
    assert iev(sem, "import_total") == {"type": "number", "answer": 2560000}
    assert iev(sem, "import_total", MAY)["answer"] == 200000


def test_import_total_ignores_slips_after_today(import_sem):
    sem = import_sem("slips")
    r = evaluate({"type": "number", "measure": "import_total", "period": JUNE}, sem, NameIndex.from_semantic(sem), "2026-06-16", None)
    assert r["answer"] == 2100000


def test_import_total_by_supplier_and_month(import_sem):
    sem = import_sem("slips")
    r = iev(sem, "import_total", type="table", by="supplier")
    assert r["answer"]["rows"] == [["Công ty An Phát", 1500000], ["Công ty Hòa Bình", 1060000]]
    both = {"kind": "range", "from": "2026-05-01", "to": "2026-06-30"}
    r = iev(sem, "import_total", both, type="table", by="month")
    assert r["answer"]["rows"] == [["2026-06", 2560000], ["2026-05", 200000]]
    r = iev(sem, "import_total", both, type="string", by="supplier", pick={"k": 1})
    assert r["answer"] == "Công ty An Phát"   # 1500000 against 1260000


def test_import_total_filters_by_supplier_with_folded_name(import_sem):
    sem = import_sem("slips")
    w = [{"field": "supplier", "value": "cong ty an phat"}]
    assert iev(sem, "import_total", where=w)["answer"] == 1500000


def test_import_total_with_item_filter_sums_line_amounts(import_sem):
    sem = import_sem("slips")
    assert iev(sem, "import_total", where=[{"field": "item", "value": "Sữa tươi"}])["answer"] == 1800000
    r = iev(sem, "import_total", type="table", by="item")
    assert r["answer"]["rows"] == [["Sữa tươi", 1800000], ["Bánh quy", 500000], ["Kẹo", 250000]]


def test_import_total_without_slip_totals_sums_line_amounts(import_sem):
    sem = import_sem("ledger")
    assert iev(sem, "import_total")["answer"] == 2550000   # cancelled PN3 out
    r = iev(sem, "import_total", type="table", by="supplier")
    assert r["answer"]["rows"] == [["Công ty An Phát", 1500000], ["Công ty Hòa Bình", 1050000]]


def test_avg_import_price_is_weighted_by_quantity(import_sem):
    sem = import_sem("slips")
    w = [{"field": "item", "value": "Bánh quy"}]
    # (300000 + 200000) / (30 + 10) = 12500; the mean of the prices 10000 and 20000 would be 15000; cancelled PN3 out
    assert iev(sem, "avg_import_price", where=w)["answer"] == 12500
    both = {"kind": "range", "from": "2026-05-01", "to": "2026-06-30"}
    assert iev(sem, "avg_import_price", both, where=w)["answer"] == 11667   # 700000 / 60 rounded half up


def test_import_qty_converts_to_the_asked_unit(import_sem):
    sem = import_sem("slips")
    w = [{"field": "item", "value": "Sữa tươi"}]
    assert iev(sem, "import_qty", where=w, args={"unit": "hộp"})["answer"] == 480   # 10 thùng x 24 + 240
    assert iev(sem, "import_qty", where=w, args={"unit": "Thùng"})["answer"] == 20
    assert iev(sem, "import_qty", where=[{"field": "item", "value": "Bánh quy"}])["answer"] == 40


def test_import_qty_without_conversion_is_error(import_sem):
    sem = import_sem("slips")
    with pytest.raises(ExecError, match="no conversion"):
        iev(sem, "import_qty", where=[{"field": "item", "value": "Kẹo"}], args={"unit": "viên"})   # bịch has no factor
    with pytest.raises(ExecError, match="no conversion"):
        iev(sem, "import_qty", where=[{"field": "item", "value": "Bánh quy"}], args={"unit": "thùng"})


def test_import_qty_over_mixed_units_needs_a_unit(import_sem):
    with pytest.raises(ExecError, match="unit"):
        iev(import_sem("slips"), "import_qty", where=[{"field": "item", "value": "Sữa tươi"}])


def test_avg_import_price_over_mixed_units_is_error(import_sem):
    with pytest.raises(ExecError, match="several units"):   # thùng and hộp
        iev(import_sem("slips"), "avg_import_price", where=[{"field": "item", "value": "Sữa tươi"}])


@pytest.mark.parametrize("measure", ["import_total", "import_count", "import_qty", "avg_import_price"])
def test_item_questions_on_itemless_import_slips_are_errors(import_sem, measure):
    sem = import_sem("itemless")
    with pytest.raises(ExecError, match="no items"):
        iev(sem, measure, where=[{"field": "item", "value": "Sữa tươi"}])
    with pytest.raises(ExecError, match="no items"):
        iev(sem, measure, type="number", by="item", having={"op": "gte", "value": 0}, pick={"output": "count"})
    assert iev(sem, "import_count")["answer"] == 4


def test_import_count_counts_slips_not_lines(import_sem):
    sem = import_sem("slips")
    assert iev(sem, "import_count")["answer"] == 4   # PN3 cancelled
    assert iev(sem, "import_count", where=[{"field": "item", "value": "Sữa tươi"}])["answer"] == 2
    r = iev(sem, "import_count", type="table", by="supplier")
    assert r["answer"]["rows"] == [["Công ty Hòa Bình", 3], ["Công ty An Phát", 1]]   # PN1 has two lines


def test_main_supplier_is_the_one_with_most_slips(import_sem):
    r = iev(import_sem("slips"), "import_count", type="string", by="supplier", pick={"k": 1})
    assert r["answer"] == "Công ty Hòa Bình"


def test_import_period_outside_import_data_is_unanswerable(import_sem):
    sem = import_sem("slips")
    early = {"kind": "range", "from": "2026-05-01", "to": "2026-05-10"}   # sales exist, the first import is May 15
    for m in ("import_total", "import_count"):
        assert iev(sem, m, early)["type"] == "unanswerable"


@pytest.mark.parametrize("measure", ["import_total", "import_count", "import_qty", "avg_import_price"])
def test_shop_without_imports_is_unanswerable(import_sem, measure):
    sem = import_sem("none")
    assert iev(sem, measure, where=[{"field": "supplier", "value": "Công ty An Phát"}])["type"] == "unanswerable"


@pytest.mark.parametrize("measure", ["import_total", "import_count", "import_qty", "avg_import_price"])
def test_unreadable_import_tables_abstain(import_sem, measure):
    sem = import_sem("none")
    sem.profile["imports_unreadable"] = True
    with pytest.raises(ExecError, match="unreadable"):
        iev(sem, measure)


def test_supplier_only_applies_to_import_measures(import_sem):
    sem = import_sem("slips")
    with pytest.raises(ExecError, match="supplier"):
        iev(sem, "revenue", where=[{"field": "supplier", "value": "Công ty An Phát"}])
    with pytest.raises(ExecError, match="supplier"):
        iev(sem, "revenue", type="table", by="supplier")
    with pytest.raises(ExecError, match="import"):
        iev(sem, "import_total", where=[{"field": "customer", "value": "An"}])


def sev(sem, measure, day="2026-06-30", type="number", as_of="2026-06-30", **more):
    plan = {"type": type, "measure": measure, "period": until(day), **more}
    return evaluate(plan, sem, NameIndex.from_semantic(sem), as_of, None)


MILK = [{"field": "item", "value": "Sữa tươi"}]


def test_stock_at_the_data_end_is_the_snapshot(stock_sem):
    sem = stock_sem("snapshot")
    assert sev(sem, "stock") == {"type": "number", "answer": 125}
    assert sev(sem, "stock", where=MILK)["answer"] == 100
    assert sev(sem, "stock", "2026-07-20")["answer"] == 125   # after the data end: nothing to replay


def test_stock_before_the_data_end_replays_sales_and_imports_back(stock_sem):
    sem = stock_sem("snapshot")
    # milk: 100 + counted sales after Jun 12 (2; the cancelled 50 is not) - imports after Jun 12 (1 thùng = 24; PN2 cancelled)
    assert sev(sem, "stock", "2026-06-12", where=MILK)["answer"] == 78
    assert sev(sem, "stock", "2026-06-12", where=[{"field": "item", "value": "Bánh quy"}])["answer"] == 25
    assert sev(sem, "stock", "2026-06-12")["answer"] == 98
    assert sev(sem, "stock", "2026-06-20", where=MILK)["answer"] == 100   # the Jun 20 sale is not after the 20th


def test_stock_replay_counts_the_end_of_day_x(stock_sem):
    sem = stock_sem("snapshot")
    assert sev(sem, "stock", "2026-06-15", where=MILK)["answer"] == 100 + 2   # the Jun 15 import is already in the stock


def test_stock_defaults_to_until_today(stock_sem):
    sem = stock_sem("snapshot")
    plan = {"type": "number", "measure": "stock", "where": MILK}
    assert evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-12", None)["answer"] == 78
    assert evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-07-05", None)["answer"] == 100


def test_stock_replay_with_an_unconverted_import_is_error(stock_sem):
    sem = stock_sem("unconverted")
    with pytest.raises(ExecError, match="conversion"):
        sev(sem, "stock", "2026-06-12", where=[{"field": "item", "value": "Kẹo"}])
    with pytest.raises(ExecError, match="conversion"):
        sev(sem, "stock", "2026-06-12")
    assert sev(sem, "stock", "2026-06-12", where=MILK)["answer"] == 78   # the broken import belongs to another item
    assert sev(sem, "stock", "2026-06-28")["answer"] == 125   # the unconverted import is not after the 28th


def test_stock_from_a_ledger_takes_the_last_row_up_to_the_end_of_day(stock_sem):
    sem = stock_sem("ledger")
    assert sev(sem, "stock", "2026-06-10", where=MILK)["answer"] == 114   # same minute: the later row sequence wins
    assert sev(sem, "stock", "2026-06-04", where=MILK)["answer"] == 120
    assert sev(sem, "stock", "2026-06-30")["answer"] == 130   # 100 + 30: the 23:00 row still belongs to the day
    assert sev(sem, "stock", "2026-06-29", where=[{"field": "item", "value": "Bánh quy"}])["answer"] == 40


def test_stock_by_item_ranks_with_ties_by_key(stock_sem):
    sem = stock_sem("snapshot")
    r = sev(sem, "stock", type="table", by="item")
    assert r["answer"]["rows"] == [["Sữa tươi", 100], ["Bánh quy", 30], ["Kẹo", 0], ["Nước", -5]]
    r = sev(sem, "stock", "2026-06-12", type="string", by="item", pick={"k": 1})
    assert r["answer"] == "Sữa tươi"


def test_stock_filters_by_item_group(stock_sem):
    sem = stock_sem("snapshot")
    assert sev(sem, "stock", where=[{"field": "item_group", "value": "Bánh kẹo"}])["answer"] == 30


def test_stock_takes_only_item_filters_and_item_grouping(stock_sem):
    sem = stock_sem("snapshot")
    with pytest.raises(ExecError, match="stock"):
        sev(sem, "stock", where=[{"field": "weekday", "value": "1"}])
    with pytest.raises(ExecError, match="stock"):
        sev(sem, "stock", type="table", by="month")
    with pytest.raises(ExecError, match="stock"):
        sev(sem, "stock_value", type="table", by="item_group")


def test_stock_big_splits_into_whole_units_and_remainder(stock_sem):
    sem = stock_sem("snapshot")
    r = sev(sem, "stock_big", type="list", where=MILK, args={"unit": "Thùng"})
    assert r == {"type": "list", "answer": [4, 4]}   # 100 = 4 x 24 + 4
    assert sev(sem, "stock_big", "2026-06-12", type="list", where=MILK, args={"unit": "thùng"})["answer"] == [3, 6]
    assert sev(sem, "stock_big", type="list", where=MILK, args={"unit": "pallet"})["answer"] == [0, 100]


def test_stock_big_defaults_to_the_largest_factor(stock_sem):
    assert sev(stock_sem("snapshot"), "stock_big", type="list", where=MILK)["answer"] == [0, 100]   # pallet = 240


def test_stock_big_needs_an_item_and_a_big_unit(stock_sem):
    sem = stock_sem("snapshot")
    with pytest.raises(ExecError, match="item"):
        sev(sem, "stock_big", type="list")
    with pytest.raises(ExecError, match="big unit"):
        sev(sem, "stock_big", type="list", where=[{"field": "item", "value": "Bánh quy"}])
    with pytest.raises(ExecError, match="big unit"):
        sev(sem, "stock_big", type="list", where=MILK, args={"unit": "kiện"})


def test_stock_big_without_any_conversion_is_unanswerable(stock_sem):
    assert sev(stock_sem("noconv"), "stock_big", type="list", where=MILK)["type"] == "unanswerable"


def test_stock_value_counts_only_positive_stock(stock_sem):
    sem = stock_sem("snapshot")
    # 100 x 2000 + 30 x 1000; the empty item and the negative one are left out
    assert sev(sem, "stock_value") == {"type": "number", "answer": 230000}
    assert sev(sem, "stock_value", "2026-06-12")["answer"] == 78 * 2000 + 25 * 1000
    assert sev(sem, "stock_value", where=MILK)["answer"] == 200000


def test_stock_value_without_catalogue_cost_is_unanswerable(stock_sem):
    assert sev(stock_sem("nocost"), "stock_value")["type"] == "unanswerable"


def test_stock_value_in_ledger_mode_uses_the_catalogue_cost(stock_sem):
    sem = stock_sem("ledger")
    assert sev(sem, "stock_value") == {"type": "number", "answer": 100 * 2000 + 30 * 1000}
    assert sev(sem, "stock_value", "2026-06-04")["answer"] == 120 * 2000   # Bánh quy has no row yet
    assert sev(sem, "stock_value", "2026-06-10", where=MILK)["answer"] == 114 * 2000


def test_stock_replay_with_unreadable_imports_abstains(stock_sem):
    sem = stock_sem("snapshot")
    sem.profile["imports_unreadable"] = True
    with pytest.raises(ExecError, match="import"):
        sev(sem, "stock", "2026-06-12", where=MILK)
    assert sev(sem, "stock", where=MILK)["answer"] == 100   # nothing to replay at the data end


@pytest.mark.parametrize("measure", ["stock", "stock_big", "stock_value"])
def test_shop_without_stock_is_unanswerable(stock_sem, measure):
    assert sev(stock_sem("none"), measure, where=MILK)["type"] == "unanswerable"


@pytest.mark.parametrize("measure", ["stock", "stock_big", "stock_value"])
def test_unreadable_stock_tables_abstain(stock_sem, measure):
    sem = stock_sem("none")
    sem.profile["stock_unreadable"] = True
    with pytest.raises(ExecError, match="unreadable"):
        sev(sem, measure, where=MILK)


@pytest.mark.parametrize("sold_before", [False, True])
def test_zero_fill_respects_the_selected_item(tiny_sem, sold_before):
    plan = {"type": "number", "measure": "revenue", "by": "item", "period": THIS_MONTH if sold_before else MAY,
            "where": [{"field": "item", "value": "Cà phê sữa" if sold_before else "Bánh mì"}],
            "having": {"op": "eq", "value": 0}, "pick": {"output": "count"},
            "args": {"sold_before": sold_before}}
    assert ev(tiny_sem, plan)["answer"] == 0   # sold bread / no earlier coffee; the other item is outside the filter


@pytest.mark.parametrize("sold_before, expected", [(False, 2), (True, 1)])
def test_zero_fill_counts_items_on_a_covered_day_without_sales(tiny_sem, sold_before, expected):
    plan = {"type": "number", "measure": "revenue", "by": "item",
            "period": {"kind": "day", "date": "2026-06-01"}, "args": {"sold_before": sold_before},
            "having": {"op": "eq", "value": 0}, "pick": {"output": "count"}}
    assert ev(tiny_sem, plan)["answer"] == expected   # coffee and bread; only bread sold before June


def test_empty_groups_can_be_counted_but_cannot_supply_a_winner(tiny_sem):
    plan = {"type": "number", "measure": "revenue", "by": "day",
            "period": {"kind": "day", "date": "2026-06-01"}, "pick": {"output": "count"}}
    assert ev(tiny_sem, plan)["answer"] == 0
    with pytest.raises(ExecError, match="empty group"):
        ev(tiny_sem, {**plan, "type": "string", "pick": {"output": "key"}})


def test_zero_fill_respects_item_group(stock_sem):
    sem = stock_sem("snapshot")
    plan = {"type": "list", "measure": "revenue", "by": "item",
            "period": {"kind": "day", "date": "2026-06-10"},
            "where": [{"field": "item_group", "value": "Bánh kẹo"}], "having": {"op": "eq", "value": 0}}
    assert ev(sem, plan)["answer"] == ["Bánh quy"]   # milk and the unclassified catalogue items are ineligible


@pytest.fixture
def ticket_sem(tiny_sem, tmp_path):
    import dataclasses

    import pandas as pd

    from src.plan.semantic import write_tables

    orders = pd.DataFrame([
        ("P1", "2026-06-02", "An", True), ("P2", "2026-06-03", "An", True),
        ("W1", "2026-06-04", "An", True), ("P3", "2026-06-04", "Bình", True),
        ("W2", "2026-06-05", "Bình", True), ("C1", "2026-06-06", "An", False),
        ("F1", "2026-06-20", "An", True),
    ], columns=["order_id", "d", "staff", "counted"])
    orders["d"] = pd.to_datetime(orders["d"])
    orders["status"] = orders["counted"].map({True: "completed", False: "cancelled"})
    lines = pd.DataFrame([("P1", 40), ("P1", 60), ("P2", 300), ("W1", 0),
                          ("P3", 200), ("W2", 0), ("C1", 1000), ("F1", 900)],
                         columns=["order_id", "amount"]).merge(orders, on="order_id")
    lines["service"] = True
    path = tmp_path / "tickets.duckdb"
    write_tables(path, orders, lines, pd.DataFrame(columns=["ik", "label"]), pd.DataFrame(columns=["ckey", "label"]))
    profile = {**tiny_sem.profile, "ticket_ledger": True, "fields": [*tiny_sem.profile["fields"], "staff"]}
    return dataclasses.replace(tiny_sem, path=path, profile=profile)


def test_ticket_average_counts_positive_paid_tickets_and_keeps_warranty_visits(ticket_sem):
    plan = {"type": "number", "measure": "avg_order_value", "period": THIS_MONTH}
    assert ev(ticket_sem, plan)["answer"] == 200   # (100 + 300 + 200) / 3 paid tickets
    assert ev(ticket_sem, {**plan, "measure": "order_count"})["answer"] == 5   # includes two warranty visits
    assert ev(ticket_sem, {**plan, "measure": "revenue"})["answer"] == 600


def test_ticket_average_uses_paid_denominator_per_filtered_group(ticket_sem):
    plan = {"type": "table", "measure": "avg_order_value", "period": THIS_MONTH, "by": "staff"}
    assert ev(ticket_sem, plan)["answer"]["rows"] == [["An", 200], ["Bình", 200]]
    assert ev(ticket_sem, {**plan, "args": {"min_orders": 2}})["answer"]["rows"] == [["An", 200]]
    one = {**plan, "type": "number", "where": [{"field": "staff", "value": "Bình"}]}
    one.pop("by")
    assert ev(ticket_sem, one)["answer"] == 200


def test_ticket_average_without_paid_tickets_is_error(ticket_sem):
    plan = {"type": "number", "measure": "avg_order_value", "period": {"kind": "day", "date": "2026-06-05"}}
    with pytest.raises(ExecError, match="division by zero"):
        ev(ticket_sem, plan)


@pytest.mark.parametrize("mode", ["snapshot", "ledger"])
def test_stock_value_rejects_missing_selected_positive_stock_cost(stock_sem, mode):
    import duckdb

    sem = stock_sem(mode)
    with duckdb.connect(str(sem.path)) as con:
        con.execute("DELETE FROM item_cost WHERE ik = ?", ["sua tuoi"])
    for where in ([], MILK):
        with pytest.raises(ExecError, match="cost"):
            sev(sem, "stock_value", where=where)
    with pytest.raises(ExecError, match="cost"):
        sev(sem, "stock_value", type="table", by="item")
    assert sev(sem, "stock_value", where=[{"field": "item", "value": "Bánh quy"}])["answer"] == 30000
    assert sev(sem, "stock", where=MILK)["answer"] == 100


def test_stock_value_ignores_missing_costs_for_nonpositive_stock(stock_sem):
    import duckdb

    sem = stock_sem("snapshot")
    with duckdb.connect(str(sem.path)) as con:
        con.execute("DELETE FROM item_cost WHERE ik IN (?, ?)", ["keo", "nuoc"])
    assert sev(sem, "stock_value")["answer"] == 230000


def test_zero_fill_respects_selected_size(tiny_sem, tmp_path):
    sem = variant(tiny_sem, tmp_path, edit=lambda lines: lines.assign(
        item_name=lines["item_name"] + lines["ik"].map({"ca phe sua": " (L)", "banh mi": " (S)"}).fillna("")))
    plan = {"type": "number", "measure": "revenue", "by": "item", "period": MAY,
            "where": [{"field": "size", "value": "S"}], "having": {"op": "eq", "value": 0},
            "pick": {"output": "count"}}
    assert ev(sem, plan)["answer"] == 0   # the only small item, bread, sold in May


def test_size_zero_fill_includes_never_sold_catalogue_items(tiny_sem, tmp_path):
    import duckdb

    sem = variant(tiny_sem, tmp_path, edit=lambda lines: lines.assign(
        item_name=lines["item_name"] + lines["ik"].map({"ca phe sua": " (L)", "banh mi": " (S)"}).fillna("")))
    with duckdb.connect(str(sem.path)) as con:
        con.execute("UPDATE item_labels SET label = ? WHERE ik = ?", ["Cà phê sữa (L)", "ca phe sua"])
        con.execute("INSERT INTO item_labels VALUES (?, ?)", ["tra sua", "Trà sữa (L)"])
    plan = {"type": "number", "measure": "revenue", "by": "item", "period": MAY,
            "where": [{"field": "size", "value": "L"}], "having": {"op": "eq", "value": 0},
            "pick": {"output": "count"}}
    assert ev(sem, plan)["answer"] == 2   # coffee sells in June; tea has never sold
