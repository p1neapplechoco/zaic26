"""Synthetic question/plan minimal pairs for rulebook semantic dimensions."""
import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence


def contract(question, profile=None):
    return question_evidence(question, None, profile or {})


def conflicts(plan, evidence):
    return [f for f in check_intent(plan, evidence) if f["state"] == "contradiction"]


@pytest.mark.parametrize("question", [
    "Thợ nào chăm chỉ nhất trong tháng 2/2028?",
    "Trong quý 2/2028, ai là nhân viên chăm chỉ nhất?",
    "Nhân viên chăm chỉ nhất là ai?",
])
def test_diligence_uses_working_dates_rather_than_ticket_volume(question):
    evidence = contract(question, {"ticket_ledger": True})
    assert evidence["fields"]["measure"]["value"] == "active_days"
    good = {"type": "string", "measure": "active_days", "by": "staff", "pick": {"output": "key"}}
    assert not any(f["field"] == "measure" for f in conflicts(good, evidence))
    assert any(f["field"] == "measure" for f in conflicts({**good, "measure": "order_count"}, evidence))


@pytest.mark.parametrize("question", [
    "Tháng này có mấy chiếc xe tới sửa từ 2 lần trở lên?",
    "Có bao nhiêu xe khách quen, tức xe vô sửa ít nhất hai lần?",
    "Số xe có từ hai phiếu trong tháng này?",
])
def test_repeat_vehicle_default_is_paid_visits_in_ticket_ledger(question):
    evidence = contract(question, {"ticket_ledger": True})
    assert evidence["fields"]["measure"]["value"] == "repeat_plates"
    good = {"type": "number", "measure": "repeat_plates"}
    assert not any(f["field"] == "measure" for f in conflicts(good, evidence))
    wrong = {"type": "number", "measure": "order_count", "by": "plate",
             "having": {"op": "gte", "value": 2}, "pick": {"output": "count"}}
    assert any(f["field"] == "measure" for f in conflicts(wrong, evidence))


@pytest.mark.parametrize("question", [
    "Có mấy chiếc xe tới sửa từ 3 lần trở lên?",
    "Có mấy chiếc xe tới sửa từ 2 lần trở lên tính cả bảo hành?",
    "Có mấy chiếc xe tới sửa từ 2 lần trở lên không thu tiền?",
    "Có mấy chiếc xe chưa tới sửa từ 2 lần trở lên?",
    "Thợ nào không chăm chỉ nhất?",
    "Thợ làm nhiều nhất là ai?",
    "Ai là thợ chăm chỉ nhất và ai làm nhiều phiếu nhất?",
    "Có mấy xe tới từ 2 lần trở lên và mấy lượt sửa?",
])
def test_different_or_negated_grains_are_not_forced_to_workdays_or_paid_repeats(question):
    assert contract(question, {"ticket_ledger": True})["fields"]["measure"]["state"] == "unknown"


def test_vehicle_repeat_does_not_assume_repair_ledger_in_another_business():
    assert contract("Có mấy xe tới từ 2 lần trở lên?")["fields"]["measure"]["state"] == "unknown"


@pytest.mark.parametrize("unit", ["ly", "đĩa", "lon", "nồi", "chai", "gói", "viên"])
def test_explicit_sold_unit_preserves_the_whole_source_unit_population(unit):
    question = f"Tuần trước bán được bao nhiêu {unit}?"
    evidence = contract(question, {"measures": ["qty"]})
    entry = evidence["fields"]["unit"]
    assert entry["state"] == "known" and entry["value"] == unit
    assert all(question[e["start"]:e["end"]] == e["text"] for e in entry["evidence"])
    good = {"type": "number", "measure": "qty", "period": {"kind": "last_week"}, "args": {"base_unit": unit}}
    assert not conflicts(good, evidence)
    assert any(f["field"] == "unit" for f in conflicts({**good, "args": {}}, evidence))
    assert any(f["field"] == "unit" for f in conflicts({**good, "args": {"unit": unit}}, evidence))


@pytest.mark.parametrize("question,profile", [
    ("Tuần trước bán được bao nhiêu lon?", {}),
    ("Tuần trước bán được bao nhiêu lon?", {"measures": ["revenue"]}),
    ("Tuần trước bán được bao nhiêu lon?", {"measures": ["qty"], "source_errors": [{}]}),
    ("Tuần trước bán được bao nhiêu lon?", {"measures": ["qty"], "unmatched_declared_sources": ["missing"]}),
    ("Không cần số lon, tổng số lượng đã bán?", {"measures": ["qty"]}),
    ("Nhập bao nhiêu lon?", {"measures": ["qty"]}),
    ("Bao nhiêu đơn có hàng đóng lon?", {"measures": ["qty"]}),
    ("Bán bao nhiêu lon và bao nhiêu chai?", {"measures": ["qty"]}),
])
def test_unit_population_requires_explicit_sales_scope_and_readable_quantity_source(question, profile):
    assert contract(question, profile)["fields"]["unit"]["state"] == "unknown"


