"""Fictional2030 explicit named top-N output contracts; no model/labels."""
from copy import deepcopy
import unicodedata

import pytest

from src.plan import schema
from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex, RAW
from test_plan_amount_column_intent import fictional_source

PROFILE = {"fields": ["customer", "item", "staff"], "measures": ["revenue", "qty"],
           "source_errors": [], "unmatched_declared_sources": []}
QUESTION = "Top 4 khách tháng 3/2030 là ai?"


def names():
    pairs = {role: [] for role in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(customer=[("Aster", "aster")], item=[("Aurora", "aurora")], staff=[("Mira", "mira")])
    result = NameIndex(pairs, {"aster"}, set())
    result.staff_aliases = {}
    return result


def evidence(question=QUESTION, *, index=None, profile=None):
    return question_evidence(question, names() if index is None else index,
        PROFILE if profile is None else profile, as_of="2030-03-31")


@pytest.mark.parametrize("question,n", [
    (QUESTION, 4),
    ("Top 2 khách hàng tháng 3/2030 là ai?", 2),
    ("Tháng 3/2030 top 7 sản phẩm bán nhiều nhất là những gì?", 7),
    ("Top 12 mặt hàng bán chạy nhất tuần rồi là những gì?", 12),
    ("Liệt kê 4 khách có doanh thu cao nhất tháng 3/2030.", 4),
    ("Liệt kê 7 khách còn nợ nhiều nhất tới 31/03/2030.", 7),
    ("Liet ke 7 san pham ban nhieu nhat tuan roi.", 7),
    ("Top 101 khach thang 3/2030 la ai?", 101),
    ("Top 999999999 khách tháng 3/2030 là ai?", 999999999),
])
def test_explicit_named_top_n_establishes_only_output_with_original_spans(question, n):
    contract = evidence(question)
    entry = contract["fields"]["output"]
    assert entry["state"] == "known" and entry["value"] == {"type": "list", "output": "key", "k": n}
    assert entry["evidence"] and all(e["source"] == "question" and question[e["start"]:e["end"]] == e["text"] for e in entry["evidence"])
    assert validate_evidence(question, contract)["fields"]["output"] == entry
    assert contract["fields"]["grouping"]["state"] == "unknown"
    assert contract["fields"]["operation"]["state"] == "unknown"
    assert contract["fields"]["unit"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "4 khách tháng 3/2030 là ai?", "Cho tôi 4 khách chi tiêu nhiều nhất tháng 3/2030.",
    "Top 4 sp tháng 3/2030 là gì?", "Top 4 hàng tháng 3/2030 là gì?",
    "Top 4 nhân viên tháng 3/2030 là ai?", "Top 4 thợ tháng 3/2030 là ai?",
    "Liệt kê 4 khách tháng 3/2030.", "Top 1 khách tháng 3/2030 là ai?",
    "Top 0 khách tháng 3/2030 là ai?", "Top -4 khách tháng 3/2030 là ai?",
    "Top +4 khách tháng 3/2030 là ai?", "Top 04 khách tháng 3/2030 là ai?",
    "Top 4.5 khách tháng 3/2030 là ai?", "Top 4,5 khách tháng 3/2030 là ai?",
    "Top 2-4 khách tháng 3/2030 là ai?", "Top 2/4 khách tháng 3/2030 là ai?",
    "Top 4a khách tháng 3/2030 là ai?", "Top4 khách tháng 3/2030 là ai?",
    "Top bốn khách tháng 3/2030 là ai?", "Top ４ khách tháng 3/2030 là ai?",
    "Top 1000000000 khách tháng 3/2030 là ai?",
    "Top " + "9" * 5000 + " khách tháng 3/2030 là ai?",
    "Không cần top 4 khách tháng 3/2030 là ai?", "Đừng liệt kê 4 khách nhiều nhất tháng 3/2030.",
    "Nếu được top 4 khách tháng 3/2030 là ai?", "Top 4 khách hoặc 4 mặt hàng tháng 3/2030?",
    "Top 4 khách và 2 mặt hàng tháng 3/2030?", "Top 4 khách, rồi tính doanh thu tháng 3/2030.",
    "Top 4 khách mỗi chi nhánh tháng 3/2030 là ai?", "Top 4 khách theo từng tháng là ai?",
    "Top 4 khách cùng nhóm tháng 3/2030 là ai?", "Top 4 khách đồng hạng tháng 3/2030 là ai?",
    "Top 4 khách có mức tăng so với tháng 2/2030 cao nhất?",
    "Top 4 khách tháng 3/2030, kèm số tiền.",
    "Top 4 khách tháng 3/2030 và số nợ của từng người?",
    "Top 4 khách tháng 3/2030, trả về giá trị doanh thu.",
    "Có bao nhiêu người trong top 4 khách tháng 3/2030?",
    "Ai nằm ngoài top 4 khách tháng 3/2030?",
    "Tên đầu tiên trong top 4 khách tháng 3/2030 là gì?",
    "Doanh thu của top 4 khách tháng 3/2030 là gì?",
    "Số điện thoại của top 4 khách tháng 3/2030 là gì?",
    "Địa chỉ của top 4 khách tháng 3/2030 là gì?",
    "Số lượng của top 4 sản phẩm tháng 3/2030 là gì?",
    "Top 4 khách tháng 3/2030 có số điện thoại nào?",
    "Top 4 khách tháng 3/2030 có địa chỉ nào?",
    "Top 4 khách tháng 3/2030, xếp hạng thứ 2 là ai?",
    "Top 4 khách tháng 3/2030, cho biết doanh thu.",
    "Top 4 khách tháng 3/2030, hiển thị cả doanh thu.",
    "Top 4 khách tháng 3/2030 có doanh thu là gì?",
    "Top 4 khách tháng 3/2030 người thứ 2 là ai?",
    "Top 4 khách tháng 3/2030 lấy mã khách.",
    "Top 3 mặt hàng bán chạy, khách hàng nào mua?",
    "Từ top 4 khách tháng 3/2030 chọn một người.",
    "Top 4 mặt hàng tháng 3/2030 có doanh thu là gì?",
    "Top 4 khách tháng 3/2030, loại trừ Aster.",
    "Top 4 khách tháng 3/2030, chỉ cần một tên.",
    'Ghi lại cụm "Top 4 khách" tháng 3/2030.',
    "Ghi lại cụm Top 4 khách tháng 3/2030.",
    "Dòng ghi chú có Top 4 khách tháng 3/2030.",
    "Top 4 khách tháng 3/2030? Ai đứng đầu tháng 2/2030?",
    "Top 4 khách tháng 3/2030\nTop 4 mặt hàng tháng 3/2030.",
])
def test_deferred_ambiguous_and_malformed_requests_do_not_gain_new_output(question):
    # The explicit paired amount form already has a table contract.
    output = evidence(question)["fields"]["output"]
    if "kèm số tiền" in question:
        assert output["value"] == {"type": "table", "output": "table"}
    else:
        assert output["state"] == "unknown"


