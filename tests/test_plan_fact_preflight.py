"""Source absence is checked before any model call; uncertainty keeps planning."""
from dataclasses import replace

import pytest

from src.plan.pipeline import PlanConfig
from tests.conftest import GOOD_REPLY
from tests.test_plan_fact_pipeline import fact_pipe
from tests.test_plan_pipeline import Q
from tests.test_plan_source_facts import BASE, ROWS


QUESTION = {**Q, "question": "Tháng này khách nữ mua bao nhiêu tiền?"}


def configured(**kwargs):
    return PlanConfig(source_fact_checks=True, n_examples=0, **kwargs)


def custom_pipe(tiny_sem, tiny_source, tmp_path, llm, rows, readme):
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    pipe.db_paths[Q["business_id"]] = tiny_source("biz_tiny", "sales.csv", rows, readme)
    (tmp_path / "data/biz_tiny/README.md").write_text(readme)
    return pipe


def test_absent_required_fact_returns_before_intent_or_answer_sampling(tiny_sem, tiny_source, tmp_path, FakeLLM):
    llm = FakeLLM(raise_exc=AssertionError("an absence certificate needs no model call"))
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    record = pipe.solve(QUESTION, configured(intent_checks=True, intent_source="model"), {}, 3, 0.6)
    assert record["status"] == "source_verified"
    assert record["prediction"] == {"type": "unanswerable"}
    assert record["samples"] == [] and record["intent_extraction"] is None
    assert record["intent"] is None and record["entities"] == []
    assert llm.calls == 0
    assert record["source_fact_certificates"][0]["decision"] == "absent"
    assert record["source_fact_certificates"][0]["question_evidence"]
    assert not record["features"]["exec_failure"] and not record["features"]["disagree"]
    assert {"id", "business_id", "question", "as_of_date", "category", "encoder", "links", "latency_s"} <= record.keys()


def test_all_blank_required_field_can_certify_no_usable_source_fact(tiny_sem, tiny_source, tmp_path, FakeLLM):
    readme = BASE + "- **Giới tính**: giới tính khách hàng\n"
    llm = FakeLLM(raise_exc=AssertionError("blank source fact does not need inference"))
    pipe = custom_pipe(tiny_sem, tiny_source, tmp_path, llm, [{**ROWS[0], "Giới tính": None}], readme)
    record = pipe.solve(QUESTION, configured(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "unanswerable"} and llm.calls == 0
    assert record["source_fact_certificates"][0]["source_state"] == "recorded_but_all_blank"


@pytest.mark.parametrize("column,value,description,decision", [
    ("Giới tính", "Nữ", "giới tính khách hàng", "present"),
    ("Ghi chú", "khách có ghi chú", "ghi chú", "unknown"),
])
def test_present_or_opaque_source_fact_continues_normal_planning(
        tiny_sem, tiny_source, tmp_path, FakeLLM, column, value, description, decision):
    readme = BASE + f"- **{column}**: {description}\n"
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe = custom_pipe(tiny_sem, tiny_source, tmp_path, llm, [{**ROWS[0], column: value}], readme)
    record = pipe.solve(QUESTION, configured(), {}, 3, 0.6)
    assert llm.calls == 2 and record["status"] == "agree"
    assert record["source_fact_certificates"][0]["decision"] == decision


def test_questions_without_a_required_missing_fact_keep_normal_sampling(tiny_sem, tiny_source, tmp_path, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    record = pipe.solve(Q, configured(), {}, 3, 0.6)
    assert llm.calls == 2 and record["prediction"] == {"type": "number", "answer": 50000}
    assert record["source_fact_certificates"] == []


def test_disabled_preflight_preserves_answer_sampling(tiny_sem, tiny_source, tmp_path, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    record = pipe.solve(QUESTION, PlanConfig(source_fact_checks=False, n_examples=0), {}, 3, 0.6)
    assert llm.calls == 2 and record["status"] == "agree"


@pytest.mark.parametrize("missing", ["mapping", "file", "readme"])
def test_missing_source_inputs_cannot_certify_absence(tiny_sem, tiny_source, tmp_path, FakeLLM, missing):
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    if missing == "mapping":
        pipe.db_paths = {}
    elif missing == "file":
        pipe.db_paths[Q["business_id"]] = tmp_path / "missing.duckdb"
    else:
        (tmp_path / "data/biz_tiny/README.md").unlink()
    # Grounding normally needs the DB too; source absence must still fail open
    # before the existing grounding boundary handles unavailable inputs.
    if missing == "file":
        pipe.candidates = lambda question: []
    record = pipe.solve(QUESTION, configured(), {}, 3, 0.6)
    assert record["status"] == "agree" and llm.calls == 2
    assert record["source_fact_certificates"][0]["decision"] == "unknown"


def test_failed_semantic_normalization_blocks_an_absence_answer(tiny_sem, tiny_source, tmp_path, FakeLLM):
    llm = FakeLLM(raise_exc=AssertionError("failed normalization never plans"))
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    pipe._sems[Q["business_id"]] = (replace(tiny_sem, status="norm_fail"), None)
    record = pipe.solve(QUESTION, configured(), {}, 3, 0.6)
    assert record["prediction"] is None and record["status"] == "norm_fail"
    assert llm.calls == 0
    assert record["source_fact_certificates"][0]["decision"] == "unknown"


@pytest.mark.parametrize("boundary", ["requested_source_facts", "verify_source_fact"])
def test_preflight_exception_records_unknown_and_continues_planning(
        tiny_sem, tiny_source, tmp_path, FakeLLM, monkeypatch, boundary):
    import src.plan.pipeline as pipeline

    def unavailable(*args, **kwargs):
        raise ValueError("synthetic source boundary failure")

    monkeypatch.setattr(pipeline, boundary, unavailable)
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe = fact_pipe(tiny_sem, tiny_source, tmp_path, llm)
    record = pipe.solve(QUESTION, configured(), {}, 3, 0.6)
    assert record["status"] == "agree" and llm.calls == 2
    cert = record["source_fact_certificates"][0]
    assert cert["decision"] == "unknown" and "ValueError" in cert["error"]


def test_one_independently_absent_requirement_is_sufficient(tiny_sem, tiny_source, tmp_path, FakeLLM):
    readme = BASE + "- **Nhóm khách**: nhóm khách\n"
    llm = FakeLLM(raise_exc=AssertionError("one absent requirement proves the requested answer unavailable"))
    pipe = custom_pipe(tiny_sem, tiny_source, tmp_path, llm, [{**ROWS[0], "Nhóm khách": "sỉ"}], readme)
    question = {**Q, "question": "Nhóm khách sỉ mua nhóm bánh được bao nhiêu tiền?"}
    record = pipe.solve(question, configured(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "unanswerable"} and llm.calls == 0, record["source_fact_certificates"]
    assert [cert["decision"] for cert in record["source_fact_certificates"]] == ["present", "absent"]
