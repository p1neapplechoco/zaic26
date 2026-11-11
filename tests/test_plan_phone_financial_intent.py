"""Fictional source layouts and original-question financial scope controls."""

from copy import deepcopy

import pytest

from src.plan import intent, schema
from src.plan.names import NameIndex, RAW


AS_OF = "2038-03-15"
MONTH = {"kind": "month", "month": "2038-02"}
CREDIT = "Tổng giá trị thu máy cũ của khách trong tháng 2/2038?"
SHARE = "Tháng 2/2038, đơn có thu lại máy cũ chiếm bao nhiêu % tổng số đơn?"
PAYABLE = "Tháng 2/2038 khách phải trả tổng bao nhiêu sau khi trừ tiền bớt và tiền thu máy cũ?"


def binding(table, roles):
    identity = table + ".xlsx"
    return {
        "table": table,
        "roles": roles,
        "source_identities": [{"declared": identity, "extracted": identity, "identity": identity, "transform": "exact"}],
    }


@pytest.fixture(params=["inline", "linked"])
def phone_sources(request):
    sales = binding("sales", {
        "Key": "order_id", "Date": "ordered_at", "Name": "item_name", "Quantity": "qty",
        "Line total": "amount", "Sold ID": "imei", "Payable": "order_total",
    })
    if request.param == "inline":
        sales["roles"]["Credit"] = "tradein"
        credit = sales
    else:
        credit = binding("credits", {"Order key": "order_id", "Credit": "tradein", "Incoming ID": "incoming_imei"})
    profile = {
        "measures": ["revenue", "tradein_total", "customer_pays", "order_count"],
        "fields": ["tradein", "item", "item_group", "model_line", "brand", "customer"],
        "source_bindings": [sales] if credit is sales else [sales, credit],
        "capabilities": {
            role: {"status": "available", "sources": [{
                "table": source["table"], "columns": {role: column for column, role in source["roles"].items()},
            }]}
            for role, source in (("devices", sales), ("tradeins", credit))
        },
    }
    pairs = {role: [] for role in {*RAW, "item", "customer", "job", "payment_method"}}
    pairs["item_group"] = [("máy cũ", "used"), ("máy mới", "new")]
    pairs["item"] = [("Sao-Bắc 32GB", "SKU-9")]
    pairs["model_line"] = [("Sao-Bắc", "sao bac")]
    pairs["brand"] = [("Lam", "lam")]
    pairs["customer"] = [("Phan Lê", "KH013")]
    names = NameIndex(pairs, {"KH013"}, set())
    names.staff_aliases = {}
    return names, profile


def contract(question, sources):
    names, profile = sources
    return intent.question_evidence(question, names, profile, as_of=AS_OF)


def conflicts(plan, proof):
    schema.validate(plan)
    return [finding for finding in intent.check_intent(plan, proof, as_of=AS_OF)
            if finding["state"] == "contradiction"]


def amount(measure, **changes):
    return {"type": "number", "measure": measure, "period": MONTH, **changes}


def share(**changes):
    return {
        "type": "percent", "measure": "order_count", "period": MONTH,
        "where": [{"field": "tradein", "value": True}],
        "compare": {"kind": "share"}, **changes,
    }


@pytest.mark.parametrize("question,correct,wrong", [
    (CREDIT, amount("tradein_total"), amount("revenue", where=[{"field": "item_group", "value": "máy cũ"}])),
    (SHARE, share(), share(where=[{"field": "item_group", "value": "máy cũ"}])),
    (PAYABLE, amount("customer_pays"), amount("revenue")),
])
def test_financial_contract_accepts_requested_role_and_rejects_proxy(phone_sources, question, correct, wrong):
    proof = contract(question, phone_sources)
    assert proof["fields"]["measure"]["value"] == correct["measure"]
    assert not conflicts(correct, proof)
    assert conflicts(wrong, proof)
    for entry in proof["fields"].values():
        for span in entry["evidence"]:
            if span["source"] == "question":
                assert question[span["start"]:span["end"]] == span["text"]


@pytest.mark.parametrize("question,wrong", [
    (CREDIT, amount("tradein_total", where=[{"field": "item_group", "value": "máy cũ"}])),
    (CREDIT, amount("tradein_total", args={"per_day": True})),
    (SHARE, share(where=[])),
    (SHARE, share(where=[{"field": "tradein", "value": False}])),
    (SHARE, share(where=[{"field": "tradein", "value": True}, {"field": "customer", "value": "Phan Lê"}])),
    (SHARE, share(compare={"kind": "share", "denom_where": [{"field": "tradein", "value": True}]})),
    (SHARE, share(compare={"kind": "pct_change", "vs": "previous"})),
    (SHARE, share(period={"kind": "this_month"})),
    (PAYABLE, amount("customer_pays", where=[{"field": "status", "value": "completed"}])),
    (PAYABLE, amount("customer_pays", type="table", by="customer")),
    (PAYABLE, {"type": "list", "items": [amount("customer_pays"), amount("customer_pays")]}),
])
def test_financial_contract_keeps_the_whole_request_scope(phone_sources, question, wrong):
    assert conflicts(wrong, contract(question, phone_sources))


