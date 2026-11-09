"""Synthetic study integration; only model and Hub transport are replaced."""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import molab_study as study
from src.plan import eval as plan_eval, submit
from tests.conftest import GOOD_REPLY, _write_calendar


def test_config_json_preserves_order_and_isolates_overrides():
    configs = study.experiment_configs(experiments='{"base":{"preset":"tools"},"cool":{"preset":"tools","overrides":{"temperature":0.3}}}')
    assert list(configs) == ["base", "cool"]
    assert configs["base"].extended_tools and configs["base"].temperature == 0.6
    assert configs["cool"].temperature == 0.3
    configs["cool"].temperature = 0.9
    assert configs["base"].temperature == 0.6


@pytest.mark.parametrize("mapping", ['{}', '{"x":{},"x":{}}', '{"../escape":{}}', '{"":{}}', '{"x":null}', '{"x":{"overrides":{"temperature":"hot"}}}'])
def test_configs_reject_unsafe_or_ambiguous_inputs(mapping):
    with pytest.raises((ValueError, TypeError)):
        study.experiment_configs(experiments=mapping)


class Hub:
    def __init__(self, root):
        self.root, self.sha, self.uploads = root, "initial", []

    def create_repo(self, repo_id, **kwargs):
        self.root.mkdir(parents=True, exist_ok=True)

    def repo_info(self, repo_id, **kwargs):
        return SimpleNamespace(private=True, sha=self.sha)

    def list_repo_files(self, repo_id, **kwargs):
        return [str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()]

    def upload_folder(self, *, folder_path, path_in_repo, **kwargs):
        if getattr(self, "fail_uploads", 0):
            self.fail_uploads -= 1
            raise ConnectionError("transient synthetic Hub outage")
        if getattr(self, "fail_arm", None) and f"/{self.fail_arm}/" in path_in_repo:
            raise ConnectionError("synthetic Hub outage")
        self.uploads.append(path_in_repo)
        for source in Path(folder_path).rglob("*"):
            if source.is_file():
                target = self.root / path_in_repo / source.relative_to(folder_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        self.sha = f"commit-{len(self.uploads)}"
        return SimpleNamespace(oid=self.sha)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    from scripts import molab_runtime as runtime

    train = tmp_path / "train"
    train.mkdir()
    questions = []
    for biz in ("dev_a", "dev_b", "hold_secret"):
        folder = train / "data" / biz
        folder.mkdir(parents=True)
        (folder / "Sales.csv").write_text("Code,When,Product,Count,Price,Value\nA,02/06/2026,Tea,1,100,100\n", encoding="utf-8")
        (folder / "README.md").write_text("""# Shop
## Cột trong `Sales.csv`
- **Code**: mã đơn
- **When**: ngày bán
- **Product**: tên hàng
- **Count**: số lượng
- **Price**: đơn giá
- **Value**: thành tiền sau giảm
""", encoding="utf-8")
        questions.append({"id": f"q_{biz}", "business_id": biz, "question": "Doanh thu tháng này?", "as_of_date": "2026-06-30"})
    (train / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions))
    (train / "answers.jsonl").write_text("".join(json.dumps({"id": q["id"], "type": "number", "answer": 100}) + "\n" for q in questions))
    shutil.copyfile(Path(__file__).resolve().parents[1] / "data" / "train" / "rulebook.md", train / "rulebook.md")
    _write_calendar(train / "calendar.csv")
    split = tmp_path / "splits.json"
    split.write_text(json.dumps({"dev": ["dev_a", "dev_b"], "holdout": ["hold_secret"]}))
    monkeypatch.setattr(study, "SPLITS_PATH", split)
    hub = Hub(tmp_path / "hub")
    monkeypatch.setattr(runtime, "HfApi", lambda: hub)
    monkeypatch.setattr(runtime, "hf_hub_download", lambda *, filename, **kwargs: str(hub.root / filename))
    state = SimpleNamespace(calls=0, fail_temperature=None, served_root="synthetic-model")

    class Model:
        def __init__(self, *args):
            pass

        def check_model(self, expected_root=None):
            return {"id": "synthetic", "root": state.served_root, "parent": None}

        def chat(self, messages, temperature=0, **kwargs):
            state.calls += 1
            if temperature == state.fail_temperature or state.calls > getattr(state, "fail_after", float("inf")):
                raise ConnectionError("synthetic outage")
            callback = getattr(state, "on_chat", None)
            if callback:
                callback()
            return {"content": GOOD_REPLY, "finish_reason": "stop", "latency_s": 0.01, "completion_tokens": 10}

    for module in (study, plan_eval, submit):
        monkeypatch.setattr(module, "LLMClient", Model)
    for key in ("MODEL_PATH", "MODEL_ID", "MODEL_REVISION", "TOKENIZER_REVISION"):
        monkeypatch.delenv(key, raising=False)
    args = dict(train_dir=train, output_dir=tmp_path / "out", local_dir=tmp_path / "local", experiments=study.experiment_configs(), base_url="http://synthetic/v1", model="synthetic", workers=1, output_repo="owner/private", checkpoint_seconds=3600)
    return SimpleNamespace(args=args, state=state, hub=hub, questions=questions, tmp=tmp_path)


