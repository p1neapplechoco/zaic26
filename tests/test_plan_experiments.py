import json
from dataclasses import asdict
from pathlib import Path

import pytest


def test_presets_keep_source_control_and_change_only_the_named_treatment():
    from src.plan.experiments import preset_config
    from src.plan.pipeline import PlanConfig

    control = asdict(preset_config("source-only"))
    assert control == asdict(PlanConfig())
    tools = asdict(preset_config("tools"))
    assert {k for k in tools if tools[k] != control[k]} == {"extended_tools"}
    planner = asdict(preset_config("planner"))
    assert {k for k in planner if planner[k] != control[k]} == {"cutoff_recovery", "retrieval", "intent_checks"}
    combined = preset_config("v4", allowed_example_businesses=["discovery-b", "discovery-a"])
    assert combined.extended_tools and combined.cutoff_recovery == "short"
    assert combined.intent_checks and combined.retrieval == "intent"
    assert combined.allowed_example_businesses == ("discovery-a", "discovery-b")
    assert not combined.structured_output
    with pytest.raises(ValueError, match="preset"):
        preset_config("unknown")


def test_business_partition_is_order_independent_disjoint_and_complete():
    from src.plan.experiments import partition_businesses

    businesses = [f"synthetic-{n}" for n in range(20)]
    result = partition_businesses(businesses, salt="fixed-study")
    assert result == partition_businesses(list(reversed(businesses)), salt="fixed-study")
    groups = [set(result[k]) for k in ("discovery", "calibration", "evaluation")]
    assert list(map(len, groups)) == [10, 5, 5]
    assert set.union(*groups) == set(businesses)
    assert not any(a & b for i, a in enumerate(groups) for b in groups[i + 1:])
    with pytest.raises(ValueError, match="three"):
        partition_businesses(["one", "two"])


def test_paired_report_scores_missing_records_and_actual_candidate_pool():
    from src.plan.experiments import paired_report

    qs = [{"id": f"q{n}", "business_id": "a" if n <= 2 else "b"} for n in range(1, 6)]
    gold = {q["id"]: {"id": q["id"], "type": "number", "answer": n} for n, q in enumerate(qs, 1)}
    pred = lambda n: {"type": "number", "answer": n}
    attempt = lambda finish="stop": {"finish_reason": finish, "prompt_tokens": 20, "completion_tokens": 4}
    sample = lambda value, attempts=None: {"answer": pred(value), "attempts": attempts or [attempt()]}
    before = {"q1": {"prediction": pred(1)}, "q2": {"prediction": None},
              "q3": {"prediction": pred(0)}, "q4": {"prediction": pred(4)}}
    after = {
        "q1": {"prediction": pred(0), "samples": [sample(1, [attempt("length"), attempt("length"), attempt()]), sample(0), sample(0)]},
        "q2": {"prediction": pred(2), "samples": [sample(2), sample(2)]},
        "q3": {"prediction": None},
        "q4": {"prediction": pred(4), "samples": [sample(4), sample(4)]},
        "q5": {"prediction": None, "status": "prepare_failed", "samples": []},
    }
    report = paired_report(qs, gold, before, after)
    assert {k: report["after"]["all"][k] for k in ("correct", "wrong", "abstained", "missing")} == {
        "correct": 2, "wrong": 1, "abstained": 2, "missing": 0}
    assert report["before"]["all"]["missing"] == 1
    assert report["after"]["all"]["PA"] == report["before"]["all"]["PA"] == .2
    assert report["transitions"] == {"C->W": 1, "A->C": 1, "W->A": 1, "C->C": 1, "A->A": 1}
    assert report["net_points"] == 0
    assert report["after"]["candidate_pool"] == {"measured_questions": 3, "has_correct": 3, "selector_regret": 1}
    assert report["after"]["runtime"]["planner_calls"] == 9
    assert report["after"]["runtime"]["cutoff_events"] == 2
    assert report["after"]["runtime"]["cutoff_questions"] == 1
    assert report["after"]["per_business"]["b"]["prepare_failed"] == 1
    assert report["after"]["runtime"]["actual_samples"] == 7


def test_current_artifact_records_never_mix_run_ids(tmp_path):
    from src.plan.experiments import load_run_records

    path = tmp_path / "dev.jsonl"
    path.write_text('\n'.join(json.dumps(r) for r in [
        {"id": "q1", "run_id": "old", "prediction": {"type": "number", "answer": 9}},
        {"id": "q1", "run_id": "current", "prediction": None},
        {"id": "q2", "run_id": "old", "prediction": None},
    ]) + '\n')
    path.with_suffix(".run.json").write_text(json.dumps({"run_id": "current"}))
    records, manifest = load_run_records(path)
    assert set(records) == {"q1"} and records["q1"]["prediction"] is None
    assert manifest["run_id"] == "current"
    path.with_suffix(".run.json").unlink()
    with pytest.raises(ValueError, match="manifest"):
        load_run_records(path)


