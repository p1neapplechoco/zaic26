"""Fictional export schemas retain native facts when a metadata card repairs sales."""
import datetime as dt
import json

import pytest

from src.agent.metadata import metadata_fingerprint
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.readme import parse_readme
from src.plan.roles import column_roles
from src.plan.semantic import build_semantic, card_roles


README = """# Lumen dispensary
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Giá vốn**: **Giá vốn lúc bán** là giá vốn một đơn vị bán.
- **Quy đổi đơn vị**: số lượng ghi theo đơn vị của dòng, hệ số quy đổi ở bảng quy đổi.
- **Thuốc**: **Kê đơn** đúng (TRUE/1) là thuốc kê đơn. Hoạt chất ghi không kèm hàm lượng.
- **Tồn kho**: **Ton kho** là tồn cuối ngày cuối có dữ liệu, theo đơn vị cơ bản.
- **Sổ chi phí**: các khoản chi vận hành theo tháng (tiền **So tien**).
- **Nhập hàng**: **Giá nhập** là giá nhập một đơn vị, theo đơn vị nhập của dòng; **Thành tiền** là tiền nhập của cả dòng.
- **Giá bán**: **Giá mới** (theo đơn vị cơ bản) áp dụng từ **Ngày áp dụng** đến trước lần đổi giá sau.
- **Lô, hạn dùng**: mỗi dòng nhập là một lô, số lô không trùng. Một dòng bán có thể lấy từ nhiều lô.
"""


def exports():
    return {
        "LumenLines.csv": [{"Mã giao dịch": "R-A", "Ma hang": "P-A", "Chi tiết hàng": "Nebula",
                            "Slg": 2, "SL cơ bản": 12, "Đ.vị": "hộp", "Thanh tien": 180,
                            "Giá vốn lúc bán": 50}],
        "LumenHeaders.csv": [{"Order ID": "R-A", "Ngày bán": "2026-06-04", "Trạng thái": "Hoàn thành",
                              "Mã KH mua": "C-A", "Tên KH": "Lâm", "Đã thu": 80, "Còn nợ": 100,
                              "Tong tien": 180, "Phương thức TT": "Ghi nợ", "Nguồn đơn": "store"}],
        "LumenGoods.csv": [{"ma_sp": "P-A", "Món": "Nebula", "Đơn vị": "viên",
                            "Phân loại": "remedies", "Giá vốn hiện tại": 7}],
        "LumenMembers.csv": [{"Customer ID": "C-A", "ten_kh": "Lâm", "Hạng": "thân thiết"}],
        "LumenFormulas.csv": [{"Mã HH": "P-A", "Kê đơn": True, "Hoạt chất": "Alpha + Beta"}],
        "LumenPacks.csv": [{"Mã sp": "P-A", "Đơn vị": "hộp", "Bằng": 6}],
        "LumenReceipts.csv": [{"Mã bill": "R-A", "Phiếu thu": "PAY-A", "Thời gian thu": "2026-06-05",
                               "Số tiền thu": 80, "PTTT": "Tiền mặt"}],
        "LumenStock.csv": [{"ID SP": "P-A", "Hàng hóa": "Nebula", "Đơn vị": "viên", "Ton kho": 24}],
    }


def source_roles(tables):
    columns = {name: list(rows[0]) for name, rows in tables.items()}
    return column_roles(parse_readme(README), columns, {name: name for name in tables})


def make_sem(tiny_source, tmp_path, *, card=None, tables=None, readme=README):
    tables = tables or exports()
    first, rows = next(iter(tables.items()))
    db = tiny_source("lumen", first, rows, readme, {f: r for f, r in tables.items() if f != first})
    if card is not None:
        metadata = tmp_path / "metadata"
        metadata.mkdir()
        (metadata / "lumen.json").write_text(json.dumps({
            "fingerprint": metadata_fingerprint(db, readme), "metadata": card,
        }), encoding="utf-8")
    else:
        metadata = None
    sem = build_semantic("lumen", db, readme, tmp_path / "sem", metadata_dir=metadata)
    return sem