def test_real_dev_run_resumes_complete_records_and_trims_crashed_utf8_tail(sandbox):
    report = study.run_study(**sandbox.args)
    assert report["selected_arm"] == "tools"
    arm = report["arms"]["tools"]
    assert arm["summary"]["correct"] == 2 and arm["eligible"]
    records = Path(arm["output_dir"]) / "dev.jsonl"
    calls = sandbox.state.calls
    records.write_bytes(records.read_bytes() + b'{"broken":"\xe1\x80')
    resumed = study.run_study(**sandbox.args)
    assert resumed["selected_arm"] == "tools" and sandbox.state.calls == calls
    assert len(records.read_text().splitlines()) == 2
    assert len(arm["run_id"]) == 64 and arm["run_id"] in arm["checkpoint_prefix"]
    json.dumps(resumed, allow_nan=False)


def test_different_configs_have_separate_histories_and_preserve_failed_arm(sandbox):
    sandbox.args["experiments"] = study.experiment_configs(experiments={"broken": {"overrides": {"temperature": 0.2}}, "good": {"preset": "tools"}})
    sandbox.state.fail_temperature = 0.2
    report = study.run_study(**sandbox.args)
    assert report["selected_arm"] == "good"
    bad, good = report["arms"]["broken"], report["arms"]["good"]
    assert not bad["eligible"] and bad["error"] and good["eligible"]
    assert bad["run_id"] != good["run_id"]
    assert (Path(bad["output_dir"]) / "dev_validation.json").is_file()
    assert (Path(bad["output_dir"]) / "dev_summary.csv").is_file()
    assert list((sandbox.hub.root / bad["checkpoint_prefix"]).glob("dev*"))


@pytest.mark.parametrize("phase", ["run_holdout", "public_dir"])
def test_subset_cannot_authorize_production_before_inference(sandbox, phase):
    sandbox.args.update(dev_businesses=["dev_a"], **{phase: True if phase == "run_holdout" else sandbox.args["train_dir"]})
    with pytest.raises(ValueError, match="subset|full DEV"):
        study.run_study(**sandbox.args)
    assert sandbox.state.calls == 0


def test_holdout_uploads_only_all_row_aggregate(sandbox):
    report = study.run_study(**sandbox.args, run_holdout=True)
    assert report["holdout"]["correct"] == 1
    for path in sandbox.hub.root.rglob("*"):
        if path.is_file():
            assert "hold_secret" not in path.read_text(errors="replace")
            assert "q_hold_secret" not in path.read_text(errors="replace")
    assert not list(sandbox.args["output_dir"].rglob("holdout.jsonl"))


