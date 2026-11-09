#!/usr/bin/env python3
"""Frozen DEV-only diagnostics. Default action only freezes a label-blind cohort."""
import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.agent.llm import LLMClient
from src.agent.runner import read_jsonl
from src.plan.experiments import actual_samples, comparability, load_run_records, paired_report, partition_businesses
from src.plan.pipeline import PlanConfig
from src.plan.run_identity import build_run_identity, digest, file_digest, question_digest, save_run_identity
from src.plan.submit import EXAMPLES, make_pipeline, pending, plan, prepare, record_prepare_failures
from scripts.molab_runtime import experiment_lock

SALT = "v5-behavior-2026-11-09"
ARMS = {
    "source-control": {}, "intent": {"intent_checks": True}, "facts": {"source_fact_checks": True},
    "compact": {"tool_docs": "compact"}, "structured": {"structured_output": True},
    "combined": {"intent_checks": True, "source_fact_checks": True, "tool_docs": "compact", "structured_output": True},
}
PHASES = ("calibration", "evaluation")
QUESTION_KEYS = ("id", "business_id", "question", "as_of_date")


def select_cohorts(questions, businesses):
    """Question hashes alone choose four per held-out DEV business; no reference input."""
    partition = partition_businesses(businesses, salt=SALT)
    if len(partition["discovery"]) != 10 or any(len(partition[p]) != 5 for p in PHASES):
        raise ValueError("this frozen protocol requires the canonical 20-business DEV partition")
    dev = set(businesses)
    questions = [{k: q[k] for k in QUESTION_KEYS} for q in questions if q["business_id"] in dev]
    if len({q["id"] for q in questions}) != len(questions):
        raise ValueError("duplicate DEV question IDs")
    cohorts = {}
    for phase in PHASES:
        selected = []
        for business in partition[phase]:
            rows = [q for q in questions if q["business_id"] == business]
            if len(rows) < 4:
                raise ValueError(f"fewer than four questions for {business}")
            ranked = sorted(rows, key=lambda q: (hashlib.sha256(f"{SALT}\0{question_digest(q)}".encode()).hexdigest(), q["id"]))
            selected.extend(ranked[:4])
        cohorts[phase] = selected
    return {"salt": SALT, "partition": partition, "cohorts": cohorts}


def arm_config(arm, phase, discovery):
    if arm not in ARMS or phase not in PHASES or phase == "evaluation" and arm not in {"source-control", "combined"}:
        raise ValueError("evaluation permits only source-control and frozen combined")
    return PlanConfig(n_samples=3, max_tokens=4096, max_repairs=2, temperature=.6,
                      extended_tools=True, allowed_example_businesses=tuple(sorted(discovery)), **ARMS[arm])


def example_identity(path, discovery):
    rows = [row for row in read_jsonl(path) if row.get("business_id") in set(discovery)]
    if not rows:
        raise ValueError("discovery example pool is empty")
    return {"full_pool_sha256": file_digest(path), "allowed_rows_sha256": digest(rows),
            "allowed_rows": len(rows), "businesses": sorted(discovery),
            "rows_per_business": dict(sorted(Counter(row["business_id"] for row in rows).items()))}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def freeze_selection(data_dir, output, examples):
    businesses = json.loads((ROOT / "src/plan/splits.json").read_text())["dev"]
    selection = select_cohorts(read_jsonl(data_dir / "questions.jsonl"), businesses)
    selection["examples"] = example_identity(examples, selection["partition"]["discovery"])
    selection["splits_sha256"] = file_digest(ROOT / "src/plan/splits.json")
    path = output / "selection.json"
    if path.exists() and json.loads(path.read_text()) != selection:
        raise ValueError("frozen cohort or example pool changed; use a new study directory")
    if not path.exists():
        write_json(path, selection)
    return selection


