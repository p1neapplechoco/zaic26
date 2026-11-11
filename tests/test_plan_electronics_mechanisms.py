"""Synthetic return notes and per-order debt evidence, independent of benchmarks."""
import pytest

from src.agent.canonical import map_status
from src.plan.compiler import ExecError
from test_plan_attributes_debt import sale
from test_plan_auxiliary import answer, aux


@pytest.mark.parametrize("note, expected", [
    ("khách mang trả", "returned"),
    ("Khách mang trả hàng", "returned"),
    ("khách mang trả tiền", "unknown"),
    ("khách mang trả nợ", "unknown"),
    ("khách không mang trả hàng", "unknown"),
    ("khách chưa trả hàng", "unknown"),
    ("không trả hàng; hủy đơn", "cancelled"),
])
def test_return_notes_distinguish_goods_money_and_negation(note, expected):
    assert map_status(note) == expected


def test_return_note_excludes_entire_order_from_sales(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 700, note="khách mang trả"),
                                   sale("A", "Cable", 30, note="khách mang trả"),
                                   sale("B", "Case", 20, note="khách mang trả tiền")]})
    assert answer(sem, "revenue")["answer"] == 20
    assert answer(sem, "order_count")["answer"] == 1
    assert answer(sem, "qty")["answer"] == 1


def test_one_obligation_does_not_make_unrelated_sales_unpaid(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 500, customer_id="C1"),
                                   sale("B", "Case", 90, customer_id="C2"),
                                   sale("C", "Cable", 80)],
                         "credit": [dict(order_id="A", initial_debt=120)],
                         "receipts": [dict(order_id="A", paid_at="2026-06-10", pay_amount=30)]})
    assert answer(sem, "debt_left")["answer"] == 90
    assert answer(sem, "debt_left", by="customer", pick={"output": "count"})["answer"] == 1


def test_cash_with_dated_partial_payment_still_owes(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 500, payment_method="cash"),
                                   sale("B", "Case", 90, payment_method="cash")],
                         "receipts": [dict(order_id="A", paid_at="2026-06-01", pay_amount=150)]})
    assert answer(sem, "debt_left")["answer"] == 350


@pytest.mark.parametrize("evidence", [dict(paid=150), dict(debt_left=350)])
def test_cash_partial_snapshot_survives_unrelated_receipt(tmp_path, evidence):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 500, payment_method="cash", **evidence),
                                   sale("B", "Case", 90, payment_method="debt")],
                         "receipts": [dict(order_id="B", paid_at="2026-06-10", pay_amount=90)]})
    assert answer(sem, "debt_left", day="2026-06-30")["answer"] == 350
    with pytest.raises(ExecError, match="snapshot|replay|payments"):
        answer(sem, "debt_left", day="2026-06-15")


def test_receipt_history_retains_settled_debt_before_later_payment(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("A", "Phone", 500, payment_method="cash", paid=500),
                                   sale("B", "Case", 90, payment_method="cash", paid=90)],
                         "receipts": [dict(order_id="A", paid_at="2026-06-20", pay_amount=500)]})
    assert answer(sem, "debt_left", day="2026-06-15")["answer"] == 500
    assert answer(sem, "debt_left", day="2026-06-30")["answer"] == 0


def test_debt_population_preserves_credit_returns_instalments_and_exclusions(tmp_path):
    sales = [sale("A", "Phone", 130, payment_method="cash"),
             sale("B", "Cable", 40, payment_method="debt", status_raw="returned"),
             sale("C", "Case", 70, payment_method="debt", status_raw="cancelled"),
             sale("D", "Case", 70, payment_method="cod"),
             sale("E", "Case", 70, payment_method="debt", channel="Shopee"),
             sale("F", "Case", 80)]
    sem = aux(tmp_path, {"sales": sales,
                         "contracts": [dict(order_id="A", upfront=10, term_count=3, monthly_amount=40, due_day=15)],
                         "receipts": [dict(order_id="B", paid_at="2026-06-20", pay_amount=40)]})
    assert answer(sem, "debt_left", day="2026-06-15")["answer"] == 160
    assert answer(sem, "debt_left", day="2026-06-30")["answer"] == 120
