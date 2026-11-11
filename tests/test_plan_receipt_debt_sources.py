"""Raw-source receipt events and explicitly documented end-of-data debt notes."""
import datetime as dt

import pytest

from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.semantic import build_semantic


RECEIPTS_README = """# Shop
## Quy ước
- Dữ liệu có đến hết 31/07/2026.
- **Công nợ**: mỗi lần khách trả tiền cho một đơn là một dòng, **Tiền thu** là số tiền trả lần đó; **Tổng thanh toán** là số khách phải trả cho cả đơn.
"""


def receipt_sale(order, day, total=100000, **extra):
    return {"Đơn số": order, "Ngày HĐ": day, "Hàng hóa": "Tea", "S.L": 1,
            "Thành tiền (đ)": total, "Tổng thanh toán": total, "Trạng thái giao": "Xong",
            "Hình thức thanh toán": "Ghi nợ", **extra}


def value(sem, measure, *, as_of="2026-07-31", **extra):
    return evaluate({"type": "number", "measure": measure,
                     "period": {"kind": "until", "date": as_of}, **extra}, sem,
                    NameIndex.from_semantic(sem), as_of, None)["answer"]


def test_abbreviated_receipt_columns_keep_actual_dates_and_event_identity(tiny_source, tmp_path):
    # The extractor repeats an order's first date in __order; later receipts
    # must retain their own date, and equal-valued distinct receipts both count.
    receipts = [
        {"Mã thanh toán": "R1", "Ma don": "A", "Ngày TT": "01/06/2026", "Tiền thu": 30000},
        {"Mã thanh toán": "R2", "Ma don": "A", "Ngày TT": "05/07/2026", "Tiền thu": 20000},
        {"Mã thanh toán": "R3", "Ma don": "A", "Ngày TT": "05/07/2026", "Tiền thu": 20000},
    ]
    db = tiny_source("receipt_events", "Sales.csv", [receipt_sale("A", "01/06/2026"),
                     receipt_sale("B", "02/07/2026", 80000)], RECEIPTS_README,
                     extra={"Receipts.csv": receipts + [receipts[1]]})
    sem = build_semantic("receipt_events", db, RECEIPTS_README, tmp_path)
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        got = con.execute("SELECT d, amount FROM payments ORDER BY d, payment_key").fetchall()
        assert got == [(dt.date(2026, 6, 1), 30000), (dt.date(2026, 7, 5), 20000),
                       (dt.date(2026, 7, 5), 20000)]
        assert con.execute("SELECT count(DISTINCT payment_key), count(source), count(source_row) FROM payments").fetchone() == (3, 3, 3)
    assert sem.profile["payments_recorded"] is True
    assert value(sem, "debt_left", as_of="2026-06-30") == 70000
    assert value(sem, "debt_left") == 110000
    assert value(sem, "debt_added", period={"kind": "month", "month": "2026-06"}) == 70000
    assert value(sem, "debt_collected", period={"kind": "month", "month": "2026-07"}) == 40000
    assert value(sem, "revenue", period={"kind": "month", "month": "2026-07"}) == 80000


NOTES_README = """# Shop
## Cột trong `Sales.csv`
- **Bill**: mã đơn
- **Giờ bán**: thời điểm đặt đơn (ngày giờ)
- **Tên hàng**: tên hàng
- **SLg**: số lượng
- **Thành tiền**: thành tiền sau giảm
- **Tong tien**: khách cần trả cho cả đơn (lặp lại ở mọi dòng của đơn)
- **TT đơn**: trạng thái đơn
- **Thanh toán bằng**: hình thức thanh toán của đơn: cash tiền mặt, transfer chuyển khoản, ewallet ví điện tử, cod giao hàng thu tiền, debt ghi nợ
- **Mã người mua**: mã khách (trống nếu khách lẻ)
- **Khách**: tên khách (Khách lẻ nếu không lưu)
- **Kênh bán**: kênh bán
- **Note**: ghi chú của đơn (lặp lại ở mọi dòng của đơn): đơn ghi nợ thì ghi khách đã đưa / còn thiếu bao nhiêu
## Quy ước
- Dữ liệu có đến hết 31/07/2026.
- **Còn nợ**: ghi chú nợ ở **Note** là tình trạng của đơn tính đến hết ngày cuối dữ liệu.
"""


def note_sale(order="A", note="còn thiếu 30k", total=100000, **extra):
    return {"Bill": order, "Giờ bán": "01/07/2026 10:30", "Tên hàng": "Tea", "SLg": 1,
            "Thành tiền": total, "Tong tien": total, "TT đơn": "completed",
            "Thanh toán bằng": "debt", "Mã người mua": "C1", "Khách": "Lan", "Kênh bán": "store",
            "Note": note, **extra}