def extra_telemetry(records):
    requests = conflicts = conflict_questions = 0
    decisions = Counter()
    for rec in records.values():
        has_conflict = False
        for sample in actual_samples(rec):
            stack = list(sample.get("plans") or [])
            while stack:
                node = stack.pop()
                if not isinstance(node, dict):
                    continue
                requests += node.get("type") == "unanswerable"
                if isinstance(node.get("items"), list):
                    stack.extend(node["items"])
                if isinstance(node.get("compare"), dict):
                    stack.append(node["compare"].get("other"))
            decisions.update(c["decision"] for c in sample.get("source_fact_certificates", []))
            count = sum(f.get("state") == "contradiction" and (f.get("origin") != "model" or f.get("field") == "entities")
                        for f in sample.get("intent_findings", []))
            conflicts += count
            has_conflict |= count > 0
        conflict_questions += has_conflict
    return {"fact_requests": requests, "fact_decisions": dict(decisions),
            "enforced_intent_conflicts": conflicts, "intent_conflict_questions": conflict_questions}


def run_arm(args, selection):
    started = time.monotonic()
    cfg = arm_config(args.arm, args.phase, selection["partition"]["discovery"])
    questions = selection["cohorts"][args.phase]
    arm_dir = args.output / args.phase / args.arm
    records_path = arm_dir / "records.jsonl"
    expected = args.expected_model
    if not expected:
        raise ValueError("run requires --expected-model or MODEL_PATH/MODEL_ID for the pinned artifact")
    llm = LLMClient(args.base_url, args.model)
    served = llm.check_model(expected)
    identity = build_run_identity(args.data_dir, questions, cfg, args.model, examples=args.examples,
                                  base_url=args.base_url, model_info=served, workers=args.workers)
    if not identity["model"]["local_files"] and not (identity["model"]["revision"] and identity["model"]["tokenizer_revision"]):
        raise ValueError("model and tokenizer need local artifact fingerprints or explicit pinned revisions")
    identity["study"] = {"purpose": "diagnostic_only_no_promotion", "salt": SALT, "phase": args.phase, "arm": args.arm,
                         "selection_sha256": digest(selection), "example_pool": selection["examples"],
                         "harness_sha256": file_digest(Path(__file__)), "workers": args.workers}
    identity["run_id"] = digest({k: v for k, v in identity.items() if k != "run_id"})
    manifest = records_path.with_suffix(".run.json")
    if manifest.exists() and json.loads(manifest.read_text()) != identity:
        raise ValueError("existing arm identity differs; frozen runs cannot mix implementations or inputs")
    if records_path.exists():
        if not manifest.exists():
            raise ValueError("records lack their run manifest")
        expected_questions = {q["id"]: question_digest(q) for q in questions}
        for record in read_jsonl(records_path):
            if record.get("run_id") != identity["run_id"] or record.get("question_hash") != expected_questions.get(record.get("id")):
                raise ValueError("records do not belong to the frozen cohort and run")
    save_run_identity(records_path, identity)
    todo = pending(questions, records_path, identity["run_id"])
    dbs, failed = prepare(args.data_dir, {q["business_id"] for q in questions}, args.work_dir, llm=None)
    write_json(arm_dir / "preparation.json", {"prepared": sorted(dbs), "failed": failed})
    ready = record_prepare_failures(todo, dbs, failed, records_path, run_id=identity["run_id"])
    if ready:
        pipe = make_pipeline(args.data_dir, dbs, args.work_dir, llm, examples_path=args.examples)
        plan(pipe, ready, cfg, records_path, args.workers, run_id=identity["run_id"])
    records, _ = load_run_records(records_path)
    write_json(arm_dir / "completion.json", {"expected": len(questions), "recorded": len(records),
               "infrastructure_failures": sum(r.get("status") in {"prepare_failed", "solve_failed"} for r in records.values()),
               "run_id": identity["run_id"], "wall_seconds": round(time.monotonic() - started, 3), **extra_telemetry(records)})
    return 0 if len(records) == len(questions) and not any(r.get("status") in {"prepare_failed", "solve_failed"} for r in records.values()) else 2


