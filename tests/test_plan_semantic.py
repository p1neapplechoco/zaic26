import datetime as dt
import json
from pathlib import Path

import pytest

from src.agent.metadata import metadata_fingerprint

from src.plan.schema import ENABLED_MEASURES
from src.plan.semantic import build_semantic, load_semantic

DEBT = {"debt_left", "debt_added", "debt_collected", "debt_age"}
IMPORT = {"import_total", "avg_import_price", "import_qty", "import_count"}
STOCK_ALL = {"stock", "stock_big", "stock_value"}


def _readme(b):
    return Path(f"data/train/data/{b}/README.md").read_text(encoding="utf-8")


def test_biz102_builds_ok(train_db, tmp_path):
    sem = build_semantic("biz_102", train_db("biz_102"), _readme("biz_102"), tmp_path)
    assert sem.status == "ok", sem.checks
    con = sem.connect()
    n_orders, n_lines = con.execute("SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM lines)").fetchone()
    assert n_orders > 100 and n_lines >= n_orders
    assert con.execute("SELECT count(*) FROM orders GROUP BY order_id HAVING count(*) > 1").fetchall() == []
    assert set(r[0] for r in con.execute("SELECT DISTINCT status FROM orders").fetchall()) <= {"completed", "cancelled", "returned", "shipping", "unknown"}
    assert load_semantic(tmp_path, "biz_102").status == "ok"


def test_invoice_only_shop(train_db, tmp_path):
    sem = build_semantic("biz_110", train_db("biz_110"), _readme("biz_110"), tmp_path)
    assert sem.no_items and sem.status == "ok"
    assert sem.connect().execute("SELECT count(*) FROM lines WHERE ik IS NOT NULL").fetchone()[0] == 0


def test_failed_checks_mark_norm_fail(tiny_sem_broken, tmp_path):
    assert tiny_sem_broken.status == "norm_fail"
    assert any(not c["passed"] for c in tiny_sem_broken.checks)


CARD_README = """# Shop

## Cột trong `BanHang.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm

## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""
CARD_ROWS = [{"Mã đơn": f"HD{i}", "Ngày bán": f"0{i}/06/2026", "Tên hàng": "Bánh mì", "Số lượng": "1", "Thành tiền": "0",
              "Tổng": "15000"} for i in range(1, 4)]
GOOD = {"measures": {"line_revenue": "banhang.Tổng"}}
BAD = {"measures": {"line_revenue": "banhang.Thành tiền"}}


def test_metadata_card_remaps_failed_roles(tiny_source, tmp_path):
    db = tiny_source("biz_card", "BanHang.csv", CARD_ROWS, CARD_README)
    (tmp_path / "cards").mkdir()
    (tmp_path / "cards" / "biz_card.json").write_text(json.dumps({"metadata": GOOD, "fingerprint": metadata_fingerprint(db, CARD_README)}), encoding="utf-8")
    sem = build_semantic("biz_card", db, CARD_README, tmp_path, metadata_dir=tmp_path / "cards")
    assert sem.status == "ok", sem.checks
    assert sem.connect().execute("SELECT sum(amount) FROM lines").fetchone()[0] == 45000


def test_metadata_canonical_status_keeps_cancelled_orders_excluded(tiny_source, tmp_path):
    rows = [{**r, "Status": "cancelled" if i == 1 else "completed"} for i, r in enumerate(CARD_ROWS)]
    db = tiny_source("biz_status_card", "BanHang.csv", rows, CARD_README)
    (tmp_path / "cards").mkdir()
    card = {**GOOD, "status": {"column": "banhang._status"}}
    (tmp_path / "cards" / "biz_status_card.json").write_text(json.dumps({"metadata": card, "fingerprint": metadata_fingerprint(db, CARD_README)}), encoding="utf-8")
    sem = build_semantic("biz_status_card", db, CARD_README, tmp_path, metadata_dir=tmp_path / "cards")
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT count(*) FROM orders WHERE counted").fetchone()[0] == 2
        assert con.execute("SELECT sum(amount) FROM lines WHERE counted").fetchone()[0] == 30000


def test_multiple_unmerged_sales_sources_fail_instead_of_dropping_one(tiny_source, tmp_path):
    readme = CARD_README + CARD_README.replace("BanHang.csv", "OtherSales.csv")
    rows = [{**r, "Thành tiền": "15000"} for r in CARD_ROWS]
    db = tiny_source("biz_parts", "BanHang.csv", rows, readme, extra={"OtherSales.csv": rows})
    sem = build_semantic("biz_parts", db, readme, tmp_path)
    assert sem.status == "norm_fail"
    assert any(c["name"] == "source_coverage" and not c["passed"] for c in sem.checks)


@pytest.mark.parametrize("intro", [
    "Mỗi dòng một lượt xe vào sửa (một phiếu), không ghi mã phiếu, không ghi tên khách.",
    "Mỗi dòng là một phiếu sửa xe.",
])
def test_repair_ticket_rows_need_no_order_id_or_item_lines(tiny_source, tmp_path, intro):
    readme = """# Shop
Mỗi dòng một lượt xe vào sửa (một phiếu), không ghi mã phiếu, không ghi tên khách.
## Cột trong `Repairs.csv`
- **Ngày**: ngày sửa
- **Xe**: dòng xe và biển số ghi chung một ô
- **Làm gì**: các việc đã làm cho xe, nhiều việc ghi chung một ô
- **Thợ**: thợ làm phiếu, ghi tên gọi
- **Tiền**: tổng tiền cả phiếu
- **Ghi chú**: ghi chú
"""
    readme = readme.replace("Mỗi dòng một lượt xe vào sửa (một phiếu), không ghi mã phiếu, không ghi tên khách.", intro)
    row = {"Ngày": "01/06/2026", "Xe": "Wave 01", "Làm gì": "Sửa xe", "Thợ": "An", "Tiền": 50000, "Ghi chú": ""}
    rows = [row, row, {**row, "Ngày": "02/06/2026", "Tiền": 0, "Ghi chú": "Bảo hành"}]
    db = tiny_source("biz_tickets", "Repairs.csv", rows, readme)
    sem = build_semantic("biz_tickets", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert sem.no_items and not sem.has_customers
    with sem.connect() as con:
        assert con.execute("SELECT count(*), count(DISTINCT order_id) FROM orders").fetchone() == (3, 3)
        assert con.execute("SELECT sum(amount) FROM lines WHERE counted").fetchone()[0] == 100000
    assert "qty" not in sem.profile["measures"]
    assert sem.profile["ticket_ledger"] is True


def test_inspection_notes_keep_ticket_revenue_and_true_returns_are_excluded(tiny_source, tmp_path):
    readme = """# Shop
