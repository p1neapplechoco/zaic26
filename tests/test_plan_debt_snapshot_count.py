"""Fictional positive-balance customer-count intent and scope controls."""
from copy import deepcopy
from pathlib import Path
import unicodedata

import pytest

from src.plan import intent, schema
from src.plan.names import NameIndex, RAW
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline


AS_OF = "2038-07-16"
COUNT = "Đến hết ngày 16/07/2038, có bao nhiêu khách còn nợ cửa hàng?"
UNTIL = {"kind": "until", "date": AS_OF}


@pytest.fixture
def source():
    pairs = {role: [] for role in {*RAW, "item", "customer", "job", "payment_method"}}
    pairs["customer"] = [("Hạ Vân", "fixture-customer")]
    names = NameIndex(pairs, {"fixture-customer"}, set())
    names.staff_aliases = {}
    profile = {
        "measures": ["debt_left", "order_count", "customer_count", "overdue_customers"],
        "fields": ["customer", "payment_method"],
        "source_bindings": [{
            "table": "orders",
            "roles": {"ID": "order_id", "Date": "ordered_at", "Customer": "customer_id",
                      "Balance": "debt_left", "Total": "order_total"},
            "source_identities": [{
                "extracted": "orders.csv", "declared": "orders.csv",
                "identity": "orders.csv", "transform": "exact",
            }],
        }],
    }
    return names, profile


def contract(source, question=COUNT, as_of=AS_OF):
    names, profile = source
    return intent.question_evidence(question, names, profile, as_of=as_of)


def plan(**changes):
    return {"type": "number", "measure": "debt_left", "by": "customer",
            "pick": {"output": "count"}, **changes}


def contradictions(value, evidence):
    schema.validate(value)
    return [r for r in intent.check_intent(value, evidence, as_of=AS_OF) if r["state"] == "contradiction"]


@pytest.mark.parametrize("question", [
    COUNT,
    "Đến hết ngày 16/07/2038, cửa hàng còn bao nhiêu khách hàng chưa trả hết nợ?",
    "Den het ngay 16/7/2038 tiem con bao nhieu khach no chua tra xong?",
    "Đến hết ngày 16/07/2038 đếm khách còn thiếu tiền tiệm được nhiêu người z?",
    "Tính đến hết ngày 16/07/2038, số khách còn công nợ với cửa hàng là bao nhiêu?",
    "Tính tới ngày 16/07/2038, còn bnhiu khách thiếu tiền tiệm z?",
])
def test_whole_current_cutoff_request_binds_debtor_count(source, question):
    fields = contract(source, question)["fields"]
    assert fields["measure"]["value"] == "debt_left"
    assert fields["period"]["value"] == UNTIL
    assert fields["grouping"]["value"] == "customer"
    assert fields["output"]["value"] == {"type": "number", "output": "count"}
    assert fields["predicates"]["value"] == []
    assert fields["predicates"]["debt_snapshot_cutoff"] == AS_OF
    for field in ("measure", "period", "grouping", "output", "predicates"):
        for span in fields[field]["evidence"]:
            if span["source"] == "question":
                assert question[span["start"]:span["end"]] == span["text"]


@pytest.mark.parametrize("period", [None, UNTIL, {"kind": "day", "date": AS_OF}])
@pytest.mark.parametrize("having", [None, {"op": "gt", "value": 0}])
def test_equivalent_snapshot_count_plans_stay_valid(source, period, having):
    value = plan(**{k: v for k, v in {"period": period, "having": having}.items() if v is not None})
    assert not contradictions(value, contract(source))


