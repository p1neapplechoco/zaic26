#!/usr/bin/env python3
"""Verify frozen V46 synthetic predictions, then score them without model calls.

This scoring process opens references only after every suite passes terminal gates.
Outputs: ROOT/results/{results.json,per-question-scores.jsonl,REPORT.md}.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
FREEZE_SHA = "aeb372a1a05e495f09e80814bb8b51331625a42d852a7d8aabf6ef87d0c58e5e"
CONFIG_SHA = "29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8"
CORPUS_SHA = "a55ffa31883561d30e835f3fad5c3d7671a8354f85d7022dfc66b7e9b443e856"
EVALUATOR_SHA = "957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77"
WEIGHT_SHA = "5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d"
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
MODEL = "gemma-43c9d014b231-43c9d014b231"
EXPECTED = {"synall": (104, 12), "synf": (104, 12), "synh": (104, 12),
            "synth": (40, 4), "synth2": (64, 8), "synth3": (72, 8),
            "synth3_held": (72, 8), "synth4": (54, 6), "synth4_held": (54, 6)}
TERMINAL_FILES = {"records.run.json", "records.jsonl", "submission.jsonl",
                  "preparation.json", "attempt-records.jsonl"}
QUESTION_KEYS = ("id", "business_id", "question", "as_of_date")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), default=str).encode()).hexdigest()


def question_digest(row):
    return digest({key: row.get(key) for key in QUESTION_KEYS})


def contained(root, value):
    path = Path(value)
    path = path if path.is_absolute() else root / path
    require(not path.is_symlink(), f"symlink artifact: {path}")
    resolved = path.resolve()
    require(resolved.is_relative_to(root.resolve()), f"artifact outside run root: {path}")
    return resolved


def tree_hashes(root):
    require(root.is_dir() and not root.is_symlink(), f"missing/linked tree: {root}")
    result = {}
    for path in sorted(root.rglob("*")):
        require(not path.is_symlink(), f"symlink in frozen tree: {path}")
        if path.is_file():
            require(path.suffix not in {".wal", ".tmp"}, f"unfinished artifact: {path}")
            result[path.relative_to(root).as_posix()] = sha(path)
    return result


def index(rows, expected, label):
    require(all(isinstance(row, dict) and isinstance(row.get("id"), str) for row in rows),
            f"invalid row identity: {label}")
    ids = [row["id"] for row in rows]
    require(len(ids) == len(set(ids)) and set(ids) == expected,
            f"missing/extra/duplicate IDs: {label}")
    return {row["id"]: row for row in rows}


def infrastructure(record):
    return bool(record.get("retryable")
                or record.get("status") in {"prepare_failed", "solve_failed", "llm_error"}
                or any(sample.get("status") == "llm_error" for sample in record.get("samples", [])))


def summarize(rows):
    counts = Counter(row["score"] for row in rows)
    require(set(counts) <= {-1, 0, 1}, "invalid individual score")
    n, correct, wrong, abstain = len(rows), counts[1], counts[-1], counts[0]
    return {"total_questions": n, "correct": correct, "wrong": wrong, "abstain": abstain,
            "penalized_accuracy": round((correct - wrong) / n, 6) if n else 0.0,
            "correct_rate": round(correct / n, 4) if n else 0,
            "wrong_rate": round(wrong / n, 4) if n else 0,
            "abstain_rate": round(abstain / n, 4) if n else 0,
            "coverage": (correct + wrong) / n if n else None,
            "precision": correct / (correct + wrong) if correct + wrong else None,
            "score_sum": sum(row["score"] for row in rows)}


def grouped(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return {name: summarize(values) for name, values in sorted(groups.items())}


def atomic_text(path, text):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def verify_all(root):
    """Validate all inference artifacts before opening any reference file."""
    results, source = root / "results", root / "source"
    pins = {}

    def pin(path, expected=None):
        path = contained(root, path)
        actual = sha(path)
        require(expected is None or actual == expected, f"frozen digest differs: {path}")
        pins[str(path)] = actual
        return path

    terminal = read(pin(results / "inference-terminal.json"))
    require(terminal.get("complete") is True and terminal.get("ready_for_scoring") is True
            and terminal.get("source_unchanged") is True
            and terminal.get("reference_contents_opened") is False
            and terminal.get("runner_failures") == []
            and terminal.get("infrastructure_remaining") == 0
            and terminal.get("expected_suites") == 9
            and terminal.get("expected_questions") == terminal.get("recorded_questions") == 668,
            "all suites must be complete, reference-blind, and frozen before scoring")
    manifest = read(pin(root / "dataset-manifest.json", terminal["dataset_manifest_sha256"]))
    specs = manifest["datasets"]
    require(len(specs) == 9 and {spec["name"] for spec in specs} == set(EXPECTED),
            "dataset manifest must contain the nine archive suites exactly once")
    run = read(pin(results / "run-manifest.json", terminal["run_manifest_sha256"]))
    for key, expected in {"source_freeze_sha256": FREEZE_SHA, "config_sha256": CONFIG_SHA,
                          "corpus_sha256": CORPUS_SHA, "model_revision": REVISION,
                          "tokenizer_revision": REVISION, "model": MODEL}.items():
        require(run.get(key) == expected, f"unexpected global run identity: {key}")
    require(run.get("dataset_manifest_sha256") == terminal["dataset_manifest_sha256"]
            and run.get("reference_contents_opened") is False
            and terminal.get("source_freeze_sha256") == FREEZE_SHA,
            "global source/data/reference-blind identity differs")
    pin(root / "run_evaluation.py", run["runner_sha256"])
    service = read(pin(root / "model-service.json", run["model_service_receipt_sha256"]))
    require(service.get("revision") == REVISION and service.get("weight_sha256") == WEIGHT_SHA
            and service.get("metadata_verified") is True and run.get("weight_sha256") == WEIGHT_SHA
            and run.get("model_id") == "google/gemma-4-12B-it",
            "pinned model-service verification differs")
    freeze = read(pin(source / "research/v46-goal/source-freeze.json", FREEZE_SHA))
    for name, expected in freeze.items():
        pin(contained(source, name), expected)
    production = {p.relative_to(source).as_posix() for p in (source / "src").rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    require(production == {name for name in freeze if name.startswith("src/")},
            "unexpected/missing frozen production source file")
    pin(source / "src/evaluator.py", EVALUATOR_SHA)
    pin(source / "research/v46-goal/candidate-config.json", CONFIG_SHA)
    pin(source / "src/plan/examples.jsonl", CORPUS_SHA)
    require(run.get("config") == read(source / "research/v46-goal/candidate-config.json"),
            "global configuration differs from frozen V46")
    receipts = {r["suite"]: r for r in terminal["suites"]}
    require(len(terminal["suites"]) == 9 and set(receipts) == set(EXPECTED), "terminal suites differ")
    verified = []
    for spec in specs:
        name, directory = spec["name"], results / spec["name"]
        require((spec["n_questions"], spec["n_businesses"]) == EXPECTED[name], f"wrong counts: {name}")
        split = contained(root, spec["input_dir"])
        input_hashes = tree_hashes(split)
        require(input_hashes == spec["input_files_sha256"], f"input snapshot differs: {name}")
        require(not any(Path(path).name.lower() in {"answers.jsonl", "gold.jsonl"} for path in input_hashes),
                f"labels present in inference input: {name}")
        for path, checksum in input_hashes.items():
            pin(split / path, checksum)
        receipt = read(pin(directory / "terminal-receipt.json"))
        require(receipt == receipts[name] and receipt.get("complete") is True
                and receipt.get("pending_ids") == receipt.get("infrastructure_ids") == []
                and receipt.get("expected_questions") == receipt.get("recorded")
                == receipt.get("terminal_noninfra") == spec["n_questions"]
                and receipt.get("inputs_unchanged") is True
                and receipt.get("native_contexts_unchanged") is True
                and receipt.get("reference_contents_opened") is False,
                f"suite terminal gates failed: {name}")
        require(set(receipt["terminal_files"]) == TERMINAL_FILES, f"incomplete artifact freeze: {name}")
        for path, checksum in receipt["terminal_files"].items():
            pin(directory / path, checksum)
        identity = read(directory / "records.run.json")
        run_id = digest({k: v for k, v in identity.items() if k != "run_id"})
        require(identity["run_id"] == receipt["run_id"] == run_id
                and identity.get("orchestrator") == run and identity.get("suite") == spec
                and identity.get("input_hashes") == input_hashes
                and identity.get("config") == run["config"]
                and identity.get("examples") == CORPUS_SHA
                and identity.get("preparation_policy") == (
                    "frozen submit.prepare with runtime LLM metadata fallback enabled; source failures retained as abstentions"),
                f"suite identity differs: {name}")
        for path, checksum in identity["implementation"]:
            pin(contained(source / "src", path), checksum)
        model = identity["model"]
        require(model.get("requested") == MODEL and model.get("revision") == REVISION
                and model.get("tokenizer_revision") == REVISION
                and model.get("served", {}).get("id") == MODEL
                and model.get("served") == run.get("served_model"),
                f"model identity differs: {name}")
        preparation = read(directory / "preparation.json")
        work = root / "work" / name
        require(preparation.get("llm_metadata_fallback_enabled") is True
                and tree_hashes(work) == preparation["files"],
                f"native preparation snapshot differs: {name}")
        for path, checksum in preparation["files"].items():
            pin(work / path, checksum)
        questions = jsonl(split / "questions.jsonl")
        require(len(questions) == spec["n_questions"]
                and all(set(q) == set(QUESTION_KEYS) for q in questions)
                and len({q["business_id"] for q in questions}) == spec["n_businesses"]
                and identity["questions"] == [question_digest(q) for q in questions],
                f"question population differs: {name}")
        ids = {q["id"] for q in questions}
        index(questions, ids, f"{name} questions")
        records = index(jsonl(directory / "records.jsonl"), ids, f"{name} records")
        predictions = index(jsonl(directory / "submission.jsonl"), ids, f"{name} submission")
        attempts = jsonl(directory / "attempt-records.jsonl")
        latest, attempts_by_id = {}, Counter()
        for record in attempts:
            require(record.get("id") in ids and record.get("run_id") == run_id
                    and "gold" not in record and "correct" not in record,
                    f"foreign/contaminated attempt record: {name}")
            latest[record["id"]] = record
            attempts_by_id[record["id"]] += 1
        require(latest == records, f"canonical records differ from terminal attempts: {name}")
        for question in questions:
            qid = question["id"]
            record = records[qid]
            prediction = record.get("prediction")
            require(record.get("run_id") == run_id and record.get("data_version") == "8:36"
                    and record.get("question_hash") == question_digest(record) == question_digest(question)
                    and not infrastructure(record) and "gold" not in record and "correct" not in record,
                    f"nonterminal/foreign/contaminated record: {name}/{qid}")
            require(prediction is None or isinstance(prediction, dict) and "id" not in prediction,
                    f"invalid selected prediction: {name}/{qid}")
            canonical = {"id": qid, **(prediction or {"type": "abstain"})}
            require(predictions[qid] == canonical, f"submission differs from selected prediction: {name}/{qid}")
        infra = {"final_infrastructure_failures": sum(infrastructure(r) for r in records.values()),
                 "infrastructure_attempts": sum(infrastructure(r) for r in attempts),
                 "questions_with_infrastructure_attempt": len({r["id"] for r in attempts if infrastructure(r)}),
                 "total_attempts": len(attempts), "retry_attempts": len(attempts) - len(records),
                 "source_preparation_failures": sum(r.get("status") == "source_preparation_failed" for r in records.values()),
                 "source_preparation_failed_businesses": len({r["business_id"] for r in records.values()
                                                              if r.get("status") == "source_preparation_failed"}),
                 "pending_questions": 0, "runner_failures": 0}
        require(infra["source_preparation_failures"] == receipt["source_preparation_failures"]
                and len(attempts) == receipt["attempts"], f"receipt counts differ: {name}")
        verified.append({"spec": spec, "questions": questions, "records": records,
                         "predictions": predictions, "infrastructure": infra,
                         "statuses": dict(Counter(r["status"] for r in records.values())),
                         "run_id": run_id, "attempts_by_id": attempts_by_id})
    require(sum(v["infrastructure"]["source_preparation_failures"] for v in verified)
            == terminal["source_preparation_failures"], "global preparation-failure count differs")
    return verified, pins


def score(root):
    verified, pins = verify_all(root)
    evaluator_path = root / "source/src/evaluator.py"
    spec = importlib.util.spec_from_file_location("frozen_v46_evaluator", evaluator_path)
    evaluator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evaluator)
    details, suites, reference_hashes = [], {}, {}
    # This is the first point where references may be opened: all nine suites are frozen.
    for suite in verified:
        manifest = suite["spec"]
        name = manifest["name"]
        gold_path = contained(root, manifest["gold_path"])
        gold_sha = sha(gold_path)
        require(manifest.get("gold_sha256", gold_sha) == gold_sha, f"reference digest differs: {name}")
        reference_hashes[str(gold_path)] = gold_sha
        ids = set(suite["predictions"])
        references = index(jsonl(gold_path), ids, f"{name} references")
        rows = []
        for question in suite["questions"]:
            qid = question["id"]
            prediction, reference = suite["predictions"][qid], references[qid]
            record = suite["records"][qid]
            rows.append({"suite": name, "id": qid, "business_id": question["business_id"],
                         "reference_type": reference["type"], "predicted_type": prediction.get("type"),
                         "score": evaluator.score_single_prediction(prediction, reference),
                         "status": record["status"], "attempts": suite["attempts_by_id"][qid],
                         "final_infrastructure_failure": infrastructure(record),
                         "source_preparation_failure": record["status"] == "source_preparation_failed"})
        metrics = summarize(rows)
        official = evaluator.evaluate_dataset(suite["predictions"], str(gold_path))
        require(all(metrics[key] == value for key, value in official.items() if key != "per_type_stats"),
                f"independent question-score summation disagrees with evaluator: {name}")
        by_type = grouped(rows, "reference_type")
        require({key: {"total": value["total_questions"], **{k: value[k] for k in ("correct", "wrong", "abstain")}}
                 for key, value in by_type.items()} == official["per_type_stats"],
                f"per-answer-type summation disagrees with evaluator: {name}")
        suites[name] = {"metrics": metrics, "official_evaluator": official,
                        "independent_summation_matches": True, "per_business": grouped(rows, "business_id"),
                        "per_answer_type": by_type, "infrastructure": suite["infrastructure"],
                        "statuses": suite["statuses"], "run_id": suite["run_id"]}
        details.extend(rows)
    aggregates = {}
    for name, selected in {"all_668": list(EXPECTED),
                           "nonduplicated_564": [s for s in EXPECTED if s not in {"synth", "synth2"}]}.items():
        rows = [row for row in details if row["suite"] in selected]
        infra_keys = next(iter(suites.values()))["infrastructure"]
        aggregates[name] = {"suites": selected, "metrics": summarize(rows),
                            "per_business": grouped(rows, "business_id"),
                            "per_answer_type": grouped(rows, "reference_type"),
                            "infrastructure": {key: sum(suites[s]["infrastructure"][key] for s in selected)
                                               for key in infra_keys}}
    require(aggregates["all_668"]["metrics"]["total_questions"] == 668
            and aggregates["nonduplicated_564"]["metrics"]["total_questions"] == 564,
            "aggregate population differs")
    # Recheck bytes and full trees after scoring, including additions/removals.
    _, after_pins = verify_all(root)
    require(after_pins == pins and all(sha(Path(path)) == checksum for path, checksum in reference_hashes.items()),
            "inference or reference artifacts changed during scoring")
    note = ("The archive has 668 set-question cases, 230 unique question IDs, and 26 unique business IDs. "
            "synth (40) and synth2 (64) partition synall's questions and share its per-business data, "
            "but their standalone rulebooks differ. The 564-case aggregate excludes synth/synth2. "
            "synf/synh and the held suites reuse question IDs with changed datasets. These cases "
            "are not all independent; IDs are scoped by suite, and no independence claim is made.")
    output = {"created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "suites": suites, "aggregates": aggregates, "overlap_note": note,
              "verification": {"passed": True, "all_suites_terminal_before_scorer_reference_read": True,
                               "inference_model_received_reference_answers": False,
                               "initial_inventory_reference_inspection": (
                                   "Before inference, a separate archive inventory parsed reference rows "
                                   "to check IDs and field/type schemas. Answer values were not displayed "
                                   "or supplied to the inference model, prompts, or retrieval corpus."),
                               "independent_per_question_summation_matches": True,
                               "independent_matching_implementation": False,
                               "source_freeze_sha256": FREEZE_SHA, "evaluator_sha256": EVALUATOR_SHA,
                               "scoring_script_sha256": sha(__file__), "frozen_artifact_sha256": pins,
                               "reference_sha256": reference_hashes, "model_revision": REVISION}}
    report = ["# Frozen V46 synthetic evaluation", "", note, "",
              "PA = (correct − wrong) / questions. Abstentions contribute zero. "
              "Inference was reference-blind: V46 received no reference answers. The scorer opened "
              "references after all suites passed terminal and hash checks. A separate initial inventory "
              "had parsed reference rows to inspect IDs and field/type schemas; answer values were not "
              "displayed or used to tune V46.", "",
              "| Set | Questions | Correct | Wrong | Abstain | PA | Source preparation failures | Final infrastructure failures |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, entry in [*suites.items(), *aggregates.items()]:
        metrics, infra = entry["metrics"], entry["infrastructure"]
        report.append(f"| {name} | {metrics['total_questions']} | {metrics['correct']} | {metrics['wrong']} | "
                      f"{metrics['abstain']} | {metrics['penalized_accuracy']:.6f} | "
                      f"{infra['source_preparation_failures']} | {infra['final_infrastructure_failures']} |")
    infra = aggregates["all_668"]["infrastructure"]
    report += ["", f"Infrastructure attempts: {infra['infrastructure_attempts']}; questions with such attempts: "
               f"{infra['questions_with_infrastructure_attempt']}; retries: {infra['retry_attempts']}; "
               f"pending questions: {infra['pending_questions']}; runner failures: {infra['runner_failures']}.", "",
               "Source preparation incompatibilities remain in the denominator as abstentions and are reported "
               "separately from infrastructure failures. V46 source, configuration, and retrieval corpus were unchanged.", "",
               "The frozen official evaluator and an independent aggregation of its individual question scores agree "
               "for every suite and answer type. This checks aggregation; it is not a second implementation of answer matching.", "",
               "Full metrics and artifact hashes are in results.json. Per-question scores, without answer "
               "values, are in per-question-scores.jsonl.", ""]
    for label, field in (("Per-business results", "per_business"), ("Per-answer-type results", "per_answer_type")):
        report += [f"## {label}", "", "| Set | Group | Questions | Correct | Wrong | Abstain | PA |",
                   "|---|---|---:|---:|---:|---:|---:|"]
        for name, entry in [*suites.items(), *aggregates.items()]:
            for group, metrics in entry[field].items():
                report.append(f"| {name} | {group} | {metrics['total_questions']} | {metrics['correct']} | "
                              f"{metrics['wrong']} | {metrics['abstain']} | {metrics['penalized_accuracy']:.6f} |")
        report.append("")
    directory = root / "results"
    atomic_text(directory / "per-question-scores.jsonl", "".join(json.dumps(row, ensure_ascii=False, allow_nan=False)
                                                              + "\n" for row in details))
    atomic_text(directory / "results.json", json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    atomic_text(directory / "REPORT.md", "\n".join(report))
    print(json.dumps({"aggregates": {key: value["metrics"] for key, value in aggregates.items()},
                      "verification_passed": True}, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/marimo/v46-synthetic-eval-20261116"))
    args = parser.parse_args(argv)
    root = args.root.resolve()
    # Share the runner lock so prediction writes cannot overlap verification or scoring.
    with (root / "results/runner.lock").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        score(root)


if __name__ == "__main__":
    main()
