"""Unit tests for official evaluation metric and string normalizer."""

import pytest
from src.evaluator import (
    normalize_string,
    match_number,
    match_percent,
    match_string,
    match_date,
    match_boolean,
    match_list,
    match_table,
    score_single_prediction,
)


def test_normalize_string():
    assert normalize_string("Sting dâu 330ml") == "sting dâu 330ml"
    assert normalize_string("  Cà   phê  Sữa  (M)! ") == "cà phê sữa m"
    assert (
        normalize_string("Xi măng Hà Tiên PCB40 bao 50kg.")
        == "xi măng hà tiên pcb40 bao 50kg"
    )
    assert normalize_string("SP-0042") == "sp 0042"


def test_match_number():
    assert match_number(48250000, 48250000)
    assert match_number(48250000.0, 48250000)
    assert not match_number("48250000", 48250000)  # rulebook §9: string is wrong format
    assert not match_number(48250000.4, 48250000)
    assert match_number(12.34, 12.34)
    assert not match_number(12.35, 12.34)
    assert not match_number(True, 1)


def test_match_percent():
    assert match_percent(-12.45, -12.45)
    assert not match_percent("-12.45", -12.45)
    assert not match_percent(12.45, -12.45)  # Sign must be correct
    assert match_percent(0.0, 0.0)


def test_match_string_with_aliases():
    ref = "Xi măng Hà Tiên PCB40 bao 50kg"
    aliases = ["SP0001", "Hà Tiên PCB40"]
    assert match_string("xi măng hà tiên pcb40 bao 50kg", ref, aliases)
    assert match_string("SP0001", ref, aliases)
    assert match_string("sp0001", ref, aliases)
    assert not match_string("Xi măng Holcim", ref, aliases)


def test_match_date():
    assert match_date("2026-08-15", "2026-08-15")
    assert match_date("2025-09", "2025-09")
    assert not match_date("2026-08-16", "2026-08-15")
    assert not match_date("15/08/2026", "15/08/2026")


def test_match_boolean():
    assert match_boolean(True, True)
    assert not match_boolean("true", True)
    assert not match_boolean(1, True)
    assert match_boolean(False, False)
    assert not match_boolean(True, False)


def test_match_list():
    ref = ["Cà phê sữa", "Bạc xỉu", "Trà đào"]
    pred = ["cà phê sữa", "bạc xỉu", "trà đào"]
    assert match_list(pred, ref)
    # Wrong order
    assert not match_list(["Bạc xỉu", "Cà phê sữa", "Trà đào"], ref)


def test_match_list_and_table_aliases():
    ref = ["Cà phê sữa (M)", "Trà đào"]
    aliases = [["SP0003"], ["SP0017"]]
    assert match_list(["sp0003", "Trà đào"], ref, aliases)
    assert not match_list(["SP0017", "Trà đào"], ref, aliases)
    table = {
        "columns": ["khach_hang", "so_tien_no"],
        "rows": [["Đỗ Đức An", 404500], ["La Thu", 92000]],
    }
    pred = {
        "columns": ["khach_hang", "so_tien_no"],
        "rows": [["La Thu", 92000], ["KH0124", 404500]],
    }
    assert match_table(pred, table, [["KH0124"], ["KH0110"]])
    assert not match_table(pred, table)
    pred["rows"][0][1] = "92000"
    assert not match_table(pred, table, [["KH0124"], ["KH0110"]])


def test_match_table():
    ref = {
        "columns": ["khach_hang", "so_tien_no"],
        "rows": [["Chị Lan", 3200000], ["Anh Tú", 1500000]],
    }
    # Same columns, swapped rows (order insensitive set)
    pred_permuted = {
        "columns": ["khach_hang", "so_tien_no"],
        "rows": [["Anh Tú", 1500000], ["chị lan", 3200000]],
    }
    assert match_table(pred_permuted, ref)


def test_penalized_scoring():
    # Correct -> +1
    ref = {"type": "number", "answer": 100}
    assert (
        score_single_prediction({"id": "q1", "type": "number", "answer": 100}, ref) == 1
    )

    # Wrong -> -1
    assert (
        score_single_prediction({"id": "q1", "type": "number", "answer": 99}, ref) == -1
    )

    # Abstain -> 0
    assert score_single_prediction({"id": "q1", "type": "abstain"}, ref) == 0

    # Missing -> 0
    assert score_single_prediction(None, ref) == 0

    # Type mismatch -> -1
    assert (
        score_single_prediction({"id": "q1", "type": "string", "answer": "100"}, ref)
        == -1
    )

    # Unanswerable reference
    ref_un = {"type": "unanswerable", "answer": None}
    assert score_single_prediction({"id": "q2", "type": "unanswerable"}, ref_un) == 1
    assert (
        score_single_prediction({"id": "q2", "type": "number", "answer": 0}, ref_un)
        == -1
    )
    assert score_single_prediction({"id": "q2", "type": "abstain"}, ref_un) == 0
    # Non-string reason makes the line unreadable -> blank
    assert (
        score_single_prediction(
            {"id": "q2", "type": "unanswerable", "reason": 1}, ref_un
        )
        == 0
    )
