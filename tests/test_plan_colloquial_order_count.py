"""Fictional2032 guarded count nouns; no benchmark queries or labels."""
from copy import deepcopy
import unicodedata

import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex, RAW
from src.plan.schema import validate


PROFILE = {
    "fields": ["item", "customer", "staff"],
    "measures": ["order_count", "revenue", "qty"],
    "source_errors": [], "unmatched_declared_sources": [],
    "source_bindings": [{"table": "fictional_sales", "source_identities": [
        {"extracted": "fictional_sales.csv", "transform": "exact"}],
        "roles": {"ref": "order_id", "label": "item_name", "buyer": "customer_name"}}],
}
QUESTION = "Có bao nhiêu đh tháng 2/2032?"


def names():
    pairs = {role: [] for role in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(item=[("Nexa", "nexa")], customer=[("Lumen", "lumen")], staff=[("Sora", "sora")])
    index = NameIndex(pairs, {"lumen"}, set())
    index.staff_aliases = {}
    return index


def evidence(question=QUESTION, *, index=None, profile=None):
    return question_evidence(question, names() if index is None else index,
        PROFILE if profile is None else profile, as_of="2032-02-29")


def measure(question=QUESTION, **kwargs):
    return evidence(question, **kwargs)["fields"]["measure"]


@pytest.mark.parametrize("question", [
    QUESTION,
    "Tháng 2/2032 có bao nhiêu ĐH?",
    "Tháng 2/2032 có mấy đh?",
    "Số đh tháng 2/2032 là bao nhiêu?",
    "Tổng số đh tháng 2/2032?",
    "Cho biết tổng cộng số o đờ tháng 2/2032?",
    "Có bnhiu o đờ tháng 2/2032?",
    "Co bao nhieu o do thang 2/2032?",
    "Có bao nhiêu\tđh tháng 2/2032?",
    "Đếm số đh tháng 2/2032.",
    "Tính tổng số o đờ tháng 2/2032.",
])
def test_explicit_count_nouns_establish_existing_measure_with_original_spans(question):
    contract = evidence(question)
    entry = contract["fields"]["measure"]
    assert entry["state"] == "known" and entry["value"] == "order_count"
    assert entry["evidence"] and all(question[e["start"]:e["end"]] == e["text"]
        for e in entry["evidence"])
    assert validate_evidence(question, contract, names=names(), profile=PROFILE)["fields"]["measure"] == entry
    assert contract["fields"]["grouping"]["state"] == "unknown"
    assert contract["fields"]["unit"]["state"] == "unknown"


def test_schema_valid_money_scalar_contradicts_count_but_count_matches():
    contract = evidence()
    count = {"type": "number", "measure": "order_count", "period": {"kind": "month", "month": "2032-02"}}
    money = {**count, "measure": "revenue"}
    for plan in (count, money): validate(plan)
    assert any(f["field"] == "measure" and f["state"] == "match" for f in check_intent(count, contract))
    assert any(f["field"] == "measure" and f["state"] == "contradiction" for f in check_intent(money, contract))


@pytest.mark.parametrize("noun", ["đh", "o đờ"])
def test_revenue_threshold_attribute_retains_order_group_count_equivalence(noun):
    question = f"Có bao nhiêu {noun} có doanh thu trên 730000 tháng 2/2032?"
    contract = evidence(question)
    assert contract["fields"]["measure"]["value"] == "order_count"
    grouped = {"type": "number", "measure": "revenue", "by": "order",
        "period": {"kind": "month", "month": "2032-02"},
        "having": {"op": "gt", "value": 730000}, "pick": {"output": "count"}}
    validate(grouped)
    assert not any(f["state"] == "contradiction" for f in check_intent(grouped, contract))
    scalar = {k: v for k, v in grouped.items() if k not in {"by", "having", "pick"}}
    assert any(f["field"] == "measure" and f["state"] == "contradiction" for f in check_intent(scalar, contract))


@pytest.mark.parametrize("role,label", [
    ("item", "ĐH"), ("item", "Số ĐH"), ("customer", "ĐH - 0907654321"),
    ("brand", "bao nhiêu đh"), ("job", "O-Đờ"), ("model", "O Đờ"),
])
def test_literal_source_identity_overlapping_count_proof_withholds_new_measure(role, label):
    index = names()
    index.pairs[role].append((label, "fictional-key"))
    question = "Số đh tháng 2/2032 là bao nhiêu?" if label == "Số ĐH" else (
        "Có bao nhiêu o đờ tháng 2/2032?" if role in {"job", "model"} else QUESTION)
    assert measure(question, index=index)["state"] == "unknown"


@pytest.mark.parametrize("label,question_label", [
    ("ĐH-01", "ĐH-01"), ("ĐH:Basic", "ĐH:Basic"), ("O Đờ-1", "O Đờ-1"),
    ("ĐH 01", "ĐH-01"), ("O-Đờ 1", "O Đờ:1"), ("ĐH_01", "ĐH_01"),
])
def test_punctuated_source_identity_cannot_be_shortened_to_count_noun(label, question_label):
    index = names()
    index.pairs["item"].append((label, "fictional-sku"))
    assert index.resolve("item", question_label) == ["fictional-sku"]
    question = f"Có bao nhiêu {question_label} tháng 2/2032?"
    assert measure(question, index=index)["state"] == "unknown"


@pytest.mark.parametrize("label,question_label", [
    ("OĐờ", "o đờ"), ("Đ H", "đh"), ("OĐờ-1", "o đờ-1"), ("Đ H01", "đh-01"),
])
def test_model_formatting_aliases_use_existing_resolver_identity(label, question_label):
    index = names()
    index.pairs["model"].append((label, "observed-model"))
    assert index.resolve("model", question_label) == ["observed-model"]
    assert measure(f"Có bao nhiêu {question_label} tháng 2/2032?", index=index)["state"] == "unknown"


@pytest.mark.parametrize("label", ["Nebula 200", "Đ H200", "OĐờ-7"])
def test_unrelated_or_longer_model_identity_does_not_block_plain_count(label):
    index = names()
    index.pairs["model"].append((label, "observed-model"))
    assert measure("Có bao nhiêu đh tháng 2/2032?", index=index)["value"] == "order_count"
    assert measure("Có bao nhiêu o đờ tháng 2/2032?", index=index)["value"] == "order_count"


@pytest.mark.parametrize("store", ["ckeys", "pmc", "staff_aliases"])
def test_source_alias_outside_pairs_prevents_new_measure(store):
    index = names()
    if store == "staff_aliases": index.staff_aliases["ĐH"] = ["sora"]
    else: getattr(index, store).add("đh")
    assert measure(index=index)["state"] == "unknown"


@pytest.mark.parametrize("case", ["none", "missing_role", "missing_aliases", "missing_ckeys", "missing_pmc"])
def test_missing_or_incomplete_identity_inventory_cannot_disambiguate_short_nouns(case):
    index = names()
    if case == "none":
        assert question_evidence(QUESTION, None, PROFILE)["fields"]["measure"]["state"] == "unknown"
        return
    if case == "missing_role": index.pairs.pop("ingredient")
    if case == "missing_aliases": del index.staff_aliases
    if case == "missing_ckeys": del index.ckeys
    if case == "missing_pmc": del index.pmc
    assert measure(index=index)["state"] == "unknown"


@pytest.mark.parametrize("update", [
    {"measures": ["revenue"]}, {"source_errors": ["fictional unreadable source"]},
    {"unmatched_declared_sources": ["fictional_missing.csv"]}, {"source_bindings": []},
    {"source_bindings": [{"roles": {"label": "item_name"}, "source_identities": [{"extracted": "x.csv"}]}]},
    {"source_bindings": [{"roles": {"ref": "order_id"}, "source_identities": []}]},
])
def test_new_measure_requires_clean_recorded_order_source(update):
    profile = deepcopy(PROFILE); profile.update(update)
    assert measure(profile=profile)["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Đh tháng 2/2032?", "O đờ tháng 2/2032?", "Có bao nhiêu dhang tháng 2/2032?",
    "Có bao nhiêu od tháng 2/2032?", "Có bao nhiêu order tháng 2/2032?",
    "Có bao nhiêu đh đã hủy tháng 2/2032?", "Có bao nhiêu o đờ trả lại tháng 2/2032?",
    "Có bao nhiêu đh đang giao tháng 2/2032?",
    "Có bao nhiêu đh lập tháng 2/2032 đã giao ít nhất 3 đợt?",
    "Có bao nhiêu o đờ vận chuyển nhiều lượt tháng 2/2032?",
    "Trung bình có bao nhiêu đh mỗi ngày tháng 2/2032?",
    "Có bao nhiêu đh theo từng tháng?", "Có bao nhiêu đh và bao nhiêu o đờ?",
    "Có bao nhiêu đh hoặc o đờ tháng 2/2032?",
    "Không hỏi có bao nhiêu đh tháng 2/2032.", "Đừng tính số đh tháng 2/2032?",
    "Nếu được, có bao nhiêu đh tháng 2/2032?",
    'Ghi lại cụm "bao nhiêu đh" tháng 2/2032.',
    "Ghi chú có bao nhiêu đh tháng 2/2032?",
    "Tôi đã nhập số đh vào báo cáo. Có bao nhiêu tiền còn thiếu?",
    "Có bao nhiêu đh tháng 2/2032? Sau đó liệt kê khách hàng.",
    "Số đh tháng 2/2032 đã được kiểm tra.",
    "Tôi đã đếm số đh tháng 2/2032.",
    "Nhân viên đã đếm số đh tháng 2/2032 để làm gì?",
    "Mã số đh tháng 2/2032 là gì?",
    "Ký hiệu số o đờ tháng 2/2032 là gì?",
    "Số đh nào đã phát hành tháng 2/2032?",
])
def test_unsupported_qualified_incidental_negated_and_ambiguous_language_stays_unknown(question):
    assert measure(question)["state"] == "unknown"


@pytest.mark.parametrize("question,expected", [
    ("Doanh thu các đh tháng 2/2032 là bao nhiêu?", "revenue"),
    ("Tổng doanh thu các o đờ tháng 2/2032 là bao nhiêu?", "revenue"),
    ("Có bao nhiêu đơn hàng tháng 2/2032?", "order_count"),
    ("Có bao nhiêu hóa đơn tháng 2/2032?", "order_count"),
    ("Số đơn hàng hủy tháng 2/2032?", None),
    ("Doanh thu hay số lượng đã bán tháng 2/2032?", None),
])
def test_existing_full_words_and_money_only_contracts_remain_unchanged(question, expected):
    entry = measure(question)
    assert entry["value"] == expected
    assert entry["state"] == ("unknown" if expected is None else "known")


def test_unicode_offset_change_and_corrupted_span_do_not_establish_contract():
    assert measure(unicodedata.normalize("NFD", QUESTION))["state"] == "unknown"
    contract = evidence()
    contract["fields"]["measure"]["evidence"][0]["text"] = "unrelated"
    assert validate_evidence(QUESTION, contract)["fields"]["measure"]["state"] == "unknown"
