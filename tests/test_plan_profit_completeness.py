import duckdb
import pytest

from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex


MONTH = {"kind": "month", "month": "2026-06"}
PROFIT = {"type": "number", "measure": "gross_profit", "period": MONTH}


def answer(sem, plan=None):
    return evaluate(plan or PROFIT, sem, NameIndex.from_semantic(sem), "2026-06-30", None)


@pytest.mark.parametrize("missing", ["all", "one"])
@pytest.mark.parametrize("ranking", [False, True])
def test_profit_rejects_missing_sale_quantity_before_aggregation(cost_sem, missing, ranking):
    sem = cost_sem("line")
    with duckdb.connect(str(sem.path)) as connection:
        where = "counted AND d >= DATE '2026-06-01'"
        if missing == "one":
            where += " AND order_id = 'F'"
        connection.execute("UPDATE lines SET qty = NULL WHERE " + where)
    plan = {**PROFIT, "type": "string", "by": "item", "pick": {"k": 1, "output": "key"}} if ranking else PROFIT
    with pytest.raises(ExecError, match="sale lines.*quantity"):
        answer(sem, plan)
    # Missing June quantities do not invalidate complete May observations.
    assert answer(sem, {**PROFIT, "period": {"kind": "month", "month": "2026-05"}})["answer"] == 19000


@pytest.mark.parametrize("column", ["qty", "amount", "cost"])
@pytest.mark.parametrize("value", ["'NaN'::DOUBLE", "'Infinity'::DOUBLE"])
def test_profit_rejects_nonfinite_operands(cost_sem, column, value):
    sem = cost_sem("line")
    with duckdb.connect(str(sem.path)) as connection:
        connection.execute(f"UPDATE lines SET {column} = {value} WHERE order_id = 'F'")
    with pytest.raises(ExecError, match="sale lines.*finite"):
        answer(sem)


def test_profit_rejects_missing_amount_but_preserves_empty_scope_and_zero_quantity(cost_sem):
    sem = cost_sem("line")
    with duckdb.connect(str(sem.path)) as connection:
        connection.execute("UPDATE lines SET amount = NULL WHERE order_id = 'F'")
    with pytest.raises(ExecError, match="sale lines.*amount"):
        answer(sem)
    empty = {**PROFIT, "period": {"kind": "day", "date": "2026-06-29"}}
    assert answer(sem, empty) == {"type": "number", "answer": 0}
    with duckdb.connect(str(sem.path)) as connection:
        connection.execute("UPDATE lines SET qty = 0, amount = 0 WHERE order_id = 'F'")
    assert answer(sem, {**PROFIT, "period": {"kind": "day", "date": "2026-06-05"}}) == {
        "type": "number", "answer": 0}


def test_profit_rejects_overflow_of_finite_per_line_profits(cost_sem):
    sem = cost_sem("line")
    with duckdb.connect(str(sem.path)) as connection:
        connection.execute("UPDATE lines SET qty=1,cost=0,amount=1e308 WHERE counted")
    with pytest.raises(ExecError, match="sale lines.*finite"):
        answer(sem)