def validate_records(records, questions):
    expected = {q["id"]: question_digest(q) for q in questions}
    if set(records) != set(expected):
        raise ValueError("incomplete or extra records: finish the frozen cohort before reporting")
    if any(record.get("question_hash") != expected[qid] for qid, record in records.items()):
        raise ValueError("record question hashes do not match the frozen cohort")


def report(args, selection):
    questions = selection["cohorts"][args.phase]
    ids = {q["id"] for q in questions}
    # References enter only after cohorts are frozen, only for these selected DEV IDs.
    gold = {r["id"]: r for r in read_jsonl(args.data_dir / "answers.jsonl") if r["id"] in ids}
    before, before_id = load_run_records(args.output / args.phase / "source-control/records.jsonl")
    validate_records(before, questions)
    arms = [args.arm] if args.arm else (["combined"] if args.phase == "evaluation" else [a for a in ARMS if a != "source-control"])
    reports = {}
    for arm in arms:
        arm_config(arm, args.phase, selection["partition"]["discovery"])
        after, after_id = load_run_records(args.output / args.phase / arm / "records.jsonl")
        validate_records(after, questions)
        if before_id.get("study", {}).get("harness_sha256") != after_id.get("study", {}).get("harness_sha256"):
            raise ValueError("paired harness implementation changed")
        comparison = comparability(before_id, after_id)
        if not comparison["same_inputs_and_runtime"] or comparison["implementation_changed"]:
            raise ValueError("paired arms differ in source, examples, model, runtime or implementation")
        if any(identity.get("study", {}).get("selection_sha256") != digest(selection) for identity in (before_id, after_id)):
            raise ValueError("paired arms do not match the frozen cohort")
        reports[arm] = {**paired_report(questions, gold, before, after), "comparability": comparison,
                        "before_extra": extra_telemetry(before), "after_extra": extra_telemetry(after),
                        "before_run_id": before_id["run_id"], "after_run_id": after_id["run_id"]}
    write_json(args.output / args.phase / "paired-report.json", {"diagnostic_only": True, "selection_sha256": digest(selection), "arms": reports})
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", choices=("plan", "prepare", "run", "report"), default="plan")
    parser.add_argument("--phase", choices=PHASES, default="calibration")
    parser.add_argument("--arm", choices=tuple(ARMS))
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/train")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/v5-behavior")
    parser.add_argument("--work-dir", type=Path, default=ROOT / "outputs/v5-behavior/cache")
    parser.add_argument("--examples", type=Path, default=EXAMPLES)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--base-url", default=os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1"))
    parser.add_argument("--model", default=os.environ.get("MODEL_NAME", "gemma"))
    parser.add_argument("--expected-model", default=os.environ.get("MODEL_PATH") or os.environ.get("MODEL_ID"))
    args = parser.parse_args(argv)
    if args.workers < 1 or args.action == "run" and args.arm is None:
        parser.error("workers must be positive and run requires --arm")
    with experiment_lock(args.output):
        selection = freeze_selection(args.data_dir, args.output, args.examples)
        if args.arm:
            arm_config(args.arm, args.phase, selection["partition"]["discovery"])
        if args.action == "run":
            return run_arm(args, selection)
        if args.action == "report":
            return report(args, selection)
        if args.action == "prepare":
            dbs, failed = prepare(args.data_dir, selection["partition"][args.phase], args.work_dir, llm=None)
            write_json(args.output / args.phase / "preparation.json", {"prepared": sorted(dbs), "failed": failed})
            return 0 if not failed else 2
        print(json.dumps({"selection_sha256": digest(selection), "partition": selection["partition"],
                          "cohort_sizes": {p: len(selection["cohorts"][p]) for p in PHASES}, "examples": selection["examples"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