@pytest.mark.parametrize("role,label", [("item", "Top 4 Khách"), ("brand", "4 Khách"),
    ("item", "Top-4-Khách"), ("customer", "4 Khách - 0901234567")])
def test_source_identity_overlapping_supporting_span_prevents_output(role, label):
    index = names()
    index.pairs[role].append((label, "fictional"))
    assert evidence(index=index)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("store", ["ckeys", "pmc", "staff_aliases"])
def test_source_alias_outside_pairs_prevents_output(store):
    index = names()
    if store == "staff_aliases":
        index.staff_aliases["Top 4 Khách"] = ["mira"]
    else:
        getattr(index, store).add("top 4 khach")
    assert evidence(index=index)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("case", ["none", "missing_role", "empty_rows", "missing_aliases", "missing_ckeys", "missing_pmc"])
def test_missing_or_incomplete_source_index_prevents_output(case):
    index = names()
    if case == "none":
        contract = question_evidence(QUESTION, None, PROFILE)
    else:
        if case == "missing_role": index.pairs.pop("ingredient")
        if case == "empty_rows": index.pairs["customer"] = []
        if case == "missing_aliases": del index.staff_aliases
        if case == "missing_ckeys": del index.ckeys
        if case == "missing_pmc": del index.pmc
        contract = evidence(index=index)
    assert contract["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("profile", [{}, {**PROFILE, "fields": []}, {**PROFILE, "fields": None},
    {**PROFILE, "source_errors": ["fictional source unreadable"]},
    {**PROFILE, "unmatched_declared_sources": ["missing.csv"]}])