Mỗi dòng một lượt xe vào sửa (một phiếu).
## Cột trong `Repairs.csv`
- **Ngày**: ngày sửa
- **Xe**: dòng xe và biển số ghi chung một ô
- **Làm gì**: các việc đã làm cho xe, nhiều việc ghi chung một ô
- **Tiền**: tổng tiền cả phiếu
- **Ghi chú**: ghi chú
"""
    notes = ["kiểm tra lại tuần sau", "khách trả tiền mặt", "khách trả lại hàng", "hủy phiếu", "Bảo hành"]
    rows = [{"Ngày": "01/06/2026", "Xe": f"Wave {i}", "Làm gì": "Sửa xe", "Tiền": amount, "Ghi chú": note}
            for i, (note, amount) in enumerate(zip(notes, [50000, 60000, 70000, 80000, 0]))]
    db = tiny_source("repair_notes", "Repairs.csv", rows, readme)
    sem = build_semantic("repair_notes", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT count(*) FROM orders WHERE counted").fetchone()[0] == 3
        assert con.execute("SELECT sum(amount) FROM lines WHERE counted").fetchone()[0] == 110000


def test_profit_profile_requires_sale_line_cost(cost_sem):
    assert "gross_profit" not in cost_sem("catalog").profile["measures"]
    assert "gross_profit" in cost_sem("line").profile["measures"]
    assert "gross_profit" in cost_sem("partial").profile["measures"]


def test_ordinary_sales_are_not_repair_ticket_ledgers(tiny_sem):
    assert tiny_sem.profile["ticket_ledger"] is False


def test_readme_sequence_order_ids_restart_inside_monthly_workbook(tmp_path):
    import pandas as pd

    from src.agent.data_layer import build_business_db
    from tests.conftest import _write_calendar

    biz = tmp_path / "source"
    biz.mkdir()
    readme = """# Shop
## Quy ước
- **Đơn**: các dòng cùng **STT** là một đơn; khách lặp lại ở mọi dòng.
"""
    with pd.ExcelWriter(biz / "Ledger.xlsx") as writer:
        pd.DataFrame([{"Tên hàng": "Tea", "Giá bán": 100}]).to_excel(writer, sheet_name="Catalog", index=False)
        for month in (1, 2):
            rows = [{"Ngày": f"01/{month:02d}/2026", "STT": 1, "Khách": "An", "Hàng": item,
                     "SL": 1, "Giá": amount, "Thành tiền": amount} for item, amount in [("Tea", 100), ("Cake", 200)]]
            pd.DataFrame(rows).to_excel(writer, sheet_name=f"T{month}-2026", index=False)
    _write_calendar(tmp_path / "calendar.csv")
    db = build_business_db(biz, tmp_path / "cache", tmp_path / "calendar.csv")
    sem = build_semantic("sequence_shop", db, readme, tmp_path / "semantic")
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 2
        assert con.execute("SELECT count(*), sum(amount) FROM lines").fetchone() == (4, 600)


def test_catalog_abbreviations_share_the_full_item_name_and_group(tiny_source, tmp_path):
    rows = [{"Ngày": "01/06/2026", "Hàng": name, "SL": 1, "Giá": 100, "Thành tiền": 100}
            for name in ["Cap C", "Cáp C", "Cáp Type-C", "Unknown cable"]]
    catalog = [{"Ghi tắt": "Cap C, Cáp C", "Tên hàng": "Cáp Type-C", "Loại": "phụ kiện"}]
    db = tiny_source("catalog_aliases", "Sales.csv", rows, "# Shop\n", extra={"Catalog.csv": catalog})
    sem = build_semantic("catalog_aliases", db, "# Shop\n", tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT item_name, i_group, count(*) FROM lines GROUP BY 1,2 ORDER BY 1").fetchall() == [
            ("Cáp Type-C", "phụ kiện", 3), ("Unknown cable", None, 1)]
        assert con.execute("SELECT count(*) FROM item_labels").fetchone()[0] == 2
    assert "item_group" in sem.profile["fields"]


def test_export_aliases_keep_dates_amounts_and_return_status(tiny_source, tmp_path):
    row = {"Đơn số": "D1", "Ngày HĐ": "01/01/2026", "Hàng hóa": "Tea", "Barcode": "SP1", "S.L": 2,
           "Giá 1 đv": 15000, "Thành tiền (đ)": 30000, "Tiền hàng trước giảm": 30000,
           "Trạng thái giao": "Xong", "ĐV": "ly", "SL (ĐV cơ bản)": 2, "Giảm (đ)": 0,
           "Hình thức thanh toán": "Tiền mặt"}
    rows = [row, {**row, "Đơn số": "D2", "Ngày HĐ": "01/02/2026", "Trạng thái giao": "Khách trả"}]
    db = tiny_source("biz_export", "Sales.csv", rows, "# Shop\n")
    sem = build_semantic("biz_export", db, "# Shop\n", tmp_path)
    assert sem.status == "ok", sem.checks
    assert sem.data_min == dt.date(2026, 1, 1)
    with sem.connect() as con:
        assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 2
        assert con.execute("SELECT sum(amount), sum(qty_base) FROM lines WHERE counted").fetchone() == (30000, 2)
        assert con.execute("SELECT DISTINCT pmc FROM orders").fetchall() == [("cash",)]


def test_lot_reference_table_does_not_duplicate_import_lines(tiny_source, tmp_path):
    lots = [{"MaPhieuNhap": "PN1", "MaHangHoa": "SP1", "MaLo": "L1", "DonGiaNhap": 5000}]
    files = {"Sales.csv": [_line("HD1")], "PhieuNhap.csv": SLIPS, "ChiTietNhap.csv": IMPORT_LINES}
    readme = "# Shop\n" + "".join(f"\n## Cột trong `{f}`\n" + "".join(f"- **{c}**: {DESC[c]}\n" for c in r[0])
                                   for f, r in files.items())
    db = tiny_source("biz_import_lots", "Sales.csv", files.pop("Sales.csv"), readme, extra={**files, "Lots.csv": lots})
    sem = build_semantic("biz_import_lots", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert len(_imports(sem, "import_id")) == 3


class ReplyLLM:
    def __init__(self, cards):
        self.cards, self.prompts = list(cards), []

    def chat(self, messages, **kw):
        self.prompts.append(messages[-1]["content"])
        return {"content": json.dumps(self.cards.pop(0)), "finish_reason": "stop"}


@pytest.mark.parametrize("cards,status", [([BAD, GOOD], "ok"), ([BAD, BAD, BAD], "norm_fail")])
def test_llm_asked_again_with_failed_checks(tiny_source, tmp_path, cards, status):
    db = tiny_source("biz_llm", "BanHang.csv", CARD_ROWS, CARD_README)
    llm = ReplyLLM(cards)
    sem = build_semantic("biz_llm", db, CARD_README, tmp_path, llm=llm, metadata_dir=tmp_path / "cards")
    assert sem.status == status
    assert len(llm.prompts) == len(cards)
    hint = "Previous column mapping failed these checks: revenue_positive"
    assert hint not in llm.prompts[0] and all(hint in p for p in llm.prompts[1:])


def test_tiny_sem_fixture(tiny_sem):
    assert ENABLED_MEASURES - {"gross_profit", "delivery_batches"} - DEBT - IMPORT - STOCK_ALL <= set(tiny_sem.profile["measures"])   # tiny_sem records no cost, debt, imports or stock
    con = tiny_sem.connect()
    rev = con.execute("SELECT sum(amount) FROM lines WHERE counted AND d BETWEEN DATE '2026-06-01' AND DATE '2026-06-16'").fetchone()[0]
    assert rev == 50000
    assert con.execute("SELECT count(DISTINCT label) FROM cust_labels WHERE label = 'Lan'").fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM cust_labels WHERE label = 'Lan'").fetchone()[0] == 2


LEDGER_README = """# Shop

