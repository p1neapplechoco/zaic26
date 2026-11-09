"""Synthetic cohort/config checks; never reads benchmark questions or answers."""
import importlib.util
from dataclasses import asdict
from pathlib import Path

import pytest


def module():
    path = Path(__file__).with_name("run_paired.py")
    assert path.is_file(), "paired diagnostic harness missing"
    spec = importlib.util.spec_from_file_location("v5_paired", path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def questions():
    return [{"id": f"b{b}-q{q}", "business_id": f"b{b}", "question": f"Synthetic {q}?", "as_of_date": "2026-06-16"}
            for b in range(20) for q in range(7)]


def test_frozen_selection_is_order_independent_disjoint_and_gold_blind():
    harness = module()
    data = questions()
    businesses = sorted({q["business_id"] for q in data})
    first = harness.select_cohorts(data, businesses)
    second = harness.select_cohorts([{**q, "answer": "arbitrary label"} for q in reversed(data)], list(reversed(businesses)))
    assert first == second
    assert len(first["partition"]["discovery"]) == 10
    for phase in ("calibration", "evaluation"):
        selected = first["cohorts"][phase]
        assert len(selected) == 20
        assert {q["business_id"] for q in selected} == set(first["partition"][phase])
        assert all(sum(q["business_id"] == b for q in selected) == 4 for b in first["partition"][phase])
        assert not any("answer" in q for q in selected)
    assert not ({q["id"] for q in first["cohorts"]["calibration"]} & {q["id"] for q in first["cohorts"]["evaluation"]})


def test_incomplete_or_duplicate_cohort_is_rejected():
    harness = module()
    data = questions()
    businesses = sorted({q["business_id"] for q in data})
    with pytest.raises(ValueError):
        harness.select_cohorts(data + [data[0]], businesses)
    with pytest.raises(ValueError):
        harness.select_cohorts(data[:2], businesses)


def test_single_factor_arms_preserve_seed_budget_and_discovery_example_filter():
    harness = module()
    discovery = ["b1", "b2"]
    control = asdict(harness.arm_config("source-control", "calibration", discovery))
    for arm, changed in [("intent", {"intent_checks"}), ("facts", {"source_fact_checks"}),
                         ("compact", {"tool_docs"}), ("structured", {"structured_output"}),
                         ("combined", {"intent_checks", "source_fact_checks", "tool_docs", "structured_output"})]:
        config = asdict(harness.arm_config(arm, "calibration", discovery))
        assert {key for key in config if config[key] != control[key]} == changed
        assert (config["n_samples"], config["max_tokens"], config["max_repairs"], config["temperature"]) == (3, 4096, 2, .6)
        assert config["allowed_example_businesses"] == ("b1", "b2")
        assert config["extended_tools"] is True and config["cutoff_recovery"] == "legacy"
    with pytest.raises(ValueError):
        harness.arm_config("intent", "evaluation", discovery)


def test_discovery_pool_fingerprint_ignores_non_discovery_content_but_records_full_pool(tmp_path):
    import json
    harness = module()
    path = tmp_path / "examples.jsonl"
    rows = [{"business_id": "a", "question": "A", "plan": {"type": "number", "measure": "revenue"}},
            {"business_id": "b", "question": "B", "plan": {"type": "number", "measure": "qty"}}]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    first = harness.example_identity(path, ["a"])
    rows[1]["question"] = "Changed outside discovery"
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
    second = harness.example_identity(path, ["a"])
    assert first["allowed_rows_sha256"] == second["allowed_rows_sha256"]
    assert first["full_pool_sha256"] != second["full_pool_sha256"]
    assert first["allowed_rows"] == 1


def test_extra_telemetry_counts_verified_facts_and_enforced_conflicts():
    harness = module()
    records = {"q": {"samples": [{"plans": [{"type": "unanswerable", "fact": "staff"}],
                                "source_fact_certificates": [{"decision": "unknown"}],
                                "intent_findings": [{"origin": "model", "field": "measure", "state": "contradiction"},
                                                    {"origin": "deterministic", "field": "measure", "state": "contradiction"}]}]}}
    result = harness.extra_telemetry(records)
    assert result["fact_requests"] == 1 and result["fact_decisions"] == {"unknown": 1}
    assert result["enforced_intent_conflicts"] == 1 and result["intent_conflict_questions"] == 1


def test_extra_telemetry_survives_malformed_saved_plans():
    harness = module()
    records = {"q": {"samples": [{"plans": [None, "bad", {"type": "list", "items": ["bad", 42, {"type": "unanswerable", "fact": "staff"}]},
                                           {"type": "number", "compare": "bad"}], "intent_findings": []}]}}
    assert harness.extra_telemetry(records)["fact_requests"] == 1


def test_report_requires_complete_matching_records():
    harness = module()
    qs = questions()[:2]
    assert hasattr(harness, "validate_records"), "report completeness guard missing"
    records = {q["id"]: {"question_hash": harness.question_digest(q)} for q in qs}
    harness.validate_records(records, qs)
    with pytest.raises(ValueError, match="incomplete"):
        harness.validate_records({qs[0]["id"]: records[qs[0]["id"]]}, qs)
    records[qs[0]["id"]]["question_hash"] = "stale"
    with pytest.raises(ValueError, match="question"):
        harness.validate_records(records, qs)