def test_coherent_native_export_schema_populates_each_quantity_and_auxiliary_role():
    roles = source_roles(exports())
    expected = {
        "LumenLines.csv": {"Mã giao dịch": "order_id", "Ma hang": "item_id", "Chi tiết hàng": "item_name",
                           "Slg": "qty", "SL cơ bản": "qty_base", "Đ.vị": "unit", "Thanh tien": "amount",
                           "Giá vốn lúc bán": "cost"},
        "LumenHeaders.csv": {"Order ID": "order_id", "Ngày bán": "ordered_at", "Mã KH mua": "customer_id",
                             "Tên KH": "customer_name", "Đã thu": "paid", "Còn nợ": "debt_left",
                             "Tong tien": "order_total", "Nguồn đơn": "channel"},
        "LumenGoods.csv": {"ma_sp": "item_id", "Món": "item_name", "Đơn vị": "base_unit",
                           "Phân loại": "item_group", "Giá vốn hiện tại": "cost"},
        "LumenMembers.csv": {"Customer ID": "customer_id", "ten_kh": "customer_name", "Hạng": "customer_group"},
        "LumenFormulas.csv": {"Mã HH": "item_id", "Kê đơn": "rx", "Hoạt chất": "ingredient"},
        "LumenPacks.csv": {"Mã sp": "item_id", "Đơn vị": "big_unit", "Bằng": "factor"},
        "LumenReceipts.csv": {"Mã bill": "order_id", "Phiếu thu": "payment_id", "Thời gian thu": "paid_at",
                              "Số tiền thu": "pay_amount", "PTTT": "payment_method"},
        "LumenStock.csv": {"ID SP": "item_id", "Hàng hóa": "item_name", "Đơn vị": "base_unit", "Ton kho": "stock"},
    }
    for table, fields in expected.items():
        assert {c: roles[table].get(c) for c in fields} == fields


