"""Impossible-quorum sampling saves calls while retaining meaningful retries."""
import pytest

from src.plan import submit
from src.plan.pipeline import PlanConfig
from tests.conftest import GOOD_REPLY, UNSUPPORTED_REPLY
from tests.test_plan_pipeline import Q, pipe_tiny


@pytest.mark.parametrize("reply,status", [(UNSUPPORTED_REPLY, "unsupported"), ("not json", "failed")])
def test_no_answer_in_two_samples_cannot_form_three_sample_quorum(pipe_tiny, FakeLLM, reply, status):
    llm = FakeLLM([reply, reply, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(max_repairs=0), {}, 3, 0.6)
    assert rec["prediction"] is None
    assert [s["status"] for s in rec["samples"]] == [status, status]
    assert llm.calls == 2


def test_one_answer_keeps_the_remaining_chance_to_agree(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, GOOD_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert rec["prediction"] == {"type": "number", "answer": 50000}
    assert len(rec["samples"]) == llm.calls == 3


def test_disabling_early_stop_keeps_all_requested_samples(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, UNSUPPORTED_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(early_stop=False), {}, 3, 0.6)
    assert rec["prediction"] is None and len(rec["samples"]) == llm.calls == 3


def test_four_samples_keep_a_possible_two_answer_quorum(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, UNSUPPORTED_REPLY, GOOD_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(), {}, 4, 0.6)
    assert rec["prediction"] == {"type": "number", "answer": 50000}
    assert len(rec["samples"]) == llm.calls == 4


def test_early_transport_failure_remains_retryable(pipe_tiny, FakeLLM, tmp_path):
    class FlakyLLM(FakeLLM):
        def chat(self, *args, **kwargs):
            if self.calls < 2:
                self.calls += 1
                raise ConnectionError("temporary disconnect")
            return super().chat(*args, **kwargs)

    llm = FlakyLLM([GOOD_REPLY])
    records = tmp_path / "records.jsonl"
    cfg = PlanConfig(max_repairs=0)
    submit.plan(pipe_tiny(llm), [Q], cfg, records, 1, run_id="retry-contract")
    first = submit.current_records(records, "retry-contract")[Q["id"]]
    assert first["status"] == "solve_failed" and first["retryable"] is True
    assert submit.pending([Q], records, "retry-contract") == [Q]
    assert llm.calls == 2
    submit.plan(pipe_tiny(FakeLLM([GOOD_REPLY, GOOD_REPLY])), [Q], cfg, records, 1, run_id="retry-contract")
    assert submit.current_records(records, "retry-contract")[Q["id"]]["prediction"] == {"type": "number", "answer": 50000}
    assert submit.pending([Q], records, "retry-contract") == []
