"""Generic intent contracts; no benchmark phrases or inferred natural language labels."""
import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex


def known(field, value, text="X"):
    return {"origin":"curated_fixture", "fields":{field:{"state":"known", "value":value,
            "evidence":[{"source":"question","start":0,"end":len(text),"text":text}]}}}


@pytest.mark.parametrize("field,value,good,bad", [
    ("unit","cup", {"args":{"base_unit":"cup"}}, {"args":{}}),
    ("measure","order_count", {"measure":"order_count"}, {"measure":"revenue"}),
    ("grouping","item_group", {"by":"item_group"}, {"by":"item"}),
    ("grouping","staff", {"by":"staff"}, {"by":"customer"}),
    ("operation","aggregate", {}, {"by":"item","pick":{"k":1}}),
    ("output",{"type":"list","output":"value"}, {"type":"list","by":"item","pick":{"output":"value"}},
                {"type":"table","by":"item","pick":{"output":"table"}}),
    ("period",{"kind":"this_month"}, {"period":{"kind":"this_month"}}, {"period":{"kind":"last_month"}}),
])
def test_known_contract_minimal_pairs(field,value,good,bad):
    base={"type":"number","measure":"qty"}
    contract=validate_evidence("X",known(field,value))
    assert check_intent(base | good,contract)[0]["state"] == "match"
    assert check_intent(base | bad,contract)[0]["state"] == "contradiction"


def test_bad_spans_and_unsupported_contract_values_become_unknown():
    bad=known("measure","revenue","Y")
    assert validate_evidence("X",bad)["fields"]["measure"]["state"]=="unknown"
    bad=known("measure","invented")
    assert validate_evidence("X",bad)["fields"]["measure"]["state"]=="unknown"
    assert check_intent({"type":"number","measure":"qty"},validate_evidence("X",bad))==[]


def test_deterministic_checks_require_bound_complete_source_and_exact_identity():
    names=NameIndex({"staff":[("Mira","m")],"item":[],"customer":[]},set(),set())
    profile={"source_bindings":[{"table":"sales","source_identities":[{"extracted":"sales.csv"}],
                               "roles":{"operator":"staff"}}],"source_errors":[],"unmatched_declared_sources":[]}
    evidence=question_evidence("Mira?", names, profile)
    wrong={"type":"number","measure":"revenue","where":[{"field":"item","value":"Mira"}]}
    assert check_intent(wrong,evidence)[0]["state"]=="contradiction"
    assert check_intent(wrong,question_evidence("Mirabelle?",names,profile))==[]
    assert check_intent(wrong,question_evidence("Mira?",names,{**profile,"source_errors":[{"fields":["staff"]}]}))==[]
    ambiguous=NameIndex({"staff":[("Mira","m")],"customer":[("Mira","c")]},set(),set())
    assert check_intent(wrong,question_evidence("Mira?",ambiguous,profile))==[]
    assert check_intent(wrong,question_evidence("Mira?",names,{}))==[]


def test_entity_role_checks_cover_comparison_denominator_and_nested_leaves():
    contract=validate_evidence("X",known("entities",[{"value":"X","role":"staff"}]))
    plan={"type":"list","items":[{"type":"percent","measure":"revenue","compare":{
        "kind":"share","denom_where":[{"field":"customer","value":"X"}]}}]}
    finding=check_intent(plan,contract)[0]
    assert finding["state"]=="contradiction" and "denom_where" in finding["plan_path"]


@pytest.mark.parametrize("field,value", [("output",{"type":[],"output":"scalar"}),
                                          ("output",{"type":"number","output":[]}),
                                          ("entities",[{"value":"X","role":[]}])])
def test_malformed_model_contract_values_are_unknown(field,value):
    assert validate_evidence("X",known(field,value),origin="model")["fields"][field]["state"]=="unknown"


def test_non_entity_field_equal_to_name_is_not_role_evidence():
    contract=validate_evidence("X",known("entities",[{"value":"X","role":"staff"}]))
    plan={"type":"number","measure":"revenue","where":[{"field":"status","value":"X"}]}
    assert check_intent(plan,contract)==[]


