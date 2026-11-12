"""Fictional closed current-cutoff debt aliases; no benchmark or label rows."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.plan import intent, pipeline, schema
from src.plan.examples import ExamplePool
from src.plan.names import NameIndex, RAW

AS_OF = "2042-05-14"
UNTIL = {"kind": "until", "date": AS_OF}
QUESTION = "Đến hết ngày 14/05/2042, có bao nhiêu khách còn dư nợ cửa hàng?"


@pytest.fixture
def source():
    pairs = {role: [] for role in {*RAW, "item", "customer", "job", "payment_method"}}
    pairs["customer"] = [("Orin Vale", "fictional-customer")]
    names = NameIndex(pairs, {"fictional-customer"}, set())
    names.staff_aliases = {}
    profile = {"fields": ["customer"], "measures": ["debt_left", "customer_count", "order_count"],
        "source_bindings": [{"table": "ledger", "roles": {
            "Ticket": "order_id", "Placed": "ordered_at", "Buyer": "customer_id",
            "Balance": "debt_left", "Total": "order_total"}, "source_identities": [{
                "declared": "ledger.csv", "extracted": "ledger.csv",
                "identity": "ledger.csv", "transform": "exact"}]}]}
    return names, profile


def evidence(source, question=QUESTION, as_of=AS_OF):
    return intent.question_evidence(question, *source, as_of=as_of)


def count_plan(**changes):
    return {"type": "number", "measure": "debt_left", "period": UNTIL,
            "by": "customer", "pick": {"output": "count"}, **changes}


@pytest.mark.parametrize("question", [
    QUESTION,
    "Tính tới ngày 14/5/2042, cửa hàng còn mấy khách hàng còn dư nợ với cửa hàng?",
    "Den het ngay 14/5/2042 tiem con bnhiu khach con du no?",
    "Tính đến hết ngày 14/05/2042, số khách hàng còn dư nợ là bao nhiêu người?",
    "Đến hết ngày 14/05/2042, đếm các khách còn dư nợ được bao nhiêu người?",
])
def test_existing_closed_snapshot_alias_binds_input_and_result_grain(source, question):
    fields = evidence(source, question)["fields"]
    for field, expected in [("measure", "debt_left"), ("grouping", "customer"),
                            ("output", {"type": "number", "output": "count"}), ("period", UNTIL)]:
        assert fields[field]["state"] == "known" and fields[field]["value"] == expected
        for span in fields[field]["evidence"]:
            if span["source"] == "question":
                assert question[span["start"]:span["end"]] == span["text"]
    assert fields["predicates"]["debt_snapshot_cutoff"] == AS_OF
    assert fields["predicates"]["exact"] is True
    checked = intent.validate_evidence(question, {}, origin="model", names=source[0],
                                     profile=source[1], as_of=AS_OF)
    assert checked["fields"]["predicates"]["debt_snapshot_cutoff"] == AS_OF


@pytest.mark.parametrize("having", [None, {"op": "gt", "value": 0}])
def test_alias_preserves_supported_positive_group_count(source, having):
    plan = count_plan(**({"having": having} if having else {}))
    schema.validate(plan)
    assert not any(f["state"] == "contradiction"
                   for f in intent.check_intent(plan, evidence(source), as_of=AS_OF))
    assert intent.source_plan(QUESTION, source[0], evidence(source)) == {**count_plan(), "where": []}


@pytest.mark.parametrize("plan", [
    {"type": "number", "measure": "debt_left", "period": UNTIL},
    count_plan(pick={"output": "value"}),
    {"type": "number", "measure": "customer_count", "period": UNTIL},
    count_plan(measure="customer_count"), count_plan(by="order"),
    count_plan(having={"op": "gte", "value": 0}), count_plan(having={"op": "eq", "value": 0}),
    count_plan(having={"op": "lt", "value": 0}), count_plan(having={"op": "gt", "value": 7}),
    count_plan(args={"per_day": True}),
    count_plan(where=[{"field": "customer", "value": "Orin Vale"}]),
    count_plan(period={"kind": "until", "date": "2042-05-13"}),
    count_plan(compare={"kind": "diff", "vs": "previous"}),
])
def test_alias_cannot_drop_debt_condition_change_cutoff_or_return_money(source, plan):
    schema.validate(plan)
    assert any(f["state"] == "contradiction"
               for f in intent.check_intent(plan, evidence(source), as_of=AS_OF))


@pytest.mark.parametrize("question", [
    "Đến hết ngày 14/05/2042, có bao nhiêu khách không còn dư nợ?",
    "Đến hết ngày 14/05/2042, có bao nhiêu khách còn dư nợ bằng 0?",
    "Đến hết ngày 14/05/2042, có bao nhiêu khách có dư nợ âm?",
    "Đến hết ngày 14/05/2042, có bao nhiêu khách còn dư nợ quá hạn?",
    "Đến hết ngày 14/05/2042, tổng dư nợ phát sinh trong tháng là bao nhiêu?",
    "Đến hết ngày 13/05/2042, có bao nhiêu khách còn dư nợ?",
    "Đến hết ngày 15/05/2042, có bao nhiêu khách còn dư nợ?",
    "Từ ngày 01/05/2042 đến hết ngày 14/05/2042, có bao nhiêu khách còn dư nợ?",
    "Đến hết ngày 14/05/2042, có bao nhiêu khách còn dư nợ và doanh thu là bao nhiêu?",
    'Đến hết ngày 14/05/2042, có bao nhiêu "khách còn dư nợ"?',
    "Ghi chú: đến hết ngày 14/05/2042 có bao nhiêu khách còn dư nợ. Doanh thu là bao nhiêu?",
    "Số khách còn dư nợ là tên cột. Doanh thu tháng này là bao nhiêu?",
    "Đến hết ngày 14/05/2042, tổng tiền khách còn dư nợ là bao nhiêu?",
    "Có bao nhiêu khách còn dư nợ?",
])
def test_other_frames_remain_outside_the_closed_snapshot_proof(source, question):
    assert "debt_snapshot_cutoff" not in evidence(source, question)["fields"]["predicates"]


@pytest.mark.parametrize("role,label", [
    ("customer", "Còn Dư Nợ"), ("item", "Dư Nợ"), ("model", "KháchCònDưNợ"),
])
def test_source_identity_overlap_cannot_establish_new_alias_proof(source, role, label):
    names, profile = deepcopy(source)
    names.pairs[role].append((label, "fictional-identity"))
    assert "debt_snapshot_cutoff" not in evidence((names, profile))["fields"]["predicates"]


@pytest.mark.parametrize("damage", ["measure", "customer", "balance", "identity", "source_error", "unmatched", "index"])
def test_missing_source_proof_withholds_alias_without_claiming_absence(source, damage):
    names, profile = deepcopy(source)
    binding = profile["source_bindings"][0]
    if damage == "measure": profile["measures"].remove("debt_left")
    elif damage == "customer": del binding["roles"]["Buyer"]
    elif damage == "balance": del binding["roles"]["Balance"]
    elif damage == "identity": binding["source_identities"] = [{}]
    elif damage == "source_error": profile["source_errors"] = ["unreadable"]
    elif damage == "unmatched": profile["unmatched_declared_sources"] = ["unbound.csv"]
    else: del names.pairs["model"]
    contract = evidence((names, profile))
    assert "debt_snapshot_cutoff" not in contract["fields"]["predicates"]
    assert intent.source_plan(QUESTION, names, contract) is None


def test_repair_preserves_the_original_alias_count_instead_of_money(source, monkeypatch):
    plans = [{"type": "number", "measure": "debt_left", "period": UNTIL}, count_plan()]
    client = SimpleNamespace(calls=0)
    def chat(messages, **kwargs):
        plan = plans[client.calls]; client.calls += 1
        return {"content": json.dumps(plan), "finish_reason": "stop", "prompt_tokens": 10,
                "completion_tokens": 10, "reasoning_tokens": 0, "latency_s": 0}
    client.chat = chat
    pipe = object.__new__(pipeline.PlanPipeline)
    pipe.llm, pipe.examples, pipe.cal, pipe.comparisons = client, ExamplePool([]), None, set()
    pipe.rulebook = (Path(__file__).resolve().parents[1] / "data/train/rulebook.md").read_text()
    pipe._sem_names = lambda _: (SimpleNamespace(status="ok", profile=source[1], no_items=True), source[0])
    executed = []
    def evaluate(plan, *args):
        executed.append(plan)
        return {"type": "number", "answer": 3}
    monkeypatch.setattr(pipeline, "evaluate", evaluate)
    q = {"id": "fictional_alias", "business_id": "fictional_shop", "as_of_date": AS_OF, "question": QUESTION}
    cfg = pipeline.PlanConfig(n_examples=0, max_repairs=1, source_fact_checks=False, intent_checks=True,
                              extended_tools=True, structured_output=True, tool_docs="compact")
    result = pipe.run_sample(q, 0, cfg, [], intent=evidence(source))
    assert result["status"] == "answered" and client.calls == 2
    assert len(executed) == 1 and executed[0] == count_plan()
    assert any(f["state"] == "contradiction" for f in result["attempts"][0]["intent_findings"])