@pytest.mark.parametrize("question", [
    "Tổng tiền bán máy cũ tháng 2/2038?",
    "Tổng tiền thu máy cũ Sao Bắc tháng 2/2038?",
    "Tổng tiền thu máy cũ có IMEI 490154203237518 tháng 2/2038?",
    "Tổng tiền thu máy cũ của Phan Lê tháng 2/2038?",
    "Tổng tiền thu máy cũ nhóm máy mới tháng 2/2038?",
    "Tháng 2/2038 khách đã trả tổng bao nhiêu?",
    "Tháng 2/2038 khách còn phải trả nợ bao nhiêu?",
    "Tháng 2/2038 khách phải trả tổng bao nhiêu cho hàng trả lại?",
    "Tháng 2/2038 khách không phải trả tổng bao nhiêu?",
    'Giải thích "tổng giá trị thu máy cũ của khách" trong tháng 2/2038?',
    "Tháng 2/2038 khách phải trả tổng bao nhiêu và tiền hàng bao nhiêu?",
    "Tháng 2/2038 so với tháng 1/2038 khách phải trả tổng bao nhiêu?",
    "Tháng 2/2038 khách phải trả tổng bao nhiêu cho các đơn có mã ZX?",
    "Tháng ni và tháng trước khách phải trả tổng bao nhiêu?",
])
def test_ambiguous_or_explicitly_scoped_request_stays_open(phone_sources, question):
    assert not contract(question, phone_sources)["fields"]["predicates"].get("exact")


def test_same_catalogue_words_as_a_device_keep_their_scope(phone_sources):
    names, _ = phone_sources
    names.pairs["item"].append(("Máy cũ", "OTHER"))
    assert not contract(CREDIT, phone_sources)["fields"]["predicates"].get("exact")


def test_observed_model_collision_uses_the_same_identity_as_lookup(phone_sources):
    names, _ = phone_sources
    names.pairs["model"].append(("MáyCũ", "fictional-model"))
    assert names.resolve("model", "máy cũ") == ["fictional-model"]
    assert not contract(CREDIT, phone_sources)["fields"]["predicates"].get("exact")


@pytest.mark.parametrize("damage", ["missing_roles", "missing_identity", "empty_identity_record",
                                    "wrong_provenance", "unverified_contributor", "source_error"])
def test_financial_proof_requires_the_bound_source(phone_sources, damage):
    names, profile = phone_sources
    profile = deepcopy(profile)
    if damage == "missing_roles":
        del profile["source_bindings"][0]["roles"]["Sold ID"]
    elif damage == "missing_identity":
        profile["source_bindings"][-1]["source_identities"] = []
    elif damage == "empty_identity_record":
        profile["source_bindings"][-1]["source_identities"] = [{}]
    elif damage == "wrong_provenance":
        profile["capabilities"]["tradeins"]["sources"][0]["table"] = "some_other_table"
    elif damage == "unverified_contributor":
        profile["capabilities"]["tradeins"]["sources"].append({"table": "unmapped_credits", "columns": {}})
    else:
        profile["source_errors"] = [{"family": "orders"}]
    assert not contract(CREDIT, (names, profile))["fields"]["predicates"].get("exact")


def test_linked_incoming_identity_must_be_proven_by_the_capability(phone_sources):
    names, profile = phone_sources
    if len(profile["source_bindings"]) == 1:
        return
    profile["capabilities"]["tradeins"]["sources"][0]["columns"]["incoming_imei"] = "Wrong column"
    assert not contract(CREDIT, (names, profile))["fields"]["predicates"].get("exact")


@pytest.mark.parametrize("question,measure", [
    ("Tháng ni khách phải trả tổng bao nhiêu?", "customer_pays"),
    ("Th này bao nhiêu % đơn có thu máy cũ của khách?", "order_count"),
])
def test_fully_proved_relative_month_is_month_to_as_of(phone_sources, question, measure):
    proof = contract(question, phone_sources)
    assert proof["fields"]["measure"]["value"] == measure
    assert proof["fields"]["period"]["value"] == {"kind": "this_month"}


def test_model_cannot_assert_exact_predicates_but_original_evidence_is_rederived(phone_sources):
    names, profile = phone_sources
    question = "Chỉ tính đơn đã hoàn thành tháng 2/2038?"
    forged = contract(question, phone_sources)
    forged["fields"]["predicates"]["exact"] = True
    checked = intent.validate_evidence(question, forged, origin="model", names=names, profile=profile, as_of=AS_OF)
    assert not checked["fields"]["predicates"].get("exact")
    plan = amount("order_count", where=[{"field": "status", "value": "completed"}, {"field": "customer", "value": "Phan Lê"}])
    assert not conflicts(plan, checked)

    checked = intent.validate_evidence(SHARE, {}, origin="model", names=names, profile=profile, as_of=AS_OF)
    assert not conflicts(share(), checked)
    assert conflicts(share(where=[]), checked)