def test_unit_identity_uses_the_executors_normalization():
    contract=validate_evidence("Ly",known("unit","Ly",text="Ly"))
    plan={"type":"number","measure":"qty","args":{"base_unit":"ly"}}
    assert check_intent(plan,contract)[0]["state"]=="match"


def test_known_comparison_base_is_checked_independently_of_current_period():
    expected={"period":{"kind":"this_month"},"vs":{"kind":"last_month"}}
    contract=validate_evidence("X",known("period",expected))
    plan={"type":"number","measure":"revenue","period":{"kind":"this_month"},
          "compare":{"kind":"diff","vs":{"kind":"last_month"}}}
    assert check_intent(plan,contract)[0]["state"]=="match"
    plan["compare"]["vs"]={"kind":"this_week"}
    finding=check_intent(plan,contract)[0]
    assert finding["state"]=="contradiction" and finding["actual"]["period"]=={"kind":"this_month"}


def test_conflicting_alternatives_remain_unknown():
    contract=known("measure","revenue")
    contract["fields"]["measure"]["alternatives"]=["revenue","qty"]
    assert validate_evidence("X",contract)["fields"]["measure"]["state"]=="unknown"


@pytest.mark.parametrize("other_role,other_label", [("staff","Míra"),("customer","Míra")])
def test_cross_role_resolver_normalization_collisions_stay_unknown(other_role,other_label):
    names=NameIndex({"item":[("Mira","item-1")],other_role:[(other_label,"other-1")]},set(),set())
    profile={"source_bindings":[{"table":"sales","source_identities":[{"extracted":"sales.csv"}],
                               "roles":{"product":"item_name","operator":"staff","buyer":"customer_name"}}],
             "source_errors":[],"unmatched_declared_sources":[]}
    # The executor accepts the exact question spelling in both roles.
    assert names.resolve("item","Mira")==["item-1"]
    assert names.resolve(other_role,"Mira")==["other-1"]
    evidence=question_evidence("Mira",names,profile)
    assert evidence["fields"]["entities"]["state"]=="unknown"
    assert check_intent({"type":"number","measure":"revenue","where":[{"field":other_role,"value":"Mira"}]},evidence)==[]


@pytest.mark.parametrize("question,field,expected", [
    ("Tổng doanh thu tháng này là bao nhiêu?", "measure", "revenue"),
    ("Tổng số lượng đã bán tháng này là bao nhiêu?", "measure", "qty"),
    ("Tổng doanh thu tháng này là bao nhiêu?", "output", {"type": "number", "output": "scalar"}),
    ("Liệt kê danh sách mặt hàng.", "output", {"type": "list"}),
    ("Lập bảng doanh thu theo từng mặt hàng.", "output", {"type": "table", "output": "table"}),
    ("Doanh thu tháng này?", "period", {"kind": "this_month"}),
    ("Doanh thu tháng này so với tháng trước chênh lệch bao nhiêu?", "period",
     {"period": {"kind": "this_month"}, "vs": {"kind": "last_month"}}),
    ("Doanh thu tháng này so với tháng trước chênh lệch bao nhiêu?", "operation", "diff"),
    ("Tổng số lượng đã bán, quy đổi sang đơn vị kg?", "unit", "kg"),
    ("Lập bảng doanh thu theo từng mặt hàng.", "grouping", "item"),
])
def test_question_establishes_only_explicit_semantic_contract(question, field, expected):
    entry = question_evidence(question, None, {})["fields"][field]
    assert entry["state"] == "known" and entry["value"] == expected
    assert all(question[e["start"]:e["end"]] == e["text"] for e in entry["evidence"])


@pytest.mark.parametrize("question,field", [
    ("Tình hình kinh doanh thế nào?", "measure"),
    ("Doanh thu hay số lượng đã bán?", "measure"),
    ("Doanh thu tháng này và tháng trước?", "period"),
    ("Doanh thu trung bình?", "measure"),
    ("Doanh thu?", "output"),
    ("Không cần doanh thu, cho biết tồn kho.", "measure"),
])
def test_ambiguous_question_semantics_remain_unknown(question, field):
    assert question_evidence(question, None, {})["fields"][field]["state"] == "unknown"


