"""Canonicalization rules on synthetic tables (no competition data)."""

from datetime import datetime

import pandas as pd
import pytest

from src.agent.canonical import canonicalize, map_status, notes, parse_date, parse_number


@pytest.mark.parametrize("raw,value,unit", [
    ("10,000.0000", 10000, None), ("40.000đ", 40000, None), ("1,400", 1400, None), ("1400", 1400, None),
    ("20tr239", 20239000, None), ("28,585tr", 28585000, None), ("1tr5", 1500000, None), ("500k", 500000, None),
    ("1.5", 1.5, None), ("0,5", 0.5, None), ("-12.000 VND", -12000, None), ("2 viên", 2, "viên"), ("3 thùng", 3, "thùng"),
])
def test_parse_number(raw, value, unit):
    assert parse_number(raw) == (value, unit)


@pytest.mark.parametrize("raw", ["SP0001", "abc", "1/2/2025", "", "435 Kinh Dương Vương"])
def test_parse_number_rejects(raw):
    assert parse_number(raw) is None


@pytest.mark.parametrize("raw,hint,expected", [
    ("2025-03-01 10:22:00", None, datetime(2025, 3, 1, 10, 22)),
    ("01/03/2025", None, datetime(2025, 3, 1)),
    ("1/3/2025 8:05", None, datetime(2025, 3, 1, 8, 5)),
    ("23 thg 5 2025", None, datetime(2025, 5, 23)),
    ("29/11", 2025, datetime(2025, 11, 29)),
    ("29/11", None, None),
    ("45658", None, datetime(2025, 1, 1)),
])
def test_parse_date(raw, hint, expected):
    assert parse_date(raw, hint, allow_serial=True) == expected


def test_serial_needs_permission():
    assert parse_date("45658") is None


@pytest.mark.parametrize("raw,state", [
    ("Hoàn thành", "completed"), ("đã xong", "completed"), ("ok", "completed"), ("Đã hoàn thành", "completed"),
    ("Đã hủy đơn", "cancelled"), ("khách hủy", "cancelled"), ("Huỷ đơn", "cancelled"), ("cancelled", "cancelled"),
    ("Đã hoàn hàng", "returned"), ("hàng trả về", "returned"), ("trả lại", "returned"),
    ("Đang giao hàng", "shipping"), ("Không giao được", "cancelled"), ("Đang hoạt động", "unknown"),
    ("Khách trả", "returned"), ("Khách trả tiền mặt", "unknown"),
    ("kiểm tra lại tuần sau", "unknown"), ("kiểm tra hàng trước khi giao", "unknown"),
    ("khách trả lại hàng", "returned"), ("khach tra lai hang", "returned"),
    ("trả lại tiền thừa cho khách", "unknown"), ("khách trả tiền rồi", "unknown"),
    ("khách tra lai hang", "returned"), ("tra lai hang bị lỗi", "returned"),
    ("kiểm tra lai tuần sau", "unknown"), ("kiem tra lại hàng trước khi giao", "unknown"),
])
def test_map_status(raw, state):
    assert map_status(raw) == state


def _sales():
    return pd.DataFrame({
        "Ngày": ["01/03/2025", "45717", "2 thg 3 2025", "2 thg 3 2025", None],
        "Mã đơn hàng": ["ORD000001", "ORD000002", "ORD000003", "ORD000003", None],
        "Tên hàng": ["Pepsi", "Coca", "Sting", "Sting", None],
        "Thành tiền": ["10,000.0000", "12.000đ", "8000", "8000", "30,000.0000"],
        "Trạng thái": ["Hoàn thành", "khách hủy", "đã xong", "đã xong", None],
        "Khách hàng": ["kl", "An", "Bình", "Bình", "Cộng ngày 01/03/2025"],
    })


