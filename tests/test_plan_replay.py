"""Historical DEV replay exercises the real preparation, engine, scorer and vote."""
import json
from pathlib import Path

import pytest

from src.plan.pipeline import PlanConfig
from src.plan.run_identity import build_run_identity, question_digest, save_run_identity


@pytest.fixture
def historical_dev(tmp_path):
    from tests.conftest import _write_calendar

    split = tmp_path / "train"
    business = split / "data" / "biz_102"
    business.mkdir(parents=True)
    (business / "sales.csv").write_text(
        "Mã đơn,Ngày bán,Tên hàng,Số lượng,Đơn giá,Thành tiền\n"
        "A,01/06/2026,First,1,100,100\nA,01/06/2026,Second,1,23,23\n")
    (business / "README.md").write_text("""# Synthetic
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
    questions = [{"id": f"synthetic-q{i}", "business_id": "biz_102", "question": "Doanh thu tháng này?",
                  "as_of_date": "2026-06-16"} for i in range(1, 4)]
    (split / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions))
    (split / "answers.jsonl").write_text("".join(json.dumps({"id": q["id"], "type": "number", "answer": 123})
                                                + "\n" for q in questions))
    manifest = build_run_identity(split, questions, PlanConfig(), "gemma", examples=root / "src/plan/examples.jsonl")
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}
    sample = lambda n: {"status": "answered", "answer": {"type": "number", "answer": n}, "plans": [plan]}
    records = [{**questions[0], "question_hash": question_digest(questions[0]), "run_id": manifest["run_id"],
                "prediction": {"type": "number", "answer": 999}, "samples": [sample(999), sample(999)]},
               {**questions[1], "question_hash": question_digest(questions[1]), "run_id": manifest["run_id"],
                "prediction": {"type": "number", "answer": 123}, "samples": [sample(123)]}]
    path = tmp_path / "historical-dev.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    save_run_identity(path, manifest)
    return split, path, records, manifest


def test_cli_replays_actual_cohort_and_counts_missing_scope_as_abstention(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import main

    split, path, records, _ = historical_dev
    # A later append from another run must never replace the pinned cohort.
    with path.open("a") as f:
        f.write(json.dumps({**records[0], "run_id": "unrelated", "prediction": None}) + "\n")
    output, details = tmp_path / "aggregate.json", tmp_path / "details.jsonl"
    assert main(["--records", str(path), "--data-dir", str(split), "--work-dir", str(tmp_path / "cache"),
                 "--out", str(output), "--details", str(details)]) == 0
    report = json.loads(output.read_text())
    assert report["mode"] == "successful-only" and report["counterfactual"] is True
    assert {k: report["paired"]["before"]["all"][k] for k in ("n", "correct", "wrong", "abstained", "missing")} == {
        "n": 3, "correct": 1, "wrong": 1, "abstained": 1, "missing": 1}
    assert {k: report["paired"]["after"]["all"][k] for k in ("correct", "wrong", "abstained", "PA")} == {
        "correct": 1, "wrong": 0, "abstained": 2, "PA": 1 / 3}
    assert report["paired"]["transitions"] == {"W->C": 1, "C->A": 1, "A->A": 1}
    assert report["paired"]["after"]["per_business"]["biz_102"]["n"] == 3
    assert report["samples"]["actual_saved"] == report["samples"]["executed"] == 3
    assert report["failed_sample_recovery"]["recovered_samples"] == 0
    rows = [json.loads(line) for line in details.read_text().splitlines()]
    assert rows[0]["prediction"] == {"type": "number", "answer": 123}
    assert rows[1]["prediction"] is None and len(rows[1]["samples"]) == 1
    assert rows[2]["status"] == "missing_record"
    assert report["fingerprints"]["records_sha256"] and report["fingerprints"]["implementation"]
    assert all(Path(name).suffix in {".py", ".md", ".json", ".jsonl"}
               for name, _ in report["fingerprints"]["implementation"])
    assert report["fingerprints"]["cache_versions"]["semantic"]
    assert report["historical_vote_mismatches"] == 1
    assert report["executed_question_intersection"]["after"]["all"]["n"] == 2


def test_failed_sample_recovery_is_opt_in_and_reported_separately(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    records[1]["samples"].append({"status": "failed", "answer": None, "plans": records[0]["samples"][0]["plans"]})
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    control = replay(path, split, tmp_path / "control", tmp_path / "control.json")
    recovered = replay(path, split, tmp_path / "recovered", tmp_path / "recovered.json", successful_only=False)
    assert control["samples"]["skipped"]["historically_unsuccessful"] == 1
    assert control["paired"]["after"]["all"]["correct"] == 1
    assert recovered["paired"]["after"]["all"]["correct"] == 2
    assert recovered["failed_sample_recovery"] == {"attempted_samples": 1, "recovered_samples": 1,
                                                   "recovered_questions": 1}
    assert recovered["mode"] == "all-plans"


def test_format_one_derives_full_requested_business_scope_without_records(historical_dev, tmp_path):
    from shutil import copytree

    from scripts.diagnostics.replay_dev import replay
    from src.plan.run_identity import digest

    split, path, records, manifest = historical_dev
    copytree(split / "data/biz_102", split / "data/biz_103")
    extra = {"id": "synthetic-missing-business", "business_id": "biz_103", "question": "Doanh thu tháng này?",
             "as_of_date": "2026-06-16"}
    with (split / "questions.jsonl").open("a") as f:
        f.write(json.dumps(extra) + "\n")
    with (split / "answers.jsonl").open("a") as f:
        f.write(json.dumps({"id": extra["id"], "type": "number", "answer": 123}) + "\n")
    manifest.pop("business_ids")
    manifest.update(format=1, questions=manifest["questions"] + [question_digest(extra)])
    manifest["run_id"] = digest({k: v for k, v in manifest.items() if k != "run_id"})
    for record in records:
        record["run_id"] = manifest["run_id"]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    save_run_identity(path, manifest)
    report = replay(path, split, tmp_path / "legacy-cache", tmp_path / "legacy.json")
    assert report["legacy_business_scope_derived"] is True
    assert report["business_ids"] == ["biz_102", "biz_103"]
    assert report["historical_missing_records"] == 2
    assert report["paired"]["before"]["per_business"]["biz_103"]["missing"] == 1
    assert report["paired"]["after"]["per_business"]["biz_103"]["abstained"] == 1
    assert report["paired"]["after"]["all"]["n"] == 4
    assert report["paired"]["after"]["all"]["PA"] == .25


@pytest.mark.parametrize("version", [1, 2])
def test_missing_scope_only_allows_legacy_manifests_with_resolvable_hashes(historical_dev, tmp_path, version):
    from scripts.diagnostics.replay_dev import replay

    split, path, _, manifest = historical_dev
    manifest.pop("business_ids")
    manifest["format"] = version
    if version == 1:
        manifest["questions"].append("unresolved-question-hash")
    save_run_identity(path, manifest)
    with pytest.raises(ValueError):
        replay(path, split, tmp_path / "unused", tmp_path / "rejected.json")
    assert not (tmp_path / "unused").exists()


@pytest.mark.parametrize("fault", ["missing_manifest", "holdout_scope", "changed_question", "foreign_record"])
def test_unpinned_or_non_dev_inputs_fail_before_preparation(historical_dev, tmp_path, fault):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, manifest = historical_dev
    if fault == "missing_manifest":
        path.with_suffix(".run.json").unlink()
    elif fault == "holdout_scope":
        manifest["business_ids"] = ["biz_101"]
        save_run_identity(path, manifest)
    elif fault == "changed_question":
        questions = [json.loads(line) for line in (split / "questions.jsonl").read_text().splitlines()]
        questions[0]["question"] = "An edited input"
        (split / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions))
    else:
        records.append({**records[0], "id": "foreign-id", "business_id": "biz_101"})
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
    cache = tmp_path / "unused"
    with pytest.raises(ValueError):
        replay(path, split, cache, tmp_path / "rejected.json")
    assert not cache.exists()


def test_preparation_failure_abstains_visibly_without_changing_scope(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, _, _ = historical_dev
    (split / "data/biz_102/sales.csv").unlink()
    report = replay(path, split, tmp_path / "cache", tmp_path / "failed.json")
    assert report["paired"]["after"]["all"]["abstained"] == 3
    assert report["paired"]["after"]["all"]["prepare_failed"] == 3
    assert "biz_102" in report["preparation_failures"]
    assert report["samples"]["executed"] == 0


def test_replay_uses_last_actual_plan_and_skips_nested_model_abstentions(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    for sample in records[0]["samples"]:
        sample["plans"] += [{"type": "list", "items": [{"type": "unsupported"}]}, None]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    report = replay(path, split, tmp_path / "cache", tmp_path / "unsupported.json")
    assert report["samples"]["skipped"]["unsupported"] == 2
    assert report["paired"]["after"]["all"]["abstained"] == 3


def test_malformed_nested_saved_plan_is_counted_without_aborting_other_questions(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    for sample in records[0]["samples"]:
        sample["plans"] = [{"type": "list", "items": [None]}]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    report = replay(path, split, tmp_path / "cache", tmp_path / "malformed.json")
    assert report["samples"]["skipped"]["validation_failed"] == 2
    assert report["samples"]["executed"] == 1
    assert report["paired"]["after"]["all"]["abstained"] == 3


def test_replay_does_not_execute_rulebook_disabled_plans(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, _, _ = historical_dev
    (split / "rulebook.md").write_text("")
    report = replay(path, split, tmp_path / "cache", tmp_path / "guarded.json")
    assert report["samples"]["executed"] == 0
    assert report["samples"]["skipped"]["validation_failed"] == 3
    assert report["paired"]["after"]["all"]["abstained"] == 3


def test_recorded_plan_can_return_executor_unanswerable(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    for sample in records[0]["samples"]:
        sample["plans"] = [{"type": "number", "measure": "revenue", "period": {"kind": "year", "year": 2020}}]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    refs = [json.loads(line) for line in (split / "answers.jsonl").read_text().splitlines()]
    refs[0] = {"id": "synthetic-q1", "type": "unanswerable"}
    (split / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in refs))
    details = tmp_path / "details.jsonl"
    report = replay(path, split, tmp_path / "cache", tmp_path / "unanswerable.json", details=details)
    first = json.loads(details.read_text().splitlines()[0])
    assert first["prediction"]["type"] == "unanswerable"
    assert isinstance(first["prediction"]["reason"], str)
    assert report["paired"]["after"]["all"]["correct"] == 1


def test_missing_sample_plans_never_reuse_another_sample_plan(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    records[0]["samples"][0]["plans"] = []
    records[0]["samples"][1]["plans"] = [None]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    report = replay(path, split, tmp_path / "cache", tmp_path / "missing-plan.json")
    assert report["samples"]["skipped"]["missing_plan"] == 2
    assert report["samples"]["executed"] == 1
    assert report["paired"]["after"]["all"]["abstained"] == 3


def test_executor_failure_is_visible_and_never_gets_an_answer(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, records, _ = historical_dev
    for sample in records[0]["samples"]:
        sample["plans"] = [{"type": "percent", "measure": "cancel_rate",
                            "period": {"kind": "day", "date": "2026-06-10"}}]
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    report = replay(path, split, tmp_path / "cache", tmp_path / "execution-failed.json")
    assert report["samples"]["skipped"]["execution_failed"] == 2
    assert report["samples"]["executed"] == 3
    assert report["samples"]["answered"] == 1
    assert report["paired"]["after"]["all"]["abstained"] == 3


def test_existing_outputs_and_cache_cannot_be_overwritten(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay

    split, path, _, _ = historical_dev
    output = tmp_path / "existing.json"
    output.write_text("preserve")
    with pytest.raises(ValueError, match="exist"):
        replay(path, split, tmp_path / "cache", output)
    assert output.read_text() == "preserve"
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "sentinel").write_text("preserve")
    with pytest.raises(ValueError, match="fresh|empty"):
        replay(path, split, cache, tmp_path / "new.json")
    assert (cache / "sentinel").read_text() == "preserve"


@pytest.mark.parametrize("status", ["prepare_failed", "solve_failed"])
def test_terminal_failure_placeholders_never_become_replay_samples(historical_dev, tmp_path, status):
    from scripts.diagnostics.replay_dev import replay
    from src.plan.submit import terminal_failure

    split, path, records, manifest = historical_dev
    failure = terminal_failure(records[0], status, "Synthetic infrastructure failure")
    failure.update(run_id=manifest["run_id"], question_hash=question_digest(records[0]))
    path.write_text(json.dumps(failure) + "\n")
    details = tmp_path / "details.jsonl"
    report = replay(path, split, tmp_path / "cache", tmp_path / "aggregate.json", details=details)
    assert report["samples"]["actual_saved"] == report["samples"]["executed"] == 0
    assert report["samples"]["skipped"] == {}
    for arm in ("before", "after"):
        assert report["paired"][arm]["runtime"]["actual_samples"] == 0
        assert report["paired"][arm]["runtime"]["records_without_attempt_telemetry"] == 0
        assert report["paired"][arm]["all"]["abstained"] == 3
    assert all(row["samples"] == [] for row in map(json.loads, details.read_text().splitlines()))


def test_real_sample_attached_to_terminal_failure_keeps_unknown_usage(historical_dev, tmp_path):
    from scripts.diagnostics.replay_dev import replay
    from src.plan.submit import terminal_failure

    split, path, records, manifest = historical_dev
    failure = terminal_failure(records[0], "solve_failed", "Synthetic solve failure",
                               samples=[{"i": 0, "status": "solve_failed", "errors": ["Legacy missing telemetry"]}])
    failure.update(run_id=manifest["run_id"], question_hash=question_digest(records[0]))
    path.write_text(json.dumps(failure) + "\n")
    details = tmp_path / "details.jsonl"
    report = replay(path, split, tmp_path / "cache", tmp_path / "aggregate.json", details=details)
    assert report["samples"]["actual_saved"] == 1
    assert report["samples"]["executed"] == 0
    assert report["samples"]["skipped"] == {"historically_unsuccessful": 1}
    for arm in ("before", "after"):
        assert report["paired"][arm]["runtime"]["actual_samples"] == 1
        assert report["paired"][arm]["runtime"]["records_without_attempt_telemetry"] == 1
    assert len(json.loads(details.read_text().splitlines()[0])["samples"]) == 1