def test_fresh_pod_restores_dev_and_real_public_work_records(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    report = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    assert report["public"]["status"] == "complete"
    calls = sandbox.state.calls
    shutil.rmtree(sandbox.args["output_dir"])
    shutil.rmtree(sandbox.args["local_dir"])
    resumed = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    assert sandbox.state.calls == calls
    records = Path(resumed["public"]["work_dir"]) / "records.jsonl"
    assert records.is_file() and len(records.read_text().splitlines()) == 1
    changed = study.run_study(**sandbox.args, run_dev=False, public_dir=public, public_limit=2)
    assert changed["public"]["run_id"] != resumed["public"]["run_id"]
    assert sandbox.state.calls > calls


def test_restore_rejects_manifest_from_another_identity(sandbox):
    report = study.run_study(**sandbox.args)
    arm = report["arms"]["tools"]
    manifest = sandbox.hub.root / arm["checkpoint_prefix"] / "dev.run.json"
    content = json.loads(manifest.read_text())
    content["model"]["requested"] = "wrong-model"
    manifest.write_text(json.dumps(content))
    shutil.rmtree(sandbox.args["output_dir"])
    calls = sandbox.state.calls
    report = study.run_study(**sandbox.args)
    assert report["selected_arm"] is None
    assert "manifest" in report["arms"]["tools"]["error"]
    assert sandbox.state.calls == calls


def test_checkpoint_contains_verified_code_snapshot_without_environment_secrets(sandbox, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "synthetic-private-token-934753")
    report = study.run_study(**sandbox.args)
    arm = report["arms"]["tools"]
    snapshot = sandbox.hub.root / arm["checkpoint_prefix"] / "code_snapshot.zip"
    assert snapshot.is_file()
    with zipfile.ZipFile(snapshot) as archive:
        names = archive.namelist()
        assert "scripts/molab_study.py" in names and "src/plan/pipeline.py" in names
        assert all(name.startswith(("src/", "scripts/", "examples/")) for name in names)
        assert not any(b"synthetic-private-token-934753" in archive.read(name) for name in names)
    assert "git_dirty" in json.loads((Path(arm["output_dir"]) / "provenance.json").read_text())


def test_code_snapshot_refuses_a_token_value_present_in_source(sandbox, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "Repeatable, identity-scoped Molab studies")
    report = study.run_study(**sandbox.args)
    assert report["selected_arm"] is None
    assert "secret" in report["arms"]["tools"]["error"].lower()
    assert not list(sandbox.hub.root.rglob("code_snapshot.zip"))
    assert sandbox.state.calls == 0


def test_cli_help_works_as_a_direct_script_without_project_pythonpath(tmp_path):
    script = Path(study.__file__).resolve()
    result = subprocess.run([sys.executable, str(script), "--help"], cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "--experiments" in result.stdout and "--run-holdout" in result.stdout


def test_final_selection_report_is_backed_up_and_public_limit_is_labeled_preview(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    report = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    arm = report["arms"]["tools"]
    saved = json.loads((sandbox.hub.root / arm["checkpoint_prefix"] / "study.json").read_text())
    assert saved["selected_arm"] == "tools"
    assert saved["public"]["complete_public"] is False
    assert report["public"]["preview"] is True


def test_holdout_failure_saves_only_aggregate_then_blocks_public(sandbox):
    answers = sandbox.args["train_dir"] / "answers.jsonl"
    rows = [json.loads(line) for line in answers.read_text().splitlines()]
    rows[-1]["answer"] = 999
    answers.write_text("".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(RuntimeError, match="DEV validation"):
        study.run_study(**sandbox.args, run_holdout=True, public_dir=sandbox.tmp / "must-not-read")
    saved = json.loads((sandbox.args["output_dir"] / "molab-plan.json").read_text())
    assert saved["holdout"]["wrong"] == 1
    assert not list(sandbox.hub.root.rglob("public"))
    assert not list(sandbox.hub.root.rglob("holdout.jsonl"))


def test_checkpoint_outage_preserves_other_arm_results_then_fails_visibly(sandbox):
    sandbox.args["experiments"] = study.experiment_configs(experiments={"blocked": {"preset": "tools"}, "healthy": {"preset": "tools"}})
    sandbox.hub.fail_arm = "blocked"
    with pytest.raises(RuntimeError, match="checkpoint"):
        study.run_study(**sandbox.args)
    saved = json.loads((sandbox.args["output_dir"] / "molab-plan.json").read_text())
    assert saved["arms"]["healthy"]["summary"]["correct"] == 2
    assert saved["arms"]["blocked"]["checkpoint_error"]


def test_source_drift_between_arms_cannot_select_an_earlier_eligible_arm(sandbox):
    sandbox.args["experiments"] = study.experiment_configs(experiments={"first": {"preset": "tools"}, "second": {"preset": "tools"}})
    source = sandbox.args["train_dir"] / "data" / "dev_a" / "Sales.csv"
    def mutate_once():
        sandbox.state.on_chat = None
        source.write_text(source.read_text().replace(",100,100", ",200,200"))
    sandbox.state.on_chat = mutate_once
    report = study.run_study(**sandbox.args)
    assert report["arms"]["first"]["eligible"]
    assert report["selected_arm"] is None
    assert "source_files" in report["comparability"]["second"]["differences"]


def test_public_infrastructure_failures_retry_three_times_and_remain_failed(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    sandbox.state.fail_after = 4  # Two agreeing samples for each DEV question.
    with pytest.raises(RuntimeError, match="infrastructure failures"):
        study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    records = list(sandbox.args["local_dir"].rglob("records.jsonl"))
    rows = [json.loads(line) for line in records[0].read_text().splitlines()]
    assert len(rows) == 3 and all(row["status"] == "solve_failed" for row in rows)
    assert any('"status": "failed"' in p.read_text() for p in sandbox.hub.root.rglob("info.json"))


def test_public_absent_released_source_is_explicitly_allowed(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    shutil.rmtree(public / "data" / "dev_a")
    report = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    assert report["public"]["status"] == "complete"
    assert report["public"]["absent_source_businesses"] == ["dev_a"]
    rows = [json.loads(line) for line in (Path(report["public"]["work_dir"]) / "records.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["status"] == "prepare_failed"


def test_different_studies_never_share_local_public_prediction_records(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    first = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    sandbox.args["output_dir"] = sandbox.tmp / "another-study-output"
    second = study.run_study(**sandbox.args, study_name="another-study", public_dir=public, public_limit=1)
    assert first["public"]["work_dir"] != second["public"]["work_dir"]
    assert (Path(first["public"]["work_dir"]) / "records.jsonl").is_file()


def test_output_directory_rejects_a_different_study_label_before_inference(sandbox):
    study.run_study(**sandbox.args)
    calls = sandbox.state.calls
    with pytest.raises(ValueError, match="belongs to study"):
        study.run_study(**sandbox.args, study_name="wrong-study")
    assert sandbox.state.calls == calls


def test_recovered_backup_clears_error_in_uploaded_report_and_status(sandbox):
    sandbox.args["experiments"] = study.experiment_configs(experiments={"first": {"preset": "tools"}, "second": {"preset": "tools"}})
    sandbox.hub.fail_uploads = 6
    report = study.run_study(**sandbox.args)
    for arm in report["arms"].values():
        remote = sandbox.hub.root / arm["checkpoint_prefix"]
        assert all("checkpoint_error" not in saved for saved in json.loads((remote / "study.json").read_text())["arms"].values())
        assert "checkpoint_error" not in json.loads((remote / "status.json").read_text())


def test_public_existing_broken_source_is_not_treated_as_a_missing_release(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    shutil.rmtree(public / "data" / "dev_a")
    (public / "data" / "dev_a").write_text("corrupted extraction")
    with pytest.raises(RuntimeError, match="infrastructure failures"):
        study.run_study(**sandbox.args, public_dir=public, public_limit=1)


def test_restore_rejects_record_ids_even_when_the_hash_is_known(sandbox):
    report = study.run_study(**sandbox.args)
    arm = report["arms"]["tools"]
    records = sandbox.hub.root / arm["checkpoint_prefix"] / "dev.jsonl"
    rows = [json.loads(line) for line in records.read_text().splitlines()]
    rows[0]["id"] = "unknown-question"
    records.write_text("".join(json.dumps(row) + "\n" for row in rows))
    shutil.rmtree(sandbox.args["output_dir"])
    calls = sandbox.state.calls
    report = study.run_study(**sandbox.args)
    assert report["selected_arm"] is None
    assert "records" in report["arms"]["tools"]["error"]
    assert sandbox.state.calls == calls


def test_returned_and_local_report_include_pinned_hub_receipts(sandbox):
    public = sandbox.tmp / "public"
    shutil.copytree(sandbox.args["train_dir"], public)
    report = study.run_study(**sandbox.args, public_dir=public, public_limit=1)
    local = json.loads((sandbox.args["output_dir"] / "molab-plan.json").read_text())
    arm = report["arms"]["tools"]
    assert report["output_repo"] == "owner/private"
    assert arm["last_hf_revision"] == sandbox.hub.sha
    assert local["arms"]["tools"]["last_hf_revision"] == arm["last_hf_revision"]
    assert report["public"]["output_repo"] == "owner/private"
    assert report["public"]["hf_revision"].startswith("commit-")
    assert local["public"]["hf_revision"] == report["public"]["hf_revision"]
    assert arm["checkpoint_prefix"] == f"studies/molab-plan/tools/{arm['run_id']}"
