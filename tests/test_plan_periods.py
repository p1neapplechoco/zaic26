from datetime import date as D
import pytest
from src.plan.periods import resolve, previous, last_year, load_calendar
A = "2026-06-16"

@pytest.mark.parametrize("p,exp", [
    ({"kind": "today"}, (D(2026,6,16), D(2026,6,16))),
    ({"kind": "this_week"}, (D(2026,6,15), D(2026,6,16))),
    ({"kind": "last_week"}, (D(2026,6,8), D(2026,6,14))),
    ({"kind": "this_month"}, (D(2026,6,1), D(2026,6,16))),
    ({"kind": "last_month"}, (D(2026,5,1), D(2026,5,31))),
    ({"kind": "last_n_days", "n": 7}, (D(2026,6,10), D(2026,6,16))),
    ({"kind": "month", "month": 9}, (D(2025,9,1), D(2025,9,30))),
    ({"kind": "month", "month": 3}, (D(2026,3,1), D(2026,3,31))),
    ({"kind": "quarter", "q": 3}, (D(2025,7,1), D(2025,9,30))),
    ({"kind": "all"}, (None, D(2026,6,16))),
])
def test_resolve(p, exp):
    assert resolve(p, A, None) == exp

def test_previous_this_month_same_days():
    assert previous({"kind": "this_month"}, A, None) == (D(2026,5,1), D(2026,5,16))

def test_previous_month_and_last_year():
    assert previous({"kind": "month", "month": "2026-03"}, A, None) == (D(2026,2,1), D(2026,2,28))
    assert last_year({"kind": "month", "month": "2024-02"}, A, None) == (D(2023,2,1), D(2023,2,28))

def test_tet_from_calendar():
    cal = load_calendar("data/train/calendar.csv")
    s, e = resolve({"kind": "tet", "year": 2026}, A, cal)
    assert 16 <= (e - s).days <= 17   # 23 Chạp .. mùng 10 Giêng
