import json
from dataclasses import replace

import pytest

from src.plan import submit
from src.plan.pipeline import PlanConfig
from tests.test_plan_submit import _fake_split


@pytest.mark.parametrize("field,value", [
    ("question", "Số đơn tháng này?"),
    ("business_id", "another_business"),
    ("as_of_date", "2026-05-31"),
])
def test_pending_rechecks_question_context(tmp_path, field, value):
    old = {"id": "q1", "question": "Doanh thu?", "business_id": "b1", "as_of_date": "2026-06-30"}
    path = tmp_path / "records.jsonl"
    path.write_text(json.dumps({**old, "data_version": submit.DATA_VERSION,
                                "prediction": {"type": "number", "answer": 123}}) + "\n")
    new = {**old, field: value}
    assert submit.pending([new], path) == [new]


@pytest.mark.parametrize("change", ["question", "source", "rulebook", "config", "examples", "model"])
def test_run_identity_invalidates_changed_inputs(tmp_path, change):
    from src.plan.run_identity import build_run_identity

    split = tmp_path / "split"
    questions = _fake_split(split, n=1)
    source = split / "data" / "biz_bad" / "sales.csv"
    source.write_text("value\n100\n")
    examples = tmp_path / "examples.jsonl"
    examples.write_text('{}\n')
    cfg = PlanConfig()
    model = "model-revision-a"
    before = build_run_identity(split, questions, cfg, model, examples=examples)
    if change == "question":
        questions = [{**questions[0], "question": "Số đơn?"}]
    elif change == "source":
        source.write_text("value\n200\n")  # same size; modification times are not sufficient
    elif change == "rulebook":
        (split / "rulebook.md").write_text("# changed semantics\n")
    elif change == "config":
        cfg = replace(cfg, max_tokens=8192)
    elif change == "examples":
        examples.write_text('{"new":true}\n')
    else:
        model = "model-revision-b"
    after = build_run_identity(split, questions, cfg, model, examples=examples)
    assert before["run_id"] != after["run_id"]
    assert after == build_run_identity(split, questions, cfg, model, examples=examples)


def test_current_records_rejects_wrong_run_identity(tmp_path):
    p = tmp_path / "records.jsonl"
    p.write_text(json.dumps({"id": "q1", "data_version": submit.DATA_VERSION, "run_id": "old"}) + "\n")
    assert submit.current_records(p, run_id="new") == {}


def test_missing_model_service_returns_failure_before_preparing(tmp_path, monkeypatch):
    from src.agent.llm import LLMClient

    split = tmp_path / "split"
    _fake_split(split, n=1)

    def unavailable(*args, **kwargs):
        raise ConnectionError("model service unavailable")

    monkeypatch.setattr(LLMClient, "check_model", unavailable, raising=False)
    monkeypatch.setattr(submit, "prepare", lambda *a, **k: pytest.fail("must not prepare without model service"))
    assert submit.main(["--data-dir", str(split), "--output", str(tmp_path / "s.jsonl"),
                        "--log-dir", str(tmp_path / "logs"), "--work-dir", str(tmp_path / "work")]) != 0
    assert not (tmp_path / "s.jsonl").exists()


@pytest.mark.parametrize("record", [{}, {"run_id": "old", "precision": 1.0},
                                    {"run_id": "current", "precision": 0.89},
                                    {"run_id": "current", "precision": float("nan")}])
def test_public_preflight_rejects_unvalidated_or_changed_run(record):
    from src.plan.run_identity import require_dev_validation

    with pytest.raises(RuntimeError, match="DEV"):
        require_dev_validation("current", record)


def _complete_validation():
    from src.plan.run_identity import digest

    manifest = {"format": 2, "config": {"n_samples": 3}, "business_ids": ["b1"], "questions": list(range(10))}
    identity = {**manifest, "run_id": digest(manifest)}
    metrics = {"expected_questions": 10, "recorded_questions": 10, "missing": 0, "prepare_failed": 0,
               "solve_failed": 0, "correct": 9, "wrong": 1, "abstained": 0, "PA": 0.8, "precision": 0.9,
               "coverage": 1.0}
    return {"format": 2, "run_id": identity["run_id"], "identity": identity, "config": identity["config"],
            "business_ids": ["b1"], "expected_businesses": 1, "prepared_businesses": 1,
            "business_preparation_failures": {}, "per_business": {"b1": {**metrics, "prepared": True}}, **metrics}


