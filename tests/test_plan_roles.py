from pathlib import Path

import pytest

from src.agent.data_layer import connect_ro, load_meta
from src.plan.readme import parse_readme
from src.plan.roles import column_roles, desc_role, norm, table_sources


def test_parse_readme_biz102():
    path = Path("data/train/data/biz_102/README.md")
    if not path.is_file():
        pytest.skip("data/train is missing")
    r = parse_readme(path.read_text(encoding="utf-8"))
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


def test_short_sales_columns_use_table_context_and_readme_order_convention():
    readme = _readme(conventions="- **Đơn**: các dòng cùng **STT** là một đơn; khách lặp lại ở mọi dòng.\n"
                     "- **Khách trả** là số tiền khách trả cho cả đơn, không phải của dòng.\n")
    roles = column_roles(readme, {
        "sales": ["Ngày", "STT", "Khách", "Hàng", "SL", "Giá", "Thành tiền", "Bớt", "Khách trả"],
        "unrelated": ["Ngày", "Khách", "Giá", "STT"],
    }, {})
    assert roles["sales"] == dict(zip(
        ["Ngày", "STT", "Khách", "Hàng", "SL", "Giá", "Thành tiền", "Bớt", "Khách trả"],
        ["ordered_at", "order_id", "customer_name", "item_name", "qty", "unit_price", "amount", "order_discount", "order_total"],
    ))
    assert roles["unrelated"] == {"STT": "line_no"}


def test_short_catalog_columns_resolve_abbreviations_and_groups():
    roles = column_roles(_readme(), {"catalog": ["Ghi tắt", "Tên hàng", "Loại"], "other": ["Ghi tắt", "Loại"]}, {})
    assert roles["catalog"] == {"Ghi tắt": "alias_names", "Tên hàng": "item_name", "Loại": "item_group"}
    assert roles["other"] == {}


CONV_README = """# Shop

## Quy ước

- Bia Hà Nội, Bia Sài Gòn bán theo thùng, 1 thùng = 24 lon.
- **Quy đổi**: một số mặt hàng bán theo bao
  - Gạo ST25: 1 bao = 10 kg
"""


def test_parse_readme_conventions_and_unit_conversions():
    r = parse_readme(CONV_README)
    assert [(c["title"], c["text"], c["items"]) for c in r["conventions"]] == [
        (None, "Bia Hà Nội, Bia Sài Gòn bán theo thùng, 1 thùng = 24 lon.", []),
        ("Quy đổi", "một số mặt hàng bán theo bao", ["Gạo ST25: 1 bao = 10 kg"]),
    ]
    assert r["unit_conversions"] == [
        {"item": "Bia Hà Nội", "big_unit": "thùng", "factor": 24, "base_unit": "lon"},
        {"item": "Bia Sài Gòn", "big_unit": "thùng", "factor": 24, "base_unit": "lon"},
        {"item": "Gạo ST25", "big_unit": "bao", "factor": 10, "base_unit": "kg"},
    ]


def _readme(columns: str = "", conventions: str = "") -> dict:
    text = "# Shop\n\n" + columns
    if conventions:
        text += "## Quy ước\n\n" + conventions
    return parse_readme(text)


def test_role_priority_description_then_convention_then_name():
    readme = _readme(
        "## Cột trong `A.xlsx`\n\n- **Đơn giá**: mã đơn\n\n",
        "- **Đơn giá** là số tiền trả lần đó.\n- **Giá bán** là tổng tiền đơn.\n",
    )
    roles = column_roles(readme, {"t": ["Đơn giá", "Giá bán", "Giá vốn"]}, {"t": "A.xlsx"})["t"]
    assert roles["Đơn giá"] == "order_id"  # description beats convention and name (unit_price)
    assert roles["Giá bán"] == "order_total"  # convention beats name (price)
    assert roles["Giá vốn"] == "cost"  # name only


def test_convention_import_role_needs_import_id_column():
    readme = _readme(conventions="- **Đơn giá** là giá nhập một đơn vị theo đơn vị nhập của dòng.\n")
    tables = {"imports": ["Mã nhập hàng", "Đơn giá"], "sales": ["Mã hóa đơn", "Đơn giá"]}
    roles = column_roles(readme, tables, {})
    assert roles["imports"]["Đơn giá"] == "import_price"
    assert roles["sales"]["Đơn giá"] == "unit_price"


