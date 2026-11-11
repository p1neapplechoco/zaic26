"""Fictional2036 cardinal groups; no benchmark questions, IDs or answers."""
from copy import deepcopy
from pathlib import Path
import unicodedata

import pytest

from src.plan import intent, rules
from src.plan.names import NameIndex, RAW
from src.plan.schema import validate

ROOT = Path(__file__).resolve().parents[1]
ASOF = "2036-08-18"
PROFILE = {
    "fields": ["item", "customer", "staff"],
    "measures": ["revenue", "order_count", "debt_left", "stock", "customer_count", "overdue_customers"],
    "source_errors": [], "unmatched_declared_sources": [],
    "source_bindings": [{"table": "fictional_ledger", "source_identities": [{
        "declared": "fictional.csv", "extracted": "fictional.csv", "transform": "exact"}],
        "roles": {"ref": "order_id", "when": "ordered_at", "buyer": "customer_name", "goods": "item_name", "opening": "stock"}}],
}
COUNT = {"type": "number", "output": "count"}


def names():
    pairs = {role: [] for role in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(item=[("Nexa", "nexa")], customer=[("Vela", "vela")], staff=[("Sora", "sora")])
    index = NameIndex(pairs, {"vela"}, set())
    index.staff_aliases = {}
    return index


def evidence(question, *, profile=None, index=None):
    return intent.question_evidence(question, names() if index is None else index,
        deepcopy(PROFILE) if profile is None else profile, as_of=ASOF)


POSITIVES = [
    ("Có bao nhiêu khách còn nợ cuối ngày 18/08/2036?", "customer"),
    ("Số khách hàng còn công nợ cuối ngày 18/08/2036 là bao nhiêu?", "customer"),
    ("Có mấy khách chưa trả hết nợ?", "customer"),
    ("Đếm khách còn thiếu tiền cửa hàng.", "customer"),
    ("Có bnhiu khách thiếu tiền cửa hàng tháng 8/2036?", "customer"),
    ("Cho biết số khách còn nợ tháng 8/2036.", "customer"),
    ("Tháng 8/2036 có bao nhiêu ngày doanh thu từ 710000 đồng trở lên?", "day"),
    ("Có mấy ngày đạt doanh thu trên 710000 đồng tháng 8/2036?", "day"),
    ("Tháng 8/2036 có bao nhiêu ngày doanh thu đạt từ 710000 đồng?", "day"),
    ("Có bao nhiêu ngày doanh thu dưới 710000 đồng tháng 8/2036?", "day"),
    ("Cuối ngày 18/08/2036 có mấy mặt hàng hết hàng?", "item"),
    ("Có bao nhiêu sản phẩm tồn kho bằng 0 cuối ngày 18/08/2036?", "item"),
    ("Cuối ngày 18/08/2036 cửa hàng đang đứt hàng mấy mặt hàng?", "item"),
    ("Co bao nhieu khach con no thang 8/2036?", "customer"),
]


@pytest.mark.parametrize("question,role", POSITIVES)
def test_one_explicit_qualified_group_count_establishes_existing_fields(question, role):
    contract = evidence(question)
    for field, value in [("output", COUNT), ("grouping", role)]:
        entry = contract["fields"][field]
        assert entry["state"] == "known" and entry["value"] == value
        assert any(e["source"] == "semantic" for e in entry["evidence"])
        for e in entry["evidence"]:
            if e["source"] == "question":
                assert question[e["start"]:e["end"]] == e["text"]
        assert intent.validate_evidence(question, contract, names=names(), profile=PROFILE,
            as_of=ASOF)["fields"][field] == entry


@pytest.mark.parametrize("question", [
    "Có bao nhiêu khách mua hàng tháng 8/2036?",
    "Có mấy khách trả góp còn nợ kỳ góp quá hạn?",
    "Có bao nhiêu khách còn nợ quá hạn?",
    "Có bao nhiêu khách còn nợ đến hạn?",
    "Không cần đếm khách còn nợ; chỉ cho biết doanh thu.",
    "Đừng đếm khách còn nợ tháng này.",
    "Không xét số khách còn nợ, doanh thu tháng này bao nhiêu?",
    "Có bao nhiêu khách không còn nợ?",
    "Có bao nhiêu khách chưa mua hàng?",
    "Đếm khách còn nợ và tính doanh thu tháng 8/2036.",
    "Có bao nhiêu khách còn nợ hoặc bao nhiêu mặt hàng hết hàng?",
    "Lần lượt cho biết số khách còn nợ và doanh thu.",
    "Bao nhiêu phần trăm khách còn nợ?",
    "Số khách còn nợ chiếm bao nhiêu %?",
    "Liệt kê danh sách khách còn nợ.",
    "Lập bảng số khách còn nợ theo từng nhân viên.",
    "Top 3 khách còn nợ nhiều nhất là ai?",
    "Có bao nhiêu ngày doanh thu trung bình trên 710000?",
    "Có bao nhiêu ngày doanh thu tăng trên 710000 so với tháng trước?",
    '"Đếm khách còn nợ" là tên báo cáo. Doanh thu tháng này là bao nhiêu?',
    "Cụm số khách còn nợ có nghĩa là gì?",
    "Tôi đã đếm khách còn nợ. Doanh thu tháng này là bao nhiêu?",
    "Báo cáo ghi số khách còn nợ.",
    "Có bao nhiêu khách còn nợ và bao nhiêu ngày doanh thu trên 710000?",
    "Có bao nhiêu ngày doanh thu từ 710000 đến 920000?",
    "Có bao nhiêu khách còn nợ còn thiếu tiền cửa hàng?",
    "Mỗi ngày có bao nhiêu khách còn nợ?",
    "Mỗi cửa hàng có bao nhiêu khách còn nợ?",
    "Có bao nhiêu khách mua hàng khi nhân viên còn nợ?",
    "Có bao nhiêu ngày nhân viên báo doanh thu trên 710000?",
    "Có bao nhiêu mặt hàng đã nhập khi kho hết hàng?",
    "Kho hết hàng nên khách hỏi có mấy mặt hàng?",
    "Số khách còn nợ là tên sản phẩm nào?",
    "Số khách còn nợ là gì?",
    "Số khách còn nợ do ai nhập?",
    "Vì sao số khách còn nợ thay đổi?",
    "Tại sao số khách còn nợ lớn?",
    "Số khách còn nợ được cập nhật ở đâu?",
    "Số khách còn nợ cập nhật bao giờ?",
    "Làm sao kiểm soát số khách còn nợ?",
    "Có phải số khách còn nợ lớn hơn 300?",
    "Số khách còn nợ có chính xác?",
    "Số khách còn nợ là tên cột?",
    "Có bao nhiêu khách còn nợ, doanh thu tháng này bao nhiêu?",
    "Có bao nhiêu ngày doanh thu trên 710000, khách nợ bao nhiêu tiền?",
    "Đếm khách còn nợ rồi tính doanh thu.",
    "Đếm khách còn nợ sau đó tính doanh thu.",
    "Có bao nhiêu khách còn nợ: doanh thu bao nhiêu?",
    "Có bao nhiêu khách còn nợ / doanh thu bao nhiêu?",
])
def test_plain_specialized_ambiguous_or_noncardinal_requests_get_no_new_count(question):
    assert evidence(question)["fields"]["output"].get("value") != COUNT


@pytest.mark.parametrize("field,value", [
    ("source_errors", ["unreadable"]), ("unmatched_declared_sources", ["missing.csv"]),
    ("source_bindings", []), ("source_bindings", [{"roles": {"buyer": "customer_name"}, "source_identities": []}]),
    ("fields", ["item"]), ("measures", ["revenue", "stock"]),
])
def test_missing_customer_source_proof_withholds_count(field, value):
    profile = deepcopy(PROFILE); profile[field] = value
    assert evidence(POSITIVES[0][0], profile=profile)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("role,question", [("customer", POSITIVES[0][0]), ("day", POSITIVES[6][0]), ("item", POSITIVES[10][0])])
def test_missing_required_raw_role_withholds_count(role, question):
    profile = deepcopy(PROFILE)
    wanted = {"customer": "customer_name", "day": "ordered_at", "item": "item_name"}[role]
    profile["source_bindings"][0]["roles"] = {k: v for k, v in profile["source_bindings"][0]["roles"].items() if v != wanted}
    assert evidence(question, profile=profile)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("role,label", [
    ("item", "Khách còn nợ"), ("item", "Khách-còn-nợ"), ("customer", "Còn nợ"),
    ("brand", "Số khách"), ("job", "Còn nợ"), ("model", "Kháchcònnợ"), ("model", "Cònnợ"),
])
def test_full_source_alias_normalization_or_model_key_overlap_stays_unknown(role, label):
    index = names(); index.pairs[role].append((label, "fictional-alias"))
    question = "Số khách còn nợ tháng 8/2036 là bao nhiêu?"
    assert evidence(question, index=index)["fields"]["output"]["state"] == "unknown"


def test_repayment_verb_and_recorded_item_homograph_remain_unknown():
    index = names(); index.pairs["item"].append(("Trà", "fictional-tea"))
    assert evidence("Có mấy khách chưa trả hết nợ?", index=index)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    'Có bao nhiêu "khách còn nợ" tháng 8/2036?',
    "Có bao nhiêu 'ngày doanh thu trên 710000' tháng 8/2036?",
    'Có mấy mặt hàng “hết hàng” tháng 8/2036?',
])
def test_quotes_cannot_establish_new_count_language(question):
    assert evidence(question)["fields"]["output"]["state"] == "unknown"


