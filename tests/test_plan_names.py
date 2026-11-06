import pytest

from src.plan.names import NameIndex
from src.plan.schema import PlanError


def test_item_accent_insensitive(tiny_sem):
    ix = NameIndex.from_semantic(tiny_sem)
    assert ix.resolve("item", "ca phe sua") == ix.resolve("item", "Cà phê sữa") != []


def test_item_exact_returns_key(tiny_sem):
    assert NameIndex.from_semantic(tiny_sem).resolve("item", "Bánh mì") == ["banh mi"]


def test_customer_phone_suffix(tiny_sem):
    ix = NameIndex.from_semantic(tiny_sem)
    assert ix.resolve("customer", "Anh Tuấn") == ix.resolve("customer", "Anh Tuấn - 0901234567") == ["anh tuan 0901234567"]


def test_customer_with_phone_picks_namesake(tiny_sem):
    assert NameIndex.from_semantic(tiny_sem).resolve("customer", "Lan - 0922222222") == ["lan 0922222222"]


def test_ambiguous_customer_is_error(tiny_sem):
    with pytest.raises(PlanError, match="ambiguous"):
        NameIndex.from_semantic(tiny_sem).resolve("customer", "Lan")


def test_unknown_name_is_error(tiny_sem):
    with pytest.raises(PlanError, match="not found"):
        NameIndex.from_semantic(tiny_sem).resolve("item", "Trà sữa")


def test_unknown_customer_is_error(tiny_sem):
    with pytest.raises(PlanError, match="not found"):
        NameIndex.from_semantic(tiny_sem).resolve("customer", "Hoa")


def test_unknown_field_is_error(tiny_sem):
    with pytest.raises(PlanError):
        NameIndex.from_semantic(tiny_sem).resolve("color", "red")


def test_payment_method_absent_is_error(tiny_sem):
    ix = NameIndex.from_semantic(tiny_sem)
    with pytest.raises(PlanError, match="not found"):
        ix.resolve("payment_method", "Tiền mặt")


def test_supplier_exact_then_folded(import_sem):
    ix = NameIndex.from_semantic(import_sem("slips"))
    assert ix.resolve("supplier", "Công ty An Phát") == ["Công ty An Phát"]
    assert ix.resolve("supplier", "cong ty hoa binh") == ["Công ty Hòa Bình"]
    with pytest.raises(PlanError, match="not found"):
        ix.resolve("supplier", "Công ty Lạ")


def test_imported_items_resolve_to_the_sales_key(import_sem):
    ix = NameIndex.from_semantic(import_sem("slips"))
    assert ix.resolve("item", "Sữa tươi") == ["sua tuoi"]
    assert ix.resolve("item", "banh quy") == ["banh quy"]   # imported, never sold


def _build(tmp_path, items, custs, orders, coded_i=False, coded_c=False):
    import datetime as dt

    import pandas as pd

    from src.plan.semantic import Semantic, write_tables

    ts = pd.Timestamp
    od = pd.DataFrame(orders, columns=["order_id", "d", "ckey", "customer_group", "channel", "payment_method", "pmc", "staff", "tbl"])
    ln = pd.DataFrame([("1", "SP1", "Cà phê", "G1"), ("2", "SP2", "Cà phê", "g1"), ("3", "SP3", "Bánh", None)],
                      columns=["order_id", "ik", "item_name", "i_group"])
    ln = ln.merge(od[["order_id", "d"]], on="order_id", how="left")
    path = tmp_path / "t.sem.duckdb"
    write_tables(path, od.assign(d=ts("2026-06-01")), ln.assign(d=ts("2026-06-01")),
                 pd.DataFrame(items, columns=["ik", "label"]), pd.DataFrame(custs, columns=["ckey", "label"]))
    return Semantic(biz="b", path=path, status="ok", roles={}, checks=[], data_min=dt.date(2026, 6, 1), data_end=dt.date(2026, 6, 1),
                    coded_items=coded_i, coded_customers=coded_c, has_customers=True, no_items=False, profile={})


def test_raw_fields_payment_and_codes(tmp_path):
    orders = [("1", None, "KH01", "Khách sỉ", "Online", "Tiền mặt", "cash", "Hà", "B1"),
              ("2", None, "KH02", "khach si", "online", "Chuyển khoản", "transfer", "Hạ", None),
              ("3", None, "KH03", None, None, "Momo", "ewallet", None, None)]
    sem = _build(tmp_path, [("SP1", "Cà phê"), ("SP2", "Cà phê"), ("SP3", "Bánh")],
                 [("KH01", "Lan"), ("KH02", "Lan"), ("KH03", "Mai")], orders, coded_i=True, coded_c=True)
    ix = NameIndex.from_semantic(sem)
    assert ix.resolve("customer_group", "khach si") == ["khach si"]
    assert ix.resolve("customer_group", "KHACH SỈ") == ["Khách sỉ", "khach si"]
    assert ix.resolve("channel", "ONLINE") == ["Online", "online"]
    assert ix.resolve("staff", "ha") == ["Hà", "Hạ"]
    assert ix.resolve("staff", "Hà") == ["Hà"]
    assert ix.resolve("table", "b1") == ["B1"]
    assert ix.resolve("item_group", "g1") == ["G1", "g1"]
    assert ix.resolve("payment_method", "Chuyển khoản") == ["transfer"]
    assert ix.resolve("payment_method", "cash") == ["cash"]
    assert ix.resolve("payment_method", "Momo") == ["ewallet"]
    assert ix.resolve("customer", "KH02") == ["KH02"]
    assert ix.resolve("customer", "Mai") == ["KH03"]
    assert ix.resolve("item", "SP3") == ["SP3"]
    assert ix.resolve("item", "Bánh") == ["SP3"]
    with pytest.raises(PlanError, match="ambiguous"):
        ix.resolve("item", "ca phe")
    with pytest.raises(PlanError, match="ambiguous"):
        ix.resolve("customer", "Lan - 0900000000")
    with pytest.raises(PlanError, match="not found"):
        ix.resolve("payment_method", "Visa")
    with pytest.raises(PlanError, match="not found"):
        ix.resolve("staff", "Nam")
