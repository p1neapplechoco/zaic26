"""Fictional root calendar-day cardinality; no benchmark identities or answers."""
from copy import deepcopy

import pytest

from src.plan import intent
from test_plan_counted_group_output import PROFILE, names


def contract(question, *, profile=None, index=None):
    return intent.question_evidence(question, names() if index is None else index,
        deepcopy(PROFILE) if profile is None else profile, as_of="2042-11-23")


@pytest.mark.parametrize("head", ["bao nhiêu", "mấy"])
@pytest.mark.parametrize("verb", ["bán", "bán ra", "bán được", "bán dc"])
@pytest.mark.parametrize("threshold", ["từ 8.700.000 đồng trở lên", "trên 9300000vnd"])
def test_owned_calendar_day_request_requires_root_count_without_global_measure(head, verb, threshold):
    q=f"Có {head} ngày trong tháng 9/2042 cửa hàng {verb} {threshold}?"
    c=contract(q);entry=c["fields"]["output"]
    assert entry["state"]=="known" and entry["value"]=={"type":"number","output":"count"}
    assert entry["required_grouping"]=="day"
    assert c["fields"]["grouping"]["state"]=="unknown"
    assert c["fields"]["measure"]["state"]=="unknown"
    assert any(e["source"]=="semantic" for e in entry["evidence"])
    assert all(q[e["start"]:e["end"]]==e["text"] for e in entry["evidence"] if e["source"]=="question")
    assert intent.validate_evidence(q,c,names=names(),profile=PROFILE,as_of="2042-11-23")["fields"]["output"]==entry


BASE="Có mấy ngày trong tháng 9/2042 cửa hàng bán được từ 8700000 đồng trở lên"


@pytest.mark.parametrize("currency", ["đồng", "vnd", "đ"])
def test_compact_operator_amount_and_existing_accent_folded_sale_auxiliary(currency):
    q=f"Có mấy ngày trong tháng 11/2044 cửa hàng bán đc từ4700000{currency} trở lên?"
    entry=contract(q)["fields"]["output"]
    assert entry["state"]=="known" and entry["required_grouping"]=="day"


@pytest.mark.parametrize("q", [
    "Đừng đếm "+BASE, "Chớ hỏi "+BASE, "Không cần "+BASE,
    "Có phải "+BASE+"?", "Hãy giải thích câu "+BASE,
    '"'+BASE+'"', "`"+BASE+"`", "‘"+BASE+"’", "«"+BASE+"»",
    BASE+" và doanh thu bao nhiêu?", BASE+" hoặc bao nhiêu khách?",
    BASE+" so với tháng trước?", BASE+" chiếm bao nhiêu phần trăm?",
    BASE+" là tên báo cáo", BASE+" đúng không?", BASE+" hả sai",
    BASE.replace("bán được", "không bán được"), BASE.replace("bán được", "bán trung bình"),
    BASE.replace("trong tháng 9/2042", "sau 3 ngày"),
    BASE.replace("8700000", "0"), BASE.replace("8700000 đồng trở lên", "8700000 đến 9900000 đồng"),
    BASE.replace("mấy ngày", "mấy ngày mỗi nhân viên"),
])
def test_nonroot_negated_multitask_unknown_residue_or_unsupported_predicate_stays_unknown(q):
    assert "required_grouping" not in contract(q)["fields"]["output"]


@pytest.mark.parametrize("change", ["index", "date_role", "revenue", "source_error", "item_collision", "model_collision"])
def test_source_identity_and_capability_are_required(change):
    p=deepcopy(PROFILE);index=names()
    if change=="index":del index.pairs["model"]
    if change=="date_role":p["source_bindings"][0]["roles"].pop("when")
    if change=="revenue":p["measures"].remove("revenue")
    if change=="source_error":p["source_errors"]=["unreadable"]
    if change=="item_collision":index.pairs["item"].append(("Ngày trong tháng", "fictional"))
    if change=="model_collision":index.pairs["model"].append(("Cửahàngbán", "fictional"))
    assert "required_grouping" not in contract(BASE,profile=p,index=index)["fields"]["output"]


def test_guard_requires_root_day_count_and_does_not_push_grouping_into_other_operand():
    c=contract(BASE)
    good={"type":"number","measure":"revenue","period":{"kind":"month","month":"2042-09"},
          "by":"day","having":{"op":"gte","value":8700000},"pick":{"output":"count"}}
    assert not any(f["state"]=="contradiction" for f in intent.check_intent(good,c,as_of="2042-11-23"))
    for bad in [{k:v for k,v in good.items() if k!="pick"},{**good,"by":"customer"}]:
        assert any(f["field"]=="output" and f["state"]=="contradiction" for f in intent.check_intent(bad,c,as_of="2042-11-23"))
    findings=intent.check_intent({**good,"compare":{"kind":"diff","other":{"type":"number","measure":"revenue","period":{"kind":"month","month":"2042-08"}}}},c,as_of="2042-11-23")
    assert not any(f["field"] in {"output","grouping"} and f["plan_path"]!="$" for f in findings)


def test_model_cannot_forge_root_grouping_annotation():
    q="Tổng doanh thu tháng 9/2042 là bao nhiêu?"
    c=contract(q);c["fields"]["output"]["required_grouping"]="day"
    assert "required_grouping" not in intent.validate_evidence(q,c,origin="model",names=names(),profile=PROFILE)["fields"]["output"]