def test_import_tables_read_generic_columns_as_import_roles():
    readme = {"columns": [], "conventions": []}
    tables = {"ledger": ["Mã nhập hàng", "Thời gian", "Tên hàng", "Số lượng", "ĐVT", "Trạng thái"],
              "slips": ["Mã nhập hàng", "Thời gian", "Mã NCC", "Trạng thái"], "sales": ["Mã hóa đơn", "Thời gian", "Tên hàng", "ĐVT", "Trạng thái"]}
    roles = column_roles(readme, tables, {})
    assert {roles["ledger"][c] for c in ("Thời gian", "ĐVT", "Trạng thái")} == {"imported_at", "import_unit", "import_status"}
    assert roles["slips"]["Thời gian"] == "imported_at" and roles["slips"]["Trạng thái"] == "import_status"
    assert (roles["sales"]["Thời gian"], roles["sales"]["ĐVT"], roles["sales"]["Trạng thái"]) == ("ordered_at", "unit", "status_raw")


def test_sheet_only_description_is_found_and_sheetless_wins():
    readme = _readme(
        "## Cột trong `A.xlsx`, sheet `S1`\n\n- **Cột lạ**: mã đơn\n- **Cột đôi**: số lượng\n\n"
        "## Cột trong `A.xlsx`\n\n- **Cột đôi**: mã đơn\n\n"
        "## Cột trong `B.xlsx`, sheet `S1`\n\n- **Cột lạ**: số lượng\n"
    )
    roles = column_roles(readme, {"t": ["Cột lạ", "Cột đôi"]}, {"t": "A.xlsx"})["t"]
    assert roles == {"Cột lạ": "order_id", "Cột đôi": "order_id"}


@pytest.mark.parametrize("template,file", [
    ("Sales_T<tháng>_<năm>.xlsx", "Sales_T3_2026.xlsx"),
    ("Sales_Thang<tháng>_<năm>.xlsx", "Sales_Thang03_2026.xlsx"),
])
def test_filename_templates_bind_monthly_sales_columns(template, file):
    readme = _readme(
        f"## Cột trong `{template}`, sheet `Lines`\n"
        "- **Order**: mã đơn\n- **When**: ngày bán\n- **State**: trạng thái đơn\n- **Value**: thành tiền sau giảm\n"
        "## Cột trong `Returns.xlsx`\n- **Value**: số tiền\n"
    )
    roles = column_roles(readme, {"sales": ["Order", "When", "State", "Value"], "other": ["Value"]},
                         {"sales": file, "other": "Unrelated.xlsx"})
    assert roles["sales"] == {"Order": "order_id", "When": "ordered_at", "State": "status_raw", "Value": "amount"}
    assert roles["other"] == {}


def test_camelcase_and_snake_case_pos_columns_preserve_roles():
    roles = column_roles(_readme(), {
        "orders": ["MaHoaDon", "NgayLap", "TinhTrang", "TongTienHang", "TongThanhToan", "MaKhachHang", "PhuongThucTT"],
        "lines": ["ma_hoa_don", "MaHangHoa", "SL", "SLQuyDoi", "GiaDonVi", "TriGia", "ChietKhau", "GiaVonLucBan"],
        "imports": ["MaPhieuNhap", "NgayNhapKho", "TinhTrang", "TongGiaTriNhap"],
        "catalog": ["MaHangHoa", "TenGoi", "DanhMuc", "DonViCoSo"],
    }, {})
    assert roles["orders"] == dict(zip(
        ["MaHoaDon", "NgayLap", "TinhTrang", "TongTienHang", "TongThanhToan", "MaKhachHang", "PhuongThucTT"],
        ["order_id", "ordered_at", "status_raw", "order_gross", "order_total", "customer_id", "payment_method"],
    ))
    assert roles["lines"] == dict(zip(
        ["ma_hoa_don", "MaHangHoa", "SL", "SLQuyDoi", "GiaDonVi", "TriGia", "ChietKhau", "GiaVonLucBan"],
        ["order_id", "item_id", "qty", "qty_base", "unit_price", "amount", "line_discount", "cost"],
    ))
    assert roles["imports"]["TinhTrang"] == "import_status"
    assert roles["imports"]["NgayNhapKho"] == "imported_at"
    assert roles["catalog"]["TenGoi"] == "item_name"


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


