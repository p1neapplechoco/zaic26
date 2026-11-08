"""Explicit experimental treatments and DEV-only, paired diagnostics."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from src.agent.runner import read_jsonl
from src.evaluator import score_single_prediction
from src.plan.pipeline import PlanConfig


def preset_config(name="source-only", **overrides):
    presets = {
        "source-only": {},
        "tools": {"extended_tools": True},
        "planner": {"cutoff_recovery": "short", "retrieval": "intent", "intent_checks": True},
        "v4": {"extended_tools": True, "cutoff_recovery": "short", "retrieval": "intent", "intent_checks": True},
    }
    if name not in presets:
        raise ValueError(f"unknown preset: {name}")
    return PlanConfig(**(presets[name] | overrides))


def partition_businesses(businesses, salt="rework-v4"):
    businesses = sorted(set(businesses))
    if len(businesses) < 3:
        raise ValueError("at least three businesses are required")
    ranked = sorted(businesses, key=lambda b: hashlib.sha256(f"{salt}\0{b}".encode()).hexdigest())
    discovery = len(ranked) // 2
    calibration = max(1, (len(ranked) - discovery) // 2)
    return {"discovery": sorted(ranked[:discovery]),
            "calibration": sorted(ranked[discovery:discovery + calibration]),
            "evaluation": sorted(ranked[discovery + calibration:])}


def load_run_records(path):
    path = Path(path)
    manifest_path = path.with_suffix(".run.json")
    if not manifest_path.is_file():
        raise ValueError(f"missing run manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text())
    if not manifest.get("run_id"):
        raise ValueError("run manifest has no run_id")
    records = {r["id"]: r for r in read_jsonl(path) if r.get("run_id") == manifest["run_id"]}
    return records, manifest


def _outcome(record, ref):
    return {1: "C", -1: "W", 0: "A"}[score_single_prediction(record.get("prediction"), ref)]


def _metrics(questions, gold, records):
    outcomes = Counter(_outcome(records.get(q["id"], {}), gold[q["id"]]) for q in questions)
    n, c, w = len(questions), outcomes["C"], outcomes["W"]
    return {"n": n, "correct": c, "wrong": w, "abstained": outcomes["A"],
            "missing": sum(q["id"] not in records for q in questions),
            "prepare_failed": sum(records.get(q["id"], {}).get("status") == "prepare_failed" for q in questions),
            "solve_failed": sum(records.get(q["id"], {}).get("status") == "solve_failed" for q in questions),
            "PA": (c - w) / n if n else None, "precision": c / (c + w) if c + w else None,
            "coverage": (c + w) / n if n else None}


def actual_samples(record):
    """Real saved sample slots, excluding infrastructure diagnostic placeholders."""
    return [s for s in (record.get("samples") or [])
            if s.get("status") not in {"prepare_failed", "solve_failed"}
            or any(k in s for k in ("i", "attempts", "plans", "answer"))]


def _arm_report(questions, gold, records):
    measured = correct_pool = regret = calls = cutoff_events = cutoff_questions = samples = 0
    usage = {k: {"sum_known": 0, "known_attempts": 0, "unknown_attempts": 0}
             for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens")}
    records_without_attempt_telemetry = 0
    intent_calls = 0
    latencies = []
    for q in questions:
        rec = records.get(q["id"], {})
        candidates = actual_samples(rec)
        samples += len(candidates)
        answers = [s["answer"] for s in candidates if s.get("answer")]
        if answers:
            measured += 1
            has_correct = any(score_single_prediction(a, gold[q["id"]]) == 1 for a in answers)
            correct_pool += has_correct
            regret += has_correct and _outcome(rec, gold[q["id"]]) != "C"
        attempts = [a for s in candidates for a in s.get("attempts", [])]
        records_without_attempt_telemetry += bool(candidates) and not attempts
        calls += len(attempts)
        cuts = sum(a.get("finish_reason") == "length" for a in attempts)
        cutoff_events += cuts
        cutoff_questions += cuts > 0
        intent_attempt = rec.get("intent_extraction")
        if isinstance(intent_attempt, dict):
            intent_calls += 1
        for attempt in attempts + ([intent_attempt] if isinstance(intent_attempt, dict) else []):
            for key, counts in usage.items():
                value = attempt.get(key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    counts["sum_known"] += value
                    counts["known_attempts"] += 1
                else:
                    counts["unknown_attempts"] += 1
        if isinstance(rec.get("latency_s"), (int, float)):
            latencies.append(rec["latency_s"])
    latencies.sort()
    quantile = lambda p: latencies[round((len(latencies) - 1) * p)] if latencies else None
    return {"all": _metrics(questions, gold, records),
            "per_business": {b: _metrics([q for q in questions if q["business_id"] == b], gold, records)
                             for b in sorted({q["business_id"] for q in questions})},
            "candidate_pool": {"measured_questions": measured, "has_correct": correct_pool, "selector_regret": regret},
            "runtime": {"planner_calls": calls, "intent_calls": intent_calls, "actual_samples": samples,
                        "cutoff_events": cutoff_events, "cutoff_questions": cutoff_questions,
                        "records_without_attempt_telemetry": records_without_attempt_telemetry,
                        "usage": usage, "latency_p50_s": quantile(.5), "latency_p95_s": quantile(.95)}}


def paired_report(questions, gold, before, after):
    missing_gold = {q["id"] for q in questions} - gold.keys()
    if missing_gold:
        raise ValueError(f"missing reference answers for {len(missing_gold)} questions")
    transitions = Counter(f"{_outcome(before.get(q['id'], {}), gold[q['id']])}->{_outcome(after.get(q['id'], {}), gold[q['id']])}"
                          for q in questions)
    first, second = _arm_report(questions, gold, before), _arm_report(questions, gold, after)
    points = lambda arm: arm["all"]["correct"] - arm["all"]["wrong"]
    return {"before": first, "after": second, "transitions": dict(transitions), "net_points": points(second) - points(first)}


def comparability(before, after):
    """Surface confounders instead of silently presenting mismatched runs as an ablation."""
    fixed = ("business_ids", "questions", "source_files", "examples", "model", "runtime")
    differences = [k for k in fixed if before.get(k) != after.get(k)]
    return {"same_inputs_and_runtime": not differences, "differences": differences,
            "config_before": before.get("config"), "config_after": after.get("config"),
            "implementation_changed": before.get("implementation") != after.get("implementation")}


def preparation_report(split_dir, businesses, work_dir):
    from src.plan.semantic import SEM_VERSION, load_semantic
    from src.agent.data_layer import CACHE_VERSION
    from src.plan.submit import prepare

    businesses = sorted(set(businesses))
    dbs, failed = prepare(Path(split_dir), businesses, Path(work_dir), llm=None)
    result = {}
    for b in businesses:
        if b not in dbs:
            result[b] = {"status": "failed", "error": failed.get(b, "missing database")}
            artifact = Path(work_dir) / "sem" / f"{b}.semantic.json"
            if artifact.is_file():
                try:
                    sem = load_semantic(Path(work_dir) / "sem", b)
                    result[b].update(semantic_status=sem.status, checks=sem.checks,
                                     diagnostics_from_saved_artifact=True,
                                     diagnostics_current=failed.get(b, "").startswith("norm_fail:"),
                                     source_errors=sem.profile.get("source_errors", []),
                                     source_bindings=sem.profile.get("source_bindings", []),
                                     capabilities=sem.profile.get("capabilities", {}))
                except Exception as error:
                    result[b]["diagnostics_error"] = f"{type(error).__name__}: {error}"
            else:
                result[b]["diagnostics_error"] = "preparation failed before saving semantic diagnostics"
            continue
        sem = load_semantic(Path(work_dir) / "sem", b)
        with sem.connect() as conn:
            counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("orders", "lines")}
        result[b] = {"status": sem.status, **counts, "checks": sem.checks,
                     "source_errors": sem.profile.get("source_errors", []),
                     "source_bindings": sem.profile.get("source_bindings", {}),
                     "capabilities": sem.profile.get("capabilities", {})}
    return {"source_cache_version": CACHE_VERSION, "semantic_version": SEM_VERSION,
            "expected_businesses": len(businesses), "prepared_businesses": len(dbs), "businesses": result}
