"""Raw source quantities require every conversion edge and an evidenced import schema."""
import importlib
import datetime as dt

import pytest

from src.plan.readme import parse_readme
from src.plan.roles import column_roles
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.semantic import build_semantic


@pytest.mark.parametrize("convention", [
    "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên.",
    "- **Quy đổi**: các đơn vị của hàng\n  - Product Z: 1 hộp = 25 vỉ; 1 vỉ = 4 viên.",
])
def test_readme_preserves_all_directed_conversion_edges(convention):
    readme = parse_readme("## Quy ước\n" + convention)
    assert readme["unit_conversions"] == [
        {"item": "Product Z", "big_unit": "hộp", "factor": 25, "base_unit": "vỉ"},
        {"item": "Product Z", "big_unit": "vỉ", "factor": 4, "base_unit": "viên"},
    ]
    assert "25 vỉ" in str(readme["conventions"])


@pytest.mark.parametrize("convention", [
    "- Product Z bán theo xe 4m3, 1 xe 4m3 = 4 m3.",
    "- **Quy đổi**: các đơn vị của hàng\n  - Product Z: 1 xe 4m3 = 4 m3.",
])
def test_readme_preserves_multiword_units_with_dimensions(convention):
    readme = parse_readme("## Quy ước\n" + convention)
    assert readme["unit_conversions"] == [
        {"item": "Product Z", "big_unit": "xe 4m3", "factor": 4, "base_unit": "m3"},
    ]


def test_readme_keeps_every_edge_when_chain_uses_multiword_units():
    readme = parse_readme("## Quy ước\n- **Quy đổi**: các đơn vị của hàng\n"
                         "  - Product Z: 1 cuộn 10m = 10 mét dài; 1 mét dài = 100 cm.\n"
                         "  - Product Q: 1 cuộn 4x50m = 200 m2.\n")
    assert readme["unit_conversions"] == [
        {"item": "Product Z", "big_unit": "cuộn 10m", "factor": 10, "base_unit": "mét dài"},
        {"item": "Product Z", "big_unit": "mét dài", "factor": 100, "base_unit": "cm"},
        {"item": "Product Q", "big_unit": "cuộn 4x50m", "factor": 200, "base_unit": "m2"},
    ]


def test_nested_conversion_keeps_decimal_comma_in_source_item_name():
    readme = parse_readme("## Quy ước\n- **Quy đổi**: các đơn vị của hàng\n"
                         "  - Solution 0,9% pack: 1 pack = 10 bottle.\n")
    assert readme["unit_conversions"] == [
        {"item": "Solution 0,9% pack", "big_unit": "pack", "factor": 10, "base_unit": "bottle"},
    ]


@pytest.mark.parametrize("raw,want", [
    (25, (25, None)), ("25", (25, None)), ("25 vỉ", (25, "vỉ")),
    (" 4 viên ", (4, "viên")), ("0,5 kg", (.5, "kg")),
    ("1.000 viên", (1000, "viên")),
    ("4 m3", (4, "m3")), ("25 cuộn 10m", (25, "cuộn 10m")),
    ("200 m2", (200, "m2")),
])
def test_factor_cell_retains_explicit_intermediate_unit(raw, want):
    parser = getattr(importlib.import_module("src.plan.unit_graph"), "parse_factor_cell", None)
    assert callable(parser), "raw conversion factors need a strict unit-preserving parser"
    assert parser(raw) == want


@pytest.mark.parametrize("raw", [None, True, 0, -2, float("inf"), "0 vỉ", "-2 viên", "25 vỉ; 4 viên", "unknown"])
def test_invalid_factor_cells_cannot_supply_a_conversion(raw):
    parser = getattr(importlib.import_module("src.plan.unit_graph"), "parse_factor_cell", None)
    assert callable(parser), "raw conversion factors need a strict unit-preserving parser"
    with pytest.raises(ValueError):
        parser(raw)


SALES_README = """# Synthetic shop
## Cột trong `sales.csv`
- **Order**: mã đơn
- **Sold**: ngày bán
- **Product**: tên hàng
- **Quantity**: số lượng
- **Unit**: đơn vị tính
- **Revenue**: thành tiền sau giảm
## Cột trong `catalog.csv`
- **Code**: mã hàng
- **Product**: tên hàng
- **Base**: đơn vị cơ bản
"""
SALES = [{"Order": "O1", "Sold": "03/06/2026", "Product": "Product Z", "Quantity": 2,
          "Unit": "hộp", "Revenue": 200}]