def test_explicit_required_status_predicate_cannot_be_dropped():
    contract = question_evidence("Doanh thu chỉ tính đơn đã hoàn thành.", None, {})
    plan = {"type": "number", "measure": "revenue"}
    assert any(f["field"] == "predicates" and f["state"] == "contradiction" for f in check_intent(plan, contract))
    plan["where"] = [{"field": "status", "value": "completed"}]
    assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


def test_known_denominator_and_direction_are_checked():
    contract = validate_evidence("X", {"fields": {
        "comparison": {"state": "known", "value": {"kind": "share", "denom_where": [{"field": "staff", "value": "Mira"}]},
                       "evidence": [{"source": "question", "start": 0, "end": 1, "text": "X"}]}}})
    plan = {"type": "percent", "measure": "revenue", "compare": {"kind": "share", "denom_where": [{"field": "staff", "value": "Mira"}]}}
    assert check_intent(plan, contract)[0]["state"] == "match"
    plan["compare"]["denom_where"][0]["value"] = "Nora"
    assert check_intent(plan, contract)[0]["state"] == "contradiction"


def test_literal_mention_does_not_require_filter_or_duplicate_comparison_entities():
    contract = validate_evidence("Mira", known("entities", [{"value": "Mira", "role": "staff"}], "Mira"))
    assert check_intent({"type": "number", "measure": "revenue"}, contract) == []
    plan = {"type": "list", "items": [{"type": "number", "measure": "revenue", "where": [{"field": "staff", "value": "Mira"}]},
                                        {"type": "number", "measure": "revenue", "where": [{"field": "staff", "value": "Nora"}]}]}
    assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


def test_explicit_overall_denominator_cannot_be_narrowed():
    contract = question_evidence("Doanh thu chiếm bao nhiêu phần trăm tổng doanh thu?", None, {})
    wrong = {"type": "percent", "measure": "revenue", "compare": {"kind": "share", "denom_where": [{"field": "staff", "value": "Mira"}]}}
    assert any(f["field"] == "comparison" and f["state"] == "contradiction" for f in check_intent(wrong, contract))
    wrong["compare"].pop("denom_where")
    assert not any(f["state"] == "contradiction" for f in check_intent(wrong, contract))


@pytest.mark.parametrize("suffix,kind,scope", [
    ("so với nhân viên Nora tăng bao nhiêu phần trăm?", "pct_vs", "where"),
    ("chiếm bao nhiêu phần trăm trong tổng doanh thu của nhân viên Nora?", "share", "denom_where"),
])
def test_explicit_entity_comparison_preserves_base_and_direction(suffix, kind, scope):
    names = NameIndex({"staff": [("Mira", "m"), ("Nora", "n")]}, set(), set())
    profile = {"source_bindings": [{"source_identities": [{"extracted": "staff.csv"}], "roles": {"operator": "staff"}}]}
    contract = question_evidence("Doanh thu của nhân viên Mira " + suffix, names, profile)
    good = {"type": "percent", "measure": "revenue", "where": [{"field": "staff", "value": "Mira"}],
            "compare": {"kind": kind, scope: [{"field": "staff", "value": "Nora"}]}}
    assert any(f["field"] == "comparison" and f["state"] == "match" for f in check_intent(good, contract))
    good["where"][0]["value"] = "Nora"
    good["compare"][scope][0]["value"] = "Mira"
    assert any(f["state"] == "contradiction" for f in check_intent(good, contract))


@pytest.mark.parametrize("actual", [{"kind": "month", "month": 3, "year": 2025},
                                     {"kind": "month", "month": "2025-3"}])
def test_explicit_month_contract_accepts_equivalent_representations(actual):
    contract = question_evidence("Doanh thu tháng 3 năm 2025?", None, {})
    plan = {"type": "number", "measure": "revenue", "period": actual}
    assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


@pytest.mark.parametrize("value", [{"kind": []}, {"kind": "share", "denom_where": "invalid"}])
def test_malformed_comparison_hypothesis_is_unknown(value):
    assert validate_evidence("X", known("comparison", value))["fields"]["comparison"]["state"] == "unknown"


