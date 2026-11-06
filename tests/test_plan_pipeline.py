import zlib
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from tests.conftest import GOOD_REPLY, UNSUPPORTED_REPLY

ROOT = Path(__file__).resolve().parent.parent
Q = {"id": "q_t", "business_id": "biz_tiny", "question": "doanh thu tháng này", "as_of_date": "2026-06-16"}


def _pipe(sem, llm):
    return PlanPipeline(ROOT / "data" / "train", {}, sem.path.parent, llm,
                        ExamplePool.load(ROOT / "src" / "plan" / "examples.jsonl"))


@pytest.fixture
def pipe_tiny(tiny_sem):
    return lambda llm: _pipe(tiny_sem, llm)


def test_repair_then_answer(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(["no json", GOOD_REPLY])).run_sample(Q, 0, PlanConfig(n_samples=1))
    assert s["status"] == "answered" and s["answer"] == {"type": "number", "answer": 50000}
    assert len(s["errors"]) == 1 and s["sql"]


def test_repairs_are_capped(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(["x"] * 10)).run_sample(Q, 0, PlanConfig(max_repairs=2))
    assert s["status"] == "failed" and len(s["errors"]) == 3


def test_truncated_reply_is_repaired(pipe_tiny, FakeLLM):
    llm = FakeLLM([('```json\n{"type":', "length"), GOOD_REPLY])
    assert pipe_tiny(llm).run_sample(Q, 0, PlanConfig())["status"] == "answered"


def test_llm_down_is_llm_error(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(raise_exc=ConnectionError("down"))).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "llm_error" and s["answer"] is None


def test_seeds_fixed_per_question_and_sample(pipe_tiny, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    rec = pipe_tiny(llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert llm.seeds == [zlib.crc32(f"{Q['id']}|{i}".encode()) for i in range(3)]
    assert rec["prediction"] == {"type": "number", "answer": 50000} and rec["features"]["disagree"] is False


def test_disagreeing_samples_abstain(pipe_tiny, FakeLLM):
    other = GOOD_REPLY.replace("revenue", "order_count")
    rec = pipe_tiny(FakeLLM([GOOD_REPLY, other, UNSUPPORTED_REPLY])).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert [s["status"] for s in rec["samples"]] == ["answered", "answered", "unsupported"]
    assert rec["prediction"] is None and rec["status"] == "no_agreement"
    assert rec["features"]["disagree"] is True and rec["features"]["exec_failure"] is False


def test_unsupported_stops_without_repair(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY])
    s = pipe_tiny(llm).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "unsupported" and s["answer"] is None and llm.calls == 1


def test_unanswerable_plan_is_an_answer(pipe_tiny, FakeLLM):
    llm = FakeLLM(['```json\n{"type":"unanswerable","reason":"khong co"}\n```'])
    s = pipe_tiny(llm).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "answered" and s["answer"]["type"] == "unanswerable"


def test_norm_fail_makes_no_llm_call(tiny_sem_broken, FakeLLM):
    llm = FakeLLM([GOOD_REPLY])
    s = _pipe(tiny_sem_broken, llm).run_sample({**Q, "business_id": "biz_bad"}, 0, PlanConfig())
    assert s["status"] == "failed" and s["errors"] == ["norm_fail"] and llm.calls == 0
