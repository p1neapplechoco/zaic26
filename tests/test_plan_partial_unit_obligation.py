"""Fictional 2042 requests bind a unit without proving a complete query."""
import datetime as dt

import pandas as pd
import pytest

from src.plan import intent, semantic
from src.plan.names import NameIndex


ASOF = "2042-09-14"
REQUEST = "Số ly đã bán dịp tổng kết là bao nhiêu, cộng mọi sản phẩm tính theo ly?"


@pytest.fixture
def shop(tmp_path):
    day = dt.date(2042, 9, 12)
    labels = [("W1", "Willow", "ly"), ("P1", "Pine", "ly"), ("R1", "Rosewood", "cai")]
    orders = pd.DataFrame([dict(order_id="T1", d=day, counted=True, status="completed")])
    lines = pd.DataFrame([dict(order_id="T1", d=day, counted=True, status="completed", ik=key,
                               item_name=name, i_group="Goods", i_base_unit=unit, unit=unit,
                               qty=1, qty_base=1, amount=10, service=False)
                          for key, name, unit in labels])
    path = tmp_path / "willow.duckdb"
    semantic.write_tables(path, orders, lines,
                          pd.DataFrame([(key, name) for key, name, _ in labels], columns=["ik", "label"]),
                          pd.DataFrame(columns=["ckey", "label"]),
                          unit_factors=pd.DataFrame([(key, unit, 1) for key, _, unit in labels],
                                                    columns=["ik", "unit", "factor"]))
    with semantic.connect_ro(path) as con:
        profile = semantic.make_profile(con, True, False, False, day, day)
    profile.update(source_errors=[], unmatched_declared_sources=[], source_bindings=[
        {"table": "sales", "roles": {"Item": "item_id", "Qty": "qty", "ID": "order_id"},
         "source_identities": [{"identity": "sales.csv"}]},
        {"table": "catalog", "roles": {"Name": "item_name", "Unit": "base_unit"},
         "source_identities": [{"identity": "catalog.csv"}]},
    ])
    sem = semantic.Semantic("willow", path, "ok", {}, [], day, day, True, False, False, False, profile)
    return sem, NameIndex.from_semantic(sem)


def evidence(shop, question=REQUEST):
    sem, names = shop
    return intent.question_evidence(question, names, sem.profile, as_of=ASOF)


@pytest.mark.parametrize("question", [
    REQUEST,
    "Cộng mọi món có đơn vị cơ bản ly; dịp tổng kết đã bán được mấy ly?",
    "So ly da ban dot tong ket la bao nhieu, cong moi mat hang tinh theo ly?",
])
def test_explicit_unit_survives_unknown_period_without_authorizing_a_plan(shop, question):
    sem, names = shop
    contract = evidence(shop, question)
    unit = contract["fields"]["unit"]
    assert unit["state"] == "known" and unit["value"] == "ly"
    assert unit["argument"] == "base_unit"
    assert not unit.get("unfiltered") and not unit.get("exclusive_argument")
    assert all(contract["fields"][field]["state"] == "unknown"
               for field in ("measure", "period", "grouping", "operation", "output"))
    assert intent.source_plan(question, names, contract) is None
    assert intent.validate_evidence(question, intent.unknown_contract("model"),
                                    profile=sem.profile, names=names, as_of=ASOF)["fields"]["unit"] == unit
    for span in unit["evidence"]:
        if span["source"] == "question":
            assert question[span["start"]:span["end"]] == span["text"]


@pytest.mark.parametrize("args,conflict", [
    ({"base_unit": "ly"}, False), ({}, True),
    ({"base_unit": "cai"}, True), ({"unit": "ly"}, True),
])
def test_partial_unit_obligation_checks_the_argument_even_for_a_scoped_sale(shop, args, conflict):
    plan = {"type": "number", "measure": "qty", "args": args,
            "period": {"kind": "yesterday"}, "where": [{"field": "item", "value": "W1"}]}
    # Missing units on a narrowed scope still require source proof in the existing checker.
    if not args:
        plan.pop("where")
    findings = intent.check_intent(plan, evidence(shop), as_of=ASOF)
    assert any(f["field"] == "unit" and f["state"] == "contradiction" for f in findings) is conflict