@pytest.mark.parametrize("question,field", [
    ("Có bao nhiêu khách hàng trong danh sách?", "output"),
    ("Doanh thu tháng này so với năm trước?", "period"),
    ("Doanh thu tháng này của năm trước?", "period"),
])
def test_incidental_shape_or_incomplete_period_scope_remains_unknown(question, field):
    assert question_evidence(question, None, {})["fields"][field]["state"] == "unknown"


def test_ordered_distinct_metrics_do_not_share_a_global_metric_contract():
    question = "Doanh thu tháng này và số đơn hôm qua lần lượt là bao nhiêu?"
    contract = question_evidence(question, None, {})
    plan = {"type": "list", "items": [
        {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}},
        {"type": "number", "measure": "order_count", "period": {"kind": "yesterday"}},
    ]}
    assert contract["fields"]["measure"]["state"] == "unknown"
    assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


@pytest.mark.parametrize("question,start", [
    ("Tổng doanh thu từ tháng trước đến nay là bao nhiêu?", "2026-10-01"),
    ("Tổng doanh thu từ tháng này đến nay là bao nhiêu?", "2026-11-01"),
    ("Tổng doanh thu từ hôm qua đến nay là bao nhiêu?", "2026-11-08"),
    ("Tổng doanh thu từ đầu tháng trước là bao nhiêu?", "2026-10-01"),
])
def test_relative_period_used_as_interval_boundary_remains_unknown(question, start):
    contract = question_evidence(question, None, {})
    correct = {"type": "number", "measure": "revenue", "period": {"kind": "range", "from": start, "to": "2026-11-09"}}
    assert contract["fields"]["period"]["state"] == "unknown"
    assert not any(f["state"] == "contradiction" for f in check_intent(correct, contract))


@pytest.mark.parametrize("question_names,explicit_eq", [("Mira|Nora", True), ("MIRA|NORA", False), ("MIRA|NORA", True)])
def test_bound_comparison_filters_accept_default_eq_and_name_case(question_names, explicit_eq):
    first, second = question_names.split("|")
    names = NameIndex({"staff": [("Mira", "m"), ("Nora", "n")]}, set(), set())
    profile = {"source_bindings": [{"source_identities": [{"extracted": "staff.csv"}], "roles": {"operator": "staff"}}]}
    question = f"Doanh thu của nhân viên {first} so với nhân viên {second} tăng bao nhiêu phần trăm?"
    contract = question_evidence(question, names, profile)
    eq = {"op": "eq"} if explicit_eq else {}
    plan = {"type": "percent", "measure": "revenue", "where": [{"field": "staff", "value": "Mira", **eq}],
            "compare": {"kind": "pct_vs", "where": [{"field": "staff", "value": "Nora", **eq}]}}
    assert contract["fields"]["comparison"]["state"] == "known"
    assert not any(f["state"] == "contradiction" for f in check_intent(plan, contract))


@pytest.mark.parametrize("question,correct", [
    ("Số đơn hàng đã hủy hôm qua là bao nhiêu?", {"type": "number", "measure": "status_count", "args": {"status": "cancelled"}, "period": {"kind": "yesterday"}}),
    ("Số đơn hàng trả lại hôm qua là bao nhiêu?", {"type": "number", "measure": "status_count", "args": {"status": "returned"}, "period": {"kind": "yesterday"}}),
    ("Số đơn hàng đang giao hôm qua là bao nhiêu?", {"type": "number", "measure": "status_count", "args": {"status": "shipping"}, "period": {"kind": "yesterday"}}),
    ("Doanh thu trên mỗi đơn hàng tháng này là bao nhiêu?", {"type": "number", "measure": "avg_order_value", "period": {"kind": "this_month"}}),
    ("Doanh thu mỗi đơn hàng tháng này là bao nhiêu?", {"type": "number", "measure": "avg_order_value", "period": {"kind": "this_month"}}),
])
def test_status_and_per_order_modifiers_do_not_establish_unmodified_metric(question, correct):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["measure"]["state"] == "unknown"
    assert not any(f["state"] == "contradiction" for f in check_intent(correct, contract))