def test_reports_expose_unknown_old_usage_and_different_experimental_inputs():
    from src.plan.experiments import comparability, paired_report

    qs = [{"id": "q", "business_id": "synthetic"}]
    gold = {"q": {"type": "number", "answer": 1}}
    old = {"q": {"prediction": None, "samples": [{"answer": None}]}}
    report = paired_report(qs, gold, old, old)
    assert report["after"]["runtime"]["records_without_attempt_telemetry"] == 1
    assert report["after"]["candidate_pool"]["measured_questions"] == 0
    match = comparability({"examples": "one"}, {"examples": "two"})
    assert not match["same_inputs_and_runtime"] and match["differences"] == ["examples"]


def test_intent_extraction_is_accounted_separately_from_planner_calls():
    from src.plan.experiments import paired_report

    qs = [{"id": "q", "business_id": "synthetic"}]
    gold = {"q": {"type": "number", "answer": 1}}
    recs = {"q": {"prediction": None, "samples": [],
                  "intent_extraction": {"prompt_tokens": 10, "completion_tokens": 5, "reasoning_tokens": None}}}
    runtime = paired_report(qs, gold, recs, recs)["after"]["runtime"]
    assert runtime["planner_calls"] == 0 and runtime["intent_calls"] == 1
    assert runtime["usage"]["prompt_tokens"]["sum_known"] == 10
    assert runtime["usage"]["reasoning_tokens"]["unknown_attempts"] == 1


def _source_split(tmp_path):
    from tests.conftest import _write_calendar

    split = tmp_path / "split"
    biz = split / "data" / "synthetic"
    biz.mkdir(parents=True)
    (biz / "sales.csv").write_text("Mã đơn,Ngày bán,Tên hàng,Số lượng,Đơn giá,Thành tiền\nA,01/06/2026,Test item,1,123,123\n")
    (biz / "README.md").write_text("""# Synthetic source
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Đơn giá**: đơn giá
- **Thành tiền**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
""")
    _write_calendar(split / "calendar.csv")
    root = Path(__file__).resolve().parents[1]
    (split / "rulebook.md").write_text((root / "data/train/rulebook.md").read_text())
    q = {"id": "synthetic-q", "business_id": "synthetic", "question": "Doanh thu tháng này?", "as_of_date": "2026-06-16"}
    (split / "questions.jsonl").write_text(json.dumps(q) + "\n")
    (split / "answers.jsonl").write_text(json.dumps({"id": q["id"], "type": "number", "answer": 123}) + "\n")
    return split


