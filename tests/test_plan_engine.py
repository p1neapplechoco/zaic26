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


def test_ranking_ties_by_key(tiny_sem):
    r = ev(tiny_sem, {"type": "list", "measure": "order_count", "by": "day", "period": {"kind": "all"}, "pick": {"k": 2, "output": "key"}})
    assert r["answer"] == ["2026-05-10", "2026-06-02"]   # one counted order each: tie broken by key


def test_rate_over_no_orders_is_error(tiny_sem):
    with pytest.raises(ExecError):
        ev(tiny_sem, {"type": "percent", "measure": "cancel_rate", "period": {"kind": "day", "date": "2026-06-10"}})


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
