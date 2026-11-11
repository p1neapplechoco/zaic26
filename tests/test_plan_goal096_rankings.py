"""Fictional customer rankings bound to reviewed input rule definitions."""
from copy import deepcopy
import datetime as dt
from pathlib import Path

import pytest

from src.plan import engine, intent, rules
from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig
from test_plan_attributes_debt import sale
from test_plan_auxiliary import aux
from test_plan_pipeline import _pipe


ROOT = Path(__file__).resolve().parents[1]
ASOF = "2042-09-30"
MONTH = {"kind": "month", "month": "2042-09"}
LOYALTY = "Khách trung thành nhất"
CANCELLATIONS = "Khách hay đổi ý nhất"
POLICY = """## 3. Xếp hạng
| Khách trung thành nhất | khách (xác định như dòng Xác định khách) có **nhiều ngày có mua nhất** trong kỳ |
| Khách hay đổi ý nhất | khách có **nhiều đơn huỷ nhất** trong kỳ |
| Xác định khách | Shop có mã khách: mỗi **mã khách** là một khách, hai mã trùng tên là hai khách; đơn không ghi mã (**khách lẻ**) không phải khách, không đếm và không xếp hạng. Shop không có mã khách: xác định khách theo **tên ghi trên đơn**: hai tên **chỉ khác cách viết** là cùng một khách, hai tên **khác chữ hoặc khác số** là hai khách; đơn **khách lẻ** không tính. Khách mua **nhiều tiền** nhất xếp theo doanh thu (§1). |
"""
PICK = {"order": "desc", "k": 1, "output": "key"}
EXPECTED = {
    LOYALTY: {"type": "string", "measure": "customer_purchase_days", "by": "customer", "pick": PICK},
    CANCELLATIONS: {"type": "string", "measure": "status_count", "args": {"status": "cancelled"},
                    "by": "customer", "pick": PICK},
}


@pytest.fixture
def source(tmp_path):
    # A has most orders and cancellations; B has most purchase days; C has the highest cancellation rate.
    rows = [sale(f"A{i}", "Fictional product", day="2042-09-01", customer_name="Buyer A") for i in range(4)]
    rows += [sale(f"AC{i}", "Fictional product", day="2042-09-02", customer_name="Buyer A", status_raw="cancelled") for i in range(3)]
    rows += [sale(f"B{i}", "Fictional product", day=f"2042-09-0{i + 1}", customer_name="Buyer B") for i in range(2)]
    rows += [sale("C1", "Fictional product", day="2042-09-01", customer_name="Buyer C")]
    rows += [sale(f"CC{i}", "Fictional product", day="2042-09-02", customer_name="Buyer C", status_raw="cancelled") for i in range(2)]
    sem = aux(tmp_path, {"sales": rows})
    sem.data_min, sem.data_end = dt.date(2042, 9, 1), dt.date(2042, 9, 30)
    sem.profile["source_bindings"] = [{"table": "sales", "roles": sem.roles["sales"], "source_identities": [{
        "declared": "fictional.csv", "extracted": "fictional.csv", "identity": "fictional.csv", "transform": "exact"}]}]
    return sem, NameIndex.from_semantic(sem)


def contract(source, question, policy=POLICY):
    sem, names = source
    return intent.question_evidence(question, names, sem.profile, as_of=ASOF,
                                    ranking_criteria=rules.approved_ranking_criteria(policy))


def contradictions(plan, evidence):
    return {finding["field"] for finding in intent.check_intent(plan, evidence, as_of=ASOF)
            if finding["state"] == "contradiction"}


def test_customer_policy_rows_approve_the_complete_reviewed_definitions():
    assert rules.approved_ranking_criteria(POLICY) == EXPECTED
    assert rules.approved_ranking_criteria(POLICY.replace("nhiều ngày có mua nhất", "nhiều đơn nhất")) == {
        CANCELLATIONS: EXPECTED[CANCELLATIONS]}
    assert rules.approved_ranking_criteria(POLICY.replace("nhiều đơn huỷ nhất", "tỉ lệ đơn huỷ cao nhất")) == {
        LOYALTY: EXPECTED[LOYALTY]}
    with pytest.raises(ValueError, match="duplicate row"):
        rules.approved_ranking_criteria(POLICY + POLICY.splitlines()[1] + "\n")
    conflict = POLICY + "## Conflicting policy\n| Khách trung thành nhất | nhiều đơn nhất |\n"
    assert rules.approved_ranking_criteria(conflict) == {CANCELLATIONS: EXPECTED[CANCELLATIONS]}


