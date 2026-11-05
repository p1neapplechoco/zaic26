import json
from pathlib import Path

import pytest

from src.plan.schema import MVP_MEASURES
from src.plan.semantic import build_semantic, load_semantic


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
    (tmp_path / "cards" / "biz_card.json").write_text(json.dumps({"metadata": GOOD}), encoding="utf-8")
    sem = build_semantic("biz_card", db, CARD_README, tmp_path, metadata_dir=tmp_path / "cards")
    assert sem.status == "ok", sem.checks
    assert sem.connect().execute("SELECT sum(amount) FROM lines").fetchone()[0] == 45000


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
    assert MVP_MEASURES <= set(tiny_sem.profile["measures"])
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