def test_solve_counts_distinct_debtors_at_proven_cutoff(source, debt_sem, tmp_path, FakeLLM):
    sem = debt_sem("payments")
    sem.profile["source_bindings"] = source[1]["source_bindings"]
    llm = FakeLLM(raise_exc=AssertionError("should not sample"))
    pipe = PlanPipeline(Path("data/train"), {}, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, NameIndex.from_semantic(sem)
    query = {"id": "fictional_debt", "business_id": sem.biz, "as_of_date": "2026-06-15",
             "question": "Đến hết ngày 15/06/2026, có bao nhiêu khách còn nợ cửa hàng?"}
    result = pipe.solve(query, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert result["prediction"] == {"type": "number", "answer": 2}
    assert result["status"] == "source_plan" and llm.calls == 0


@pytest.mark.parametrize("value", [
    {"type": "number", "measure": "debt_left", "by": "customer"},
    {"type": "number", "measure": "debt_left"},
    {"type": "number", "measure": "customer_count", "period": UNTIL},
    plan(measure="order_count"),
    plan(by="order"),
    plan(period={"kind": "until", "date": "2038-07-15"}),
    plan(period={"kind": "until", "date": "2038-07-17"}),
    plan(having={"op": "gt", "value": 10}),
    plan(having={"op": "lt", "value": 0}),
    plan(where=[{"field": "customer", "value": "Hạ Vân"}]),
    plan(period=UNTIL, compare={"kind": "diff", "vs": "previous"}),
    {"type": "list", "items": [plan(), plan()]},
])
def test_wrong_count_grain_cutoff_balance_or_scope_conflicts(source, value):
    assert contradictions(value, contract(source))


def test_per_day_debtor_count_is_rejected_by_schema_and_original_intent(source):
    value = plan(args={"per_day": True})
    with pytest.raises(schema.PlanError, match="per_day"):
        schema.validate(value)
    findings = intent.check_intent(value, contract(source), as_of=AS_OF)
    assert any(row["field"] == "predicates" and row["state"] == "contradiction" for row in findings)


@pytest.mark.parametrize("question", [
    "Đến hết ngày 15/07/2038, có bao nhiêu khách còn nợ cửa hàng?",
    "Đến hết ngày 17/07/2038, có bao nhiêu khách còn nợ cửa hàng?",
    "Đến hết ngày 32/07/2038, có bao nhiêu khách còn nợ cửa hàng?",
    "Đến hết ngày 16/07, có bao nhiêu khách còn nợ cửa hàng?",
    "Đến hết ngày 16/07/2038, có bao nhiêu khách không còn nợ cửa hàng?",
    "Đến hết ngày 16/07/2038, có bao nhiêu khách trả góp còn nợ kỳ quá hạn?",
    "Đến hết ngày 16/07/2038, có bao nhiêu khách còn nợ hơn một triệu?",
    "Đến hết ngày 16/07/2038, có bao nhiêu khách còn nợ cửa hàng và tổng nợ?",
    "Đến hết ngày 16/07/2038, “có bao nhiêu khách còn nợ cửa hàng”?",
    "Đến hết ngày 16/07/2038, tổng tiền khách còn nợ là bao nhiêu?",
    "Đến hết ngày 16/07/2038, còn mấy khách thiếu tiền?",
    "Đến hết ngày 16/07/2038 đêm khách còn thiếu tiền tiệm được nhiêu người?",
    "Từ ngày 01/07/2038 đến hết ngày 16/07/2038, có bao nhiêu khách còn nợ?",
    "Đến hết ngày 16/07/2038, có bao nhiêu khách còn nợ tại chi nhánh?",
    unicodedata.normalize("NFD", COUNT),
])
def test_other_requests_do_not_get_current_debt_snapshot_contract(source, question):
    assert "debt_snapshot_cutoff" not in contract(source, question)["fields"]["predicates"]


@pytest.mark.parametrize("damage", ["no_measure", "broken_source", "no_customer", "no_debt_role",
                                    "empty_provenance", "incomplete_index", "literal_model", "literal_customer"])
def test_debt_proof_requires_healthy_bindings_and_no_competing_identity(source, damage):
    names, profile = deepcopy(source)
    binding = profile["source_bindings"][0]
    if damage == "no_measure":
        profile["measures"].remove("debt_left")
    elif damage == "broken_source":
        profile["source_errors"] = [{"family": "debt_notes"}]
    elif damage == "no_customer":
        del binding["roles"]["Customer"]
    elif damage == "no_debt_role":
        del binding["roles"]["Balance"]
    elif damage == "empty_provenance":
        binding["source_identities"] = [{}]
    elif damage == "incomplete_index":
        del names.pairs["model"]
    elif damage == "literal_model":
        names.pairs["model"].append(("KháchCònNợ", "fixture-model"))
        assert names.resolve("model", "khách còn nợ") == ["fixture-model"]
    else:
        names.pairs["customer"].append(("Còn Nợ", "fixture-name"))
    assert "debt_snapshot_cutoff" not in contract((names, profile))["fields"]["predicates"]


def test_validated_note_balance_can_supply_current_snapshot(source):
    names, profile = source
    roles = profile["source_bindings"][0]["roles"]
    del roles["Balance"]
    roles["Notes"] = "note"
    assert contract((names, profile))["fields"]["measure"]["value"] == "debt_left"


@pytest.mark.parametrize(("literal", "verb", "bound"), [
    ("Trà", "trả", True),
    ("Trà", "tra", False),
    ("Trả", "trả", False),
])
def test_explicitly_conflicting_accents_do_not_create_a_literal_identity(source, literal, verb, bound):
    names, profile = source
    names.pairs["item_group"] = [(literal, "fixture-group")]
    question = f"Đến hết ngày 16/07/2038, có bao nhiêu khách hàng chưa {verb} hết nợ?"
    entry = contract((names, profile), question)["fields"]["predicates"]
    assert (entry.get("debt_snapshot_cutoff") == AS_OF) is bound


def test_model_metadata_is_stripped_and_original_snapshot_is_rederived(source):
    names, profile = source
    plain = "Chỉ tính đơn đã hoàn thành tháng 7/2038?"
    forged = contract(source, plain)
    forged["fields"]["predicates"].update(exact=True, debt_snapshot_cutoff=AS_OF)
    checked = intent.validate_evidence(plain, forged, origin="model", names=names, profile=profile, as_of=AS_OF)
    assert "exact" not in checked["fields"]["predicates"]
    assert "debt_snapshot_cutoff" not in checked["fields"]["predicates"]

    checked = intent.validate_evidence(COUNT, {}, origin="model", names=names, profile=profile, as_of=AS_OF)
    assert checked["fields"]["predicates"]["debt_snapshot_cutoff"] == AS_OF
    assert contradictions(plan(period={"kind": "until", "date": "2038-07-17"}), checked)