def test_incomplete_index_and_normalization_offsets_stay_unknown():
    index = names(); del index.pairs["model"]
    assert evidence(POSITIVES[0][0], index=index)["fields"]["output"]["state"] == "unknown"
    assert evidence(unicodedata.normalize("NFD", POSITIVES[0][0]))["fields"]["output"]["state"] == "unknown"


def test_existing_checker_accepts_count_and_rejects_money_group_value_and_wrong_role():
    contract = evidence(POSITIVES[0][0])
    good = {"type": "number", "measure": "debt_left", "by": "customer",
        "period": {"kind": "until", "date": ASOF}, "having": {"op": "gt", "value": 0}, "pick": {"output": "count"}}
    wrong_value = {k: v for k, v in good.items() if k != "pick"}
    wrong_total = {k: v for k, v in good.items() if k not in {"by", "pick", "having"}}
    wrong_role = {**good, "by": "item"}
    for plan in [good, wrong_value, wrong_total, wrong_role]: validate(plan)
    assert not any(f["state"] == "contradiction" for f in intent.check_intent(good, contract, as_of=ASOF))
    for plan in [wrong_value, wrong_total]:
        assert any(f["field"] == "output" and f["state"] == "contradiction" for f in intent.check_intent(plan, contract, as_of=ASOF))
    assert any(f["field"] == "grouping" and f["state"] == "contradiction" for f in intent.check_intent(wrong_role, contract, as_of=ASOF))


