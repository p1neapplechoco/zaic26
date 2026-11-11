"""Verify and independently rescore the complete fixed V38 DEV32 diagnostic."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MAIN = HERE.parents[1]
RUNNERS = MAIN / "research/v34-goal"
BASELINE = MAIN / "research/v26-goal/train-dev32-v26"
REMOTE = "/marimo/zaic26-v38"
COHORT_SHA256 = "f1712828ff4768ca243eb303fa8b36dcb98f738fd91943526240e5f58881114e"
COHORT_DIGEST = "bfa59be21f2b15d59d01fe63121e12a3bdecd0de4382e4419a0af4e943562252"
CONFIG_SHA256 = "29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8"
TRAIN_QUESTIONS_SHA256 = "b258ebd978a6d51b3b0b431b26926f958e56522beeb7da2984fea8333e21cec1"
TRAIN_LABELS_SHA256 = "0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d"
BASELINE_MANIFEST_SHA256 = "9df82099a3ea263a00bce8552ef9d808f1b04ab9d272589da677982478a928a6"
BASELINE_SCORE_SHA256 = "a57f96681f3dc90244a6de59a3de0c92225c691fbcc00e86f2aa6fe45c524c2f"
HELPER_SHA256 = {
    "candidate_dev.py": "84c0f20b9fda3c231e7f8f11928a03e6d8b10abee3c1e01287e3117676917a82",
    "full_public.py": "b81c4e63c94d69e9e40d2a1b316a7e9c0beb840888e9776942c0909c0d90aa0d",
    "runner_readiness.py": "78b53a9623654933e8e342c1853e6f84c03777abd202d306b797198fab9a72aa",
}
TERMINAL_FILES = {
    "records.run.json", "records.jsonl", "attempt-records.jsonl",
    "frozen-artifacts.before.json", "frozen-artifacts.after.json",
    "metrics.json", "scored.json", "evaluation-oracle-freeze.json",
}
QUESTION_KEYS = ("id", "business_id", "question", "as_of_date")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pinned(path, expected):
    require(path.is_file() and sha(path) == expected, "artifact digest differs: " + str(path))
    return path


def read(path):
    return json.loads(path.read_text())


def is_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def strata(details, field):
    def stats(rows):
        scores = [r[field] for r in rows]
        return dict(n=len(scores), correct=scores.count(1), wrong=scores.count(-1),
                    abstain=scores.count(0), PA=sum(scores) / len(scores))
    result = {"all": stats(details)}
    for overlap in ("exact_example_context", "exact_example_text"):
        result[overlap] = stats([r for r in details if r[overlap]])
        result["not_" + overlap] = stats([r for r in details if not r[overlap]])
    return result


def verify(run, source, preflight_path, pins):
    run, source, preflight_path = Path(run).resolve(), Path(source).resolve(), Path(preflight_path).resolve()
    require(isinstance(pins, dict) and set(pins) == {"run_id", "source_freeze_sha256", "preflight_sha256", "files"}
            and all(is_sha(pins[k]) for k in ("run_id", "source_freeze_sha256", "preflight_sha256"))
            and isinstance(pins["files"], dict) and set(pins["files"]) == TERMINAL_FILES
            and all(is_sha(v) for v in pins["files"].values()), "reviewed terminal pins are incomplete")
    file_pins, run_id = pins["files"], pins["run_id"]
    metrics = read(pinned(run / "metrics.json", file_pins["metrics.json"]))
    require(metrics.get("run_id") == run_id and metrics.get("manifest_sha256") == file_pins["records.run.json"]
            and metrics.get("n") == 32 and all(metrics.get(k) is True for k in (
                "all_terminal_noninfra", "inference_reference_blind", "frozen_artifacts_unchanged")),
            "incomplete or foreign terminal DEV32 metrics")
    for name in sorted(TERMINAL_FILES - {"scored.json"}):
        pinned(run / name, file_pins[name])
    manifest = read(run / "records.run.json")
    freeze = read(pinned(HERE / "source-freeze.json", pins["source_freeze_sha256"]))
    require(isinstance(freeze, dict) and freeze, "empty V38 source freeze")
    for name, expected in freeze.items():
        path = (source / name).resolve()
        require(path.is_relative_to(source) and path.is_file() and sha(path) == expected,
                "source payload differs: " + name)
    src_pins = {name: pin for name, pin in freeze.items() if name.startswith("src/")}
    actual = {p.relative_to(source).as_posix() for p in (source / "src").rglob("*")
              if p.is_file() and p.suffix != ".pyc" and "__pycache__" not in p.parts}
    require(set(src_pins) == actual, "source payload inventory differs")
    for name, expected in HELPER_SHA256.items():
        pinned(RUNNERS / name, expected)
    sys.path.insert(0, str(source))
    sys.path.insert(0, str(RUNNERS))
    import candidate_dev
    import full_public
    import runner_readiness
    from src import evaluator
    from src.plan import run_identity
    for module in (candidate_dev, full_public, runner_readiness):
        pinned(Path(module.__file__), HELPER_SHA256[module.__name__ + ".py"])
    pinned(Path(evaluator.__file__), src_pins["src/evaluator.py"])
    pinned(Path(run_identity.__file__), src_pins["src/plan/run_identity.py"])

    require(manifest.get("format") == 2 and manifest.get("run_id") == run_id
            and run_identity.digest({k: v for k, v in manifest.items() if k != "run_id"}) == run_id,
            "wrong DEV32 manifest identity")
    implementation = [[name.removeprefix("src/"), pin] for name, pin in sorted(src_pins.items())
                      if Path(name).suffix in {".py", ".md", ".json", ".jsonl"}]
    require(manifest["implementation"] == implementation, "runtime implementation differs from source freeze")
    config = read(pinned(RUNNERS / "candidate-config.json", CONFIG_SHA256))
    cohort = read(pinned(RUNNERS / "config-pilot/selection.json", COHORT_SHA256))
    questions = [{k: q[k] for k in QUESTION_KEYS} for q in cohort["questions"]]
    ids = [q["id"] for q in questions]
    businesses = sorted({q["business_id"] for q in questions})
    require(len(ids) == len(set(ids)) == 32 and len(businesses) == 16
            and run_identity.digest(questions) == COHORT_DIGEST
            and manifest["questions"] == [run_identity.question_digest(q) for q in questions]
            and manifest["business_ids"] == businesses, "fixed ordered DEV32 cohort differs")
    require(config == manifest["config"] == metrics["config"], "DEV32 config differs")
    pinned(MAIN / "data/train/questions.jsonl", TRAIN_QUESTIONS_SHA256)

    before = read(run / "frozen-artifacts.before.json")
    after = read(run / "frozen-artifacts.after.json")
    candidate = manifest["candidate_dev"]
    preflight = read(pinned(preflight_path, pins["preflight_sha256"]))
    require(preflight.get("checked") is True and preflight.get("n") == 32
            and preflight.get("semantic_version") == 34 and preflight.get("businesses") == businesses
            and preflight.get("config") == config, "wrong CACHE8/SEM34 DEV32 preflight")
    require(after.pop("unchanged", None) is True
            and before == after == candidate["frozen_artifacts"] == preflight["frozen_artifacts"]
            and before["source"] == src_pins, "preflight and terminal frozen snapshots differ")

    previous = read(pinned(BASELINE / "records.run.json", BASELINE_MANIFEST_SHA256))
    require(all(manifest[k] == previous[k] for k in (
        "config", "source_files", "business_ids", "questions", "examples", "model", "runtime")),
        "V38 raw, cohort, examples, model or runtime identity differs from V26 legacy")
    require(candidate.get("reference_used_only_after_all_terminal") is True
            and all(candidate[k] == previous["candidate_dev"][k] for k in (
                "infra_retry_passes", "server_max_num_seqs_declared")), "DEV32 runtime policy differs")
    expected_inputs = {REMOTE + "/data/train/" + name: pin for name, pin in manifest["source_files"]}
    require(before["source_inputs"] == expected_inputs, "raw input snapshot differs")
    require(before["context_fingerprints"] == previous["candidate_dev"]["frozen_artifacts"]["context_fingerprints"]
            and set(before["context_fingerprints"]) == set(businesses)
            and all(fp["raw"] == fp["semantic"] and fp["raw"][0] == 8
                    for fp in before["context_fingerprints"].values()), "CACHE8 input fingerprints differ")
    dev = set(read(source / "src/plan/splits.json")["dev"])
    names = {f"{family}/{biz}{suffix}" for biz in dev for family, suffix in (
        ("db", ".duckdb"), ("db", ".meta.json"), ("sem", ".sem.duckdb"), ("sem", ".semantic.json"))}
    require(len(dev) == 20 and set(businesses) <= dev and before["prepared_root"] == REMOTE + "/local/v38-goal/dev"
            and set(before["prepared"]) == names and all(is_sha(pin) for pin in before["prepared"].values()),
            "V38 prepared artifact inventory differs")
    label_remote = REMOTE + "/data/train/answers.jsonl"
    fixed = {REMOTE + "/research/v34-goal/" + name: pin for name, pin in {
        **HELPER_SHA256, "source-freeze.json": pins["source_freeze_sha256"],
        "candidate-config.json": CONFIG_SHA256, "config-pilot/selection.json": COHORT_SHA256,
    }.items()}
    fixed.update({REMOTE + "/src/plan/examples.jsonl": manifest["examples"], label_remote: TRAIN_LABELS_SHA256})
    require(before["fixed"] == fixed and src_pins["src/plan/examples.jsonl"] == manifest["examples"],
            "fixed V38 runner, examples or official label identity differs")

    records = full_public.read(run / "records.jsonl")
    require([r.get("id") for r in records] == ids, "incomplete or reordered canonical DEV32 records")
    history_path = run / "attempt-records.jsonl"
    latest = full_public.latest_records(history_path, questions, run_id, run_identity.question_digest, "8:34")
    require(records == [latest.get(qid) for qid in ids], "canonical records differ from latest journal")
    require(all(not full_public.retryable(r) and isinstance(r.get("status"), str)
                and (r.get("prediction") is None or isinstance(r["prediction"], dict) and "id" not in r["prediction"])
                for r in records), "nonterminal or malformed canonical DEV32 record")
    history = full_public.read(history_path)
    attempts = [a for row in history for s in row.get("samples", []) for a in s.get("attempts", [])]
    attempts += [r["intent_extraction"] for r in history if isinstance(r.get("intent_extraction"), dict)]
    accounting = dict(calls=len(attempts), cutoffs=sum(a.get("finish_reason") == "length" for a in attempts),
                      call_errors=sum(bool(a.get("call_error")) for a in attempts), record_attempts=len(history),
                      historical_infrastructure_records=sum(full_public.retryable(r) for r in history))
    for key in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
        accounting[key] = sum(a.get(key) or 0 for a in attempts)
    require(all(metrics.get(k) == v for k, v in accounting.items())
            and type(metrics.get("wall_s")) in {int, float}
            and math.isfinite(metrics["wall_s"]) and metrics["wall_s"] >= 0, "terminal trace accounting differs")
    accounting["wall_s"] = metrics["wall_s"]

    examples = full_public.read(source / "src/plan/examples.jsonl")
    example_text = {r["question"] for r in examples}
    context = lambda q: (q["business_id"], q["question"], q["as_of_date"])
    example_context = {context(r) for r in examples}
    require(sum(context(q) in example_context for q in questions) == 5
            and sum(q["question"] in example_text for q in questions) == 6, "DEV32 example strata differ")
    legacy = read(pinned(BASELINE / "independent-score.json", BASELINE_SCORE_SHA256))
    old_rows = {r["id"]: r for r in legacy["details"]}
    require(legacy.get("passed") is True and legacy.get("independently_rescored") is True
            and len(legacy["details"]) == 32 and set(old_rows) == set(ids)
            and all(type(r["score"]) is int and r["score"] in {-1, 0, 1} for r in old_rows.values()),
            "V26 legacy comparison is incomplete")
    oracle = read(run / "evaluation-oracle-freeze.json")
    require(oracle.get("unchanged") is True and oracle.get("path") == label_remote
            and oracle.get("before") == oracle.get("after") == TRAIN_LABELS_SHA256, "official label freeze differs")

    # Canonical completeness and trace identity are established before any label decoding.
    scored_path = pinned(run / "scored.json", file_pins["scored.json"])
    labels_path = pinned(MAIN / "data/train/answers.jsonl", TRAIN_LABELS_SHA256)
    gold = candidate_dev.read_selected_labels(labels_path, set(ids))
    remote = read(scored_path)
    details, expected_scored = [], {}
    for q, record in zip(questions, records, strict=True):
        qid = q["id"]
        score = evaluator.score_single_prediction(record.get("prediction") or {"type": "abstain"}, gold[qid])
        old = old_rows[qid]
        exact_context, exact_text = context(q) in example_context, q["question"] in example_text
        require(old["example_exact_context"] == exact_context and old["example_exact_text"] == exact_text,
                "V26 legacy example strata differ")
        details.append(dict(id=qid, status=record["status"], score=score, old_score=old["score"],
                            exact_example_context=exact_context, exact_example_text=exact_text))
        expected_scored[qid] = {k: record[k] for k in ("id", "business_id", "question", "prediction", "status")}
        expected_scored[qid].update(score=score, gold=gold[qid])
    require(len(remote) == 32 and {row["id"]: row for row in remote} == expected_scored, "runner scores differ")
    scores, baseline = strata(details, "score"), strata(details, "old_score")
    total = scores["all"]
    require(all(total[k] == metrics[k] for k in ("n", "correct", "wrong", "PA"))
            and total["abstain"] == metrics["abstained"]
            and baseline["all"] == legacy["metrics"]["all"], "independent aggregate scores differ")
    pinned(labels_path, TRAIN_LABELS_SHA256)
    for name, pin in file_pins.items():
        pinned(run / name, pin)
    return {
        "passed": True, "independently_rescored": True, "frozen_inputs_unchanged": True,
        "scope": "Fixed failure-enriched DEV32 development diagnostic",
        "run_id": run_id, "source_freeze_sha256": pins["source_freeze_sha256"],
        "manifest_sha256": file_pins["records.run.json"], "preflight_sha256": pins["preflight_sha256"],
        "terminal_file_pins": file_pins, "source_payload_files_verified": len(freeze),
        "baseline_manifest_sha256": BASELINE_MANIFEST_SHA256, "baseline_score_sha256": BASELINE_SCORE_SHA256,
        "cohort_digest": COHORT_DIGEST, "config_sha256": CONFIG_SHA256,
        "model_identity_sha256": run_identity.digest(manifest["model"]), "data_version": "8:34",
        "runtime": manifest["runtime"], "trace_accounting": accounting,
        "metrics": scores, "baseline": baseline, "PA_delta_vs_V26": total["PA"] - baseline["all"]["PA"],
        "changes": [r for r in details if r["score"] != r["old_score"]], "details": details,
        "overlap_definitions": {"exact_example_context": "business_id + question + as_of_date",
                                "exact_example_text": "exact question text in any business"},
        "full_train_evaluated": False, "holdout_labels_decoded": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "source", "preflight", "pins"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--pins-sha256", required=True)
    args = parser.parse_args(argv)
    out = args.run.resolve() / "independent-score.json"
    require(not out.exists() and not out.is_symlink(), "preserving existing independent score")
    pins = read(pinned(args.pins, args.pins_sha256))
    result = verify(args.run, args.source, args.preflight, pins)
    result["reviewed_pins_sha256"] = args.pins_sha256
    with tempfile.NamedTemporaryFile("w", dir=out.parent, prefix=".independent-score-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.link(temporary, out)
        finally:
            temporary.unlink()
    print(json.dumps({k: v for k, v in result.items() if k != "details"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
