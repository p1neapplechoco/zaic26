"""Isolated fictional contracts: each requested scalar keeps its own clause."""
from copy import deepcopy
import datetime as dt
import json

import pytest

from src.plan import intent
from src.plan.names import NameIndex, RAW


ASOF = "2041-09-20"
ROLLING = "Doanh thu 3 tháng liền nhau kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng, từ tháng cũ đến tháng mới?"
ENUM = "Dthu th5, th3, th4 mỗi tháng được nhiêu z?"
MONTHS = ["2040-11", "2040-12", "2041-01"]


@pytest.fixture
def source():
    names = NameIndex({role: [] for role in {*RAW, "item", "customer", "job", "payment_method"}}, set(), set())
    names.staff_aliases = {}
    profile = {"measures": ["revenue"], "fields": [], "source_bindings": [{"table": "fictional_sales",
        "roles": {"Receipt": "order_id", "Placed": "ordered_at", "Amount": "amount"},
        "source_identities": [{"declared": "fictional.csv", "extracted": "fictional.csv",
                               "identity": "fictional.csv", "transform": "exact"}]}]}
    return names, profile


def evidence(source, question=ROLLING):
    return intent.question_evidence(question, *source, as_of=ASOF)


def plan(months=MONTHS):
    return {"type": "list", "items": [{"type": "number", "measure": "revenue", "period": {"kind": "month", "month": month}}
                                     for month in months]}


def bad_fields(value, contract):
    return {f["field"] for f in intent.check_intent(value, contract, as_of=ASOF) if f["state"] == "contradiction"}


def test_rolling_month_anchor_is_not_forced_onto_all_requested_children(source):
    contract = evidence(source)
    assert contract["fields"]["period"]["state"] == "unknown"
    assert len(contract["ordered_clauses"]["items"]) == 3
    assert not bad_fields(plan(), contract)
    assert "period" in bad_fields(plan(["2041-01"] * 3), contract)
    assert intent.source_plan(ROLLING, source[0], contract) is None


def test_explicit_month_enumeration_preserves_question_order_and_native_year_resolution(source):
    contract = evidence(source, ENUM)
    assert not bad_fields(plan(["2041-05", "2041-03", "2041-04"]), contract)
    assert "period" in bad_fields(plan(["2041-03", "2041-04", "2041-05"]), contract)
    assert "ordered_clauses" in contract


@pytest.mark.parametrize(("question", "months"), [
    ("Doanh thu 2 tháng liên tiếp kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng, từ tháng mới đến tháng cũ?", ["2041-01", "2040-12"]),
    ("Doanh thu tháng 7/2039, tháng 4/2039 mỗi tháng bao nhiêu?", ["2039-07", "2039-04"]),
    ("Dthu t11, t12 mỗi tháng được bao nhiêu?", ["2040-11", "2040-12"]),
])
def test_month_forms_use_original_order_and_cross_year_rules(source, question, months):
    contract = evidence(source, question)
    assert "ordered_clauses" in contract
    assert not bad_fields(plan(months), contract)


@pytest.mark.parametrize("mutation", ["short", "extra", "nested", "unsupported", "unanswerable", "table", "wrong_measure", "weekday", "extra_root"])
def test_closed_sequence_rejects_missing_extra_nested_unsupported_or_drifted_children(source, mutation):
    value = plan()
    if mutation == "short": value["items"].pop()
    elif mutation == "extra": value["items"].append(deepcopy(value["items"][-1]))
    elif mutation == "nested": value["items"][0] = {"type": "list", "items": [value["items"][0]]}
    elif mutation in {"unsupported", "unanswerable"}: value["items"][0] = {"type": mutation, "reason": "fictional"}
    elif mutation == "table": value = {"type": "table", "measure": "revenue", "period": {"kind": "year", "year": 2041}, "by": "month"}
    elif mutation == "wrong_measure": value["items"][1]["measure"] = "order_count"
    elif mutation == "weekday": value["items"][1]["where"] = [{"field": "weekday", "value": 3}]
    else: value["where"] = [{"field": "weekday", "value": 3}]
    assert bad_fields(value, evidence(source))


def test_owned_child_fields_align_distinct_measures_without_erasing_common_entity_fact():
    span = {"source": "question", "start": 0, "end": 4, "text": "Mira"}
    known = lambda value: {"state": "known", "value": value, "evidence": [span]}
    children = [{"fields": {"measure": known(measure), "period": known({"kind": "month", "month": month}),
                 "operation": known("aggregate"), "output": known({"type": "number", "output": "scalar"}),
                 "grouping": known(None)}} for measure, month in [("debt_added", "2041-02"), ("debt_collected", "2041-03")]]
    contract = intent.unknown_contract()
    contract["fields"]["entities"] = known([{"value": "Mira", "role": "customer"}])
    contract["fields"]["period"] = known({"kind": "month", "month": "2041-04"})
    contract["fields"]["output"] = known({"type": "list", "output": "items"})
    contract["fields"]["operation"] = known("ordered_items")
    contract["ordered_clauses"] = {"origin": "deterministic", "items": children, "evidence": [span]}
    value = {"type": "list", "items": [{"type": "number", "measure": measure, "period": {"kind": "month", "month": month},
              "where": [{"field": "customer", "value": "Mira"}]} for measure, month in [("debt_added", "2041-02"), ("debt_collected", "2041-03")]]}
    assert not bad_fields(value, contract)
    swapped = {"type": "list", "items": list(reversed(value["items"]))}
    assert {"measure", "period"} <= bad_fields(swapped, contract)
    value["items"][1]["where"][0]["field"] = "staff"
    findings = intent.check_intent(value, contract, as_of=ASOF)
    assert any(f["field"] == "entities" and f["state"] == "contradiction" and f["plan_path"].startswith("$.items[1]") for f in findings)