def test_existing_scalar_customer_counts_remain_valid():
    for question, measure in [("Có bao nhiêu khách mua hàng tháng 8/2036?", "customer_count"),
        ("Có mấy khách trả góp còn nợ kỳ góp quá hạn?", "overdue_customers")]:
        contract = evidence(question)
        plan = {"type": "number", "measure": measure, "period": {"kind": "month", "month": "2036-08"}}
        validate(plan)
        assert contract["fields"]["output"]["state"] == "unknown"
        assert not any(f["field"] in {"output", "grouping"} and f["state"] == "contradiction"
            for f in intent.check_intent(plan, contract, as_of=ASOF))


@pytest.mark.parametrize("split", ["train", "public_test"])
def test_existing_train_policy_and_fictional_source_roles_enable_the_same_domain(split):
    text = (ROOT / "data" / split / "rulebook.md").read_text()
    assert {"debt_left", "revenue", "stock"} <= rules.enabled_measures(text)
    assert evidence(POSITIVES[0][0])["fields"]["output"]["value"] == COUNT


def test_known_output_and_existing_ambiguity_returns_are_preserved():
    table = evidence("Lập bảng doanh thu theo từng mặt hàng.")
    assert table["fields"]["output"]["value"] == {"type": "table", "output": "table"}
    assert evidence("Có bao nhiêu khách còn nợ hay mua hàng?")["fields"]["output"]["state"] == "unknown"
    assert evidence("Tổng doanh thu tháng 8/2036 là bao nhiêu?")["fields"]["output"]["value"] == {"type": "number", "output": "scalar"}


@pytest.mark.parametrize("extended", [False, True])
@pytest.mark.parametrize("facts", [False, True])
def test_existing_native_language_accepts_the_established_count_shape(extended, facts):
    import json
    import xgrammar
    from xgrammar.testing import _is_grammar_accept_string
    from src.plan.json_schema import build_decoder_json_schema, decoder_ordered_plan
    plan = {"type": "number", "measure": "debt_left", "period": {"kind": "until", "date": ASOF},
        "by": "customer", "pick": {"output": "count"}, "having": {"op": "gt", "value": 0}}
    decoder = build_decoder_json_schema({"debt_left", "stock", "revenue"}, set(),
        extended_tools=extended, fields={"customer", "item"}, profile=PROFILE, source_fact_checks=facts)
    grammar = xgrammar.Grammar.from_json_schema(decoder, any_order=False)
    assert _is_grammar_accept_string(grammar, json.dumps(decoder_ordered_plan(plan, extended_tools=extended)))