@pytest.mark.parametrize("encoding", ["NFD", "cp437", "cp850"])
def test_reversible_filename_binding_restores_declared_roles(encoding):
    import unicodedata
    declared = "Danh sách hàng hóa.xlsx"
    physical = unicodedata.normalize("NFD", declared) if encoding == "NFD" else declared.encode("utf-8").decode(encoding)
    readme = _readme(f"## Cột trong `{declared}`\n- **Category**: nhóm hàng\n- **Delivered**: ngày giao\n- **Batch**: đợt giao 1 2 3\n- **Volume**: số lượng\n- **Vehicle**: biển số xe\n")
    roles = column_roles(readme, {"catalog": ["Category", "Delivered", "Batch", "Volume", "Vehicle"]}, {"catalog": physical})
    assert roles["catalog"] == {"Category": "item_group", "Delivered": "delivery_date", "Batch": "delivery_batch", "Volume": "qty", "Vehicle": "plate"}


def test_filename_identity_refuses_two_physical_candidates():
    declared = "Danh sách hàng hóa.xlsx"
    physical = declared.encode("utf-8").decode("cp437")
    readme = _readme(f"## Cột trong `{declared}`\n- **Category**: nhóm hàng\n")
    with pytest.raises(ValueError, match="[Aa]mbigu"):
        column_roles(readme, {"a": ["Category"], "b": ["Category"]}, {"a": declared, "b": physical})


def test_filename_identity_refuses_two_declared_candidates():
    declared = "Danh sách hàng hóa.xlsx"
    physical = declared.encode("utf-8").decode("cp437")
    readme = _readme(f"## Cột trong `{declared}`\n- **Category**: nhóm hàng\n## Cột trong `{physical}`\n- **Category**: số lượng\n")
    with pytest.raises(ValueError, match="[Aa]mbigu"):
        column_roles(readme, {"a": ["Category"]}, {"a": physical})


@pytest.mark.parametrize("markup", ["**", "`"])
def test_qualified_convention_only_binds_its_table(markup):
    readme = _readme(conventions=f"- {markup}sales.Value{markup} là tổng tiền đơn.\n")
    roles = column_roles(readme, {"sales": ["Value"], "other": ["Value"]},
                         {"sales": "db.sqlite", "other": "db.sqlite"})
    assert roles == {"sales": {"Value": "order_total"}, "other": {}}


def test_backtick_conventions_keep_description_priority_and_import_guard():
    readme = _readme("## Cột trong `A.xlsx`\n- **Giá bán**: mã đơn\n\n",
                     "- `Giá bán` là tổng tiền đơn.\n"
                     "- `Đơn giá` là giá nhập một đơn vị theo đơn vị nhập của dòng.\n")
    roles = column_roles(readme, {"imports": ["Mã nhập hàng", "Đơn giá", "Giá bán"],
                                 "sales": ["Mã hóa đơn", "Đơn giá"]},
                         {"imports": "A.xlsx", "sales": "B.xlsx"})
    assert roles["imports"]["Giá bán"] == "order_id"
    assert roles["imports"]["Đơn giá"] == "import_price"
    assert roles["sales"]["Đơn giá"] == "unit_price"


@pytest.mark.parametrize("markup", ["**", "`"])
def test_convention_definition_does_not_consume_an_earlier_reference(markup):
    readme = _readme(conventions=(f"- Tham chiếu {markup}Reference{markup} trong sổ; "
                                  f"{markup}Value{markup} là tổng tiền đơn.\n"))
    assert column_roles(readme, {"sales": ["Value"]}, {})["sales"] == {"Value": "order_total"}


