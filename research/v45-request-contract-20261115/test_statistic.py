"""Fictional requests: a total proof consumes one complete flow request."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unicodedata

import pytest

from src.plan.intent import question_evidence
from src.plan.names import NameIndex, RAW

spec = importlib.util.spec_from_file_location("request_statistic", Path(__file__).with_name("statistic.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
total_evidence = module.total_evidence

PROFILE = {
    "fields": ["item", "customer", "staff", "supplier", "table"],
    "measures": ["revenue", "qty", "order_count", "import_total"],
    "source_errors": [], "unmatched_declared_sources": [],
    "source_bindings": [{"table": "fictional_events", "source_identities": [{"extracted": "fictional.csv"}],
                         "roles": {"when": "ordered_at", "id": "order_id", "item": "item_name",
                                   "buyer": "customer_name", "operator": "staff", "table": "table",
                                   "vendor": "supplier", "quantity": "qty", "amount": "order_total"}}],
}
QUESTION = "Tổng doanh thu tháng 7/2032 là bao nhiêu?"


def names():
    pairs = {role: [] for role in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(item=[("Đèn Vân", "item-1")], customer=[("Minh Tinh", "customer-1")],
                 staff=[("Mira", "staff-1")], table=[("Bàn Mây", "table-1")])
    result = NameIndex(pairs, {"customer-1"}, set())
    result.staff_aliases = {}
    return result


def contract(question, index, profile):
    return question_evidence(question, index, profile, as_of="2032-07-31")


def proof(question=QUESTION, index=None, profile=None, base=None):
    index = names() if index is None else index
    profile = deepcopy(PROFILE) if profile is None else profile
    return total_evidence(question, index, profile, contract(question, index, profile) if base is None else base)


@pytest.mark.parametrize("question", [
    QUESTION,
    "Tháng 7/2032, tổng doanh thu là bao nhiêu?",
    "Tính tổng số lượng đã bán tháng 7/2032.",
    "Cho biết tổng số đơn hàng trong tháng 7/2032.",
    "Tổng cộng doanh thu tháng 7/2032 là bao nhiêu?",
    "Doanh thu tháng 7/2032 tổng cộng là bao nhiêu?",
    "Tổng tiền nhập hàng tháng 7/2032 là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032 của khách hàng Minh Tinh là bao nhiêu?",
    "Tổng doanh thu của mặt hàng Đèn Vân tháng 7/2032 là bao nhiêu?",
    "Tổng doanh thu là bao nhiêu?",
])
def test_complete_explicit_total_flow_request_has_exact_known_entry(question):
    assert proof(question) == {"state": "known", "value": "period_total", "evidence": [
        {"source": "question", "start": 0, "end": len(question), "text": question}]}


@pytest.mark.parametrize("question", [
    "Doanh thu tháng 7/2032 là bao nhiêu?",
    "Số lượng đã bán tháng 7/2032 là bao nhiêu?",
    "Tổng doanh thu trung bình mỗi ngày tháng 7/2032 là bao nhiêu?",
    "Trung bình tổng doanh thu mỗi ngày tháng 7/2032 là bao nhiêu?",
    "Lấy tổng doanh thu tháng 7/2032 chia cho số ngày.",
    "Tổng doanh thu tháng 7/2032 và trung bình mỗi ngày là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032, tổng doanh thu tháng 6/2032 lần lượt là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032 rồi tính trung bình ngày tháng 6/2032.",
    "Tính trung bình của tổng doanh thu tháng 7/2032 và tổng tháng 6/2032.",
    "Không tính tổng doanh thu tháng 7/2032.",
    "Đừng tính tổng doanh thu tháng 7/2032.",
    'Ghi lại cụm "Tổng doanh thu tháng 7/2032 là bao nhiêu?"',
    '"Tổng doanh thu" tháng 7/2032 là bao nhiêu?',
    "Tổng doanh thu tháng 7/2032 hoặc tổng số đơn hàng tháng 7/2032?",
    "Tổng doanh thu tháng 7/2032 theo từng ngày là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032 của khách nợ quá hạn là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032 nếu loại phần ghi chú thì là bao nhiêu?",
    "Tổng doanh thu tháng 7/2032 xấp xỉ khoảng bao nhiêu?",
    "Tổng doanh thu tháng 7/2032\nTổng số đơn hàng tháng 7/2032.",
    "Tổng tiền nợ mới tháng 7/2032 là bao nhiêu?",
    "Tổng tiền còn nợ tháng 7/2032 là bao nhiêu?",
])
def test_absent_total_rate_multiple_clauses_and_unexplained_residue_have_no_new_entry(question):
    assert proof(question) is None


@pytest.mark.parametrize("role,label", [
    ("item", "Tổng doanh thu"), ("customer", "TỔNG DOANH THU"),
    ("staff", "tổng-doanh-thu"), ("model", "TONGDOANHTHU"),
    ("supplier", "tháng 7/2032"), ("item", "bao nhiêu"),
])
def test_source_identity_overlapping_request_language_is_not_total_evidence(role, label):
    index = names()
    index.pairs[role].append((label, "collision"))
    assert proof(index=index) is None


def test_cross_role_entity_collision_does_not_authorize_scope():
    index = names()
    index.pairs["staff"].append(("Minh Tinh", "staff-2"))
    assert proof("Tổng doanh thu tháng 7/2032 của khách hàng Minh Tinh là bao nhiêu?", index=index) is None


@pytest.mark.parametrize("attribute", ["staff_aliases", "ckeys", "pmc"])
def test_incomplete_source_name_index_cannot_prove_absence_of_language_collision(attribute):
    index = names()
    delattr(index, attribute)
    assert proof(index=index) is None


@pytest.mark.parametrize("change", [
    {"measures": []}, {"source_errors": ["unreadable"]}, {"unmatched_declared_sources": ["missing.csv"]},
    {"source_bindings": []},
])
def test_incomplete_sources_do_not_add_statistic(change):
    assert proof(profile={**deepcopy(PROFILE), **change}) is None


@pytest.mark.parametrize("field", ["period", "entities"])
def test_inexact_or_fabricated_consumed_spans_do_not_hide_residue(field):
    question = "Tổng doanh thu tháng 7/2032 của khách hàng Minh Tinh là bao nhiêu?"
    index = names()
    base = contract(question, index, PROFILE)
    base["fields"][field]["evidence"][0]["text"] = "invented"
    assert proof(question, index=index, base=base) is None


def test_model_measure_annotation_cannot_manufacture_flow_proof():
    question = "Tổng tiền còn nợ tháng 7/2032 là bao nhiêu?"
    index = names()
    base = contract(question, index, PROFILE)
    base["fields"]["measure"] = {"state": "known", "value": "revenue", "evidence": [
        {"source": "question", "start": 0, "end": len(question), "text": question}]}
    assert proof(question, index=index, base=base) is None


def test_decomposed_unicode_remains_unknown_instead_of_shifting_spans():
    assert proof(unicodedata.normalize("NFD", QUESTION)) is None


def test_inputs_are_not_mutated_when_proof_is_added():
    index = names()
    profile = deepcopy(PROFILE)
    base = contract(QUESTION, index, profile)
    before = deepcopy((index.__dict__, profile, base))
    assert proof(index=index, profile=profile, base=base) is not None
    assert (index.__dict__, profile, base) == before


@pytest.mark.parametrize("label", ["TỔNGDOANHTHU", "TỔNG.DOANHTHU", "TỔNGDOANH-THU", "TỔNG_DOANHTHU"])
def test_accented_compact_model_identity_cannot_be_request_language(label):
    index = names()
    index.pairs["model"].append((label, "collision"))
    assert index.resolve("model", "Tổng doanh thu") == ["collision"]
    assert proof(index=index) is None


@pytest.mark.parametrize("label", ["İris", "Straße", "ﬁlum"])
def test_casefold_length_change_does_not_reuse_shifted_question_positions(label):
    index = names()
    index.pairs["customer"].append((label, "casefold-customer"))
    question = f"Tổng doanh thu tháng 7/2032 của khách hàng {label} là bao nhiêu?"
    assert len(question.casefold()) != len(question)
    assert proof(question, index=index) is None


def test_accented_compact_model_identity_with_extra_qualifier_does_not_collide():
    index = names()
    index.pairs["model"].append(("TỔNGDOANHTHU2", "distinct-model"))
    assert proof(index=index) is not None
