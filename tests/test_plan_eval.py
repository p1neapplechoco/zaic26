import json
from pathlib import Path

import pytest

from src.agent.runner import read_jsonl
from src.plan import eval as plan_eval
from src.plan.pipeline import PlanConfig
from src.plan.run_identity import require_dev_validation
from tests.test_plan_submit import _fake_split


def test_failed_business_gets_scored_durable_records_without_reaching_planner(tmp_path, FakeLLM, monkeypatch):
    split = tmp_path / "split"
    questions = _fake_split(split, n=2)
    questions[1] = {**questions[1], "business_id": "biz_ok"}
    (split / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions))
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *args: FakeLLM([]))
    monkeypatch.setattr(plan_eval, "prepare", lambda *args, **kwargs: (
        {"biz_ok": Path("ok.duckdb")}, {"biz_bad": "metadata input exceeds context"}))

    allowed = {"biz_ok"}

    class Pipeline:
        def solve(self, q, *args):
            assert q["business_id"] in allowed, "failed businesses must not reach planning"
            return {**q, "category": "revenue", "prediction": {"type": "number", "answer": 1},
                    "status": "agree", "features": {"exec_failure": False, "invalid": False,
                    "empty_result": False, "enc_min_conf": 1}, "samples": [{"status": "answered"}], "latency_s": 0}

    monkeypatch.setattr(plan_eval, "make_pipeline", lambda *args: Pipeline())
    path = tmp_path / "dev.jsonl"
    summary = plan_eval.run_split(split, ["biz_bad", "biz_ok"], "http://unused", "fake", path,
                                  PlanConfig(), tmp_path / "work", workers=1)
    records = {r["id"]: r for r in read_jsonl(path)}
    assert set(records) == {"q0", "q1"}
    failed = records["q0"]
    assert failed["status"] == "prepare_failed" and failed["error"] == "metadata input exceeds context"
    assert failed["gold"] == {"id": "q0", "type": "number", "answer": 1}
    assert failed["correct"] == 0 and failed["prediction"] is None
    assert failed["run_id"] and len(failed["question_hash"]) == 64
    row = summary.loc["all"]
    assert row["n"] == row["expected_questions"] == row["recorded_questions"] == 2
    assert row["missing"] == 0 and row["prepare_failed"] == 1 and row["solve_failed"] == 0
    assert row["expected_businesses"] == 2 and row["prepared_businesses"] == 1
    artifact = json.loads(json.dumps(summary.attrs["validation"]))
    assert artifact["business_preparation_failures"] == {"biz_bad": "metadata input exceeds context"}
    assert artifact["per_business"]["biz_bad"]["abstained"] == 1
    assert artifact["per_business"]["biz_ok"]["correct"] == 1
    assert artifact["per_business"]["biz_ok"]["PA"] == 1
    assert artifact["config"] == artifact["identity"]["config"]
    with pytest.raises(RuntimeError, match="DEV"):
        require_dev_validation(artifact["run_id"], artifact)

    allowed.add("biz_bad")
    monkeypatch.setattr(plan_eval, "prepare", lambda split, bizs, *args, **kwargs: (
        {biz: Path("ok.duckdb") for biz in bizs}, {}))
    recovered = plan_eval.run_split(split, ["biz_bad", "biz_ok"], "http://unused", "fake", path,
                                    PlanConfig(), tmp_path / "work", workers=1)
    assert len(read_jsonl(path)) == 3  # retry only the failed business, retaining its earlier diagnosis
    assert recovered.loc["all", "correct"] == 2 and recovered.loc["all", "prepare_failed"] == 0
    validation = json.loads(json.dumps(recovered.attrs["validation"], allow_nan=False))
    assert validation["run_id"] == artifact["run_id"] and validation["business_preparation_failures"] == {}
    require_dev_validation(validation["run_id"], validation)
    monkeypatch.setattr(plan_eval, "make_pipeline", lambda *args: pytest.fail("completed questions must resume"))
    resumed = plan_eval.run_split(split, ["biz_bad", "biz_ok"], "http://unused", "fake", path,
                                  PlanConfig(), tmp_path / "work", workers=1)
    assert len(read_jsonl(path)) == 3
    require_dev_validation(validation["run_id"], resumed.attrs["validation"])


def test_complete_unsupported_run_is_terminal_and_has_complete_business_diagnostics(tmp_path, FakeLLM, monkeypatch):
    from src.plan import submit

    split = tmp_path / "split"
    questions = _fake_split(split, n=1)
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *args: FakeLLM([]))
    monkeypatch.setattr(plan_eval, "prepare", lambda *args, **kwargs: ({"biz_bad": Path("ok.duckdb")}, {}))

    class Pipeline:
        def solve(self, q, *args):
            return {**q, "category": "revenue", "prediction": None, "status": "all_unsupported",
                    "features": {"exec_failure": False, "invalid": False, "empty_result": False,
                    "enc_min_conf": 1}, "samples": [{"status": "unsupported"}], "latency_s": 0}

    monkeypatch.setattr(plan_eval, "make_pipeline", lambda *args: Pipeline())
    path = tmp_path / "dev.jsonl"
    summary = plan_eval.run_split(split, ["biz_bad"], "http://unused", "fake", path,
                                  PlanConfig(), tmp_path / "work", workers=1)
    artifact = summary.attrs["validation"]
    assert artifact["expected_questions"] == artifact["recorded_questions"] == 1
    assert artifact["prepare_failed"] == artifact["solve_failed"] == artifact["missing"] == 0
    assert artifact["per_business"]["biz_bad"]["abstained"] == 1
    assert artifact["per_business"]["biz_bad"]["prepared"] is True
    assert submit.pending(questions, path, artifact["run_id"]) == []


def test_empty_requested_business_has_zero_question_metrics(tmp_path, FakeLLM, monkeypatch):
    split = tmp_path / "split"
    _fake_split(split, n=1)
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *args: FakeLLM([]))
    monkeypatch.setattr(plan_eval, "prepare", lambda split, bizs, *args, **kwargs: (
        {biz: Path("ok.duckdb") for biz in bizs}, {}))

    class Pipeline:
        def solve(self, q, *args):
            return {**q, "category": "revenue", "prediction": {"type": "number", "answer": 1},
                    "status": "agree", "features": {"exec_failure": False, "invalid": False,
                    "empty_result": False, "enc_min_conf": 1}, "samples": [{"status": "answered"}], "latency_s": 0}

    monkeypatch.setattr(plan_eval, "make_pipeline", lambda *args: Pipeline())
    summary = plan_eval.run_split(split, ["biz_bad", "biz_empty"], "http://unused", "fake", tmp_path / "dev.jsonl",
                                  PlanConfig(), tmp_path / "work", workers=1)
    artifact = summary.attrs["validation"]
    assert artifact["per_business"]["biz_empty"]["n"] == 0
    assert artifact["per_business"]["biz_empty"]["correct"] == 0
    assert artifact["per_business"]["biz_empty"]["PA"] is None
    require_dev_validation(artifact["run_id"], json.loads(json.dumps(artifact, allow_nan=False)))