def test_effective_price_schema_binds_history_and_leaves_unrelated_dates_alone():
    roles = column_roles(_readme(), {
        "history": ["Mã H.hóa", "Ngày áp dụng", "Giá mới", "Giá cũ"],
        "unrelated": ["Mã H.hóa", "Ngày áp dụng"],
        "catalog": ["MaHangHoa", "GiaBanLe"],
    }, {})
    assert roles["history"] == {"Mã H.hóa": "item_id", "Ngày áp dụng": "price_from",
                                 "Giá mới": "new_price", "Giá cũ": "old_price"}
    assert roles["unrelated"] == {"Mã H.hóa": "item_id"}
    assert roles["catalog"] == {"MaHangHoa": "item_id"}


def test_retail_price_history_requires_matching_effective_price_convention():
    readme = _readme(conventions=(
        "- **Giá bán**: `history.GiaBanLe` (theo đơn vị cơ bản) áp dụng từ "
        "`history.NgayApDung` đến trước lần đổi giá sau của cùng mặt hàng.\n"))
    columns = ["MaHangHoa", "NgayApDung", "GiaBanLe"]
    roles = column_roles(readme, {"history": columns, "catalog": columns},
                         {"history": "db.sqlite", "catalog": "db.sqlite"})
    assert roles["history"] == {"MaHangHoa": "item_id", "NgayApDung": "price_from", "GiaBanLe": "new_price"}
    assert roles["catalog"] == {"MaHangHoa": "item_id"}
    assert column_roles(_readme(), {"history": columns}, {})["history"] == {"MaHangHoa": "item_id"}


def test_expense_purchase_date_needs_expense_context_and_preserves_import_dates():
    roles = column_roles(_readme(), {
        "expenses": ["Ngày mua", "Tiền chi", "Nhóm"],
        "unrelated": ["Ngày mua", "Nhóm"],
        "imports": ["Mã nhập hàng", "Ngày mua", "Tiền chi"],
    }, {})
    assert roles["expenses"] == {"Ngày mua": "expense_date", "Tiền chi": "expense_amount"}
    assert roles["unrelated"] == {}
    assert "Ngày mua" not in roles["imports"]


def test_received_base_quantity_needs_import_item_context():
    roles = column_roles(_readme(), {
        "lots": ["MaHangHoa", "MaLo", "MaPhieuNhap", "HanSuDung", "SLNhapQuyDoi", "DonGiaNhap"],
        "sales": ["MaHoaDon", "MaHangHoa", "SL", "SLNhapQuyDoi"],
        "unrelated": ["SLNhapQuyDoi"],
    }, {})
    assert roles["lots"]["SLNhapQuyDoi"] == "qty_base"
    assert roles["lots"]["DonGiaNhap"] == "import_price"
    assert roles["sales"]["SL"] == "qty"
    assert "SLNhapQuyDoi" not in roles["sales"]
    assert roles["unrelated"] == {}


def test_recorded_drug_headers_require_scoped_prescription_evidence():
    readme = _readme(conventions=(
        "- **Thuốc**: `drugs.BanTheoDon` đúng (TRUE/1) là thuốc kê đơn. "
        'Hoạt chất ghi không kèm hàm lượng; nhiều chất nối bằng " + ".\n'))
    columns = ["MaHangHoa", "ThanhPhanChinh", "BanTheoDon"]
    roles = column_roles(readme, {"drugs": columns, "products": columns},
                         {"drugs": "db.sqlite", "products": "db.sqlite"})
    assert roles["drugs"] == {"MaHangHoa": "item_id", "ThanhPhanChinh": "ingredient", "BanTheoDon": "rx"}
    assert roles["products"] == {"MaHangHoa": "item_id"}
    assert column_roles(_readme(), {"drugs": columns}, {})["drugs"] == {"MaHangHoa": "item_id"}


def test_contextual_adapters_do_not_override_explicit_column_descriptions():
    readme = _readme("## Cột trong `A.xlsx`\n"
                     "- **Ngày áp dụng**: ngày tạo mặt hàng trên phần mềm\n"
                     "- **Ngày mua**: ngày nhập\n\n")
    roles = column_roles(readme, {
        "history": ["Mã hàng", "Ngày áp dụng", "Giá mới"],
        "expenses": ["Ngày mua", "Tiền chi"],
    }, {"history": "A.xlsx", "expenses": "A.xlsx"})
    assert roles["history"]["Ngày áp dụng"] == "created_at"
    assert roles["expenses"]["Ngày mua"] == "ordered_at"