@pytest.mark.parametrize("question", [
    "Doanh thu dịp tổng kết là bao nhiêu, cộng mọi sản phẩm tính theo ly?",
    'Giải thích "cộng mọi sản phẩm tính theo ly"; đã bán mấy ly?',
    "Giải thích cụm từ cộng mọi món tính theo ly trong câu bán bao nhiêu ly?",
    "Cụm từ cộng mọi món tính theo ly nằm trong câu đã bán mấy ly?",
    "`Cộng mọi sản phẩm tính theo ly`; đã bán mấy ly?",
    "Không cộng mọi sản phẩm tính theo ly; đã bán mấy ly?",
    "Cộng mỗi mặt hàng tính theo ly, hôm qua bán ra được bao nhiêu ly?",
    "Cộng mọi sản phẩm tính theo ly; mỗi ngày đã bán mấy ly?",
    "Cộng mọi sản phẩm tính theo ly và cái; đã bán mấy ly?",
    "Cộng mọi sản phẩm tính theo ly; đã bán mấy cái?",
    "Cộng mọi sản phẩm tính theo ly; đã bán mấy ly cho khách mới?",
    "Cộng mọi sản phẩm tính theo ly; đã bán mấy ly và doanh thu bao nhiêu?",
    "Cộng mọi sản phẩm tính theo ly; đã bán mấy ly so với đợt trước?",
    "Cộng mọi mặt hàng tính theo ly; đã bán mấy ly, quy đổi sang đơn vị cái?",
    "Cộng mọi sản phẩm tính theo ly; các kỳ lần lượt đã bán mấy ly?",
    "Cộng mọi món tính theo ly; kỳ trước đã bán mấy ly; kỳ sau đã bán mấy ly?",
    "Cộng mọi món tính theo ly; đã bán mấy ly, đồng thời báo cáo tồn kho?",
    "Cộng mọi món tính theo ly; đã bán mấy ly? Tính lượng nhập.",
    "Cộng mọi món tính theo ly; tổng hay trung bình bán mấy ly?",
])
def test_ambiguous_or_nonquantity_requests_do_not_gain_a_unit_role(shop, question):
    assert evidence(shop, question)["fields"]["unit"]["state"] == "unknown"


@pytest.mark.parametrize("change", ["incomplete", "alternate", "identity", "no_catalog"])
def test_partial_unit_keeps_the_existing_source_and_identity_proof_gates(shop, change):
    sem, names = shop
    if change == "incomplete":
        names.quantity_unit_roles["complete"] = False
    elif change == "alternate":
        names.quantity_unit_roles["declared"].setdefault("ly", set()).add("R1")
    elif change == "identity":
        names.pairs["customer"].append(("Cộng mọi sản phẩm tính theo ly", "CUSTOMER"))
    else:
        sem.profile["source_bindings"] = sem.profile["source_bindings"][:1]
    assert evidence(shop)["fields"]["unit"]["state"] == "unknown"


def test_partial_binding_does_not_replace_an_existing_target_conversion(shop):
    contract = evidence(shop, "Tổng số lượng đã bán hôm qua, quy đổi sang đơn vị ly?")
    unit = contract["fields"]["unit"]
    assert unit["state"] == "known" and unit["argument"] == "unit"
    assert unit["exclusive_argument"] is True


def test_existing_period_does_not_turn_partial_unit_evidence_into_a_closed_plan(shop):
    _, names = shop
    question = REQUEST.replace("dịp tổng kết", "tháng 9/2042")
    contract = evidence(shop, question)
    assert contract["fields"]["period"]["value"] == {"kind": "month", "month": "2042-09"}
    assert contract["fields"]["unit"]["argument"] == "base_unit"
    assert intent.source_plan(question, names, contract) is None
