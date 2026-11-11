"""Unchanged synthetic tiny_sem fixture copied for existing regression checks."""
import pytest

@pytest.fixture(scope="session")
def tiny_sem(tmp_path_factory):
    import datetime as dt

    import pandas as pd

    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, save_semantic, write_tables

    out = tmp_path_factory.mktemp("sem_tiny")
    ts = pd.Timestamp
    orders = pd.DataFrame([
        ("A", ts("2026-06-02"), 9, "completed", True, False, "anh tuan 0901234567"),
        ("B", ts("2026-06-03"), 15, "cancelled", False, False, "lan 0911111111"),
        ("C", ts("2026-05-20"), None, "returned", False, False, "lan 0922222222"),
        ("D", ts("2026-06-20"), None, "completed", True, True, None),
        ("E", ts("2026-05-10"), None, "completed", True, True, None),
    ], columns=["order_id", "d", "hour", "status", "counted", "walk_in", "ckey"])
    lines = pd.DataFrame([
        ("A", "ca phe sua", "Cà phê sữa", "ly", 2, 15000, 30000, False),
        ("A", "banh mi", "Bánh mì", "cái", 1, 15000, 15000, False),
        ("A", "phi phuc vu", "Phí phục vụ", None, None, None, 5000, True),
        ("B", "ca phe sua", "Cà phê sữa", "ly", 1, 40000, 40000, False),
        ("C", "banh mi", "Bánh mì", "cái", 1, 10000, 10000, False),
        ("D", "ca phe sua", "Cà phê sữa", "ly", 1, 99000, 99000, False),
        ("E", "banh mi", "Bánh mì", "cái", 1, 25000, 25000, False),
    ], columns=["order_id", "ik", "item_name", "unit", "qty", "unit_price", "amount", "service"])
    lines = lines.merge(orders, on="order_id")
    lines["qty_base"], lines["i_base_unit"] = lines["qty"], lines["unit"]
    items = pd.DataFrame([("ca phe sua", "Cà phê sữa"), ("banh mi", "Bánh mì"), ("phi phuc vu", "Phí phục vụ")], columns=["ik", "label"])
    custs = pd.DataFrame([("anh tuan 0901234567", "Anh Tuấn"), ("lan 0911111111", "Lan"), ("lan 0922222222", "Lan")], columns=["ckey", "label"])
    path = out / "biz_tiny.sem.duckdb"
    write_tables(path, orders, lines, items, custs)
    con = connect_ro(path)
    try:
        profile = make_profile(con, has_status=True, has_customers=True, no_items=False,
                               data_min=dt.date(2026, 5, 1), data_end=dt.date(2026, 6, 30))
    finally:
        con.close()
    sem = Semantic(biz="biz_tiny", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 5, 1),
                   data_end=dt.date(2026, 6, 30), coded_items=False, coded_customers=False, has_customers=True,
                   no_items=False, profile=profile)
    save_semantic(sem, fingerprint=None)
    return sem
