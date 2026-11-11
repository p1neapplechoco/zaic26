"""A workbook column's description belongs to its recorded worksheet."""
import pandas as pd

from src.agent.data_layer import build_business_db, load_meta
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.readme import parse_readme
from src.plan.roles import column_roles
from src.plan.semantic import build_semantic


README = """# Synthetic workbook
## Cột trong `Ledger.xlsx`, sheet `Catalog`
- **Name**: tên hàng
- **ĐVT**: đơn vị cơ bản
- **Ratio**: quy đổi đơn vị lớn ra ĐVT
## Cột trong `Ledger.xlsx`, sheet `Incoming`
- **Slip**: mã phiếu nhập
- **Date**: ngày nhập
- **Name**: tên hàng
- **Qty**: số lượng nhập
- **ĐVT**: đơn vị nhập
- **Price**: giá nhập một đơn vị (theo đơn vị nhập của dòng)
- **Amount**: tiền nhập của cả dòng
## Cột trong `Ledger.xlsx`, sheet `Sales`
- **Bill**: mã đơn
- **Date**: ngày bán
- **Name**: tên hàng
- **Qty**: số lượng
- **ĐVT**: đơn vị tính
- **Revenue**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""


def test_known_sheet_excludes_other_sheets_and_keeps_file_defaults():
    readme = parse_readme(README + """\n## Cột trong `Ledger.xlsx`
- **Shared**: ghi chú
- **ĐVT**: đơn vị tính
""")
    columns = ["Slip", "ĐVT", "Shared", "Ratio"]
    roles = column_roles(readme, {"incoming": columns, "catalog": columns, "other": columns},
                         {"incoming": "Ledger.xlsx", "catalog": "Ledger.xlsx", "other": "Ledger.xlsx"},
                         sheets={"incoming": "Incoming", "catalog": "Catalog", "other": "Other"})
    assert roles["incoming"] == {"Slip": "import_id", "ĐVT": "import_unit", "Shared": "note"}
    assert roles["catalog"] == {"ĐVT": "base_unit", "Shared": "note", "Ratio": "factor"}
    assert roles["other"] == {"ĐVT": "unit", "Shared": "note"}


def test_sheet_descriptions_preserve_the_import_unit_and_converted_quantity(tmp_path):
    folder = tmp_path / "raw" / "sheet_shop"
    folder.mkdir(parents=True)
    with pd.ExcelWriter(folder / "Ledger.xlsx", engine="openpyxl") as writer:
        pd.DataFrame([{"Name": "Product Z", "ĐVT": "gói", "Ratio": "1 thùng = 24 gói"}]).to_excel(
            writer, sheet_name="Catalog", index=False)
        pd.DataFrame([{"Slip": "I1", "Date": "02/06/2026", "Name": "Product Z", "Qty": 32,
                       "ĐVT": "thùng", "Price": 10, "Amount": 320}]).to_excel(
            writer, sheet_name="Incoming", index=False)
        pd.DataFrame([{"Bill": "B1", "Date": "03/06/2026", "Name": "Product Z", "Qty": 1,
                       "ĐVT": "gói", "Revenue": 100}]).to_excel(writer, sheet_name="Sales", index=False)
    (folder / "README.md").write_text(README, encoding="utf-8")
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n"
                        "2026-06-02,2,1,1,2026,false,\n2026-06-03,3,2,1,2026,false,\n", encoding="utf-8")
    db = build_business_db(folder, tmp_path / "db", calendar)
    meta = load_meta(db)
    assert {t.get("sheet") for t in meta["tables"]} >= {"Catalog", "Incoming", "Sales"}
    sem = build_semantic("sheet_shop", db, README, tmp_path / "semantic")
    assert sem.status == "ok", sem.checks
    incoming = next(roles for roles in sem.roles.values() if "import_id" in roles.values())
    assert incoming["ĐVT"] == "import_unit"
    with sem.connect() as con:
        assert con.execute("SELECT import_unit, qty, qty_base FROM imports").fetchall() == [("thùng", 32, 768)]
    assert evaluate({"type": "number", "measure": "import_qty", "args": {"unit": "gói"},
                     "period": {"kind": "month", "month": "2026-06"}},
                    sem, NameIndex.from_semantic(sem), "2026-06-30", None)["answer"] == 768