## Cột trong `SoBanHang.csv`
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
{extra}
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
{conv}"""

LEDGER_ROWS = [
    {"Ngày bán": "02/06/2026", "STT": "1", "Tên hàng": "Bánh mì", "Số lượng": "1", "Thành tiền": "15000"},
    {"Ngày bán": "02/06/2026", "STT": "1", "Tên hàng": "Bánh mì", "Số lượng": "1", "Thành tiền": "15000"},
    {"Ngày bán": "03/06/2026", "STT": "2", "Tên hàng": "Cà phê sữa", "Số lượng": "2", "Thành tiền": "30000"},
]


def test_ledger_without_order_code_keeps_identical_rows(tiny_source, tmp_path):
    db = tiny_source("biz_led", "SoBanHang.csv", LEDGER_ROWS, LEDGER_README.format(extra="", conv=""))
    sem = build_semantic("biz_led", db, LEDGER_README.format(extra="", conv=""), tmp_path)
    con = sem.connect()
    assert con.execute("SELECT count(*), sum(amount) FROM lines").fetchone() == (3, 60000)
    assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 3


def test_ledger_order_convention_groups_rows(tiny_source, tmp_path):
    readme = LEDGER_README.format(extra="- **STT**: số thứ tự dòng trong đơn\n",
                                  conv="- **Đơn**: các dòng cùng **STT** là một đơn.\n")
    db = tiny_source("biz_led2", "SoBanHang.csv", LEDGER_ROWS, readme)
    sem = build_semantic("biz_led2", db, readme, tmp_path)
    con = sem.connect()
    assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 2
    # same order, every cell equal: an export error, counted once (rulebook §8)
    assert con.execute("SELECT count(*), sum(amount) FROM lines").fetchone() == (2, 45000)


DESC = {
    "Mã đơn": "mã đơn", "Ngày bán": "ngày bán", "Tên hàng": "tên hàng", "Số lượng": "số lượng", "Đơn giá": "đơn giá",
    "Thành tiền": "thành tiền sau giảm", "Đơn vị tính": "đơn vị tính", "Trạng thái": "trạng thái đơn",
    "Mã khách": "mã khách (trống nếu khách lẻ)", "Tên khách": "tên khách (khách lẻ nếu không lưu)",
    "Tổng tiền hàng": "tổng tiền hàng của đơn (cộng thành tiền các dòng, trước giảm giá của đơn)",
    "Đơn vị lớn": "đơn vị lớn (thùng, hộp, tấn)", "Hệ số": "hệ số: số đơn vị cơ bản trong 1 đơn vị lớn",
    "Đơn vị cơ bản": "đơn vị cơ bản", "Ghi chú": "ghi chú", "Giá vốn": "giá vốn",
    "Tổng tiền đơn": "tổng tiền đơn", "Hình thức thanh toán": "hình thức thanh toán", "Kênh bán": "kênh bán",
    "Còn nợ": "còn nợ", "Mã phiếu thu": "mã phiếu thu", "Thời điểm thu": "thời điểm thu", "Số tiền": "số tiền",
    "Hạn thanh toán": "hạn thanh toán", "Mã phiếu": "mã phiếu", "Thời gian": "thời gian", "Giá trị": "giá trị",
    "Mã phiếu nhập": "mã phiếu nhập", "Ngày nhập": "ngày nhập", "Nhà cung cấp": "nhà cung cấp", "Mã nhà cung cấp": "mã nhà cung cấp",
    "Tổng tiền phiếu nhập": "tổng tiền phiếu nhập", "Trạng thái phiếu nhập": "trạng thái phiếu nhập",
    "Số lượng nhập": "số lượng nhập", "Đơn vị nhập": "đơn vị nhập", "Mã hàng": "mã hàng",
    "Giá nhập": "giá nhập một đơn vị theo đơn vị nhập của dòng", "Tiền nhập": "tiền nhập của cả dòng",
    "Tồn kho": "tồn kho đơn vị cơ bản", "Ngày tạo": "ngày tạo",
}
COLS = {"status": "Trạng thái", "code": "Mã khách", "name": "Tên khách", "unit": "Đơn vị tính", "price": "Đơn giá",
        "gross": "Tổng tiền hàng", "note": "Ghi chú", "total": "Tổng tiền đơn", "pm": "Hình thức thanh toán",
        "channel": "Kênh bán", "left": "Còn nợ"}


def _line(order, item="Bánh mì", amt=15000, qty=1, day="02/06/2026", **more):
    row = {"Mã đơn": order, "Ngày bán": day, "Tên hàng": item, "Số lượng": qty, "Thành tiền": amt}
    if qty is None:
        del row["Số lượng"]
    return {**row, **{COLS[k]: v for k, v in more.items()}}


def _shop(tiny_source, tmp_path, biz, rows, conv="", extra=None, **kw):
    files = {"BanHang.csv": rows, **(extra or {})}
    cols = "".join(f"\n## Cột trong `{f}`\n" + "".join(f"- **{c}**: {DESC[c]}\n" for c in r[0]) for f, r in files.items())
    readme = f"# Shop\n{cols}\n## Quy ước\n- Dữ liệu có đến hết 30/06/2026.\n{conv}"
    return build_semantic(biz, tiny_source(biz, "BanHang.csv", rows, readme, extra), readme, tmp_path, **kw)


def _orders(sem, cols="status, counted"):
    return {r[0]: r[1:] for r in sem.connect().execute(f"SELECT order_id, {cols} FROM orders").fetchall()}


def _check_of(sem, name):
    return next(c for c in sem.checks if c["name"] == name)


def test_returned_or_cancelled_line_marks_whole_order(tiny_source, tmp_path):
    rows = [_line("HD1", status="Hoàn thành"), _line("HD1", "Sữa", 20000, status="Trả hàng"),
            _line("HD2", status="Hoàn thành"),
            _line("HD3", status="Hoàn thành"), _line("HD3", "Sữa", 20000, status="Đã hủy"),
            _line("HD4", status="")]
    sem = _shop(tiny_source, tmp_path, "biz_st", rows)
    assert _orders(sem) == {"HD1": ("returned", False), "HD2": ("completed", True), "HD3": ("cancelled", False),
                            "HD4": ("unknown", True)}
    # rulebook §1: an order returned only in part is dropped whole
    assert sem.connect().execute("SELECT sum(amount) FROM lines WHERE counted").fetchone()[0] == 30000


def _counted_revenue(sem):
    return sem.connect().execute("SELECT sum(amount) FROM lines WHERE counted").fetchone()[0]


def test_status_from_notes_when_no_status_column(tiny_source, tmp_path):
    # rulebook §8 "Sổ không có cột trạng thái": status is in Ghi chú; a note without one is completed
    rows = [_line("HD1", note="Huỷ đơn"), _line("HD2", note="Khách trả hàng"), _line("HD3", note="giao nhanh", amt=20000),
            _line("HD4", note="", amt=30000)]
    sem = _shop(tiny_source, tmp_path, "biz_note", rows)
    assert _orders(sem) == {"HD1": ("cancelled", False), "HD2": ("returned", False), "HD3": ("completed", True),
                            "HD4": ("completed", True)}
    assert _counted_revenue(sem) == 50000
    assert {"cancel_rate", "status_count"} <= set(sem.profile["measures"]) and "status" in sem.profile["fields"]


def test_note_status_on_any_line_marks_whole_order(tiny_source, tmp_path):
    rows = [_line("HD1", note="giao nhanh"), _line("HD1", "Sữa", 20000, note="Khách trả hàng"), _line("HD2", amt=30000, note="")]
    sem = _shop(tiny_source, tmp_path, "biz_note2", rows)
    assert _orders(sem) == {"HD1": ("returned", False), "HD2": ("completed", True)}
    assert _counted_revenue(sem) == 30000


def test_note_status_matches_whole_words_only(tiny_source, tmp_path):
    # map_status reads any whole status word: a conditional "hủy" still marks the order cancelled
    rows = [_line("HD1", note="khách hẹn hủy nếu trễ"), _line("HD2", note="huyền giao"), _line("HD3", note="Đang giao")]
    sem = _shop(tiny_source, tmp_path, "biz_note3", rows)
    assert _orders(sem) == {"HD1": ("cancelled", False), "HD2": ("completed", True), "HD3": ("shipping", True)}


def test_notes_without_status_words_offer_no_status_measures(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_note4", [_line("HD1", note="giao nhanh"), _line("HD2", note="Đã giao")])
    assert _orders(sem) == {"HD1": ("completed", True), "HD2": ("completed", True)}
    assert not {"cancel_rate", "status_count"} & set(sem.profile["measures"])


def test_status_column_wins_over_notes(tiny_source, tmp_path):
    rows = [_line("HD1", status="Hoàn thành", note="Huỷ đơn"), _line("HD2", status="Đã hủy", note="")]
    sem = _shop(tiny_source, tmp_path, "biz_note5", rows)
    assert _orders(sem) == {"HD1": ("completed", True), "HD2": ("cancelled", False)}


@pytest.mark.parametrize("conv,hd2", [("", "completed"), ("- **Trả hàng**: dòng trả hàng ghi số lượng âm.\n", "returned")])
def test_negative_qty_convention_marks_returned(tiny_source, tmp_path, conv, hd2):
    sem = _shop(tiny_source, tmp_path, "biz_neg", [_line("HD1", qty=2, amt=30000), _line("HD2", qty=-1, amt=-15000)], conv)
    assert _orders(sem, "status") == {"HD1": ("completed",), "HD2": (hd2,)}


def test_qty_base_rules(tiny_source, tmp_path):
    conv_rows = [{"Tên hàng": "Bia Hà Nội", "Đơn vị lớn": "thùng", "Hệ số": 24, "Đơn vị cơ bản": "lon"},
                 {"Tên hàng": "Gạo", "Đơn vị lớn": "bao", "Hệ số": 50, "Đơn vị cơ bản": "kg"}]
    rows = [_line("HD1", "Bia Hà Nội", 600000, qty=2, unit="thùng"), _line("HD1", "Bia Hà Nội", 36000, qty=3, unit="lon"),
            _line("HD2", "Nước suối", 60000, qty=2, unit="lốc"), _line("HD2", "Kẹo", 10000, qty=5, unit="gói"),
            _line("HD3", "Gạo", 20000, qty=1, unit="kg"), _line("HD3", "Gạo", 40000, qty=2, unit="túi")]
    sem = _shop(tiny_source, tmp_path, "biz_qty", rows, "- **Quy đổi**: Nước suối bán theo lốc, 1 lốc = 6 chai.\n",
                extra={"QuyDoi.csv": conv_rows})
    got = {(n, u): q for n, u, q in sem.connect().execute("SELECT item_name, unit, qty_base FROM lines").fetchall()}
    assert got == {
        ("Bia Hà Nội", "thùng"): 48,  # conversion table
        ("Bia Hà Nội", "lon"): 3,  # the base unit itself
        ("Nước suối", "lốc"): 12,  # README unit_conversions
        ("Kẹo", "gói"): 5,  # no conversion row: a base unit, factor 1 (§10)
        ("Gạo", "kg"): 1,
        ("Gạo", "túi"): None,  # the catalogue names kg as base unit and has no factor for túi
    }


def _costs(sem):
    return sem.connect().execute("SELECT item_name, unit, cost, base_cost FROM lines ORDER BY order_id").fetchall()


def test_cost_on_sale_lines(tiny_source, tmp_path):
    rows = [{**_line("HD1", qty=2, amt=30000, unit="cái"), "Giá vốn": 6000}, {**_line("HD2", "Sữa", 20000, unit="hộp"), "Giá vốn": None}]
    sem = _shop(tiny_source, tmp_path, "biz_cost1", rows)
    assert _costs(sem) == [("Bánh mì", "cái", 6000, None), ("Sữa", "hộp", None, None)]
    assert "gross_profit" in sem.profile["measures"]


def test_catalogue_cost_per_base_unit(tiny_source, tmp_path):
    rows = [_line("HD1", qty=2, amt=30000, unit="cái"), _line("HD2", "Sữa", 20000, unit="hộp")]
    cat = [{"Tên hàng": "Bánh mì", "Giá vốn": 6000, "Đơn vị cơ bản": "cái"}, {"Tên hàng": "Sữa", "Đơn vị cơ bản": "hộp"}]
    sem = _shop(tiny_source, tmp_path, "biz_cost2", rows, extra={"DanhMuc.csv": cat})
    assert _costs(sem) == [("Bánh mì", "cái", None, 6000), ("Sữa", "hộp", None, None)]
    assert "gross_profit" not in sem.profile["measures"]


def test_no_cost_recorded_no_gross_profit(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_cost3", [_line("HD1", unit="cái")])
    assert _costs(sem) == [("Bánh mì", "cái", None, None)]
    assert "gross_profit" not in sem.profile["measures"]


def _pay(order, day, amt, pid):
    return {"Mã phiếu thu": pid, "Mã đơn": order, "Thời điểm thu": day, "Số tiền": amt}


def test_payments_table_and_debt_flags(tiny_source, tmp_path):
    import datetime as dt

    rows = [_line("HD1", total=15000, pm="Ghi nợ", channel="Tại quầy"),
            _line("HD2", amt=20000, total=20000, pm="COD", channel="Shopee"),
            _line("HD3", amt=30000, total=30000, pm="Tiền mặt", channel="Tại quầy")]
    pays = [_pay("HD1", "02/06/2026 10:00", 5000, "PT1"), _pay("HD1", "05/06/2026 08:30", 10000, "PT2"),
            _pay("HD3", "02/06/2026 09:00", 30000, "PT3")]
    sem = _shop(tiny_source, tmp_path, "biz_debt1", rows, extra={"ThanhToan.csv": pays})
    assert sem.status == "ok", sem.checks
    assert _check_of(sem, "payments")["passed"]
    got = sem.connect().execute("SELECT order_id, d, amount FROM payments ORDER BY order_id, d").fetchall()
    assert got == [("HD1", dt.date(2026, 6, 2), 5000), ("HD1", dt.date(2026, 6, 5), 10000), ("HD3", dt.date(2026, 6, 2), 30000)]
    assert _orders(sem, "order_total, pmc, debt, market") == {"HD1": (15000, "debt", True, False), "HD2": (20000, "cod", False, True),
                                                               "HD3": (30000, "cash", False, False)}
    assert DEBT <= set(sem.profile["measures"])


def test_payment_days_are_not_the_order_day(tiny_source, tmp_path):
    import datetime as dt

    # ISO times of instalments on one order: preparation adds a `__order` copy holding the first payment's time
    pays = [_pay("HD001", "2026-06-02 10:00:00", 5000, "PT1"), _pay("HD001", "2026-06-05 08:30:00", 10000, "PT2")]
    sem = _shop(tiny_source, tmp_path, "biz_debt7", [_line("HD001", total=15000, pm="Ghi nợ")], extra={"ThanhToan.csv": pays})
    got = sem.connect().execute("SELECT d FROM payments ORDER BY d").fetchall()
    assert got == [(dt.date(2026, 6, 2),), (dt.date(2026, 6, 5),)]


def test_payments_table_with_generic_names(tiny_source, tmp_path):
    import datetime as dt

    pays = [{"Mã phiếu": "PT1", "Mã đơn": "HD1", "Thời gian": "05/06/2026 09:00", "Giá trị": 10000}]
    sem = _shop(tiny_source, tmp_path, "biz_debt2", [_line("HD1", total=15000, pm="Ghi nợ")], extra={"ThanhToan.csv": pays})
    assert sem.connect().execute("SELECT order_id, d, amount FROM payments").fetchall() == [("HD1", dt.date(2026, 6, 5), 10000)]


def test_debt_column_without_payments(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_debt3", [_line("HD1", total=15000, left=5000)])
    assert _orders(sem, "order_total, debt_left, debt") == {"HD1": (15000, 5000, None)}
    m = set(sem.profile["measures"])
    assert {"debt_left", "debt_age"} <= m and not {"debt_added", "debt_collected"} & m


def test_debt_terms_table_marks_debt_orders(tiny_source, tmp_path):
    rows = [_line("HD1", total=15000), _line("HD2", amt=20000, total=20000)]
    extra = {"HanNo.csv": [{"Mã đơn": "HD1", "Hạn thanh toán": "30/06/2026"}], "ThanhToan.csv": [_pay("HD1", "05/06/2026", 10000, "PT1")]}
    sem = _shop(tiny_source, tmp_path, "biz_debt4", rows, extra=extra)
    assert _orders(sem, "debt") == {"HD1": (True,), "HD2": (False,)}
    assert DEBT <= set(sem.profile["measures"])


def test_no_debt_records_no_debt_measures(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_debt5", [_line("HD1")])
    assert not DEBT & set(sem.profile["measures"])
    assert sem.connect().execute("SELECT count(*) FROM payments").fetchone()[0] == 0


def test_payments_table_without_amount_means_no_payments(tiny_source, tmp_path):
    pays = [{"Mã phiếu thu": "PT1", "Mã đơn": "HD1", "Thời điểm thu": "05/06/2026"}]
    sem = _shop(tiny_source, tmp_path, "biz_debt6", [_line("HD1", total=15000)], extra={"ThanhToan.csv": pays})
    assert sem.status == "ok" and _check_of(sem, "payments")["passed"]
    assert sem.connect().execute("SELECT count(*) FROM payments").fetchone()[0] == 0
    assert not DEBT & set(sem.profile["measures"])


def test_customer_keys_coded_shop(tiny_source, tmp_path):
    rows = [_line("HD1", code="KH01", name="Chị Hoa"), _line("HD2", code="", name="Khách lẻ"), _line("HD3", code="KH01", name="Hoa")]
    sem = _shop(tiny_source, tmp_path, "biz_cc", rows)
    assert sem.coded_customers and sem.has_customers
    assert _orders(sem, "walk_in, ckey") == {"HD1": (False, "KH01"), "HD2": (True, None), "HD3": (False, "KH01")}


def test_customer_keys_named_shop(tiny_source, tmp_path):
    names = ["Anh Tuấn - 0901234567", "anh tuan - 0901 234 567", "Anh Tuấn - 0909999999", "Khách lẻ", "KL", "Khách vãng lai", "", "Lan"]
    sem = _shop(tiny_source, tmp_path, "biz_cn", [_line(f"HD{i}", name=n) for i, n in enumerate(names, 1)])
    assert not sem.coded_customers and sem.has_customers
    assert _orders(sem, "walk_in, ckey") == {
        "HD1": (False, "anh tuan 0901234567"), "HD2": (False, "anh tuan 0901234567"), "HD3": (False, "anh tuan 0909999999"),
        "HD4": (True, None), "HD5": (True, None), "HD6": (True, None), "HD7": (True, None), "HD8": (False, "lan")}


def test_dates_in_calendar_check(tiny_source, tmp_path):
    good = _shop(tiny_source, tmp_path, "biz_cal", [_line("HD1")])
    bad = _shop(tiny_source, tmp_path, "biz_cal2", [_line("HD1"), _line("HD2", day="15/12/2025")])
    assert _check_of(good, "dates_in_calendar")["passed"] and good.status == "ok"
    assert not _check_of(bad, "dates_in_calendar")["passed"] and bad.status == "norm_fail"


@pytest.mark.parametrize("n,bad,passed,skipped", [(19, 5, True, True), (20, 0, True, False), (40, 1, True, False), (20, 2, False, False)])
def test_line_math_check(tiny_source, tmp_path, n, bad, passed, skipped):
    rows = [_line(f"HD{i}", qty=2, price=10000, amt=20000 - 1000 * (i < bad)) for i in range(n)]
    c = _check_of(_shop(tiny_source, tmp_path, "biz_lm", rows), "line_math")
    assert (c["passed"], c["detail"].startswith("skipped")) == (passed, skipped)


@pytest.mark.parametrize("gross3,passed", [(20000, True), (25000, False)])
def test_order_sum_check(tiny_source, tmp_path, gross3, passed):
    rows = [_line("HD1", gross=35000), _line("HD1", "Sữa", 20000, gross=35000), _line("HD2", gross=15000),
            _line("HD3", "Sữa", 20000, gross=gross3)]
    c = _check_of(_shop(tiny_source, tmp_path, "biz_os", rows), "order_sum")
    assert c["passed"] == passed and not c["detail"].startswith("skipped")


def test_cached_norm_fail_rebuilt_when_card_appears(tiny_source, tmp_path):
    db = tiny_source("biz_late", "BanHang.csv", CARD_ROWS, CARD_README)
    cards = tmp_path / "cards"
    assert build_semantic("biz_late", db, CARD_README, tmp_path, metadata_dir=cards).status == "norm_fail"
    cards.mkdir()
    (cards / "biz_late.json").write_text(json.dumps({"metadata": GOOD, "fingerprint": metadata_fingerprint(db, CARD_README)}), encoding="utf-8")
    assert build_semantic("biz_late", db, CARD_README, tmp_path, metadata_dir=cards).status == "ok"


def test_first_build_crash_falls_back_to_card(tiny_source, tmp_path, monkeypatch):
    import src.plan.semantic as S

    real, calls = S._build, []

    def crash_first(*a):
        calls.append(1)
        if len(calls) == 1:
            raise KeyError("boom")
        return real(*a)

    monkeypatch.setattr(S, "_build", crash_first)
    db = tiny_source("biz_crash", "BanHang.csv", CARD_ROWS, CARD_README)
    (tmp_path / "cards").mkdir()
    (tmp_path / "cards" / "biz_crash.json").write_text(json.dumps({"metadata": GOOD, "fingerprint": metadata_fingerprint(db, CARD_README)}), encoding="utf-8")
    sem = build_semantic("biz_crash", db, CARD_README, tmp_path, metadata_dir=tmp_path / "cards")
    assert sem.status == "ok" and len(calls) == 2


def test_build_crash_without_fallback_is_norm_fail(tiny_source, tmp_path, monkeypatch):
    import src.plan.semantic as S

    def crash(*a):
        raise KeyError("boom")

    monkeypatch.setattr(S, "_build", crash)
    db = tiny_source("biz_crash2", "BanHang.csv", CARD_ROWS, CARD_README)
    sem = build_semantic("biz_crash2", db, CARD_README, tmp_path)
    assert sem.status == "norm_fail" and [c["name"] for c in sem.checks] == ["build"]


def test_total_rows_dropped_real_items_kept(tiny_source, tmp_path):
    rows = [_line("HD1", "Công tắc 2 chiều", 30000, qty=None), _line("HD1", "Tông đơ cắt tóc", 200000, qty=None),
            _line("HD1", "Tổng cộng", 230000, qty=None), _line("HD2", "Bánh mì", 15000, qty=None),
            _line("HD2", "Phí ship", 15000, qty=None), _line("HD2", "Cộng:", 30000, qty=None)]
    sem = _shop(tiny_source, tmp_path, "biz_junk", rows)
    got = sorted(r[0] for r in sem.connect().execute("SELECT item_name FROM lines").fetchall())
    assert got == ["Bánh mì", "Công tắc 2 chiều", "Tông đơ cắt tóc"]


SLIPS = [{"Mã phiếu nhập": "PN1", "Ngày nhập": "02/06/2026", "Nhà cung cấp": "Công ty An Phát", "Tổng tiền phiếu nhập": 1500000,
          "Trạng thái phiếu nhập": "Đã nhập"},
         {"Mã phiếu nhập": "PN2", "Ngày nhập": "10/06/2026", "Nhà cung cấp": "Công ty Hòa Bình", "Tổng tiền phiếu nhập": 600000,
          "Trạng thái phiếu nhập": "Đã hủy"}]
IMPORT_LINES = [{"Mã phiếu nhập": "PN1", "Tên hàng": "Sữa tươi", "Số lượng nhập": 10, "Đơn vị nhập": "thùng", "Giá nhập": 120000},
                {"Mã phiếu nhập": "PN1", "Tên hàng": "Bánh quy", "Số lượng nhập": 30, "Đơn vị nhập": "gói", "Giá nhập": 10000},
                {"Mã phiếu nhập": "PN2", "Tên hàng": "Sữa tươi", "Số lượng nhập": 240, "Đơn vị nhập": "hộp", "Giá nhập": 2500}]


def _imports(sem, cols):
    return sem.connect().execute(f"SELECT {cols} FROM imports ORDER BY import_id, item_name NULLS LAST").fetchall()


def test_import_slips_and_lines_become_one_row_per_line(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_imp1", [_line("HD1")], extra={"PhieuNhap.csv": SLIPS, "ChiTietNhap.csv": IMPORT_LINES})
    assert sem.status == "ok", sem.checks
    got = _imports(sem, "import_id, d, supplier, cancelled, ik, qty, import_unit, import_amount, import_total")
    d = dt.date
    assert got == [("PN1", d(2026, 6, 2), "Công ty An Phát", False, "banh quy", 30, "gói", 300000, 1500000),
                   ("PN1", d(2026, 6, 2), "Công ty An Phát", False, "sua tuoi", 10, "thùng", 1200000, 1500000),
                   ("PN2", d(2026, 6, 10), "Công ty Hòa Bình", True, "sua tuoi", 240, "hộp", 600000, 600000)]
    assert IMPORT <= set(sem.profile["measures"]) and "supplier" in sem.profile["fields"]
    assert sem.profile["top_values"]["supplier"] == ["Công ty An Phát", "Công ty Hòa Bình"]


def test_import_ledger_fills_slip_values_down(tiny_source, tmp_path):
    ledger = [{"Mã phiếu nhập": "PN1", "Ngày nhập": "02/06/2026", "Nhà cung cấp": "Công ty An Phát", "Tên hàng": "Sữa tươi",
               "Số lượng nhập": 10, "Đơn vị nhập": "thùng", "Giá nhập": 120000, "Tiền nhập": 1200000},
              {"Mã phiếu nhập": "PN1", "Ngày nhập": None, "Nhà cung cấp": None, "Tên hàng": "Bánh quy", "Số lượng nhập": 30,
               "Đơn vị nhập": "gói", "Giá nhập": 10000, "Tiền nhập": 300000}]
    sem = _shop(tiny_source, tmp_path, "biz_imp2", [_line("HD1")], extra={"SoNhap.csv": ledger})
    got = _imports(sem, "d, supplier, import_amount, import_total")
    assert got == [(dt.date(2026, 6, 2), "Công ty An Phát", 300000, None), (dt.date(2026, 6, 2), "Công ty An Phát", 1200000, None)]
    assert IMPORT <= set(sem.profile["measures"])


def test_import_supplier_code_named_by_a_supplier_table(tiny_source, tmp_path):
    slips = [{"Mã phiếu nhập": "PN1", "Ngày nhập": "02/06/2026", "Mã nhà cung cấp": "NCC1", "Tổng tiền phiếu nhập": 1500000}]
    sup = [{"Mã nhà cung cấp": "NCC1", "Nhà cung cấp": "Công ty An Phát"}]
    extra = {"PhieuNhap.csv": slips, "ChiTietNhap.csv": IMPORT_LINES[:2], "NCC.csv": sup}
    sem = _shop(tiny_source, tmp_path, "biz_imp3", [_line("HD1")], extra=extra)
    assert {r[0] for r in _imports(sem, "supplier")} == {"Công ty An Phát"}


def test_import_item_keys_follow_the_sales_lines(tiny_source, tmp_path):
    sales = [{**_line("HD1", "Sữa tươi"), "Mã hàng": "SP1"}, {**_line("HD2", "Bánh quy", 20000), "Mã hàng": "SP2"}]
    lines = [{"Mã phiếu nhập": "PN1", "Mã hàng": "SP1", "Tên hàng": None, "Số lượng nhập": 10, "Đơn vị nhập": "hộp", "Giá nhập": 5000},
             {"Mã phiếu nhập": "PN1", "Mã hàng": None, "Tên hàng": "Bánh quy", "Số lượng nhập": 3, "Đơn vị nhập": "gói", "Giá nhập": 9000}]
    sem = _shop(tiny_source, tmp_path, "biz_imp4", sales, extra={"PhieuNhap.csv": SLIPS[:1], "ChiTietNhap.csv": lines})
    assert sem.coded_items
    got = {r[0] for r in _imports(sem, "ik")}
    sold = {r[0] for r in sem.connect().execute("SELECT DISTINCT ik FROM lines").fetchall()}
    assert got == sold == {"SP1", "SP2"}


def test_import_units_get_conversion_factors(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_imp5", [_line("HD1", "Sữa tươi")], conv="- Sữa tươi bán theo hộp, 1 thùng = 24 hộp.\n",
                extra={"PhieuNhap.csv": SLIPS, "ChiTietNhap.csv": IMPORT_LINES})
    qb = {(r[0], r[1]): r[2] for r in sem.connect().execute("SELECT import_id, unit_key, qty_base FROM imports WHERE ik = 'sua tuoi'").fetchall()}
    assert qb == {("PN1", "thung"): 240, ("PN2", "hop"): 240}
    f = {(r[0], r[1]): r[2] for r in sem.connect().execute("SELECT ik, unit, factor FROM unit_factors").fetchall()}
    assert f[("sua tuoi", "thung")] == 24 and f[("sua tuoi", "hop")] == 1


def test_no_import_records_no_import_measures(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_imp6", [_line("HD1")])
    assert not IMPORT & set(sem.profile["measures"]) and "supplier" not in sem.profile["fields"]
    assert sem.connect().execute("SELECT count(*) FROM imports").fetchone()[0] == 0


def test_import_slips_without_lines_offer_total_and_count_only(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_imp7", [_line("HD1")], extra={"PhieuNhap.csv": SLIPS})
    assert {"import_total", "import_count"} <= set(sem.profile["measures"])
    assert not {"import_qty", "avg_import_price"} & set(sem.profile["measures"])


def test_import_slip_with_item_and_total_does_not_require_quantity(tiny_source, tmp_path):
    slips = [{**SLIPS[0], "Tên hàng": "Bánh mì"}]
    sem = _shop(tiny_source, tmp_path, "biz_item_slip", [_line("HD1")], extra={"PhieuNhap.csv": slips})
    assert {"import_total", "import_count"} <= set(sem.profile["measures"])
    assert _imports(sem, "import_id, import_total") == [("PN1", 1500000)]


def test_unreadable_import_tables_keep_the_shop_ok_but_are_recorded(tiny_source, tmp_path, monkeypatch):
    import src.plan.semantic as S

    def crash(*a):
        raise KeyError("boom")

    monkeypatch.setattr(S, "_imports", crash)
    sem = _shop(tiny_source, tmp_path, "biz_imp8", [_line("HD1")], extra={"PhieuNhap.csv": SLIPS, "ChiTietNhap.csv": IMPORT_LINES})
    assert sem.status == "ok" and sem.profile["imports_unreadable"] is True
    assert not IMPORT & set(sem.profile["measures"])
    assert load_semantic(tmp_path, "biz_imp8").profile["imports_unreadable"] is True


STOCK = {"Tên hàng": "Bánh mì", "Tồn kho": 10}
STOCK_MEASURES = {"stock", "stock_big"}
LEDGER = [{"Thời gian": "05/06/2026 09:00", "Tên hàng": "Bánh mì", "Số lượng": 4, "Tồn kho": 6},
          {"Thời gian": "02/06/2026 08:00", "Tên hàng": "Bánh mì", "Số lượng": 10, "Tồn kho": 10},
          {"Thời gian": "05/06/2026 09:00", "Tên hàng": "Sữa", "Số lượng": 2, "Tồn kho": 8}]


def _stock_now(sem):
    return sem.connect().execute("SELECT ik, stock FROM stock_now ORDER BY ik").fetchall()


def _item_cost(sem):
    return sem.connect().execute("SELECT ik, cost FROM item_cost ORDER BY ik").fetchall()


def test_stock_snapshot_is_summed_per_item(tiny_source, tmp_path):
    snap = [STOCK, {"Tên hàng": "Bánh mì", "Tồn kho": 5}, {"Tên hàng": "Sữa", "Tồn kho": -3}, {"Tên hàng": "Kẹo", "Tồn kho": 0}]
    sem = _shop(tiny_source, tmp_path, "biz_stk1", [_line("HD1")], extra={"TonKho.csv": snap})
    assert sem.status == "ok", sem.checks
    assert _stock_now(sem) == [("banh mi", 15), ("keo", 0), ("sua", -3)]
    assert sem.connect().execute("SELECT count(*) FROM stock_ledger").fetchone()[0] == 0
    assert STOCK_MEASURES <= set(sem.profile["measures"]) and "stock_value" not in sem.profile["measures"]
    assert sem.profile["stock_unreadable"] is False


def test_stock_keys_follow_the_sales_lines_in_coded_and_uncoded_shops(tiny_source, tmp_path):
    sales = [{**_line("HD1", "Sữa tươi"), "Mã hàng": "SP1"}, {**_line("HD2", "Bánh quy", 20000), "Mã hàng": "SP2"}]
    snap = [{"Mã hàng": "SP1", "Tên hàng": None, "Tồn kho": 7}, {"Mã hàng": None, "Tên hàng": "Bánh quy", "Tồn kho": 3}]
    coded = _shop(tiny_source, tmp_path, "biz_stk2", sales, extra={"TonKho.csv": snap})
    assert coded.coded_items and _stock_now(coded) == [("SP1", 7), ("SP2", 3)]
    plain = _shop(tiny_source, tmp_path, "biz_stk3", [_line("HD1", "Sữa tươi"), _line("HD2", "Bánh quy", 20000)],
                  extra={"TonKho.csv": [{"Tên hàng": "SỮA  tươi", "Tồn kho": 7}, {"Tên hàng": "Bánh quy", "Tồn kho": 3}]})
    sold = {r[0] for r in plain.connect().execute("SELECT DISTINCT ik FROM lines").fetchall()}
    assert not plain.coded_items and {r[0] for r in _stock_now(plain)} == sold == {"sua tuoi", "banh quy"}


def test_stock_ledger_rows_keep_time_then_row_order(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_stk4", [_line("HD1")], extra={"TheKho.csv": LEDGER})
    assert sem.status == "ok", sem.checks
    got = sem.connect().execute('SELECT ik, "at", stock, seq FROM stock_ledger ORDER BY "at", seq').fetchall()
    assert got == [("banh mi", dt.datetime(2026, 6, 2, 8), 10, 1), ("banh mi", dt.datetime(2026, 6, 5, 9), 6, 0),
                   ("sua", dt.datetime(2026, 6, 5, 9), 8, 2)]
    assert sem.connect().execute("SELECT count(*) FROM stock_now").fetchone()[0] == 0
    assert STOCK_MEASURES <= set(sem.profile["measures"])
    assert sem.connect().execute("SELECT count(*) FROM lines").fetchone()[0] == 1  # the ledger is not a sales table


def test_stock_value_needs_catalogue_cost_per_base_unit(tiny_source, tmp_path):
    cat = [{"Tên hàng": "Bánh mì", "Giá vốn": 6000, "Đơn vị cơ bản": "cái", "Tồn kho": 12},
           {"Tên hàng": "Sữa", "Giá vốn": None, "Đơn vị cơ bản": "hộp", "Tồn kho": 4}]
    sem = _shop(tiny_source, tmp_path, "biz_stk5", [_line("HD1", unit="cái")], extra={"DanhMuc.csv": cat})
    assert _stock_now(sem) == [("banh mi", 12), ("sua", 4)]
    assert _item_cost(sem) == [("banh mi", 6000)]
    assert (STOCK_MEASURES | {"stock_value"}) <= set(sem.profile["measures"])


def _stock_kinds(sem):
    con = sem.connect()
    return [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("stock_now", "stock_ledger")]


def test_ledger_without_a_qty_role_is_still_a_ledger(tiny_source, tmp_path):
    rows = [{"Thời gian": "05/06/2026 09:00", "Tên hàng": "Bánh mì", "Tồn kho": 6},
            {"Thời gian": "02/06/2026 08:00", "Tên hàng": "Bánh mì", "Tồn kho": 10}]
    sem = _shop(tiny_source, tmp_path, "biz_stk8", [_line("HD1")], extra={"TheKho.csv": rows})
    assert _stock_kinds(sem) == [0, 2]


def test_ledger_whose_time_column_has_another_date_role_is_still_a_ledger(tiny_source, tmp_path):
    rows = [{"Ngày tạo": "05/06/2026 09:00", "Tên hàng": "Bánh mì", "Số lượng": 4, "Tồn kho": 6},
            {"Ngày tạo": "02/06/2026 08:00", "Tên hàng": "Bánh mì", "Số lượng": 10, "Tồn kho": 10}]
    sem = _shop(tiny_source, tmp_path, "biz_stk9", [_line("HD1")], extra={"TheKho.csv": rows})
    assert _stock_kinds(sem) == [0, 2]


def test_one_dated_row_per_item_stays_a_snapshot(tiny_source, tmp_path):
    rows = [{"Ngày tạo": "05/06/2026 09:00", "Tên hàng": "Bánh mì", "Tồn kho": 6},
            {"Ngày tạo": "02/06/2026 08:00", "Tên hàng": "Sữa", "Tồn kho": 10}]
    sem = _shop(tiny_source, tmp_path, "biz_stk10", [_line("HD1")], extra={"TonKho.csv": rows})
    assert _stock_kinds(sem) == [2, 0]


def test_unit_factors_cover_catalogue_conversions_of_items_never_imported(tiny_source, tmp_path):
    from src.plan.engine import evaluate
    from src.plan.names import NameIndex

    conv = "- Sữa tươi bán theo hộp, 1 thùng = 24 hộp.\n- Nước bán theo chai, 1 thùng = 12 chai.\n"
    stock = [{"Tên hàng": "Sữa tươi", "Tồn kho": 100}, {"Tên hàng": "Nước", "Tồn kho": 7}]
    sem = _shop(tiny_source, tmp_path, "biz_stk11", [_line("HD1", "Sữa tươi")], conv=conv, extra={"TonKho.csv": stock})
    f = {(r[0], r[1]): r[2] for r in sem.connect().execute("SELECT ik, unit, factor FROM unit_factors").fetchall()}
    assert f[("sua tuoi", "thung")] == 24 and f[("nuoc", "thung")] == 12   # no import table at all
    plan = {"type": "list", "measure": "stock_big", "args": {"unit": "thùng"}, "period": {"kind": "until", "date": "2026-06-30"},
            "where": [{"field": "item", "value": "Sữa tươi"}]}
    assert evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-30", None) == {"type": "list", "answer": [4, 4]}


def test_ledger_shop_takes_stock_value_cost_from_the_catalogue(tiny_source, tmp_path):
    cat = [{"Tên hàng": "Bánh mì", "Giá vốn": 6000, "Đơn vị cơ bản": "cái"}]
    sem = _shop(tiny_source, tmp_path, "biz_stk12", [_line("HD1", unit="cái")], extra={"TheKho.csv": LEDGER, "DanhMuc.csv": cat})
    assert _stock_kinds(sem)[1] == 3 and _item_cost(sem) == [("banh mi", 6000)]
    assert "stock_value" in sem.profile["measures"]


def test_no_stock_data_no_stock_measures(tiny_source, tmp_path):
    sem = _shop(tiny_source, tmp_path, "biz_stk6", [_line("HD1")])
    assert not (STOCK_MEASURES | {"stock_value"}) & set(sem.profile["measures"]) and sem.profile["stock_unreadable"] is False
    con = sem.connect()
    assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("stock_now", "stock_ledger")] == [0, 0]


def test_unreadable_stock_tables_keep_the_shop_ok_but_are_recorded(tiny_source, tmp_path, monkeypatch):
    import src.plan.semantic as S

    def crash(*a):
        raise KeyError("boom")

    monkeypatch.setattr(S, "_stock", crash)
    sem = _shop(tiny_source, tmp_path, "biz_stk7", [_line("HD1")], extra={"TonKho.csv": [STOCK]})
    assert sem.status == "ok" and sem.profile["stock_unreadable"] is True
    assert not (STOCK_MEASURES | {"stock_value"}) & set(sem.profile["measures"])
    assert load_semantic(tmp_path, "biz_stk7").profile["stock_unreadable"] is True


def test_unit_factors_do_not_depend_on_row_order():
    import itertools

    from src.plan.semantic import _unit_factors

    fac = {(("id", "SP1"), "thung"): 24.0, (("nm", "sua tuoi"), "thung"): 12.0, (("nm", "sua tuoi"), "lon"): 6.0}
    combos = [("SP1", None, "SP1", "hop"), (None, "sua tuoi", "SP1", "hop"), ("SP1", "sua tuoi", "SP1", "chai"), (None, None, None, "x")]
    want = {("SP1", "thung"): 24.0, ("SP1", "lon"): 6.0, ("SP1", "chai"): 1.0}
    for perm in itertools.permutations(combos):
        assert _unit_factors(perm, fac) == want


def test_stale_metadata_card_is_ignored_without_model(tiny_source, tmp_path):
    db = tiny_source('biz_stale_card', 'BanHang.csv', CARD_ROWS, CARD_README)
    cards = tmp_path / 'cards'
    cards.mkdir()
    (cards / 'biz_stale_card.json').write_text(json.dumps({'metadata': GOOD, 'fingerprint': 'stale-source'}), encoding='utf-8')
    sem = build_semantic('biz_stale_card', db, CARD_README, tmp_path / 'sem', metadata_dir=cards)
    assert sem.status == 'norm_fail'
    assert sem.connect().execute('SELECT coalesce(sum(amount),0) FROM lines').fetchone()[0] == 0
