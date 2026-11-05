from datetime import date

import pytest

from src.plan.compiler import ExecError, Query, compile_value, run
from src.plan.engine import evaluate
from src.plan.names import NameIndex

T = date(2026, 6, 16)


@pytest.mark.parametrize("field", ["shift", "size", "weekday", "item", "status"])
def test_empty_in_list_is_exec_error(tiny_sem, field):
    plan = {"type": "number", "measure": "order_count", "period": {"kind": "all"}, "where": [{"field": field, "op": "in", "value": []}]}
    with pytest.raises(ExecError, match="empty"):
        evaluate(plan, tiny_sem, NameIndex.from_semantic(tiny_sem), "2026-06-16", None)


def test_run_maps_duckdb_errors(tiny_sem):
    with pytest.raises(ExecError):
        run(tiny_sem, Query("SELECT CAST(? AS INTEGER)", ["x"]))


def test_values_are_parameters_not_sql_text(tiny_sem):
    t = date(2026, 6, 16)
    q = compile_value("revenue", {}, [{"field": "item", "op": "eq", "value": "Cà phê sữa"}], (None, t), None,
                      tiny_sem, NameIndex.from_semantic(tiny_sem), t)
    assert "Cà phê" not in q.sql and "ca phe" not in q.sql.lower()


def test_by_customer_drops_walk_ins(tiny_sem):
    q = compile_value("order_count", {}, [], (None, T), "customer", tiny_sem, NameIndex.from_semantic(tiny_sem), T)
    assert sorted(run(tiny_sem, q)) == [("anh tuan 0901234567", 1)]