CATALOG = [{"Code": "Z1", "Product": "Product Z", "Base": "viên"}]
JUNE = {"kind": "month", "month": "2026-06"}


@pytest.mark.parametrize("factor", ["25 vỉ", "25"])
def test_raw_factor_cells_produce_base_quantities(tiny_source, tmp_path, factor):
    readme = SALES_README + """## Cột trong `conversions.csv`
- **Product**: tên hàng
- **Pack**: đơn vị lớn (thùng, hộp, tấn...)
- **Ratio**: hệ số: 1 đơn vị lớn bằng bấy nhiêu đơn vị ngay dưới nó
- **Base**: đơn vị cơ bản
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""
    conversions = [{"Product": "Product Z", "Pack": "hộp", "Ratio": factor, "Base": "viên"},
                   {"Product": "Product Z", "Pack": "vỉ", "Ratio": "4", "Base": "viên"}]
    db = tiny_source("raw_units", "sales.csv", SALES, readme,
                     extra={"catalog.csv": CATALOG, "conversions.csv": conversions})
    sem = build_semantic("raw_units", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        # A suffixed factor targets the intermediate strip; a bare factor targets the declared base.
        expected = 200 if factor == "25 vỉ" else 50
        assert con.execute("SELECT sum(qty_base) FROM lines WHERE counted").fetchone() == (expected,)
        assert con.execute("SELECT DISTINCT i_base_unit FROM lines").fetchall() == [("vien",)]


IMPORT_CONVENTIONS = """## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Nhập hàng**: **Giá nhập** là giá nhập một đơn vị, theo đơn vị nhập của dòng; **Thành tiền** là tiền nhập của cả dòng.
"""
IMPORT_COLS = ["Số phiếu", "Product", "Nhà cung cấp", "Giá nhập", "SL nhập", "ĐVT nhập", "Ngày nhập", "Thành tiền"]


def test_handwritten_import_schema_bootstraps_guarded_convention_roles():
    readme = parse_readme(IMPORT_CONVENTIONS)
    roles = column_roles(readme, {"ledger": IMPORT_COLS, "unrelated": ["Số phiếu", "Product", "Ngày nhập", "Thành tiền"]}, {})
    assert roles["ledger"] == dict(zip(IMPORT_COLS, [
        "import_id", "item_name", "supplier_name", "import_price", "qty", "import_unit", "imported_at", "import_amount",
    ]))
    assert not {"import_id", "imported_at", "import_amount"} & set(roles["unrelated"].values())
    without_contract = column_roles(parse_readme(""), {"ledger": IMPORT_COLS}, {})
    assert "import_id" not in without_contract["ledger"].values()


def test_import_bootstrap_uses_roles_instead_of_one_literal_header_set():
    cols = ["Số phiếu", "Tên hàng", "Nhà cung cấp", "Giá nhập", "Số lượng nhập", "Đơn vị nhập", "Ngày nhập", "Thành tiền"]
    roles = column_roles(parse_readme(IMPORT_CONVENTIONS), {"unseen": cols}, {})["unseen"]
    assert roles == dict(zip(cols, [
        "import_id", "item_name", "supplier_name", "import_price", "qty", "import_unit", "imported_at", "import_amount",
    ]))


def test_receipt_code_and_date_bind_only_beside_an_explicit_payment_amount():
    readme = parse_readme("## Quy ước\n- **Tiền thu** là số tiền trả lần đó.\n")
    roles = column_roles(readme, {
        "receipts": ["MaDon", "Mã thanh toán", "Ngày TT", "Tiền thu"],
        "other": ["MaDon", "Mã thanh toán", "Ngày TT"],
        "sales": ["MaDon", "Tên hàng", "Mã thanh toán", "Ngày TT", "Tiền thu"],
    }, {})
    assert roles["receipts"] == {"MaDon": "order_id", "Mã thanh toán": "payment_id", "Ngày TT": "paid_at", "Tiền thu": "pay_amount"}
    assert "paid_at" not in roles["other"].values()
    assert "paid_at" not in roles["sales"].values()


def test_conversion_export_roles_require_the_declared_unit_convention():
    readme = parse_readme("## Quy ước\n- Hệ số quy đổi ở `conversions.csv`.\n")
    cols = ["Mã vạch", "Bằng", "Quy cách"]
    roles = column_roles(readme, {"packs": cols, "other": ["Bằng", "Quy cách"]}, {})
    assert roles["packs"] == {"Mã vạch": "item_id", "Bằng": "factor", "Quy cách": "big_unit"}
    assert roles["other"] == {}
    assert column_roles(parse_readme(""), {"packs": cols}, {})["packs"] == {"Mã vạch": "item_id"}


@pytest.mark.parametrize("conversion_source", ["readme", "raw_catalog"])
def test_handwritten_imports_reach_count_and_converted_quantity(tiny_source, tmp_path, conversion_source):
    readme = SALES_README + IMPORT_CONVENTIONS
    extra = {"catalog.csv": CATALOG}
    if conversion_source == "readme":
        readme += "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên.\n"
    else:
        readme += "- Hệ số quy đổi ở `conversions.csv`.\n"
        extra["conversions.csv"] = [{"Mã vạch": "Z1", "Bằng": 100, "Quy cách": "hộp"},
                                    {"Mã vạch": "Z1", "Bằng": 4, "Quy cách": "vỉ"}]
    rows = [dict(zip(IMPORT_COLS, ["R1", "Product Z", "Supplier", 10, 3, "hộp", "02/06/2026", 30])),
            dict(zip(IMPORT_COLS, ["R1", "Product Z", "Supplier", 2, 5, "vỉ", "02/06/2026", 10])),
            dict(zip(IMPORT_COLS, ["R2", "Product Z", "Supplier", 1, 7, "viên", "04/06/2026", 7]))]
    db = tiny_source("raw_imports", "sales.csv", SALES, readme, extra={**extra, "incoming.csv": rows})
    sem = build_semantic("raw_imports", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT count(DISTINCT import_id), sum(qty_base), sum(import_amount) FROM imports WHERE NOT cancelled").fetchone() == (2, 327, 47)
        assert con.execute("SELECT DISTINCT d FROM imports ORDER BY d").fetchall() == [
            (dt.date(2026, 6, 2),), (dt.date(2026, 6, 4),),
        ]
    assert evaluate({"type": "number", "measure": "import_count", "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 2
    assert evaluate({"type": "number", "measure": "import_qty", "args": {"unit": "viên"}, "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 327


def test_conflicting_readme_chains_cannot_supply_quantity(tiny_source, tmp_path):
    readme = SALES_README + IMPORT_CONVENTIONS + (
        "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên; 1 hộp = 101 viên.\n"
    )
    db = tiny_source("unsafe_units", "sales.csv", SALES, readme, extra={"catalog.csv": CATALOG})
    sem = build_semantic("unsafe_units", db, readme, tmp_path)
    with pytest.raises(ExecError, match="source.*unreadable"):
        evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)


@pytest.mark.parametrize("ambiguity", ["competing_master_bases", "multiple_terminals_without_master"])
def test_ambiguous_final_unit_is_not_selected_from_first_source_row(tiny_source, tmp_path, ambiguity):
    readme = SALES_README + IMPORT_CONVENTIONS + "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên.\n"
    extra = {"catalog.csv": CATALOG + [{"Code": "Z1", "Product": "Product Z", "Base": "kg"}]}
    if ambiguity == "multiple_terminals_without_master":
        readme = SALES_README.split("## Cột trong `catalog.csv`")[0] + IMPORT_CONVENTIONS + (
            "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên; 1 crate = 3 bottle.\n"
        )
        extra = {}
    db = tiny_source("ambiguous_units", "sales.csv", SALES, readme, extra=extra)
    sem = build_semantic("ambiguous_units", db, readme, tmp_path)
    with pytest.raises(ExecError, match="source.*unreadable"):
        evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)


def test_name_only_import_cannot_choose_between_two_catalog_codes(tiny_source, tmp_path):
    readme = SALES_README + IMPORT_CONVENTIONS + "- Hệ số quy đổi ở `conversions.csv`.\n"
    rows = [dict(zip(IMPORT_COLS, ["R1", "Product Z", "Supplier", 10, 3, "hộp", "02/06/2026", 30]))]
    db = tiny_source("ambiguous_product", "sales.csv", SALES, readme, extra={
        "catalog.csv": CATALOG + [{"Code": "Z2", "Product": "Product Z", "Base": "viên"}],
        "conversions.csv": [{"Mã vạch": "Z1", "Bằng": 100, "Quy cách": "hộp"},
                            {"Mã vạch": "Z2", "Bằng": 200, "Quy cách": "hộp"}],
        "incoming.csv": rows,
    })
    sem = build_semantic("ambiguous_product", db, readme, tmp_path)
    with pytest.raises(ExecError, match="conversion"):
        evaluate({"type": "number", "measure": "import_qty", "args": {"unit": "viên"}, "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)


def test_named_and_code_keyed_conversion_conflict_blocks_quantity_only(tiny_source, tmp_path):
    readme = SALES_README + IMPORT_CONVENTIONS + (
        "- Hệ số quy đổi ở `conversions.csv`.\n- Product Z bán theo hộp, 1 hộp = 101 viên.\n"
    )
    db = tiny_source("conflicting_identity_units", "sales.csv", SALES, readme, extra={
        "catalog.csv": CATALOG,
        "conversions.csv": [{"Mã vạch": "Z1", "Bằng": 100, "Quy cách": "hộp"}],
    })
    sem = build_semantic("conflicting_identity_units", db, readme, tmp_path)
    assert evaluate({"type": "number", "measure": "revenue", "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 200
    with pytest.raises(ExecError, match="source.*unreadable"):
        evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)


@pytest.mark.parametrize("source_problem", [
    "conflicting_targetless_factors", "declared_base_disconnected_from_chain", "conflicting_bases_without_edges",
])
def test_unproven_catalogue_conversions_block_quantity_with_scoped_source_error(tiny_source, tmp_path, source_problem):
    readme = SALES_README + IMPORT_CONVENTIONS
    sales = SALES
    extra = {"catalog.csv": CATALOG}
    if source_problem == "conflicting_targetless_factors":
        readme += "- Hệ số quy đổi ở `conversions.csv`.\n"
        extra["conversions.csv"] = [
            {"Mã vạch": "Z1", "Bằng": factor, "Quy cách": "hộp"} for factor in (100, 101)
        ]
    elif source_problem == "declared_base_disconnected_from_chain":
        extra["catalog.csv"] = [{**CATALOG[0], "Base": "kg"}]
        readme += "- Product Z bán theo hộp, 1 hộp = 25 vỉ; 1 vỉ = 4 viên.\n"
    else:
        extra["catalog.csv"] = [CATALOG[0], {**CATALOG[0], "Base": "kg"}]
        sales = [{**SALES[0], "Unit": "viên"}]
    db = tiny_source("unproven_catalogue", "sales.csv", sales, readme, extra=extra)
    sem = build_semantic("unproven_catalogue", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert evaluate({"type": "number", "measure": "revenue", "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 200
    assert any(e["family"] == "units" for e in sem.profile["source_errors"])
    with pytest.raises(ExecError, match="source.*unreadable"):
        evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)


def test_repeated_identical_targetless_factor_is_still_a_valid_definition(tiny_source, tmp_path):
    readme = SALES_README + IMPORT_CONVENTIONS + "- Hệ số quy đổi ở `conversions.csv`.\n"
    conversion = {"Mã vạch": "Z1", "Bằng": 100, "Quy cách": "hộp"}
    db = tiny_source("repeated_conversion", "sales.csv", SALES, readme,
                     extra={"catalog.csv": CATALOG, "conversions.csv": [conversion, conversion]})
    sem = build_semantic("repeated_conversion", db, readme, tmp_path)
    assert evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 200


@pytest.mark.parametrize("difference", ["base", "factor"])
def test_distinct_catalogue_codes_keep_unit_facts_when_display_names_match(tiny_source, tmp_path, difference):
    readme = SALES_README.replace("## Cột trong `catalog.csv`", "- **Code**: mã hàng\n## Cột trong `catalog.csv`") + IMPORT_CONVENTIONS
    sales = [{**SALES[0], "Code": "Z1", "Unit": "kg"},
             {**SALES[0], "Order": "O2", "Code": "Z2", "Quantity": 3, "Unit": "viên", "Revenue": 300}]
    catalog = [{"Code": "Z1", "Product": "Product Z", "Base": "kg"},
               {"Code": "Z2", "Product": "Product Z", "Base": "viên"}]
    extra = {"catalog.csv": catalog}
    cases = [("Z1", "kg", 2), ("Z2", "viên", 3)]
    if difference == "factor":
        catalog[0]["Base"] = "viên"
        sales = [{**row, "Unit": "hộp"} for row in sales]
        extra["conversions.csv"] = [{"Mã vạch": code, "Product": "Product Z", "Quy cách": "hộp", "Bằng": factor}
                                    for code, factor in [("Z1", 100), ("Z2", 200)]]
        readme += "- Hệ số quy đổi ở `conversions.csv`.\n## Cột trong `conversions.csv`\n- **Product**: tên hàng\n"
        cases = [("Z1", "viên", 200), ("Z2", "viên", 600)]
    db = tiny_source("shared_product_name", "sales.csv", sales, readme, extra=extra)
    sem = build_semantic("shared_product_name", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert not [e for e in sem.profile["source_errors"] if e["family"] == "units"]
    for code, unit, want in cases:
        assert evaluate({"type": "number", "measure": "qty", "period": JUNE, "args": {"unit": unit},
                         "where": [{"field": "item", "value": code}]}, sem,
                        NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == want


@pytest.mark.parametrize("base,conversion,sale_units,want", [
    ("gói", "1 lốc = 4 gói; 1 thùng = 24 gói", ["lốc", "thùng"], 56),
    ("viên", "1 hộp = 25 vỉ; 1 vỉ = 4 viên", ["hộp", "vỉ"], 208),
    ("viên", "1 hộp=25vỉ;1vỉ=4viên", ["hộp", "vỉ"], 208),
])
def test_all_equalities_in_one_raw_catalogue_cell_supply_conversions(tiny_source, tmp_path, base, conversion, sale_units, want):
    readme = SALES_README + "- **Conversion**: quy đổi đơn vị lớn ra ĐVT\n" + IMPORT_CONVENTIONS
    catalog = [{**CATALOG[0], "Base": base, "Conversion": conversion}]
    sales = [{**SALES[0], "Order": f"O{index}", "Unit": unit} for index, unit in enumerate(sale_units)]
    db = tiny_source("multiple_equalities", "sales.csv", sales, readme, extra={"catalog.csv": catalog})
    sem = build_semantic("multiple_equalities", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert not [e for e in sem.profile["source_errors"] if e["family"] == "units"]
    assert evaluate({"type": "number", "measure": "qty", "period": JUNE, "args": {"unit": base}}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == want


@pytest.mark.parametrize("conversion", [
    "1 lốc = 4 gói; trailing text", "1 lốc = 4 gói;", "1 lốc = 4 gói = 12 cái",
    "1 lốc = 4 gói; 1 lốc = 5 gói", "1 lốc = 0 gói; 1 thùng = 24 gói",
])
def test_invalid_multi_equality_catalogue_cell_blocks_quantity_only(tiny_source, tmp_path, conversion):
    readme = SALES_README + "- **Conversion**: quy đổi đơn vị lớn ra ĐVT\n" + IMPORT_CONVENTIONS
    db = tiny_source("invalid_equalities", "sales.csv", [{**SALES[0], "Unit": "lốc"}], readme,
                     extra={"catalog.csv": [{**CATALOG[0], "Base": "gói", "Conversion": conversion}]})
    sem = build_semantic("invalid_equalities", db, readme, tmp_path)
    assert evaluate({"type": "number", "measure": "revenue", "period": JUNE}, sem,
                    NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 200
    with pytest.raises(ExecError, match="source.*unreadable"):
        evaluate({"type": "number", "measure": "qty", "period": JUNE}, sem,
                 NameIndex.from_semantic(sem), "2026-06-30", None)
