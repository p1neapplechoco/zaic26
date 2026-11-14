"""Offline V45 PUBLIC1000 ablation analysis. No inference, training, or network."""
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import zlib

SOURCE_SHA = "1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d"
CONFIG_SHA = "29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8"
EXAMPLES_SHA = "5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3"
SCORER_SHA = "dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3"
EVALUATOR_SHA = "957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77"
RUNNER_SHA = "9c05350096cfef215061ca3117801d8da0a1148c81f9486a0eb99b6be441af1e"
REFERENCE_SHA = "39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3"
HISTORICAL_SHA = "df49552698dc14a8f2cf8022e8d7c3214a70dd8c1aadd772afa7629099cf3f26"
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
RUN_FILES = ("records.run.json", "records.jsonl", "attempt-records.jsonl", "submission.jsonl",
             "frozen-artifacts.before.json", "frozen-artifacts.after.json", "metrics.json")
CAVEATS = [
    "One stochastic run per arm; signed differences do not establish a reproducible gain.",
    "The zero arm runs first and the control second on one shared model service with prefix caching; wall-time differences also reflect warmup and run order.",
    "n_examples=0 removes retrieved R0-238 worked examples. Generic DSL/tool-card examples remain; the pool is still loaded and hashed.",
    "Historical V45 is descriptive: its serving hardware, software, preparation and batching may differ from the fresh matched arms.",
    "Scores use the preserved owner reference, without official accepted alias/code sets; valid alternatives can differ locally.",
    "The user-reported official 0.941 has no bound artifact/version here and is not attributed to any run.",
    "Saved terminal completeness is checked. Actual process exit, image identity, service ownership and live model7 verification remain external launch/closure evidence.",
    "Calls count saved logical generation attempts, not SDK wire retries; unknown token usage is reported separately. Wall time covers the saved invocation only.",
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_scorer(source):
    source = Path(source).resolve()
    freeze_path = source / "research/v45-goal/source-freeze.json"
    config_path = source / "research/v45-goal/candidate-config.json"
    require(sha(freeze_path) == SOURCE_SHA and sha(config_path) == CONFIG_SHA, "wrong frozen V45 source/config")
    freeze = read(freeze_path)
    expected = {k: v for k, v in freeze.items() if k.startswith("src/")}
    actual = {str(p.relative_to(source)): sha(p) for p in (source / "src").rglob("*")
              if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}
    require(len(actual) == 58 and actual == expected, "frozen V45 source files differ")
    helpers = [source / "research/v45-goal" / n for n in ("full_public.py", "runner_readiness.py")]
    require(all(sha(p) == freeze[str(p.relative_to(source))] for p in helpers), "frozen runner/helper differs")
    scorer_path, evaluator_path = source / "scripts/score_public.py", source / "src/evaluator.py"
    require(sha(scorer_path) == SCORER_SHA and sha(evaluator_path) == EVALUATOR_SHA, "frozen scorer/evaluator differs")
    sys.path.insert(0, str(source))
    spec = importlib.util.spec_from_file_location("v45_frozen_score_public", scorer_path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    require(Path(sys.modules["src.evaluator"].__file__).resolve() == evaluator_path,
            "wrong evaluator imported; run this helper in a fresh Python process")
    return scorer, read(config_path), [freeze_path, config_path, scorer_path, *helpers, *[source / n for n in actual]]


def question_hash(row):
    return digest({k: row.get(k) for k in ("id", "business_id", "question", "as_of_date")})


def infrastructure(record):
    return bool(record.get("retryable") or record.get("status") in {"prepare_failed", "solve_failed", "llm_error"}
                or any(s.get("status") == "llm_error" for s in record.get("samples", [])))


def load_run(path, k, cfg, questions, scorer):
    manifest, metrics = read(path / "records.run.json"), read(path / "metrics.json")
    require(manifest.get("config") == metrics.get("config") == {**cfg, "n_examples": k}, "configuration differs beyond n_examples")
    require(manifest.get("run_id") == digest({n: v for n, v in manifest.items() if n != "run_id"}), "manifest run identity differs")
    require(metrics.get("run_id") == manifest["run_id"] and metrics.get("manifest_sha256") == sha(path / "records.run.json"), "metrics identity differs")
    require(type(metrics.get("n")) is int and type(metrics.get("expected_questions")) is int
            and metrics["n"] == metrics["expected_questions"] == 1000
            and metrics.get("all_terminal_noninfra") is True and metrics.get("infrastructure_record_ids") == []
            and metrics.get("frozen_artifacts_unchanged") is True and metrics.get("inference_reference_blind") is True,
            "incomplete 1000-question run or terminal infrastructure failure")
    require(manifest.get("questions") == [question_hash(q) for q in questions]
            and manifest.get("business_ids") == sorted({q["business_id"] for q in questions}), "manifest question cohort differs")
    require(manifest.get("examples") == EXAMPLES_SHA, "original R0-238 example pool differs")
    require(manifest.get("full_public", {}).get("runner_sha256") == RUNNER_SHA, "frozen full-public runner differs")
    model = manifest.get("model", {})
    require(model.get("revision") == model.get("tokenizer_revision") == REVISION, "model revision differs")
    before, after = read(path / "frozen-artifacts.before.json"), read(path / "frozen-artifacts.after.json")
    require(after.pop("unchanged", None) is True and before == after == manifest.get("full_public", {}).get("frozen_artifacts"), "protected snapshot differs")
    require(manifest["full_public"].get("reference_used_only_after_all_terminal") is True, "reference-blind contract missing")
    records = scorer.read_jsonl(path / "records.jsonl")
    indexed = scorer.index(records)
    qs = scorer.index(questions)
    require(len(records) == len(indexed) == 1000 and set(indexed) == set(qs), "expected exactly 1000 unique terminal records")
    history = scorer.read_jsonl(path / "attempt-records.jsonl")
    latest = {}
    audits, attempted, nonempty = [], 0, 0
    for record in records + history:
        qid = record.get("id")
        require(qid in qs and question_hash(record) == record.get("question_hash") == question_hash(qs[qid]), "record question identity differs")
        require(record.get("run_id") == manifest["run_id"] and record.get("data_version") == "8:36", "foreign record identity/version")
        require("gold" not in record and "correct" not in record, "reference-contaminated inference record")
        require(isinstance(record.get("samples"), list), "sample ledger missing")
        for sample in record["samples"]:
            audit = sample.get("example_audit")
            require(type(audit) is list and all(isinstance(a, dict) for a in audit), "example audit must be a list of objects")
            if k == 0:
                require(audit == [], "zero example audit is nonempty")
            if sample.get("attempts"):
                prompts = [m.get("content", "") for m in sample.get("messages", []) if m.get("role") == "user" and "## Examples" in m.get("content", "")]
                section = prompts[0].split("## Examples", 1)[1].split("## Your task", 1)[0].strip() if prompts else None
                if k == 0:
                    require(section == "", "zero prompt contains a retrieved example")
                else:
                    require(0 < len(audit) <= k, "control sample has no retrieved example or exceeds its example budget")
                    require(section is not None and section.startswith("### Example 1\nQuestion: "),
                            "control prompt has no retrieved example")
            require(type(sample.get("i")) is int and sample.get("seed") == zlib.crc32(f"{qid}|{sample['i']}".encode()), "sample seed differs")
    require(not any(infrastructure(r) for r in records), "terminal infrastructure records remain")
    for record in history:
        latest[record["id"]] = record
    require(latest == indexed, "canonical terminal records differ from latest journal")
    predictions = scorer.read_jsonl(path / "submission.jsonl")
    require(len(predictions) == 1000 and set(scorer.index(predictions)) == set(qs), "submission must contain 1000 unique IDs")
    expected = {r["id"]: {"id": r["id"], **(r.get("prediction") or {"type": "abstain"})} for r in records}
    require(scorer.index(predictions) == expected, "submission differs from terminal predictions")
    require(metrics.get("records_sha256") == sha(path / "records.jsonl")
            and metrics.get("submission_sha256") == sha(path / "submission.jsonl"), "terminal file hash differs")
    attempts = [a for r in history for s in r["samples"] for a in s.get("attempts", [])]
    attempts += [r["intent_extraction"] for r in history if isinstance(r.get("intent_extraction"), dict)]
    for r in records:
        for sample in r["samples"]:
            audits.append(len(sample["example_audit"]))
            attempted += bool(sample.get("attempts"))
            nonempty += bool(sample["example_audit"])
    telemetry = {"logical_calls": len(attempts), "finish_reasons": dict(Counter(str(a.get("finish_reason")) for a in attempts)),
                 "cutoffs": sum(a.get("finish_reason") == "length" for a in attempts),
                 "call_errors": sum(bool(a.get("call_error")) for a in attempts),
                 "history_records": len(history), "historical_infrastructure_records": sum(infrastructure(r) for r in history),
                 "wall_s_this_invocation": metrics.get("wall_s_this_invocation"), "runtime_declared": manifest.get("runtime"),
                 "server_max_num_seqs_declared": manifest["full_public"].get("server_max_num_seqs_declared")}
    for field in ("prompt_tokens", "completion_tokens", "reasoning_tokens"):
        known = [a.get(field) for a in attempts if type(a.get(field)) is int and a[field] >= 0]
        telemetry[field + "_known_subtotal"] = sum(known)
        telemetry[field + "_missing_or_invalid"] = len(attempts) - len(known)
    return {"manifest": manifest, "before": before, "records": indexed, "predictions": predictions,
            "summary": {"run_id": manifest["run_id"], "config": manifest["config"], "model": model,
                        "statuses": dict(Counter(r["status"] for r in records)),
                        "example_audit": {"samples": len(audits), "attempted_samples": attempted, "nonempty_samples": nonempty,
                                          "selected_examples": sum(audits)}, "telemetry": telemetry}}


def parity(zero, control):
    z, c = zero["manifest"], control["manifest"]
    require({k: v for k, v in z.items() if k not in {"run_id", "config", "full_public"}}
            == {k: v for k, v in c.items() if k not in {"run_id", "config", "full_public"}}, "matched source/cohort/model/runtime differ")
    require({k: v for k, v in z["full_public"].items() if k != "frozen_artifacts"}
            == {k: v for k, v in c["full_public"].items() if k != "frozen_artifacts"}, "matched runner/options differ")
    zb, cb = zero["before"], control["before"]
    require({k: v for k, v in zb.items() if k != "fixed"} == {k: v for k, v in cb.items() if k != "fixed"}, "matched prepared/source snapshot differs")
    different = {k for k in zb["fixed"].keys() | cb["fixed"].keys() if zb["fixed"].get(k) != cb["fixed"].get(k)}
    zd, cd = ({k: b["fixed"][k] for k in different if k in b["fixed"]} for b in (zb, cb))
    require(len(zd) == len(cd) == 1 and next(iter(cd.values())) == CONFIG_SHA, "fixed inputs differ beyond the ablation configuration")


def paired(left, right):
    names = {1: "C", -1: "W", 0: "A"}
    transitions = Counter(names[right[q]["score"]] + "->" + names[left[q]["score"]] for q in left)
    delta = sum(left[q]["score"] - right[q]["score"] for q in left)
    return {"direction": "right -> left", "n": len(left), "signed_delta": delta, "PA_delta": round(delta / len(left), 6),
            "transitions": dict(sorted(transitions.items())),
            "changed_predictions": sum(left[q]["prediction"] != right[q]["prediction"] for q in left)}


def analyze(args):
    source, zero_path, control_path = (Path(getattr(args, k)).resolve() for k in ("source", "zero", "control"))
    out = Path(args.out).resolve()
    require(not out.exists(), "output directory must be fresh")
    scorer, cfg, sources = load_scorer(source)
    paths = sources + [Path(__file__).resolve(), Path(args.historical).resolve(), Path(args.questions).resolve(), Path(args.reference).resolve()]
    paths += [p / n for p in (zero_path, control_path) for n in RUN_FILES]
    protected = {str(p): sha(p) for p in sorted(set(paths))}
    questions = scorer.read_jsonl(args.questions)
    require(len(questions) == len(scorer.index(questions)) == 1000 and len({q["business_id"] for q in questions}) == 14,
            "questions must contain exactly 1000 unique IDs over 14 businesses")
    zero, control = load_run(zero_path, 0, cfg, questions, scorer), load_run(control_path, 2, cfg, questions, scorer)
    parity(zero, control)
    expected_source = {str(p.relative_to(source)): sha(p) for p in sources if p.is_relative_to(source / "src")}
    require(zero["before"]["source"] == expected_source, "runtime source snapshot differs from frozen scorer source")
    require(zero["manifest"]["implementation"] == [[k[4:], v] for k, v in sorted(expected_source.items())], "runtime implementation differs")
    historical = scorer.read_jsonl(args.historical)
    require(sha(args.historical) == HISTORICAL_SHA, "historical V45 submission SHA differs")
    require(len(historical) == 1000 and set(scorer.index(historical)) == set(scorer.index(questions)), "historical submission needs 1000 unique matching IDs")
    require(sha(args.reference) == REFERENCE_SHA, "reference SHA differs")
    # First reference-content decode: both complete matched runs and treatment checks already passed.
    references = scorer.read_jsonl(args.reference)
    runs, details = {}, {}
    for name, predictions in (("zero", zero["predictions"]), ("control", control["predictions"]), ("historical", historical)):
        score = scorer.compare(predictions, references, questions, scope="all")
        details[name] = {r["id"]: r for r in score.pop("details")}
        runs[name] = {**({} if name == "historical" else {"zero": zero, "control": control}[name]["summary"]), **score}
    failures = {}
    for name in runs:
        failures[name] = []
        for qid, row in details[name].items():
            if row["score"] == 1:
                continue
            rec = {"zero": zero, "control": control}.get(name, {}).get("records", {}).get(qid, {})
            failures[name].append({k: row[k] for k in ("id", "business_id", "reference_type", "prediction_type", "score")}
                                 | {"status": rec.get("status"), "paired_scores": {n: d[qid]["score"] for n, d in details.items()},
                                    "sample_statuses": dict(Counter(s.get("status") for s in rec.get("samples", []))),
                                    "prediction_sha256": digest(row["prediction"]), "reference_sha256": digest(row["reference"])})
    after = {str(p): sha(p) for p in sorted(set(paths))}
    require(after == protected, "protected inputs changed during analysis")
    result = {"status": "PASS_OFFLINE_PAIRED_PUBLIC1000_ANALYSIS", "runs": runs,
              "paired": {"zero_vs_control": paired(details["zero"], details["control"]),
                         "zero_vs_historical": paired(details["zero"], details["historical"]),
                         "control_vs_historical": paired(details["control"], details["historical"])},
              "wrong_and_abstain_details": failures,
              "provenance": {"source_freeze_sha256": SOURCE_SHA, "scorer_sha256": SCORER_SHA,
                             "evaluator_sha256": EVALUATOR_SHA, "source_root": str(source), "protected_unchanged": True,
                             "protected_before": protected, "protected_after": after}, "caveats": CAVEATS}
    lines = ["# V45 zero retrieved examples: matched PUBLIC1000 analysis", "", "Local owner-reference scores; denominator 1,000 in every run.", "",
             "| Run | Correct | Wrong | Abstain | PA |", "|---|---:|---:|---:|---:|"]
    for name, run in runs.items():
        m = run["all"]
        lines.append(f"| {name} | {m['correct']} | {m['wrong']} | {m['abstain']} | {m['PA']:.3f} |")
    lines += ["", "Transitions use the comparator → named run direction.", ""]
    for name, comparison in result["paired"].items():
        lines.append(f"- {name}: signed delta {comparison['signed_delta']:+d}; PA delta {comparison['PA_delta']:+.3f}; transitions `{json.dumps(comparison['transitions'], sort_keys=True)}`.")
    lines += ["", "Business/type aggregates, wrong/abstain IDs and hashed answers, statuses, and logical-call/token/runtime summaries are in ANALYSIS.json. No question or answer literals are emitted.", ""]
    lines += ["- " + caveat for caveat in CAVEATS]
    out.mkdir(parents=True)
    (out / "ANALYSIS.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "zero", "control", "historical", "questions", "reference", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    result = analyze(args)
    print(json.dumps({"status": result["status"], "scores": {k: r["all"] for k, r in result["runs"].items()}, "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
