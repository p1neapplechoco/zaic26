"""Release gates reject regressions and malformed deliverables without real data/model calls."""
import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def release():
    path = Path(__file__).with_name("release.py")
    assert path.is_file(), "release runner is not implemented"
    spec = importlib.util.spec_from_file_location("v5_release", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validation(c=955, w=56, n=1103):
    from src.plan.run_identity import digest
    identity = {"format": 2, "config": {"extended_tools": True}, "business_ids": ["synthetic"],
                "questions": ["synthetic-question-hash"] * n}
    identity["run_id"] = digest(identity)
    metrics = {"n": n, "correct": c, "wrong": w, "abstained": n-c-w,
               "PA": (c-w)/n, "precision": c/(c+w), "coverage": (c+w)/n,
               "expected_questions": n, "recorded_questions": n, "missing": 0,
               "prepare_failed": 0, "solve_failed": 0}
    return {"format": 2, "run_id": identity["run_id"], "identity": identity,
            "config": identity["config"], "business_ids": ["synthetic"],
            "business_preparation_failures": {}, "expected_businesses": 1,
            "prepared_businesses": 1, "per_business": {"synthetic": {**metrics, "prepared": True}}, **metrics}


@pytest.mark.parametrize("c,w,want", [(990, 90, "combined"), (954,55,"combined"),
                                      (953,55,"control"), (800,100,"control")])
def test_gate_uses_fresh_control_net_points_and_existing_precision_gate(release, c, w, want):
    assert release.choose_arm("combined", {"control": validation(), "combined": validation(c,w)}) == want


def test_incomplete_candidate_falls_back_only_to_control(release):
    broken = validation(1000, 20)
    broken["solve_failed"] = 1
    assert release.choose_arm("combined", {"control": validation(), "combined": broken,
                                           "compact": validation(1050, 0)}) == "control"


def test_bad_control_fails_closed_even_if_candidate_passes(release):
    with pytest.raises(RuntimeError, match="DEV validation"):
        release.choose_arm("combined", {"control": validation(800,100), "combined": validation(1050,0)})


def test_historical_holdout_is_descriptive_not_a_floor(release):
    assert release.choose_arm("combined", {"control": validation(900,60),
                                           "combined": validation(901,60)}) == "combined"


def test_gate_checks_manifest_integrity_and_control_can_win_without_optional_arm(release):
    assert release.choose_arm("control", {"control": validation()}) == "control"
    broken = validation()
    broken["identity"]["config"]["extended_tools"] = False
    with pytest.raises(RuntimeError, match="DEV validation"):
        release.choose_arm("control", {"control": broken})


def test_public_artifact_validates_types_order_counts_and_hash(release, tmp_path):
    path = tmp_path / "submission.jsonl"
    path.write_text('{"id":"a","type":"number","answer":3}\n{"id":"b","type":"abstain"}\n')
    result = release.artifact_info(path, ["a", "b"])
    assert result["questions"] == 2 and result["answered"] == 1 and result["abstained"] == 1
    import hashlib
    assert result["sha256"] == hashlib.sha256(b'{"id":"a","type":"number","answer":3}\n{"id":"b","type":"abstain"}\n').hexdigest()


@pytest.mark.parametrize("rows", [
    [{"id":"a","type":"number","answer":float("nan")}],
    [{"id":"a","type":"boolean","answer":12}],
    [{"id":"a","type":"abstain","answer":0}],
    [{"id":"other","type":"abstain"}],
    [{"id":"a","type":"abstain"}, {"id":"a","type":"abstain"}],
])
def test_public_artifact_rejects_invalid_or_incomplete_output(release, tmp_path, rows):
    path = tmp_path / "submission.jsonl"
    path.write_text("".join(json.dumps(r)+"\n" for r in rows))
    with pytest.raises((ValueError, RuntimeError)):
        release.artifact_info(path, ["a"])