def test_canonicalize_sales_table():
    df, rep = canonicalize(_sales())
    assert df["_row_kind"].tolist() == ["data"] * 4 + ["subtotal"]
    assert df["Ngày__date"].dt.strftime("%Y-%m-%d").tolist()[:3] == ["2025-03-01", "2025-03-01", "2025-03-02"]
    assert df["Thành tiền__num"].tolist()[:3] == [10000, 12000, 8000]
    assert df["Ngày"].tolist()[0] == "01/03/2025"  # raw kept
    assert df["_dup"].tolist() == [False, False, False, True, False]
    assert df["_status"].tolist()[:3] == ["completed", "cancelled", "completed"]
    assert rep["columns"]["Ngày"]["coverage"] == 1.0
    assert any("_dup" in n for n in notes(rep))


def test_fill_down_continuation_lines():
    raw = pd.DataFrame({
        "Mã đơn hàng": ["ORD000001", None, None, "ORD000002", None, None],
        "Ngày đặt hàng": ["01/02/2025", None, None, "02/02/2025", None, None],
        "Trạng thái đơn hàng": ["ok", None, None, "hủy", None, None],
        "Tên sản phẩm": ["A", "B", "C", "A", "D", "Ghi chú: tiền tính bằng đồng"],
        "Tổng tiền": ["1,000", "2,000", "3,000", "4,000", "5,000", None],
    })
    df, rep = canonicalize(raw)
    assert df["Mã đơn hàng"].tolist()[:5] == ["ORD000001"] * 3 + ["ORD000002"] * 2
    assert df["_row_kind"].tolist()[-1] == "note"
    assert pd.isna(df["Mã đơn hàng"].iloc[-1])
    assert df["_filled"].sum() == 3
    assert df["_status"].tolist()[:5] == ["completed"] * 3 + ["cancelled"] * 2
    assert df["Ngày đặt hàng__date"].iloc[:5].notna().all()
    assert rep["filled_rows"] == 3


def test_repeated_header_rows_and_year_hint():
    raw = pd.DataFrame({
        "Mã bill": ["ORD000001", "Mã bill", "ORD000002"],
        "Ngày": ["29/11", "Ngày", "30/11"],
        "Cộng": ["40000", "Cộng", "65000"],
        "_sheet": ["T11_2025", "T11_2025", "T11_2025"],
    })
    df, rep = canonicalize(raw)
    assert df["_row_kind"].tolist() == ["data", "header", "data"]
    assert df["Ngày__date"].dt.strftime("%Y-%m-%d").tolist()[::2] == ["2025-11-29", "2025-11-30"]
    assert rep["columns"]["Cộng"]["coverage"] == 1.0


def test_order_date_from_first_line():
    raw = pd.DataFrame({
        "Mã phiếu": ["ORD000001", "ORD000001", "ORD000002"],
        "Ngày lập": ["31/03/2025", "45748", "02/04/2025"],
        "Tiền": ["1.000", "2.000", "3.000"],
    })
    df, rep = canonicalize(raw)
    assert df["Ngày lập__date"].dt.strftime("%m-%d").tolist() == ["03-31", "04-01", "04-02"]
    assert df["Ngày lập__date__order"].dt.strftime("%m-%d").tolist() == ["03-31", "03-31", "04-02"]
    assert rep["order_dates"]["Ngày lập__date"]["orders_with_conflicting_dates"] == 1


def test_leaves_clean_and_code_columns_alone():
    raw = pd.DataFrame({"Mã hàng": ["SP0001", "SP0002"], "SĐT": ["0912345678", "0987654321"],
                        "IMEI": ["354292272342416 / 357115905813536", "350635399019180"],
                        "Số lượng": [1, 2], "Tên": ["A", "B"]})
    df, rep = canonicalize(raw)
    assert list(df.columns) == [*raw.columns, '_original_row_hash']
    pd.testing.assert_frame_equal(df[raw.columns], raw, check_dtype=False)
    assert rep["columns"] == {}
