from pathlib import Path

from src.agent.data_layer import connect_ro, load_meta
from src.plan.readme import parse_readme
from src.plan.roles import column_roles, desc_role, norm, table_sources


def test_parse_readme_biz102():
    r = parse_readme(Path("data/train/data/biz_102/README.md").read_text(encoding="utf-8"))
    assert r["data_end"] == "2026-06-16"
    assert {"file": "DonHang_ChiTiet.xlsx", "sheet": None, "column": "Mã đơn hàng", "description": "mã đơn"} in r["columns"]


def test_norm_keys():
    assert desc_role(norm("thành tiền sau giảm")) == "amount"
    assert desc_role(norm("tên khách (Khách lẻ nếu không lưu)")) == "customer_name"


def test_table_sources_strips_union_prefix():
    meta = {"tables": [{"name": "t", "source": "2 files unioned (column _source): A.xlsx, B.xlsx"},
                       {"name": "u", "source": "C.xlsx"}]}
    assert table_sources(meta) == {"t": "A.xlsx", "u": "C.xlsx"}


def test_generic_roles_by_table_kind():
    readme = {"columns": [], "conventions": []}
    roles = column_roles(readme, {"lines": ["Mã hàng", "Giảm giá", "Trạng thái"], "orders": ["Giảm giá", "Khách hàng"]}, {})
    assert roles["lines"]["Giảm giá"] == "line_discount"
    assert roles["lines"]["Trạng thái"] == "status_raw"
    assert roles["orders"]["Giảm giá"] == "order_discount"


def test_roles_biz102(train_db):
    db = train_db("biz_102")
    meta = load_meta(db)
    con = connect_ro(db)
    tables = {t["name"]: [c for (c, *_) in con.execute(f'DESCRIBE "{t["name"]}"').fetchall()
                          if not c.startswith("_") and "__" not in c] for t in meta["tables"] if t["name"] != "calendar"}
    r = parse_readme(Path("data/train/data/biz_102/README.md").read_text(encoding="utf-8"))
    roles = column_roles(r, tables, table_sources(meta))
    sales = next(t for t in roles if "Mã đơn hàng" in roles[t])
    assert roles[sales]["Mã đơn hàng"] == "order_id"
    assert roles[sales]["Ngày đặt hàng"] == "ordered_at"
    assert roles[sales]["Tổng tiền"] == "amount"
    assert roles[sales]["Trạng thái đơn hàng"] == "status_raw"
    assert roles[sales]["Tên sản phẩm"] == "item_name"