def test_unknown_or_unreadable_source_context_prevents_output(profile):
    assert evidence(profile=profile)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("question,expected", [
    ("Liệt kê danh sách 4 khách nhiều nhất tháng 3/2030.", {"type": "list"}),
    ("Lập bảng top 4 khách tháng 3/2030.", {"type": "table", "output": "table"}),
    ("Top 4 khách tháng 3/2030, kèm số tiền.", {"type": "table", "output": "table"}),
    ("Tổng doanh thu của top 4 khách tháng 3/2030 là bao nhiêu?", {"type": "number", "output": "scalar"}),
    ("Top 4 khách tháng 3/2030; tổng doanh thu là bao nhiêu?", {"type": "number", "output": "scalar"}),
    ("Khách nào có doanh thu cao nhất tháng 3/2030?", {"type": "string", "output": "key", "k": 1}),
])
def test_existing_known_outputs_are_never_replaced(question, expected):
    assert evidence(question)["fields"]["output"]["value"] == expected


def test_unicode_and_corrupted_original_spans_stay_unknown():
    assert evidence(unicodedata.normalize("NFD", QUESTION))["fields"]["output"]["state"] == "unknown"
    contract = evidence()
    contract["fields"]["output"]["evidence"][0]["text"] = "unrelated"
    assert validate_evidence(QUESTION, contract)["fields"]["output"]["state"] == "unknown"


def test_new_contract_rejects_valid_single_winner_wrong_projection_and_cardinality_at_root():
    contract = evidence()
    correct = {"type": "list", "measure": "revenue", "period": {"kind": "month", "month": "2030-03"},
               "by": "customer", "pick": {"k": 4, "output": "key"}}
    wrongs = [{**correct, "type": "string", "pick": {"k": 1, "output": "key"}},
        {**correct, "pick": {"k": 2, "output": "key"}}, {**correct, "pick": {"output": "key"}},
        {**correct, "pick": {"k": 4, "output": "value"}},
        {**correct, "type": "table", "pick": {"k": 4, "output": "table"}},
        {"type": "list", "items": [correct]}]
    assert not any(f["state"] == "contradiction" for f in check_intent(correct, contract))
    for plan in wrongs:
        schema.validate(plan)
        findings = [f for f in check_intent(plan, contract) if f["field"] == "output"]
        assert len(findings) == 1 and findings[0]["state"] == "contradiction" and findings[0]["plan_path"] == "$"
    for plan in ({**correct, "by": "item", "pick": {"k": 4, "output": "key", "order": "asc"}},
                 {"type": "unsupported"}, {"type": "unanswerable", "fact": "customer_address"}):
        assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


@pytest.mark.parametrize("n,expected_names", [(2, ["Orion", "Mira"]), (4, ["Orion", "Mira", "Aster"])])
def test_engine_valid_single_winner_omits_requested_top_n_but_cap_does_not_pad(fictional_source, n, expected_names):
    from src.plan.engine import evaluate
    sem = fictional_source
    index = NameIndex.from_semantic(sem)
    contract = question_evidence(f"Top {n} khách tháng 3/2030 là ai?", index, sem.profile, as_of="2030-03-31")
    top = {"type": "list", "measure": "revenue", "period": {"kind": "month", "month": "2030-03"},
           "by": "customer", "pick": {"k": n, "output": "key", "order": "desc"}}
    winner = {**deepcopy(top), "type": "string", "pick": {"k": 1, "output": "key", "order": "desc"}}
    for plan in (top, winner): schema.validate(plan)
    assert evaluate(top, sem, index, "2030-03-31", None) == {"type": "list", "answer": expected_names}
    assert evaluate(winner, sem, index, "2030-03-31", None) == {"type": "string", "answer": "Orion"}
    assert not any(f["state"] == "contradiction" for f in check_intent(top, contract))
    assert any(f["field"] == "output" and f["state"] == "contradiction" for f in check_intent(winner, contract))
