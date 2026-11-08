import json
import zlib

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig
from src.plan.prompt import build_messages
from tests.test_plan_pipeline import Q, _pipe
from tests.conftest import GOOD_REPLY


def test_example_retrieval_masks_entities_before_ranking():
    name = "Cà phê sữa đá xay caramel đặc biệt"

    def row(question, measure, entity):
        return {"business_id": "other", "question": question, "as_of_date": "2026-06-30",
                "plan": {"type": "number", "measure": measure, "period": {"kind": "this_month"},
                         "where": [{"field": "item", "value": entity}]}}

    pool = ExamplePool([row(f"Doanh thu {name} tháng 6?", "revenue", name),
                        row("Số lượng Trà đào tháng 6?", "qty", "Trà đào")])
    got = pool.pick(f"Số lượng {name} tháng 6?", "target", k=1,
                    candidates=[{"value": name, "where": ["item"]}])
    assert got[0]["plan"]["measure"] == "qty"


def test_profile_separates_implemented_and_recorded_measures(tiny_sem):
    user = build_messages("nợ bao nhiêu", "2026-06-16", tiny_sem, {"revenue", "debt_left"}, [], [])[1]["content"]
    profile = json.loads(user.split("## Business profile\n", 1)[1].split("\n\n", 1)[0])
    assert profile["measures"] == ["debt_left", "revenue"]
    assert "revenue" in profile["recorded_measures"] and "debt_left" not in profile["recorded_measures"]
    assert profile["ledger_grain"] == "order_line"


def test_stop_after_two_agreeing_samples_preserves_answer(tiny_sem, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "number", "answer": 50000}
    assert len(record["samples"]) == 2 and llm.calls == 2
    assert llm.seeds == [zlib.crc32(f"{Q['id']}|{i}".encode()) for i in range(2)]


def test_third_sample_resolves_first_two_disagreement(tiny_sem, FakeLLM):
    other = GOOD_REPLY.replace("revenue", "order_count")
    llm = FakeLLM([GOOD_REPLY, other, GOOD_REPLY])
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "number", "answer": 50000}
    assert len(record["samples"]) == 3 and llm.calls == 3


def test_larger_sample_budget_does_not_stop_at_two(tiny_sem, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 4)
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 4, 0.6)
    assert len(record["samples"]) == 4 and llm.calls == 4
