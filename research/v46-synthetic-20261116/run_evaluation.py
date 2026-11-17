#!/usr/bin/env python3
"""Reference-blind orchestration of the unchanged frozen V46 on new suites.

Runtime layout: ROOT/source, ROOT/dataset-manifest.json, ROOT/inputs/<suite>.
Outputs and native contexts live in ROOT/results/<suite> and ROOT/work/<suite>.
The manifest's gold_path is metadata only; this program never opens it.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
import fcntl
import hashlib
import importlib.metadata
import json
import multiprocessing
import os
from pathlib import Path
import sys
import time
import traceback

sys.dont_write_bytecode = True
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
MODEL = "gemma-43c9d014b231-43c9d014b231"
FREEZE_SHA = "aeb372a1a05e495f09e80814bb8b51331625a42d852a7d8aabf6ef87d0c58e5e"
CONFIG_SHA = "29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8"
CORPUS_SHA = "a55ffa31883561d30e835f3fad5c3d7671a8354f85d7022dfc66b7e9b443e856"
WEIGHT_SHA = "5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d"
QUESTION_KEYS = {"id", "business_id", "question", "as_of_date"}
INFRA_RETRIES = 2
PREPARATION_WORKERS = 8


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def atomic_write(path, value, *, rows=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        if rows:
            for row in value:
                stream.write(json.dumps(row, ensure_ascii=False, default=str, allow_nan=False) + "\n")
        else:
            json.dump(value, stream, ensure_ascii=False, indent=2, default=str, allow_nan=False)
            stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def tree_hashes(root):
    root = Path(root)
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise RuntimeError(f"symlink in pinned input/context tree: {path}")
        if path.is_file():
            if path.suffix == ".wal" or path.suffix == ".tmp":
                raise RuntimeError(f"unfinished artifact: {path}")
            result[path.relative_to(root).as_posix()] = sha(path)
    return result


def source_snapshot(source):
    freeze_path = source / "research/v46-goal/source-freeze.json"
    if sha(freeze_path) != FREEZE_SHA:
        raise RuntimeError("V46 source-freeze SHA256 mismatch")
    freeze = json.loads(freeze_path.read_text())
    actual = {name: sha(source / name) for name in freeze}
    if actual != freeze:
        raise RuntimeError("frozen V46 payload changed")
    production = {p.relative_to(source).as_posix() for p in (source / "src").rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    if production != {name for name in freeze if name.startswith("src/")}:
        raise RuntimeError("unexpected/missing production source file")
    return actual


def pin_json(path, value):
    path = Path(path)
    if path.exists():
        if json.loads(path.read_text()) != value:
            raise RuntimeError(f"resume manifest changed; use a fresh run root: {path}")
    else:
        atomic_write(path, value)


def verified_model_service(root):
    path = root / "model-service.json"
    receipt = json.loads(path.read_text())
    if (receipt.get("revision") != REVISION or receipt.get("weight_sha256") != WEIGHT_SHA
            or receipt.get("metadata_verified") is not True):
        raise RuntimeError("local model-service receipt does not verify the pinned V46 checkpoint")
    return path


def recover_tail(path):
    if not path.exists() or not path.stat().st_size:
        return
    with path.open("rb+") as stream:
        data = stream.read()
        lines = data.splitlines(keepends=True)
        try:
            json.loads(lines[-1])
        except (ValueError, UnicodeDecodeError):
            if lines[-1].endswith(b"\n"):
                raise RuntimeError(f"invalid complete journal row: {path}")
            with path.with_name("truncated-tails.log").open("ab") as backup:
                backup.write(lines[-1] + b"\n")
                backup.flush()
                os.fsync(backup.fileno())
            stream.truncate(len(data) - len(lines[-1]))
            stream.flush()
            os.fsync(stream.fileno())


def infrastructure(record):
    # Match the full_public retry rule; source preparation failures have a distinct status.
    return bool(record.get("retryable")
                or record.get("status") in {"prepare_failed", "solve_failed", "llm_error"}
                or any(s.get("status") == "llm_error" for s in record.get("samples", [])))


def preparation_is_infrastructure(error):
    text = str(error).lower()
    return any(word in text for word in (
        "modulenotfounderror", "importerror", "permissionerror", "memoryerror",
        "no space left", "too many open files", "cannot allocate memory",
        "resource temporarily unavailable", "brokenprocesspool", "segmentation fault",
        "input/output error", "oserror:", "filenotfounderror:",
        "apiconnectionerror", "apitimeouterror", "ratelimiterror", "internalservererror",
        "authenticationerror", "permissiondeniederror", "badrequesterror", "apistatuserror",
        "connectionerror", "timeouterror", "connecterror", "readtimeout", "httperror",
        "unhandledpreparationerror",
    ))


def status_for(name, questions, records, attempts):
    current = list(records.values())
    infra = [r["id"] for r in current if infrastructure(r)]
    pending = [q["id"] for q in questions if q["id"] not in records]
    return {
        "suite": name, "expected_questions": len(questions), "recorded": len(current),
        "terminal_noninfra": len(current) - len(infra),
        "answered": sum(bool(r.get("prediction")) for r in current),
        "abstained": sum(not r.get("prediction") for r in current),
        "source_preparation_failures": sum(r.get("status") == "source_preparation_failed" for r in current),
        "statuses": dict(Counter(r.get("status") for r in current)),
        "pending_ids": pending, "infrastructure_ids": infra,
        "attempts": sum(attempts.values()),
        "complete": not pending and not infra,
        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def persist_progress(directory, name, questions, records, attempts):
    ordered = [records[q["id"]] for q in questions if q["id"] in records]
    predictions = [{"id": r["id"], **(r.get("prediction") or {"type": "abstain"})} for r in ordered]
    atomic_write(directory / "submission.jsonl", predictions, rows=True)
    status = status_for(name, questions, records, attempts)
    atomic_write(directory / "status.json", status)
    print(json.dumps({"event": "progress", **{k: v for k, v in status.items()
                     if k not in {"pending_ids", "infrastructure_ids"}},
                     "pending": len(status["pending_ids"]),
                     "infrastructure_remaining": len(status["infrastructure_ids"])}, ensure_ascii=False), flush=True)
    return status


def load_records(journal, questions, run_id, question_digest, data_version):
    expected = {q["id"]: question_digest(q) for q in questions}
    records, attempts = {}, Counter()
    recover_tail(journal)
    for record in read_jsonl(journal) if journal.exists() else []:
        qid = record.get("id")
        if (qid not in expected or record.get("run_id") != run_id
                or record.get("data_version") != data_version
                or record.get("question_hash") != expected[qid]
                or question_digest(record) != expected[qid]
                or "gold" in record or "correct" in record):
            raise RuntimeError(f"foreign, stale or contaminated journal record: {qid}")
        records[qid] = record
        attempts[qid] += 1
    return records, attempts


def prepare_businesses(prepare, split, businesses, work, llm, directory, name):
    """Run the frozen preparation API independently for each business."""
    databases, failed, exceptions = {}, {}, {}
    with ThreadPoolExecutor(max_workers=PREPARATION_WORKERS) as pool:
        futures = {pool.submit(prepare, split, [business], work, llm=llm): business for business in businesses}
        for completed, future in enumerate(as_completed(futures), 1):
            business = futures[future]
            try:
                ready, errors = future.result()
                if set(ready) | set(errors) != {business} or set(ready) & set(errors):
                    raise RuntimeError("native preparation returned inconsistent business membership")
                databases.update(ready)
                failed.update(errors)
            except Exception as error:
                failed[business] = f"UnhandledPreparationError: {type(error).__name__}: {error}"
                exceptions[business] = traceback.format_exc()
            progress = {"event": "preparation_progress", "suite": name, "business": business,
                        "completed_businesses": completed, "expected_businesses": len(businesses),
                        "prepared_businesses": len(databases), "failed_businesses": len(failed),
                        "preparation_workers": PREPARATION_WORKERS,
                        "business_status": "prepared" if business in databases else "failed",
                        "error": failed.get(business),
                        "updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            atomic_write(directory / "preparation-progress.json", progress)
            print(json.dumps(progress, ensure_ascii=False), flush=True)
    return databases, failed, exceptions


def run_suite(root, spec, source, cfg, llm, served, global_manifest, workers):
    from src.plan.run_identity import build_run_identity, digest, question_digest
    from src.plan.submit import (DATA_VERSION, EXAMPLES, append_records, make_pipeline,
                                 prepare, terminal_failure)

    name = spec["name"]
    split = Path(spec["input_dir"])
    split = split.resolve() if split.is_absolute() else (root / split).resolve()
    questions = read_jsonl(split / "questions.jsonl")
    if (any(set(q) != QUESTION_KEYS for q in questions)
            or len(questions) != spec["n_questions"]
            or len({q["id"] for q in questions}) != len(questions)):
        raise RuntimeError(f"question fields/count/uniqueness invalid: {name}")
    businesses = sorted({q["business_id"] for q in questions})
    if len(businesses) != spec["n_businesses"]:
        raise RuntimeError(f"business count invalid: {name}")
    for business in businesses:
        if not isinstance(business, str) or Path(business).name != business or business in {".", ".."}:
            raise RuntimeError(f"unsafe business ID: {business!r}")
    if any(p.name.lower() in {"answers.jsonl", "gold.jsonl"} for p in split.rglob("*")):
        raise RuntimeError(f"inference input contains labels: {name}")
    input_hashes = tree_hashes(split)
    if spec.get("input_files_sha256") is not None and input_hashes != spec["input_files_sha256"]:
        raise RuntimeError(f"staged input hashes differ from dataset manifest: {name}")
    directory, work = root / "results" / name, root / "work" / name
    directory.mkdir(parents=True, exist_ok=True)
    journal = directory / "attempt-records.jsonl"
    identity = build_run_identity(split, questions, cfg, MODEL, examples=EXAMPLES,
                                  base_url=global_manifest["base_url"], model_info=served,
                                  workers=workers, business_ids=businesses)
    identity.pop("run_id")
    identity.update(orchestrator=global_manifest, suite=spec, input_hashes=input_hashes,
                    preparation_policy="frozen submit.prepare with runtime LLM metadata fallback enabled; source failures retained as abstentions",
                    preparation_workers=PREPARATION_WORKERS,
                    seed_rule="crc32(f'{question_id}|{sample_index}')")
    identity["run_id"] = digest(identity)
    manifest_path = directory / "records.run.json"
    if journal.exists() and not manifest_path.exists():
        raise RuntimeError(f"journal exists without original run manifest: {name}")
    pin_json(manifest_path, identity)
    run_id = identity["run_id"]
    records, attempts = load_records(journal, questions, run_id, question_digest, DATA_VERSION)
    prep_path = directory / "preparation.json"
    if prep_path.exists():
        preparation = json.loads(prep_path.read_text())
        if preparation["files"] != tree_hashes(work):
            raise RuntimeError(f"native contexts changed on resume: {name}")
        databases = {b: Path(p) for b, p in preparation["databases"].items()}
        failed = preparation["failures"]
    else:
        started = time.monotonic()
        print(json.dumps({"event": "preparing", "suite": name, "businesses": businesses}), flush=True)
        databases, failed, preparation_exceptions = prepare_businesses(
            prepare, split, businesses, work, llm, directory, name)
        # Keep source incompatibility visible; do not patch semantic profiles for the new data.
        metadata_errors = {}
        for business in failed:
            card = work / "metadata" / f"{business}.failed.json"
            if card.exists():
                metadata = json.loads(card.read_text())
                errors = [metadata.get("error")] + [r.get("error") for r in metadata.get("replies", [])]
                metadata_errors[business] = list(dict.fromkeys(str(error) for error in errors if error))
        preparation = {"databases": {b: str(p) for b, p in databases.items()}, "failures": failed,
                       "llm_metadata_fallback_enabled": True, "llm_calls": None,
                       "preparation_workers": PREPARATION_WORKERS,
                       "preparation_exceptions": preparation_exceptions,
                       "llm_call_accounting": "not separately counted; native metadata cards retain final attempt telemetry",
                       "metadata_errors": metadata_errors, "wall_s": round(time.monotonic() - started, 3),
                       "files": tree_hashes(work)}
        atomic_write(prep_path, preparation)

    def save(record):
        qid = record["id"]
        record["attempt_number"] = attempts[qid] + 1
        append_records(journal, [record], run_id=run_id, gold=None)
        with journal.open("rb") as stream:
            os.fsync(stream.fileno())
        record = {**record, "run_id": run_id, "data_version": DATA_VERSION,
                  "question_hash": question_digest(record)}
        attempts[qid] += 1
        records[qid] = record
        persist_progress(directory, name, questions, records, attempts)

    for question in questions:
        if question["business_id"] not in databases and question["id"] not in records:
            error = failed.get(question["business_id"], "native preparation returned no database")
            metadata_errors = preparation.get("metadata_errors", {}).get(question["business_id"], [])
            infra = preparation_is_infrastructure(error) or any(map(preparation_is_infrastructure, metadata_errors))
            record = terminal_failure(question, "prepare_failed" if infra else "source_preparation_failed", error)
            record.update(retryable=infra, failure_stage="preparation",
                          failure_kind="infrastructure" if infra else "source_or_semantic_incompatibility",
                          metadata_errors=metadata_errors)
            save(record)

    ready = [q for q in questions if q["business_id"] in databases]
    pipe = make_pipeline(split, databases, work, llm) if ready else None
    for retry_pass in range(INFRA_RETRIES + 1):
        todo = [q for q in ready if attempts[q["id"]] < INFRA_RETRIES + 1
                and (q["id"] not in records or infrastructure(records[q["id"]]))]
        if not todo:
            break
        print(json.dumps({"event": "inference_pass", "suite": name, "pass": retry_pass + 1,
                          "pending": len(todo), "workers": workers}), flush=True)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(pipe.solve, q, cfg, {}, cfg.n_samples, cfg.temperature): q for q in todo}
            for future in as_completed(futures):
                question = futures[future]
                try:
                    record = {**question, **future.result()}
                    if infrastructure(record):
                        record.update(retryable=True, failure_stage="inference", failure_kind="infrastructure")
                except Exception as error:
                    record = terminal_failure(question, "solve_failed", f"{type(error).__name__}: {error}")
                    record.update(failure_stage="inference", failure_kind="infrastructure_or_unhandled_error",
                                  exception_traceback=traceback.format_exc())
                save(record)
        atomic_write(directory / "records.jsonl", [records[q["id"]] for q in questions if q["id"] in records], rows=True)

    if input_hashes != tree_hashes(split) or preparation["files"] != tree_hashes(work):
        raise RuntimeError(f"input or prepared context changed during inference: {name}")
    source_snapshot(source)
    atomic_write(directory / "records.jsonl", [records[q["id"]] for q in questions if q["id"] in records], rows=True)
    status = persist_progress(directory, name, questions, records, attempts)
    receipt = {**status, "run_id": run_id, "source_freeze_sha256": FREEZE_SHA,
               "config_sha256": CONFIG_SHA, "corpus_sha256": CORPUS_SHA,
               "model_revision": REVISION, "tokenizer_revision": REVISION,
               "inputs_unchanged": True, "native_contexts_unchanged": True,
               "reference_contents_opened": False,
               "terminal_files": {p.name: sha(p) for p in (manifest_path, directory / "records.jsonl",
                                      directory / "submission.jsonl", prep_path, journal)}}
    atomic_write(directory / "terminal-receipt.json", receipt)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    args = parser.parse_args(argv)
    if not 1 <= args.workers <= 48:
        parser.error("workers must be in 1..48 (pinned server capacity)")
    root = args.root.resolve()
    # spawn avoids forking live preparation threads and starts only one child for each one-job native pool.
    if multiprocessing.get_start_method(allow_none=True) is None:
        multiprocessing.set_start_method("spawn")
    elif multiprocessing.get_start_method() != "spawn":
        raise RuntimeError("parallel native preparation requires multiprocessing start method spawn")
    source = root / "source"
    manifest_path = root / "dataset-manifest.json"
    source_snapshot(source)
    config_path = source / "research/v46-goal/candidate-config.json"
    if sha(config_path) != CONFIG_SHA or sha(source / "src/plan/examples.jsonl") != CORPUS_SHA:
        raise RuntimeError("V46 config or retrieval corpus mismatch")
    dataset = json.loads(manifest_path.read_text())
    suites = dataset.get("datasets", dataset.get("suites")) if isinstance(dataset, dict) else dataset
    if not isinstance(suites, list) or not suites:
        raise RuntimeError("dataset manifest must enumerate suites")
    names = [spec["name"] for spec in suites]
    if len(set(names)) != len(names) or any(Path(n).name != n or n in {".", ".."} for n in names):
        raise RuntimeError("suite names must be unique safe directory names")
    sys.path.insert(0, str(source))
    import src
    from src.agent.data_layer import CACHE_VERSION
    from src.agent.llm import LLMClient
    from src.plan.pipeline import PlanConfig
    from src.plan.semantic import SEM_VERSION
    if Path(src.__file__).resolve().parent != source / "src" or (CACHE_VERSION, SEM_VERSION) != (8, 36):
        raise RuntimeError("expected isolated frozen V46 CACHE8/SEM36")
    cfg = PlanConfig(**json.loads(config_path.read_text()))
    service_receipt = verified_model_service(root)
    os.environ.update(MODEL_ID="google/gemma-4-12B-it", MODEL_PATH=str(root / "model"),
                      MODEL_REVISION=REVISION, TOKENIZER_REVISION=REVISION)
    llm = LLMClient(args.base_url, MODEL)
    served = llm.check_model(str(root / "model"))
    runtime = {name: importlib.metadata.version(name) for name in
               ("duckdb", "pandas", "numpy", "pyarrow", "openpyxl", "openai")}
    global_manifest = {
        "format": 1, "runner_sha256": sha(__file__), "dataset_manifest_sha256": sha(manifest_path),
        "source_freeze_sha256": FREEZE_SHA, "config_sha256": CONFIG_SHA, "corpus_sha256": CORPUS_SHA,
        "config": asdict(cfg), "model": MODEL, "model_revision": REVISION, "tokenizer_revision": REVISION,
        "model_id": "google/gemma-4-12B-it", "served_model": served,
        "model_service_receipt_sha256": sha(service_receipt), "weight_sha256": WEIGHT_SHA,
        "base_url": args.base_url, "workers": args.workers, "infra_retries": INFRA_RETRIES,
        "preparation_workers": PREPARATION_WORKERS, "preparation_process_start_method": "spawn",
        "python": sys.version, "runtime": runtime, "reference_contents_opened": False,
    }
    (root / "results").mkdir(exist_ok=True)
    with (root / "results/runner.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pin_json(root / "results/run-manifest.json", global_manifest)
        receipts, failures = [], []
        for spec in suites:
            try:
                receipts.append(run_suite(root, spec, source, cfg, llm, served, global_manifest, args.workers))
            except Exception as error:
                failure = {"suite": spec["name"], "error": f"{type(error).__name__}: {error}",
                           "exception_traceback": traceback.format_exc(), "complete": False}
                failures.append(failure)
                atomic_write(root / "results" / spec["name"] / "runner-error.json", failure)
                print(json.dumps({"event": "suite_error", **failure}), flush=True)
            atomic_write(root / "results/status.json", {"suites": receipts, "runner_failures": failures,
                         "expected_suites": len(suites), "expected_questions": sum(s["n_questions"] for s in suites)})
        source_snapshot(source)
        if (sha(manifest_path) != global_manifest["dataset_manifest_sha256"]
                or sha(__file__) != global_manifest["runner_sha256"]
                or sha(service_receipt) != global_manifest["model_service_receipt_sha256"]):
            raise RuntimeError("dataset manifest, model-service receipt or runner changed during run")
        for receipt in receipts:
            directory = root / "results" / receipt["suite"]
            identity = json.loads((directory / "records.run.json").read_text())
            split = Path(identity["suite"]["input_dir"])
            split = split if split.is_absolute() else root / split
            preparation = json.loads((directory / "preparation.json").read_text())
            if (identity["input_hashes"] != tree_hashes(split)
                    or preparation["files"] != tree_hashes(root / "work" / receipt["suite"])
                    or any(sha(directory / name) != h for name, h in receipt["terminal_files"].items())):
                raise RuntimeError(f"completed suite artifacts changed: {receipt['suite']}")
        complete = not failures and len(receipts) == len(suites) and all(r["complete"] for r in receipts)
        terminal = {"complete": complete, "ready_for_scoring": complete,
                    "expected_suites": len(suites), "expected_questions": sum(s["n_questions"] for s in suites),
                    "recorded_questions": sum(r["recorded"] for r in receipts),
                    "source_preparation_failures": sum(r["source_preparation_failures"] for r in receipts),
                    "infrastructure_remaining": sum(len(r["infrastructure_ids"]) for r in receipts),
                    "runner_failures": failures, "suites": receipts,
                    "source_freeze_sha256": FREEZE_SHA, "source_unchanged": True,
                    "dataset_manifest_sha256": sha(manifest_path), "reference_contents_opened": False,
                    "run_manifest_sha256": sha(root / "results/run-manifest.json")}
        atomic_write(root / "results/inference-terminal.json", terminal)
        print(json.dumps({"event": "inference_terminal", **terminal}), flush=True)
        return 0 if complete else 2


if __name__ == "__main__":
    raise SystemExit(main())
