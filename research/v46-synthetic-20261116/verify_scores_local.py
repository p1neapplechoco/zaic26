#!/usr/bin/env python3
"""Independently rescore fetched terminal predictions against the original archive.

Only after all nine remote suites are complete are archive members opened. Gold
is streamed in memory, never extracted or printed. No model or inference runs.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import time

sys.dont_write_bytecode = True
ARCHIVE_SHA = "913c7797cfce0d70a5f56bda81d9e19bc2dbd70e943ee309ea175d1005d8b185"
EVALUATOR_SHA = "957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77"
EXPECTED = {"synall": 104, "synf": 104, "synh": 104, "synth": 40, "synth2": 64,
            "synth3": 72, "synth3_held": 72, "synth4": 54, "synth4_held": 54}
METRICS = ("total_questions", "correct", "wrong", "abstain", "penalized_accuracy")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def index(rows, count, label):
    indexed = {}
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("id"), str), f"invalid ID: {label}")
        require(row["id"] not in indexed, f"duplicate ID: {label}/{row['id']}")
        indexed[row["id"]] = row
    require(len(indexed) == count, f"wrong question count: {label}")
    return indexed


def metrics(scores):
    counts = Counter(scores)
    require(set(counts) <= {-1, 0, 1}, "invalid question score")
    return {"total_questions": len(scores), "correct": counts[1], "wrong": counts[-1],
            "abstain": counts[0], "penalized_accuracy": round(sum(scores) / len(scores), 6)}


def compare(actual, remote, label):
    require(all(actual[key] == remote.get(key) for key in METRICS), f"score disagreement: {label}")


def verify(results_dir, archive):
    # Completion gates precede even the archive hash/read, including its gold members.
    pins = {}

    def pinned(path, expected=None):
        require(not path.is_symlink(), f"linked fetched artifact: {path}")
        checksum = sha(path)
        require(expected is None or checksum == expected, f"fetched artifact hash differs: {path}")
        pins[str(path)] = checksum
        return path

    terminal = read(pinned(results_dir / "inference-terminal.json"))
    require(terminal.get("complete") is True and terminal.get("ready_for_scoring") is True
            and terminal.get("source_unchanged") is True
            and terminal.get("reference_contents_opened") is False
            and terminal.get("runner_failures") == [] and terminal.get("infrastructure_remaining") == 0
            and terminal.get("expected_suites") == 9
            and terminal.get("expected_questions") == terminal.get("recorded_questions") == 668,
            "remote evaluation is not terminal, complete, and reference-blind")
    remote = read(pinned(results_dir / "results.json"))
    proof = remote.get("verification", {})
    require(proof.get("passed") is True and proof.get("all_suites_terminal_before_scorer_reference_read") is True
            and proof.get("inference_model_received_reference_answers") is False
            and proof.get("evaluator_sha256") == EVALUATOR_SHA
            and set(remote["suites"]) == set(EXPECTED), "remote scoring proof or suite population differs")
    receipts = {row["suite"]: row for row in terminal["suites"]}
    require(len(terminal["suites"]) == 9 and set(receipts) == set(EXPECTED), "terminal receipt population differs")
    submissions = {}
    for name, count in EXPECTED.items():
        directory = results_dir / name
        receipt = read(pinned(directory / "terminal-receipt.json"))
        require(receipt == receipts[name] and receipt.get("complete") is True
                and receipt.get("expected_questions") == receipt.get("recorded")
                == receipt.get("terminal_noninfra") == count
                and receipt.get("pending_ids") == receipt.get("infrastructure_ids") == []
                and receipt.get("reference_contents_opened") is False
                and receipt.get("inputs_unchanged") is True and receipt.get("native_contexts_unchanged") is True
                and remote["suites"][name].get("run_id") == receipt["run_id"],
                f"suite did not complete or identity differs: {name}")
        path = pinned(directory / "submission.jsonl", receipt["terminal_files"]["submission.jsonl"])
        submissions[name] = index((json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                                   if line.strip()), count, f"{name} submission")
    evaluator_path = Path(__file__).resolve().parents[1] / "goal096/frozen-v46/src/evaluator.py"
    require(sha(evaluator_path) == EVALUATOR_SHA, "local frozen evaluator has changed")
    require(sha(archive) == ARCHIVE_SHA, "original synthetic archive hash differs")
    module_spec = importlib.util.spec_from_file_location("local_frozen_v46_evaluator", evaluator_path)
    evaluator = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(evaluator)
    scores_by_suite, suites, reference_hashes = {}, {}, {}
    with tarfile.open(archive, "r:gz") as tar:
        members = {}
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            require(not path.is_absolute() and ".." not in path.parts
                    and (member.isfile() or member.isdir()), f"unsafe archive member: {member.name}")
            require(member.name not in members, f"duplicate archive member: {member.name}")
            members[member.name] = member

        def archived_rows(name):
            require(name in members and members[name].isfile(), f"missing regular archive member: {name}")
            checksum = hashlib.sha256()
            with tar.extractfile(members[name]) as stream:
                for line in stream:
                    checksum.update(line)
                    if line.strip():
                        yield json.loads(line)
            reference_hashes[name] = checksum.hexdigest()

        for name, count in EXPECTED.items():
            base = f"synthetic/{name}"
            split = f"{base}/split" if name in {"synall", "synf", "synh"} else base
            gold = f"{base}/gold/answers.jsonl" if split != base else f"{base}/answers.jsonl"
            questions = index(archived_rows(f"{split}/questions.jsonl"), count, f"{name} questions")
            references = index(archived_rows(gold), count, f"{name} references")
            predictions = submissions[name]
            require(set(predictions) == set(questions) == set(references),
                    f"submission IDs differ from original archive: {name}")
            scores = [evaluator.score_single_prediction(predictions[qid], references[qid]) for qid in questions]
            actual = metrics(scores)
            compare(actual, remote["suites"][name]["metrics"], name)
            compare(actual, remote["suites"][name]["official_evaluator"], f"{name} official evaluator")
            scores_by_suite[name], suites[name] = scores, actual
    aggregates = {}
    for name, selected, count in (("all_668", list(EXPECTED), 668),
                                   ("nonduplicated_564", [s for s in EXPECTED if s not in {"synth", "synth2"}], 564)):
        published = remote["aggregates"][name]
        require(len(published["suites"]) == len(selected) and set(published["suites"]) == set(selected),
                f"aggregate suite population differs: {name}")
        actual = metrics([score for suite in selected for score in scores_by_suite[suite]])
        require(actual["total_questions"] == count, f"aggregate case count differs: {name}")
        compare(actual, published["metrics"], name)
        aggregates[name] = actual
    require(all(sha(Path(path)) == checksum for path, checksum in pins.items())
            and sha(archive) == ARCHIVE_SHA and sha(evaluator_path) == EVALUATOR_SHA,
            "local verification inputs changed during scoring")
    result = {"passed": True, "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "suites": suites, "aggregates": aggregates, "archive_sha256": ARCHIVE_SHA,
              "evaluator_sha256": EVALUATOR_SHA, "verification_script_sha256": sha(__file__),
              "fetched_artifact_sha256": pins, "archive_member_sha256": reference_hashes,
              "all_submission_ids_match_original_archive": True,
              "note": "Independent local rerun and aggregation using the same frozen matching implementation; "
                      "suite IDs remain separate. The 564-case aggregate excludes synth/synth2, "
                      "and neither aggregate is claimed to contain statistically independent cases."}
    output = results_dir / "local-independent-verification.json"
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(output)
    print(json.dumps({"passed": True, "suites": suites, "aggregates": aggregates, "output": str(output)},
                     ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, required=True,
                        help="Fetched results directory containing results.json and suite subdirectories")
    parser.add_argument("--archive", type=Path, default=Path("/home/pineapple/Downloads/synthetic.tar.gz"))
    args = parser.parse_args(argv)
    verify(args.results_dir.resolve(), args.archive.resolve())


if __name__ == "__main__":
    main()