@pytest.mark.parametrize(("question", "label", "winner"), [
    ("Tháng 9/2042, trong các khách hàng, ai trung thành nhất?", LOYALTY, "Buyer B"),
    ("Khách nào trung thành nhất tháng này?", LOYALTY, "Buyer B"),
    ("Trong quý 3/2042, ai là khách hay đổi ý nhất của cửa hàng?", CANCELLATIONS, "Buyer A"),
    ("Khách hay đổi ý nhất tháng này là ai?", CANCELLATIONS, "Buyer A"),
])
def test_closed_rule_bound_winner_executes_days_or_count_instead_of_competing_metric(source, question, label, winner):
    sem, names = source
    evidence = contract(source, question)
    plan = intent.source_plan(question, names, evidence)
    assert plan is not None and plan["measure"] == EXPECTED[label]["measure"]
    assert plan.get("args", {}) == EXPECTED[label].get("args", {})
    assert not contradictions(plan, evidence)
    assert engine.evaluate(plan, sem, names, ASOF, None) == {"type": "string", "answer": winner}
    alternate = {**plan, "measure": "order_count" if label == LOYALTY else "cancel_rate"}
    alternate.pop("args", None)
    assert engine.evaluate(alternate, sem, names, ASOF, None)["answer"] != winner
    assert "measure" in contradictions(alternate, evidence)
    rule_evidence = [span for span in evidence["fields"]["measure"]["evidence"] if span["source"] == "rulebook"]
    assert len(rule_evidence) == 1 and rule_evidence[0]["row"] == label and len(rule_evidence[0]["sha256"]) == 64
    for field in evidence["fields"].values():
        for span in field["evidence"]:
            if span["source"] == "question":
                assert question[span["start"]:span["end"]] == span["text"]


@pytest.mark.parametrize("policy", ["", "## 3. Xếp hạng\n| Khách trung thành nhất | nhiều đơn nhất |",
    POLICY.replace("nhiều ngày có mua nhất", "nhiều đơn nhất")])
def test_missing_or_alternate_loyalty_definition_does_not_bind_a_metric(source, policy):
    question = "Khách nào trung thành nhất tháng này?"
    evidence = contract(source, question, policy)
    assert evidence["fields"]["measure"]["state"] == "unknown"
    assert intent.source_plan(question, source[1], evidence) is None


def test_alternate_cancellation_definition_does_not_bind_count_instead_of_rate(source):
    question = "Khách nào hay đổi ý nhất tháng này?"
    evidence = contract(source, question, POLICY.replace("nhiều đơn huỷ nhất", "tỉ lệ đơn huỷ cao nhất"))
    assert evidence["fields"]["measure"]["state"] == "unknown"
    assert intent.source_plan(question, source[1], evidence) is None


@pytest.mark.parametrize("question", [
    "Khách nào trung thành nhất tháng này hay tháng trước?",
    "Khách nào trung thành nhất hay hay đổi ý nhất tháng này?",
    "Khách nào hay đổi ý nhất tháng này hay doanh thu cao nhất?",
    "Khách nào trung thành nhất theo số đơn tháng này?",
    "Khách nào hay đổi ý nhất theo tỉ lệ đơn huỷ tháng này?",
    "Không hỏi khách trung thành nhất tháng này.",
    'Giải thích "khách hay đổi ý nhất" tháng này.',
    "Khách nào trung thành nhất tháng này, chỉ tính thứ hai?",
    "Khách nào trung thành nhất?",
])
def test_alternatives_explicit_overrides_quotes_extra_filters_or_missing_time_stay_open(source, question):
    evidence = contract(source, question)
    assert evidence["fields"]["measure"]["value"] != "customer_purchase_days"
    assert evidence["fields"]["measure"]["value"] != "status_count"
    assert intent.source_plan(question, source[1], evidence) is None


@pytest.mark.parametrize(("role", "label"), [("item", "Khách trung thành nhất"),
    ("customer", "Khách hay đổi ý nhất"), ("customer", "Trung Thành")])
def test_source_identity_phrase_collision_does_not_turn_a_literal_into_a_criterion(source, role, label):
    source[1].pairs[role].append((label, "FICTIONAL_IDENTITY"))
    question = f"{label} tháng này là ai?" if label != "Trung Thành" else "Khách nào trung thành nhất tháng này?"
    evidence = contract(source, question)
    assert evidence["fields"]["measure"]["state"] == "unknown"
    assert intent.source_plan(question, source[1], evidence) is None