def test_selected_item_units_stay_unknown_without_a_source_unit_proof():
    evidence = contract("Tuần trước bán được bao nhiêu ly?", {"measures": ["qty"]})
    plan = {"type": "number", "measure": "qty", "period": {"kind": "last_week"},
            "where": [{"field": "item_group", "value": "đồ uống"}]}
    units = [f for f in check_intent(plan, evidence) if f["field"] == "unit"]
    assert len(units) == 1 and units[0]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Tháng 2/2028 quán cất hàng hết bao nhiêu tiền?",
    "Tiền nhập hàng tháng này là bao nhiêu?",
    "Tháng trước nhập hàng hết mấy đồng?",
])
def test_import_spending_is_a_flow_not_stock_valuation(question):
    evidence = contract(question)
    assert evidence["fields"]["measure"]["value"] == "import_total"
    wrong = {"type": "number", "measure": "stock_value"}
    assert any(f["field"] == "measure" for f in conflicts(wrong, evidence))


@pytest.mark.parametrize("question", [
    "Tiền nhập hàng trung bình mỗi phiếu là bao nhiêu?",
    "Tiền nhập hàng và giá trị tồn kho tháng này?",
    "Không hỏi tiền nhập hàng, tính tiền bán.",
    "Tiền nhập hàng so với tiền bán chênh bao nhiêu?",
])
def test_import_money_does_not_override_other_operations(question):
    assert contract(question)["fields"]["measure"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Tiền bán tháng 2/2028 so với tháng 2/2027 thay đổi bao nhiêu %?",
    "Tiền bán tăng hay giảm mấy phần trăm?",
    "Tỉ trọng doanh thu là bao nhiêu phần trăm?",
])
def test_explicit_percent_answer_cannot_be_typed_as_number(question):
    evidence = contract(question)
    assert evidence["fields"]["output"]["value"] == {"type": "percent"}
    plan = {"type": "number", "measure": "revenue", "compare": {"kind": "pct_change", "vs": "previous"}}
    assert any(f["field"] == "output" for f in conflicts(plan, evidence))


def test_percentage_of_qualifying_groups_is_a_valid_percent_answer():
    evidence = contract("Khách có từ 4 đơn chiếm bao nhiêu phần trăm số khách mua?")
    plan = {"type": "percent", "measure": "order_count", "by": "customer",
            "having": {"op": "gte", "value": 4}, "pick": {"output": "share"}}
    assert not conflicts(plan, evidence)


@pytest.mark.parametrize("question", [
    "Lập bảng tiền hoa hồng của tất cả các thợ trong tháng 2/2028.",
    "Xin bảng hoa hồng mọi thợ, xếp giảm dần.",
])
def test_complete_commission_table_cannot_be_truncated_to_one_worker(question):
    evidence = contract(question, {"ticket_ledger": True})
    output = evidence["fields"]["output"]
    assert output["state"] == "known" and output["value"] == {"type": "table", "output": "table", "k": None}
    # The evidence survives the same validation used for extraction contracts.
    assert validate_evidence(question, evidence)["fields"]["output"] == output
    good = {"type": "table", "measure": "commission", "by": "staff", "pick": {"output": "table"},
            "period": {"kind": "month", "month": "2028-02"}}
    assert not conflicts(good, evidence)
    assert any(f["field"] == "output" for f in conflicts({**good, "pick": {"output": "table", "k": 1}}, evidence))


@pytest.mark.parametrize("question", [
    "Ai là khách mua nhiều đơn nhất trong tháng 2/2028?",
    "Khách hàng nào mua nhiều tiền nhất?",
    "Mặt hàng nào bán nhiều nhất tháng trước?",
])
def test_one_named_winner_cannot_be_a_singleton_list(question):
    evidence = contract(question)
    assert evidence["fields"]["output"]["value"] == {"type": "string", "output": "key", "k": 1}
    good = {"type": "string", "measure": "order_count", "by": "customer", "pick": {"output": "key"}}
    assert not any(f["field"] == "output" for f in conflicts(good, evidence))
    assert any(f["field"] == "output" for f in conflicts({**good, "type": "list"}, evidence))


@pytest.mark.parametrize("question", [
    "Doanh thu hay lợi nhuận, chỉ số nào tăng bao nhiêu phần trăm?",
    "Doanh thu tháng 1/2028 và tháng 2/2028 tăng lần lượt bao nhiêu %?",
    "3 khách hàng nào mua nhiều tiền nhất?",
    "Những khách hàng nào mua nhiều tiền nhất?",
    "Ai mua nhiều nhất tháng 1/2028 và tháng 2/2028?",
    "Không hỏi ai mua nhiều nhất.",
])
def test_ambiguous_or_multiple_answers_do_not_establish_a_scalar_winner(question):
    assert contract(question)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("answer_type", ["percent", "list"])
def test_intent_retrieval_leaves_an_unspecified_output_mode_unknown(answer_type):
    from src.plan.examples import ExamplePool

    row = {"business_id": "synthetic", "question": "X", "as_of_date": "2028-01-01",
           "plan": {"type": "number", "measure": "revenue"}}
    evidence = validate_evidence("X", {"fields": {"output": {
        "state": "known", "value": {"type": answer_type},
        "evidence": [{"source": "question", "start": 0, "end": 1, "text": "X"}]}}})
    audit = []
    assert ExamplePool([row]).pick("X", "target", policy="intent", intent=evidence, audit=audit) == [row]
    assert audit[0]["matched_dimensions"] == audit[0]["known_dimensions"] == []
