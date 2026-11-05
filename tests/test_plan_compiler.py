from datetime import date

from src.plan.compiler import compile_value, run
from src.plan.names import NameIndex

T = date(2026, 6, 16)


def test_values_are_parameters_not_sql_text(tiny_sem):
    t = date(2026, 6, 16)
    q = compile_value("revenue", {}, [{"field": "item", "op": "eq", "value": "Cà phê sữa"}], (None, t), None,
                      tiny_sem, NameIndex.from_semantic(tiny_sem), t)
    assert "Cà phê" not in q.sql and "ca phe" not in q.sql.lower()


def test_by_customer_drops_walk_ins(tiny_sem):
    q = compile_value("order_count", {}, [], (None, T), "customer", tiny_sem, NameIndex.from_semantic(tiny_sem), T)
    assert sorted(run(tiny_sem, q)) == [("anh tuan 0901234567", 1)]
