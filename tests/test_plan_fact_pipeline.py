import json

import pytest

from src.plan.pipeline import PlanConfig
from tests.test_plan_pipeline import Q, _pipe
from tests.test_plan_source_facts import BASE, ROWS
from tests.conftest import GOOD_REPLY, UNSUPPORTED_REPLY


def fact_pipe(tiny_sem, tiny_source, tmp_path, llm):
    readme = BASE + "\nDữ liệu không ghi địa chỉ khách hàng.\n"
    db = tiny_source("biz_tiny", "sales.csv", ROWS, readme)
    pipe = _pipe(tiny_sem, llm)
    pipe.db_paths = {"biz_tiny": db}
    pipe.split_dir = tmp_path
    path = tmp_path / "data/biz_tiny/README.md"
    path.parent.mkdir(parents=True)
    path.write_text(readme)
    return pipe


def reply(plan):
    return '```json\n' + json.dumps(plan) + '\n```'


def config(**kwargs):
    assert hasattr(PlanConfig(), "source_fact_checks"), "source fact feature missing"
    return PlanConfig(source_fact_checks=True, **kwargs)


def test_verified_standalone_fact_is_typed_answer(tiny_sem, tiny_source, tmp_path, FakeLLM):
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, FakeLLM([reply({"type": "unanswerable", "fact": "customer_address"})]))
    sample = pipe.run_sample({**Q, "question": "Địa chỉ khách hàng?"}, 0, config())
    assert sample["status"] == "answered" and sample["answer"]["type"] == "unanswerable"
    assert sample["source_fact_certificates"][0]["decision"] == "absent"
    assert sample["sql"] == []


@pytest.mark.parametrize("plan", [
    {"type": "unanswerable", "reason": "No source"},
    {"type": "unanswerable", "fact": "customer_address", "reason": "Trust me"},
    {"type": "unanswerable", "fact": "invented"},
    {"type": "list", "items": [{"type": "unanswerable", "fact": "customer_address"}]},
    {"type": "unsupported", "reason": "No source"},
])
def test_unverified_requests_never_become_answers(tiny_sem, tiny_source, tmp_path, FakeLLM, plan):
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, FakeLLM([reply(plan)] * 3))
    sample = pipe.run_sample({**Q, "question": "Địa chỉ khách hàng?"}, 0, config())
    assert sample["answer"] is None


def test_unrelated_fact_can_repair_to_answer_but_cannot_claim_absence(tiny_sem, tiny_source, tmp_path, FakeLLM):
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, FakeLLM([
        reply({"type": "unanswerable", "fact": "customer_address"}), GOOD_REPLY]))
    sample = pipe.run_sample(Q, 0, config())
    assert sample["answer"] == {"type": "number", "answer": 50000}
    assert sample["source_fact_certificates"][0]["decision"] == "unbound"
    assert len(sample["attempts"]) == 2


def test_original_metric_contract_is_preserved_through_repair(tiny_sem, FakeLLM):
    wrong = GOOD_REPLY.replace('"revenue"', '"qty"')
    pipe = _pipe(tiny_sem, FakeLLM(["not JSON", wrong, GOOD_REPLY]))
    sample = pipe.run_sample(Q, 0, PlanConfig(intent_checks=True))
    assert sample["answer"] == {"type": "number", "answer": 50000}
    assert len(sample["attempts"]) == 3
    assert any(f["field"] == "measure" and f["state"] == "contradiction" for f in sample["intent_findings"])


def test_model_hypothesis_cannot_erase_original_metric(tiny_sem, FakeLLM):
    pipe = _pipe(tiny_sem, FakeLLM(['{"fields":{}}', GOOD_REPLY.replace('"revenue"', '"qty"'), GOOD_REPLY]))
    sample = pipe.run_sample(Q, 0, PlanConfig(intent_checks=True, intent_source="model"))
    assert sample["intent_extraction"]["call_error"] is None
    assert sample["answer"] == {"type": "number", "answer": 50000}
    assert len(sample["attempts"]) == 2
    assert [plan["measure"] for plan in sample["plans"]] == ["qty", "revenue"]
    assert any(f["field"] == "measure" and f["state"] == "contradiction" for f in sample["intent_findings"])