def test_public_preflight_accepts_complete_matching_validation_at_precision_boundary():
    from src.plan.run_identity import require_dev_validation

    validation = _complete_validation()
    require_dev_validation(validation["run_id"], validation)


@pytest.mark.parametrize("change", ["legacy", "missing", "prepare_failed", "solve_failed", "business_failed",
                                    "wrong_run", "wrong_config", "wrong_scope", "business_incomplete", "business_metrics_missing"])
def test_public_preflight_rejects_high_precision_incomplete_validation(change):
    from src.plan.run_identity import require_dev_validation

    validation = _complete_validation()
    run_id = validation["run_id"]
    validation["precision"] = 0.99
    if change == "legacy":
        validation = {"run_id": run_id, "precision": 0.99}
    elif change in {"missing", "prepare_failed", "solve_failed"}:
        validation[change] = 1
    elif change == "business_failed":
        validation["business_preparation_failures"] = {"b1": "source broke"}
    elif change == "wrong_run":
        validation["run_id"] = "another-run"
    elif change == "wrong_config":
        validation["config"] = {"n_samples": 1}
    elif change == "wrong_scope":
        validation["business_ids"] = ["b2"]
    elif change == "business_incomplete":
        validation["per_business"]["b1"]["recorded_questions"] = 9
    else:
        del validation["per_business"]["b1"]["PA"]
    with pytest.raises(RuntimeError, match="DEV"):
        require_dev_validation(run_id, validation)


@pytest.mark.parametrize("models,expected", [
    ([{"id": "other", "root": "intended"}], "intended"),
    ([{"id": "gemma", "root": "old-adapter"}], "intended"),
])
def test_model_preflight_rejects_wrong_alias_or_artifact(models, expected):
    from types import SimpleNamespace
    from src.agent.llm import LLMClient

    llm = object.__new__(LLMClient)
    llm.model = "gemma"
    llm.client = SimpleNamespace(with_options=lambda **kw: SimpleNamespace(
        models=SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(**m) for m in models]))))
    with pytest.raises(RuntimeError, match="model"):
        llm.check_model(expected)


def test_run_identity_tracks_local_weights(tmp_path):
    from src.plan.run_identity import build_run_identity

    split = tmp_path / "split"
    questions = _fake_split(split, n=1)
    examples = tmp_path / "examples.jsonl"
    examples.write_text('{}\n')
    model_dir = tmp_path / "weights"
    model_dir.mkdir()
    weight = model_dir / "model.safetensors"
    weight.write_bytes(b"old weights")
    kw = {"examples": examples, "model_info": {"id": "gemma", "root": str(model_dir)}}
    before = build_run_identity(split, questions, PlanConfig(), "gemma", **kw)
    weight.write_bytes(b"new weights")
    assert build_run_identity(split, questions, PlanConfig(), "gemma", **kw)["run_id"] != before["run_id"]


def test_model_preflight_accepts_equivalent_local_paths(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from src.agent.llm import LLMClient

    (tmp_path / "weights").mkdir()
    monkeypatch.chdir(tmp_path)
    llm = object.__new__(LLMClient)
    llm.model = "gemma"
    model = SimpleNamespace(id="gemma", root="weights", parent=None)
    llm.client = SimpleNamespace(with_options=lambda **kw: SimpleNamespace(
        models=SimpleNamespace(list=lambda: SimpleNamespace(data=[model]))))
    assert llm.check_model("./weights/")["id"] == "gemma"


def test_public_preflight_does_not_impose_arbitrary_answer_coverage_threshold():
    from src.plan.run_identity import require_dev_validation

    validation = _complete_validation()
    metrics = {"correct": 1, "wrong": 0, "abstained": 9, "precision": 1.0, "coverage": 0.1, "PA": 0.1}
    validation.update(metrics)
    validation["per_business"]["b1"].update(metrics)
    require_dev_validation(validation["run_id"], validation)