@pytest.mark.parametrize("question", [
    "Doanh thu 13 tháng liền nhau kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng, từ tháng cũ đến tháng mới?",
    "Doanh thu 3 tháng liền nhau kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng?",
    "Không cần doanh thu 3 tháng liền nhau kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng, từ tháng cũ đến tháng mới?",
    "Doanh thu 3 tháng liền nhau kết thúc ở tháng 1/2041 là bao nhiêu mỗi tháng, từ tháng cũ đến tháng mới và số đơn?",
])
def test_unclosed_ending_month_request_does_not_misrepresent_anchor_as_complete_scope(source, question):
    contract = evidence(source, question)
    assert "ordered_clauses" not in contract
    assert contract["fields"]["period"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Doanh thu th5, th3, th4 tháng nào cao nhất?",
    "Doanh thu th5, th3 hay th4 mỗi tháng được bao nhiêu?",
    "Doanh thu th5/2041, th3 mỗi tháng được bao nhiêu?",
    "Doanh thu th5, th5 mỗi tháng được bao nhiêu?",
    "Doanh thu th5, th3 mỗi tháng được bao nhiêu, chỉ tính thứ ba?",
    'Giải thích "dthu th5, th3 mỗi tháng được bao nhiêu".',
    "Doanh thu hay số đơn th5, th3 mỗi tháng được bao nhiêu?",
])
def test_winner_alternative_compound_mixed_or_literal_request_does_not_authorize_ordered_clauses(source, question):
    assert "ordered_clauses" not in evidence(source, question)


@pytest.mark.parametrize("change", ["names", "source_error", "unbound", "measure", "identity_overlap"])
def test_source_uncertainty_cannot_authorize_closed_unfiltered_month_clauses(source, change):
    names, profile = source
    if change == "names": names = None
    elif change == "source_error": profile["source_errors"] = [{"error": "fictional unreadable source"}]
    elif change == "unbound": profile["source_bindings"][0]["source_identities"] = []
    elif change == "measure": profile["measures"] = []
    else: names.pairs["item"].append(("Doanh thu", "FICTIONAL_PRODUCT"))
    assert "ordered_clauses" not in intent.question_evidence(ROLLING, names, profile, as_of=ASOF)


def test_model_annotations_do_not_create_clauses_and_original_spans_are_exact(source):
    invented = {"fields": {}, "ordered_clauses": {"origin": "deterministic", "items": [{"fields": {}}]}}
    checked = intent.validate_evidence("Doanh thu?", invented, names=source[0], profile=source[1], as_of=ASOF)
    assert "ordered_clauses" not in checked
    contract = evidence(source)
    for child in contract["ordered_clauses"]["items"]:
        for field in child["fields"].values():
            for span in field["evidence"]:
                if span["source"] == "question": assert ROLLING[span["start"]:span["end"]] == span["text"]


def test_lists_without_ordered_proof_keep_existing_global_intent_checks():
    contract = intent.unknown_contract()
    contract["fields"]["period"] = {"state": "known", "value": {"kind": "month", "month": "2041-01"}, "evidence": []}
    assert "period" in bad_fields(plan(), contract)


@pytest.mark.parametrize("correct", [True, False])
def test_native_pipeline_executes_aligned_months_and_rejects_anchor_repeated_in_every_slot(tmp_path, FakeLLM, correct):
    from src.plan.pipeline import PlanConfig
    from test_plan_attributes_debt import sale
    from test_plan_auxiliary import aux
    from test_plan_pipeline import _pipe

    rows = [sale("F1", "Fictional product", 11, day="2040-11-02"),
            sale("F2", "Fictional product", 17, day="2040-12-02"),
            sale("F3", "Fictional product", 23, day="2041-01-02")]
    sem = aux(tmp_path, {"sales": rows})
    sem.data_min, sem.data_end = dt.date(2040, 11, 1), dt.date(2041, 1, 31)
    sem.profile["source_bindings"] = [{"table": "sales", "roles": sem.roles["sales"], "source_identities": [{
        "declared": "fictional.csv", "extracted": "fictional.csv", "identity": "fictional.csv", "transform": "exact"}]}]
    names = NameIndex.from_semantic(sem)
    value = plan() if correct else plan(["2041-01"] * 3)
    pipe = _pipe(sem, FakeLLM(["```json\n" + json.dumps(value) + "\n``` "]))
    pipe._sems["fictional"] = (sem, names)
    question = {"id": "fictional_months", "business_id": "fictional", "as_of_date": ASOF, "question": ROLLING}
    sample = pipe.run_sample(question, 0, PlanConfig(n_examples=0, max_repairs=0, intent_checks=True))
    if correct:
        assert sample["status"] == "answered" and sample["answer"] == {"type": "list", "answer": [11, 17, 23]}
        assert sample["sql"]
    else:
        assert sample["status"] == "intent_conflict" and sample["answer"] is None
        assert any(f["field"] == "period" and f["state"] == "contradiction" for f in sample["intent_findings"])