def note_sem(tiny_source, tmp_path, rows, readme=NOTES_README):
    db = tiny_source("note_snapshot", "Sales.csv", rows, readme)
    sem = build_semantic("note_snapshot", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    return sem


@pytest.mark.parametrize("note,total,want", [
    ("còn thiếu 30k", 100000, 30000),
    ("ck 40 nghìn, thiếu lại 60.000đ", 100000, 60000),
    ("ghi sổ 99.334đ", 100000, 99334),
    ("chưa trả, ghi nợ 416 nghìn", 500000, 416000),
    ("trả 259k, nợ 449.500đ", 708500, 449500),
    ("nợ 1tr645", 2000000, 1645000),
    ("đưa trước 236k, còn lại ghi sổ", 300000, 64000),
    ("nợ cả đơn", 150000, 150000),
    ("ghi nợ 1tr645, đã trả đủ", 2000000, 0),
    ("nợ 69 nghìn, khách ck đủ rồi", 100000, 0),
    ("ghi sổ, khách trả hết rồi", 100000, 0),
    ("ghi sổ, khách  trả hết rồi.", 100000, 0),
])
def test_documented_debt_notes_populate_existing_snapshot_state(tiny_source, tmp_path, note, total, want):
    sem = note_sem(tiny_source, tmp_path, [note_sale(note=note, total=total)])
    assert value(sem, "debt_left") == want
    with sem.connect() as con:
        assert con.execute("SELECT debt_left FROM orders").fetchone() == (want,)
        assert con.execute("SELECT count(*) FROM payments").fetchone() == (0,)
    assert sem.profile["payments_recorded"] is False


def test_debt_notes_keep_order_grain_returns_and_rulebook_exclusions(tiny_source, tmp_path):
    first = note_sale(note="còn thiếu 30k", **{"Thành tiền": 60000})
    rows = [first, first, {**first, "Tên hàng": "Cake", "Thành tiền": 40000},
            note_sale("B", "nợ 20k", **{"TT đơn": "returned"}),
            note_sale("C", "unknown", **{"TT đơn": "cancelled"}),
            note_sale("D", "unknown", **{"Thanh toán bằng": "cod"}),
            note_sale("E", "unknown", **{"Kênh bán": "shopee"}),
            note_sale("F", "nợ 10k", **{"Mã người mua": None, "Khách": "Khách lẻ"}),
            note_sale("G", "không ghi nợ", **{"Thanh toán bằng": "cash"})]
    sem = note_sem(tiny_source, tmp_path, rows)
    assert value(sem, "debt_left") == 60000
    assert value(sem, "debt_left", by="customer", pick={"output": "count"}) == 1
    assert value(sem, "debt_left", where=[{"field": "debt_age", "op": "gt", "value": 10}]) == 60000


@pytest.mark.parametrize("note", [None, "ghi sổ", "chưa trả đủ", "nợ 200k", "còn thiếu 20k, còn thiếu 30k",
                                 "đưa trước 120k", "không còn thiếu 20k", "chưa ghi nợ 20k",
                                 "không nợ cả đơn", "chưa nợ cả đơn"])
def test_unreadable_debt_note_blocks_only_debt_state(tiny_source, tmp_path, note):
    sem = note_sem(tiny_source, tmp_path, [note_sale(note=note)])
    assert value(sem, "revenue") == 100000
    with pytest.raises(ExecError, match="source.*unreadable"):
        value(sem, "debt_left")


def test_conflicting_repeated_order_notes_are_not_arbitrarily_selected(tiny_source, tmp_path):
    sem = note_sem(tiny_source, tmp_path, [note_sale(note="nợ 20k"),
                    note_sale(note="nợ 30k", **{"Tên hàng": "Cake"})])
    with pytest.raises(ExecError, match="conflict"):
        value(sem, "debt_left")


def test_note_snapshot_reconciles_with_recorded_debt_instead_of_overwriting_it(tiny_source, tmp_path):
    sem = note_sem(tiny_source, tmp_path, [note_sale(note="nợ 20k", **{"Công nợ": 30000})])
    assert value(sem, "revenue") == 100000
    with pytest.raises(ExecError, match="conflicting recorded debt"):
        value(sem, "debt_left")


def test_note_snapshot_does_not_create_history_or_debt_flows(tiny_source, tmp_path):
    sem = note_sem(tiny_source, tmp_path, [note_sale()])
    with pytest.raises(ExecError, match="before the last day"):
        value(sem, "debt_left", as_of="2026-07-30")
    with pytest.raises(ExecError, match="payments"):
        value(sem, "debt_added")
    with pytest.raises(ExecError, match="payments"):
        value(sem, "debt_collected")


def test_note_snapshot_requires_its_declared_observation_date(tiny_source, tmp_path):
    readme = NOTES_README.replace("- Dữ liệu có đến hết 31/07/2026.\n", "")
    sem = note_sem(tiny_source, tmp_path, [note_sale()], readme)
    assert value(sem, "revenue") == 100000
    with pytest.raises(ExecError, match="declared data-end date"):
        value(sem, "debt_left")


def test_documented_note_source_cannot_silently_drop_orders_without_notes(tiny_source, tmp_path):
    # A partially populated header is joined to complete line-level sales.
    readme = NOTES_README.replace("`Sales.csv`", "`Headers.csv`")
    readme += "\n" + NOTES_README.split("## Quy ước")[0].removeprefix("# Shop\n")
    headers = [note_sale()]
    for row in headers:
        for col in ("Tên hàng", "SLg", "Thành tiền"):
            row.pop(col)
    lines = [{k: v for k, v in note_sale(order).items() if k != "Note"} for order in ("A", "B")]
    db = tiny_source("partial_note_header", "Sales.csv", lines, readme, extra={"Headers.csv": headers})
    sem = build_semantic("partial_note_header", db, readme, tmp_path)
    assert sem.status == "ok", sem.checks
    assert value(sem, "revenue") == 200000
    with pytest.raises(ExecError, match="missing.*snapshot"):
        value(sem, "debt_left")


def test_ordinary_undocumented_notes_do_not_become_debt_snapshots(tiny_source, tmp_path):
    readme = NOTES_README.replace("- **Còn nợ**: ghi chú nợ ở **Note** là tình trạng của đơn tính đến hết ngày cuối dữ liệu.\n", "")
    sem = note_sem(tiny_source, tmp_path, [note_sale()], readme)
    with pytest.raises(ExecError, match="no debt_left"):
        value(sem, "debt_left")
