"""Fictional gate-order checks for the independent public scorer."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import types

import pytest


HELPER = Path(__file__).with_name("independent_public_score.py")
RUN_ID = "1" * 64
MANIFEST = "2" * 64
FREEZE = "3" * 64
PREFLIGHT = "4" * 64
PIN_FILE = "5" * 64
TERMINAL = {name: f"{i:064x}" for i, name in enumerate((
    "attempt-records.jsonl", "evaluation-oracle-freeze.json", "evaluation.json",
    "frozen-artifacts.after.json", "frozen-artifacts.before.json", "metrics.json", "records.jsonl",
    "records.run.json", "submission.jsonl",
), start=101)}
TERMINAL["records.run.json"] = MANIFEST
RUNNER = "b81c4e63c94d69e9e40d2a1b316a7e9c0beb840888e9776942c0909c0d90aa0d"
READINESS = "78b53a9623654933e8e342c1853e6f84c03777abd202d306b797198fab9a72aa"
REMOTE = "/marimo/zaic26-v38"
MODEL = "gemma-43c9d014b231-43c9d014b231"
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"


class ReferenceReached(Exception):
    pass


@pytest.mark.parametrize("damage,error", [
    ("incomplete", "run is incomplete or failed terminal gates"),
    ("foreign_manifest", "artifact digest differs: .*records.run.json"),
    ("wrong_terminal_pin", "artifact digest differs: .*evaluation.json"),
    ("wrong_preflight_pin", "artifact digest differs: .*public-preflight.json"),
    ("wrong_prepared_root", "wrong V38 public prepared root"),
    ("wrong_runner_path", "frozen V38 public runner differs"),
    ("wrong_freeze", "artifact digest differs: .*source-freeze.json"),
    ("wrong_model_revision", "model identity differs"),
    ("preflight_differs", "terminal snapshot differs"),
    ("incomplete_records", "incomplete canonical output"),
    ("wrong_data_version", "foreign question record"),
    ("embedded_gold", "nonterminal/contaminated question record"),
    ("submission_drift", "submission differs from canonical selected predictions"),
    ("output_digest_drift", "canonical output digest mismatch"),
    ("empty_oracle", "evaluation reference receipt is incomplete or changed"),
    ("partial_oracle", "evaluation reference receipt is incomplete or changed"),
    ("complete", None),
])
def test_reference_access_follows_terminal_identity_and_canonical_gates(monkeypatch, tmp_path, damage, error):
    spec = importlib.util.spec_from_file_location("fictional_v38_scorer", HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.MAIN, helper.SOURCE = tmp_path, tmp_path / "source"
    run = tmp_path / "terminal"
    config = {}
    reference = tmp_path / "submissions/public_test_answers_double_checked/submission.jsonl"
    fixed = {
        REMOTE + "/data/public_test/questions.jsonl": "questions",
        REMOTE + "/research/v34-goal/source-freeze.json": FREEZE,
        REMOTE + "/research/v34-goal/full_public.py": RUNNER,
        REMOTE + "/research/v34-goal/runner_readiness.py": READINESS,
        REMOTE + "/submissions/public_test_answers_double_checked/submission.jsonl": "ref",
        REMOTE + "/submissions/public_test_answers_double_checked/leaderboard-result.json": "receipt",
    }
    before = {"fixed": fixed, "prepared_root": REMOTE + "/local/v38-goal/public"}
    if damage == "wrong_prepared_root":
        before["prepared_root"] = REMOTE + "/local/v34-goal/public"
    elif damage == "wrong_runner_path":
        fixed[REMOTE + "/research/v38-goal/full_public.py"] = fixed.pop(REMOTE + "/research/v34-goal/full_public.py")
    questions = [{"id": str(i)} for i in range(1000)]
    records = [dict(q, run_id=RUN_ID, data_version="8:34", question_hash=q["id"], prediction=None,
                    status="all_failed", samples=[]) for q in questions]
    submission = [dict(q, type="abstain") for q in questions]
    model = {"requested": MODEL, "revision": REVISION, "tokenizer_revision": REVISION,
             "served": {"id": MODEL, "root": "google/gemma-4-12B-it"}}
    manifest = {"run_id": RUN_ID, "implementation": [], "config": config, "model": model,
                "questions": [q["id"] for q in questions],
                "full_public": {"frozen_artifacts": before, "runner_sha256": RUNNER,
                                "reference_used_only_after_all_terminal": True}}
    metrics = {"run_id": RUN_ID, "manifest_sha256": MANIFEST, "n": 1000, "expected_questions": 1000,
               "all_terminal_noninfra": True, "frozen_artifacts_unchanged": True, "infrastructure_record_ids": [],
               "inference_reference_blind": True, "evaluation": {}, "submission_sha256": TERMINAL["submission.jsonl"],
               "records_sha256": TERMINAL["records.jsonl"], "config": config}
    preflight = {"checked": True, "n": 1000, "semantic_version": 34, "config": config, "frozen_artifacts": before}
    if damage == "incomplete":
        metrics["n"] = 999
    elif damage == "wrong_model_revision":
        model["tokenizer_revision"] = "different"
    elif damage == "preflight_differs":
        preflight["frozen_artifacts"] = {}
    elif damage == "incomplete_records":
        records.pop()
    elif damage == "wrong_data_version":
        records[0]["data_version"] = "8:32"
    elif damage == "embedded_gold":
        records[0]["gold"] = "synthetic"
    elif damage == "submission_drift":
        submission[0] = dict(questions[0], type="number", answer=7)
    elif damage == "output_digest_drift":
        metrics["records_sha256"] = "different"
    reference_pins = {path: sha for path, sha in fixed.items() if "/submissions/" in path}
    if damage == "empty_oracle":
        reference_pins = {}
    elif damage == "partial_oracle":
        reference_pins.pop(REMOTE + "/submissions/public_test_answers_double_checked/leaderboard-result.json")
    oracle = {"unchanged": True, "before": reference_pins, "after": reference_pins}
    files = {"metrics.json": metrics, "records.run.json": manifest, "source-freeze.json": {},
             "candidate-config.json": config, "frozen-artifacts.before.json": before,
             "frozen-artifacts.after.json": dict(before, unchanged=True), "public-preflight.json": preflight,
             "evaluation-oracle-freeze.json": oracle,
             "review-pins.json": {"run_id": RUN_ID, "source_freeze_sha256": FREEZE,
                                  "preflight_sha256": PREFLIGHT, "files": TERMINAL}}
    attempted_reference = []
    checked_outputs = []

    def fake_sha(path):
        if path in (reference, reference.with_name("leaderboard-result.json")):
            attempted_reference.append(path)
            raise ReferenceReached
        if path.parent == run and path.name in {"records.jsonl", "submission.jsonl"}:
            checked_outputs.append(path.name)
        if path.name == "records.run.json" and damage == "foreign_manifest":
            return "different"
        if path.name == "evaluation.json" and damage == "wrong_terminal_pin":
            return "different"
        if path.parent == run:
            return TERMINAL[path.name]
        return {
            "source-freeze.json": "different" if damage == "wrong_freeze" else FREEZE,
            "public-preflight.json": "different" if damage == "wrong_preflight_pin" else PREFLIGHT,
            "review-pins.json": PIN_FILE,
            "candidate-config.json": helper.CONFIG_SHA, "questions.jsonl": "questions",
        }[path.name]

    modules = {name: types.ModuleType(name) for name in
               ("src", "src.plan", "src.plan.run_identity", "scripts", "scripts.score_public")}
    modules["src"].__file__ = str(helper.SOURCE / "src/__init__.py")
    identity = modules["src.plan.run_identity"]
    identity.digest = lambda value: RUN_ID
    identity.question_digest = lambda question: question["id"]
    scorer = modules["scripts.score_public"]
    scorer.__file__ = str(helper.SOURCE / "scripts/score_public.py")
    scorer.read_jsonl = lambda path: {"questions.jsonl": questions, "records.jsonl": records,
                                     "submission.jsonl": submission}[path.name]
    scorer.index = lambda rows: {row["id"]: row for row in rows}
    modules["scripts"].score_public = scorer
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(helper, "sha", fake_sha)
    monkeypatch.setattr(helper, "read", lambda path: deepcopy(files[path.name]))
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "argv", ["scorer", "--run", str(run), "--preflight", str(tmp_path / "public-preflight.json"),
                                     "--pins", str(tmp_path / "review-pins.json"), "--pins-sha256", PIN_FILE])
    if error:
        with pytest.raises(RuntimeError, match=error):
            helper.main()
        assert not attempted_reference
    else:
        with pytest.raises(ReferenceReached):
            helper.main()
        assert attempted_reference == [reference]
        assert set(checked_outputs) == {"records.jsonl", "submission.jsonl"}