class _PlannerBoundary:
    def __init__(self):
        self.requests = []

    def check_model(self, *args):
        return {"id": "gemma"}

    def chat(self, messages, **kwargs):
        self.requests.append(kwargs)
        return {"content": "```json\n" + json.dumps({"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}) + "\n```",
                "finish_reason": "stop", "prompt_tokens": 10, "completion_tokens": 5}


def test_preflight_builds_every_source_without_model_calls(tmp_path, monkeypatch):
    from src.agent.llm import LLMClient
    from src.plan.experiments import preparation_report

    split = _source_split(tmp_path)
    monkeypatch.setattr(LLMClient, "chat", lambda *a, **kw: pytest.fail("preparation-only must never call a model"))
    result = preparation_report(split, ["synthetic", "missing"], tmp_path / "work")
    assert result["expected_businesses"] == 2 and result["prepared_businesses"] == 1
    assert result["businesses"]["synthetic"]["status"] == "ok"
    assert result["businesses"]["synthetic"]["orders"] == 1
    assert result["businesses"]["synthetic"]["lines"] == 1
    assert result["businesses"]["missing"]["status"] == "failed"


def test_submission_uses_explicit_config_and_example_pool(tmp_path):
    from src.plan import submit
    from src.plan.experiments import preset_config

    split = _source_split(tmp_path)
    examples = tmp_path / "discovery.jsonl"
    examples.write_text("")
    cfg = preset_config("tools", n_samples=2, temperature=.2)
    llm = _PlannerBoundary()
    out = tmp_path / "submission.jsonl"
    work = tmp_path / "work"
    assert submit.main(["--data-dir", str(split), "--output", str(out), "--log-dir", str(tmp_path / "logs"),
                        "--work-dir", str(work), "--workers", "1"], llm=llm, cfg=cfg, examples_path=examples) == 0
    assert json.loads(out.read_text())["answer"] == 123
    assert len(llm.requests) == 2 and all(r["temperature"] == .2 for r in llm.requests)
    manifest = json.loads((work / "records.run.json").read_text())
    assert manifest["config"]["extended_tools"] and manifest["config"]["temperature"] == .2
    assert manifest["examples"] == __import__("hashlib").sha256(b"").hexdigest()


def test_eval_and_gate_use_the_same_explicit_pool_and_config(tmp_path, monkeypatch):
    from src.plan import eval as evaluation
    from src.plan.experiments import preset_config
    from src.plan.run_identity import require_dev_validation

    split = _source_split(tmp_path)
    examples = tmp_path / "discovery.jsonl"
    examples.write_text("")
    cfg = preset_config("tools", n_samples=2, allowed_example_businesses=["discovery"])
    llm = _PlannerBoundary()
    monkeypatch.setattr(evaluation, "LLMClient", lambda *a: llm)
    frame = evaluation.run_split(split, ["synthetic"], "unused", "gemma", tmp_path / "dev.jsonl", cfg,
                                 tmp_path / "work", workers=1, examples_path=examples)
    artifact = json.loads(json.dumps(frame.attrs["validation"], allow_nan=False))
    assert artifact["correct"] == 1
    assert artifact["identity"]["config"]["allowed_example_businesses"] == ["discovery"]
    require_dev_validation(artifact["run_id"], artifact)


def test_preparation_cli_is_offline_and_reports_failure_exit(tmp_path):
    import subprocess
    import sys

    split = _source_split(tmp_path)
    report = tmp_path / "preflight.json"
    run = subprocess.run([sys.executable, "scripts/diagnostics/rework_v4.py", "prepare", "--data-dir", str(split),
                          "--businesses", "synthetic", "missing", "--work-dir", str(tmp_path / "work"),
                          "--out", str(report)], capture_output=True, text=True)
    assert run.returncode == 2, run.stderr
    assert json.loads(report.read_text())["prepared_businesses"] == 1


def test_submission_honors_notebook_environment_config(tmp_path, monkeypatch):
    from src.plan import submit

    split = _source_split(tmp_path)
    examples = tmp_path / "discovery.jsonl"
    examples.write_text("")
    monkeypatch.setenv("PLAN_PRESET", "tools")
    monkeypatch.setenv("PLAN_OVERRIDES", '{"n_samples":2,"temperature":0.2}')
    monkeypatch.setenv("EXAMPLES_PATH", str(examples))
    work = tmp_path / "work"
    assert submit.main(["--data-dir", str(split), "--output", str(tmp_path / "submission.jsonl"),
                        "--log-dir", str(tmp_path / "logs"), "--work-dir", str(work), "--workers", "1"],
                       llm=_PlannerBoundary()) == 0
    manifest = json.loads((work / "records.run.json").read_text())
    assert manifest["config"]["extended_tools"] and manifest["config"]["temperature"] == .2
    assert manifest["examples"] == __import__("hashlib").sha256(b"").hexdigest()


@pytest.mark.parametrize("status", ["prepare_failed", "solve_failed"])
def test_failure_placeholders_are_not_counted_as_generated_samples(status):
    from src.plan.experiments import paired_report
    from src.plan.submit import terminal_failure

    q = {"id": "q", "business_id": "synthetic", "question": "Synthetic?"}
    recs = {"q": terminal_failure(q, status, "synthetic infrastructure failure")}
    runtime = paired_report([q], {"q": {"type": "number", "answer": 1}}, recs, recs)["after"]["runtime"]
    assert runtime["actual_samples"] == 0
    assert runtime["records_without_attempt_telemetry"] == 0


def test_failed_preflight_retains_saved_semantic_source_diagnostics(tmp_path):
    from src.plan.experiments import preparation_report

    split = _source_split(tmp_path)
    (split / "data/synthetic/sales.csv").write_text("Unknown,Other\nA,B\n")
    result = preparation_report(split, ["synthetic"], tmp_path / "work")["businesses"]["synthetic"]
    assert result["status"] == "failed" and result["semantic_status"] == "norm_fail"
    assert result["checks"] and any(not c["passed"] for c in result["checks"])
    assert result["source_bindings"][0]["source_identities"][0]["identity"] == "sales.csv"


def test_compare_rejects_unresolved_manifest_questions(tmp_path, monkeypatch):
    from scripts.diagnostics import rework_v4 as cli
    from src.plan.run_identity import question_digest

    root = tmp_path / "root"
    (root / "src/plan").mkdir(parents=True)
    (root / "src/plan/splits.json").write_text(json.dumps({"dev": ["synthetic"]}))
    monkeypatch.setattr(cli, "ROOT", root)
    split = _source_split(tmp_path)
    q = json.loads((split / "questions.jsonl").read_text())
    manifest = {"run_id": "synthetic-run", "business_ids": ["synthetic"],
                "questions": [question_digest({**q, "question": "Old synthetic wording"})]}
    paths = [tmp_path / "before.jsonl", tmp_path / "after.jsonl"]
    for path in paths:
        path.write_text("")
        path.with_suffix(".run.json").write_text(json.dumps(manifest))
    with pytest.raises(SystemExit) as error:
        cli.main(["compare", "--data-dir", str(split), "--before", str(paths[0]), "--after", str(paths[1]),
                  "--out", str(tmp_path / "comparison.json")])
    assert error.value.code == 2