def test_native_export_facts_reach_real_semantic_relations_and_profit(tiny_source, tmp_path):
    sem = make_sem(tiny_source, tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT qty,qty_base,cost,base_cost FROM lines").fetchall() == [(2, 12, 50, 7)]
        assert con.execute("SELECT paid,debt_left,customer_group FROM orders").fetchall() == [(80, 100, "thân thiết")]
        assert con.execute("SELECT rx,ingredient FROM item_attributes").fetchall() == [(True, "Alpha + Beta")]
        assert con.execute("SELECT order_id,d,amount,payment_key FROM payments").fetchall() == [
            ("R-A", dt.date(2026, 6, 5), 80, "lumenreceipts|PAY-A")]
        assert con.execute("SELECT stock FROM stock_now").fetchall() == [(24,)]
    result = evaluate({"type": "number", "measure": "gross_profit", "period": {"kind": "month", "month": "2026-06"}},
                      sem, NameIndex.from_semantic(sem), "2026-06-30", None)
    assert result == {"type": "number", "answer": 80}


def test_card_cannot_replace_native_sale_quantity_with_the_base_quantity():
    columns = {"sales": ["Slg", "SL cơ bản", "Thanh tien", "Ma hang", "Đ.vị"]}
    native = column_roles(parse_readme(README), columns, {})
    conflicts = []
    mapped = card_roles(native, {"measures": {"quantity": "sales.SL cơ bản", "base_quantity": "sales.SL cơ bản"}}, columns, conflicts)
    assert mapped["sales"]["Slg"] == "qty"
    assert mapped["sales"]["SL cơ bản"] == "qty_base"
    assert conflicts == [{"table": "sales", "column": "SL cơ bản", "native": "qty_base", "card_roles": ["qty", "qty_base"]}]


@pytest.mark.parametrize("with_customer_join", [False, True])
def test_card_repairs_an_unsupported_generic_customer_name_guess(tiny_source, tmp_path, with_customer_join):
    tables = {"LumenOpaque.csv": [{"Receipt": "R-A", "Sold": "2026-06-04", "Tên gọi": "Nebula",
                                    "Qty": 2, "Revenue": 180}]}
    card = {"orders": {"order_key": "lumenopaque.Receipt", "item": "lumenopaque.Tên gọi"},
            "time": {"order_date": "lumenopaque.Sold"},
            "measures": {"quantity": "lumenopaque.Qty", "line_revenue": "lumenopaque.Revenue"}}
    if with_customer_join:
        tables["LumenOpaque.csv"][0]["Buyer"] = "Lâm"
        tables["LumenLookup.csv"] = [{"Label": "Nebula"}]
        card["dimensions"] = {"customer_name": "lumenopaque.Buyer", "product_name": "lumenlookup.Label"}
        card["lookups"] = {"joins": [{"from": "lumenopaque.Tên gọi", "to": "lumenlookup.Label", "by": "name"}]}
    sem = make_sem(tiny_source, tmp_path, tables=tables, card=card)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT item_name,qty,amount FROM lines").fetchall() == [("Nebula", 2, 180)]
        assert con.execute("SELECT ckey FROM orders").fetchall() == [("lam" if with_customer_join else None,)]


@pytest.mark.parametrize("evidence", ["description", "convention", "customer_key"])
def test_card_cannot_replace_a_supported_generic_customer_name(tiny_source, tmp_path, evidence):
    tables = {"LumenOpaque.csv": [{"Receipt": "R-A", "Sold": "2026-06-04", "Tên gọi": "Lâm",
                                    "Tổng tiền hàng": 180}]}
    card = {"orders": {"order_key": "lumenopaque.Receipt", "item": "lumenopaque.Tên gọi"},
            "time": {"order_date": "lumenopaque.Sold"}}
    readme = README
    if evidence == "description":
        readme += "\n## Cột trong `LumenOpaque.csv`\n- **Tên gọi**: tên khách\n"
    elif evidence == "convention":
        readme += "- **Tên gọi** là tên khách.\n"
    else:
        tables["LumenOpaque.csv"][0]["Mã KH"] = "C-A"
    sem = make_sem(tiny_source, tmp_path, tables=tables, card=card, readme=readme)
    assert sem.status == "ok", sem.checks
    assert sem.roles["lumenopaque"]["Tên gọi"] == "customer_name"
    assert sem.no_items
    with sem.connect() as con:
        assert con.execute("SELECT ckey FROM orders").fetchall() == [("C-A" if evidence == "customer_key" else "lam",)]
        assert con.execute("SELECT amount FROM lines").fetchall() == [(180,)]


@pytest.mark.parametrize("item_key", ["Mã sp", "Mã hàng"])
def test_native_conversion_factor_disambiguates_the_large_unit(tiny_source, tmp_path, item_key):
    tables = exports()
    pack = tables["LumenPacks.csv"][0]
    pack["Hệ số quy đổi"] = pack.pop("Bằng")
    pack[item_key] = pack.pop("Mã sp")
    roles = source_roles(tables)
    assert roles["LumenPacks.csv"]["Đơn vị"] == "big_unit"
    assert roles["LumenGoods.csv"]["Đơn vị"] == "base_unit"
    sem = make_sem(tiny_source, tmp_path, tables=tables)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT unit,factor FROM unit_factors ORDER BY unit").fetchall() == [("hop", 6), ("vien", 1)]


def test_factor_without_a_conversion_contract_does_not_guess_the_unit_role():
    columns = {"packs": ["Mã hàng", "Đơn vị", "Hệ số quy đổi"]}
    roles = column_roles(parse_readme(""), columns, {})
    assert "Đơn vị" not in roles["packs"]


def test_duplicate_conversion_factor_candidates_remain_unbound():
    columns = {"packs": ["Mã hàng", "Đơn vị", "Bằng", "Bang"]}
    roles = column_roles(parse_readme(README), columns, {})
    assert "factor" not in roles["packs"].values()


def test_one_source_quantity_in_a_proven_base_unit_survives_duplicate_card_refs(tiny_source, tmp_path):
    tables = exports()
    line = tables["LumenLines.csv"][0]
    del line["SL cơ bản"]
    line["Số lượng"] = line.pop("Slg")
    line["Đ.vị"] = "viên"
    sem = make_sem(tiny_source, tmp_path, tables=tables)
    columns = {"sales": list(line)}
    native = column_roles(parse_readme(README), columns, {})
    mapped = card_roles(native, {"measures": {"quantity": "sales.Số lượng", "base_quantity": "sales.Số lượng"}}, columns)
    assert mapped["sales"]["Số lượng"] == "qty"
    with sem.connect() as con:
        assert con.execute("SELECT qty,qty_base FROM lines").fetchall() == [(2, 2)]


def test_card_repairs_opaque_sales_but_preserves_complete_native_auxiliary_facts(tiny_source, tmp_path):
    tables = exports()
    tables["LumenLines.csv"][0]["ReceiptKey"] = tables["LumenLines.csv"][0].pop("Mã giao dịch")
    tables["LumenHeaders.csv"][0]["HeaderKey"] = tables["LumenHeaders.csv"][0].pop("Order ID")
    tables["LumenHeaders.csv"][0]["SoldOn"] = tables["LumenHeaders.csv"][0].pop("Ngày bán")
    card = {"orders": {"order_key": "lumenlines.ReceiptKey", "header_key": "lumenheaders.HeaderKey"},
            "time": {"order_date": "lumenheaders.SoldOn"},
            "measures": {"quantity": "lumenlines.SL cơ bản", "base_quantity": "lumenlines.SL cơ bản"}}
    sem = make_sem(tiny_source, tmp_path, card=card, tables=tables)
    assert sem.status == "ok", sem.checks
    assert sem.profile["metadata_conflicts"][0]["card_roles"] == ["qty", "qty_base"]
    with sem.connect() as con:
        assert con.execute("SELECT qty,qty_base,cost FROM lines").fetchall() == [(2, 12, 50)]
        assert con.execute("SELECT paid,debt_left,customer_group FROM orders").fetchall() == [(80, 100, "thân thiết")]
        assert con.execute("SELECT rx,ingredient FROM item_attributes").fetchall() == [(True, "Alpha + Beta")]
        assert con.execute("SELECT amount FROM payments").fetchall() == [(80,)]


def test_metadata_card_binds_declared_payment_cost_attributes_and_conversion_refs():
    columns = {"sales": ["Merchandise", "Cost"], "receipts": ["ReceiptOrder", "Received", "Cash"],
               "goods": ["Code", "BaseCost"], "attributes": ["ForeignCode", "Formula", "Prescription"],
               "packs": ["ProductKey", "Pack", "Ratio", "Base"]}
    native = {t: {} for t in columns}
    card = {"orders": {"item": "sales.Merchandise"},
            "measures": {"cost_on_line": "sales.Cost", "catalog_cost": "goods.BaseCost",
                          "payment_amount": "receipts.Cash", "payment_date": "receipts.Received",
                          "payment_order_key": "receipts.ReceiptOrder"},
            "dimensions": {"product_code": "goods.Code", "active_ingredient": "attributes.Formula",
                           "prescription_flag": "attributes.Prescription"},
            "lookups": {"unit_conversion": {"item": "packs.ProductKey", "unit": "packs.Pack",
                                               "factor": "packs.Ratio", "base_unit": "packs.Base"},
                        "joins": [{"from": "attributes.ForeignCode", "to": "goods.Code", "by": "code"},
                                  {"from": "packs.ProductKey", "to": "goods.Code", "by": "code"}]}}
    mapped = card_roles(native, card, columns)
    assert mapped == {"sales": {"Merchandise": "item_name", "Cost": "cost"},
                      "receipts": {"ReceiptOrder": "order_id", "Received": "paid_at", "Cash": "pay_amount"},
                      "goods": {"Code": "item_id", "BaseCost": "cost"},
                      "attributes": {"ForeignCode": "item_id", "Formula": "ingredient", "Prescription": "rx"},
                      "packs": {"ProductKey": "item_id", "Pack": "big_unit", "Ratio": "factor", "Base": "base_unit"}}


def test_lot_import_price_and_expense_schemas_bind_complete_real_relations(tiny_source, tmp_path):
    tables = exports()
    tables.update({
        "LumenImports.csv": [{"Số phiếu": "I-A", "Product": "Nebula", "SL nhập": 3, "ĐVT nhập": "hộp",
                               "Giá nhập": 42, "Thành tiền": 126, "Ngày nhập": "2026-06-01",
                               "Nhà cung cấp": "Orion", "Lô": "LOT-A", "HSD": "2027-08-01"}],
        "LumenAllocations.csv": [{"Mã hóa đơn": "R-A", "Lô": "LOT-A", "SL quy ra lẻ": 12,
                                   "SL trả (ĐVT cơ bản)": 0}],
        "LumenPrices.csv": [{"Mã sản phẩm": "P-A", "Sản phẩm": "Nebula", "Giá mới": 15,
                              "Ngày áp dụng": "2026-06-01", "Giá cũ": None}],
        "LumenExpenses.csv": [{"Ngày chi": "2026-06-02", "Mục": "electricity", "So tien": 30}],
    })
    sem = make_sem(tiny_source, tmp_path, tables=tables)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT qty,qty_base,import_price,import_amount FROM imports").fetchall() == [(3, 18, 42, 126)]
        assert con.execute("SELECT qty_base,unit_cost_base FROM lots").fetchall() == [(18, 7)]
        assert con.execute("SELECT qty_base,returned_qty_base FROM lot_sales").fetchall() == [(12, 0)]
        assert con.execute("SELECT price_base FROM price_history").fetchall() == [(15,)]
        assert con.execute("SELECT amount,category FROM expenses").fetchall() == [(30, "electricity")]


def test_standalone_lot_schema_retains_its_explicit_base_quantity_and_item_key():
    columns = {"lots": ["Mã phiếu nhập", "Mã món", "Lô", "SL nhập (ĐVT cơ bản)", "HSD"]}
    roles = column_roles(parse_readme(README), columns, {})
    assert roles["lots"] == {"Mã phiếu nhập": "import_id", "Mã món": "item_id", "Lô": "lot_id",
                             "SL nhập (ĐVT cơ bản)": "qty_base", "HSD": "expiry"}


def test_ambiguous_join_roles_and_duplicate_quantity_candidates_stay_unbound():
    columns = {"items": ["Code"], "orders": ["Code"], "other": ["Foreign"],
               "sales": ["Ma hang", "Thanh tien", "Slg", "SLG"]}
    roles = column_roles(parse_readme(README), columns, {})
    assert not any(roles["sales"].get(c) == "qty" for c in ["Slg", "SLG"])
    mapped = card_roles(roles, {"dimensions": {"product_code": "items.Code"},
                               "orders": {"order_key": "orders.Code"},
                               "lookups": {"joins": [
                                   {"from": "other.Foreign", "to": "items.Code", "by": "code"},
                                   {"from": "other.Foreign", "to": "orders.Code", "by": "code"}]}}, columns)
    assert "Foreign" not in mapped["other"]


@pytest.mark.parametrize("columns", [["Hạng", "Đơn vị", "Bằng", "Slg", "Ngày bán"],
                                     ["Hạng", "Tên KH"], ["Ma HH", "Bằng"]])
def test_short_headers_without_a_coherent_source_do_not_create_fact_roles(columns):
    roles = column_roles(parse_readme(""), {"unrelated": columns}, {})["unrelated"]
    assert not set(roles.values()) & {"qty", "qty_base", "factor", "base_unit", "big_unit", "customer_group"}


@pytest.mark.parametrize("native_amount", [0, None])
def test_card_repairs_a_source_amount_that_cannot_supply_revenue(tiny_source, tmp_path, native_amount):
    tables = {"LumenOpaque.csv": [{"Receipt": "R-A", "Sold": "2026-06-04", "Tên hàng": "Nebula",
                                    "Số lượng": 2, "Thành tiền": native_amount, "RecordedRevenue": 180}]}
    card = {"orders": {"order_key": "lumenopaque.Receipt"}, "time": {"order_date": "lumenopaque.Sold"},
            "measures": {"line_revenue": "lumenopaque.RecordedRevenue"}}
    readme = README + "\n## Cột trong `LumenOpaque.csv`\n- **Thành tiền**: thành tiền sau giảm\n"
    sem = make_sem(tiny_source, tmp_path, tables=tables, card=card, readme=readme)
    assert sem.status == "ok", sem.checks
    assert sem.roles["lumenopaque"]["RecordedRevenue"] == "amount"
    assert "Thành tiền" not in sem.roles["lumenopaque"]
    with sem.connect() as con:
        assert con.execute("SELECT qty,amount FROM lines").fetchall() == [(2, 180)]


@pytest.mark.parametrize("native_amounts", [[180], [0, 180], [None, 180]])
def test_card_date_repair_preserves_populated_native_revenue(tiny_source, tmp_path, native_amounts):
    tables = {"LumenOpaque.csv": [{"Receipt": f"R-{i}", "Sold": "2026-06-04", "Tên hàng": "Nebula",
                                    "Số lượng": 2, "Thành tiền": amount, "OtherValue": 900}
                                   for i, amount in enumerate(native_amounts)]}
    card = {"orders": {"order_key": "lumenopaque.Receipt"}, "time": {"order_date": "lumenopaque.Sold"},
            "measures": {"line_revenue": "lumenopaque.OtherValue"}}
    readme = README + "\n## Cột trong `LumenOpaque.csv`\n- **Thành tiền**: thành tiền sau giảm\n"
    sem = make_sem(tiny_source, tmp_path, tables=tables, card=card, readme=readme)
    assert sem.status == "ok", sem.checks
    assert sem.roles["lumenopaque"]["Thành tiền"] == "amount"
    assert "OtherValue" not in sem.roles["lumenopaque"]
    with sem.connect() as con:
        assert con.execute("SELECT sum(amount) FROM lines").fetchone() == (180,)


@pytest.mark.parametrize("native_amount", [0, None])
def test_failed_revenue_mapping_cannot_retype_a_recorded_base_quantity(tiny_source, tmp_path, native_amount):
    tables = exports()
    tables["LumenLines.csv"][0]["Thanh tien"] = native_amount
    card = {"measures": {"line_revenue": "lumenlines.SL cơ bản"}}
    sem = make_sem(tiny_source, tmp_path, tables=tables, card=card)
    assert sem.status == "norm_fail"
    assert sem.roles["lumenlines"]["SL cơ bản"] == "qty_base"
    assert sem.roles["lumenlines"]["Slg"] == "qty"
    assert sem.profile["metadata_conflicts"][0]["native"] == "qty_base"
    with sem.connect() as con:
        assert con.execute("SELECT qty,qty_base FROM lines").fetchone() == (2, 12)