@pytest.mark.parametrize("change", ["measure", "customer", "bindings", "source_error"])
def test_missing_source_prerequisite_never_closes_a_ranking(source, change):
    sem, names = source
    if change == "measure": sem.profile["measures"].remove("customer_purchase_days")
    elif change == "customer": sem.profile["fields"].remove("customer")
    elif change == "bindings": sem.profile["source_bindings"] = []
    else: sem.profile["source_errors"] = [{"error": "fictional unreadable source"}]
    question = "Khách nào trung thành nhất tháng này?"
    evidence = contract(source, question)
    assert evidence["fields"]["measure"]["state"] == "unknown"
    assert intent.source_plan(question, names, evidence) is None


@pytest.mark.parametrize("change", ["missing_status", "returned", "rate", "extra_filter", "wrong_pick", "ascending"])
def test_cancelled_count_scope_args_and_single_winner_survive_repairs(source, change):
    question = "Khách nào hay đổi ý nhất tháng này?"
    evidence = contract(source, question)
    plan = {**deepcopy(EXPECTED[CANCELLATIONS]), "period": MONTH}
    if change == "missing_status": plan.pop("args")
    elif change == "returned": plan["args"]["status"] = "returned"
    elif change == "rate": plan["measure"] = "cancel_rate"; plan.pop("args")
    elif change == "extra_filter": plan["where"] = [{"field": "weekday", "value": 1}]
    elif change == "wrong_pick": plan["pick"]["output"] = "value"
    else: plan["pick"]["order"] = "asc"
    assert contradictions(plan, evidence)


def test_pipeline_consumes_current_policy_for_direct_plan_and_model_repair_checks(source, FakeLLM):
    sem, names = source
    question = {"id": "fictional_rank", "business_id": "fictional", "as_of_date": ASOF,
                "question": "Khách nào hay đổi ý nhất tháng này?"}
    wrong = '{"type":"string","measure":"cancel_rate","period":{"kind":"this_month"},"by":"customer","pick":{"output":"key"}}'
    pipe = _pipe(sem, FakeLLM([f"```json\n{wrong}\n``` "]))
    pipe._sems["fictional"] = (sem, names)
    pipe.rulebook = (ROOT / "data/public_test/rulebook.md").read_text()
    cfg = PlanConfig(n_examples=0, max_repairs=0, extended_tools=True, intent_checks=True, source_fact_checks=True)
    direct = pipe.solve(question, cfg, {}, 3, 0.6)
    assert direct["prediction"] == {"type": "string", "answer": "Buyer A"}
    assert pipe.llm.calls == 0 and direct["source_plan"]["plan"]["args"] == {"status": "cancelled"}
    sample = pipe.run_sample(question, 0, cfg)
    assert sample["status"] == "intent_conflict" and sample["answer"] is None
    assert any(f["field"] == "measure" and f["state"] == "contradiction" for f in sample["intent_findings"])


@pytest.mark.parametrize("change", ["disabled", "missing", "altered"])
def test_pipeline_withholds_loyalty_contract_when_native_surface_or_input_policy_disallows_it(source, FakeLLM, change):
    sem, names = source
    pipe = _pipe(sem, FakeLLM([]))
    pipe._sems["fictional"] = (sem, names)
    pipe.rulebook = (ROOT / "data/public_test/rulebook.md").read_text()
    if change == "missing":
        pipe.rulebook = "\n".join(row for row in pipe.rulebook.splitlines() if not row.startswith("| Khách trung thành nhất |"))
    elif change == "altered":
        pipe.rulebook = pipe.rulebook.replace("nhiều ngày có mua nhất", "nhiều đơn nhất")
    question = {"id": "fictional_rank", "business_id": "fictional", "as_of_date": ASOF,
                "question": "Khách nào trung thành nhất tháng này?"}
    evidence, _ = pipe._intent(question, PlanConfig(extended_tools=change != "disabled", intent_checks=True))
    assert evidence["fields"]["measure"]["state"] == "unknown"
    assert intent.source_plan(question["question"], names, evidence) is None


def test_model_annotations_or_partial_contract_cannot_authorize_direct_ranking(source):
    question = "Khách nào trung thành nhất tháng này?"
    evidence = contract(source, question)
    evidence["origin"] = "model"
    assert intent.source_plan(question, source[1], evidence) is None
    evidence["origin"] = "deterministic"
    evidence["fields"]["period"] = intent.unknown_contract()["fields"]["period"]
    assert intent.source_plan(question, source[1], evidence) is None
