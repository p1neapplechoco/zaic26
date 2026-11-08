#!/usr/bin/env python3
"""Counterfactual DEV execution of saved plans; never calls a model or creates samples."""
import argparse
import json
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.answers import coerce_answer
from src.agent.data_layer import CACHE_VERSION
from src.agent.runner import read_jsonl
from src.evaluator import score_single_prediction
from src.plan import periods
from src.plan.compiler import ExecError, Unanswerable
from src.plan.engine import evaluate
from src.plan.experiments import actual_samples, load_run_records, paired_report
from src.plan.intent import walk_plans
from src.plan.names import NameIndex
from src.plan.rules import enabled_comparisons, enabled_fields, enabled_measures
from src.plan.run_identity import digest, file_digest, question_digest
from src.plan.schema import validate
from src.plan.semantic import SEM_VERSION, load_semantic
from src.plan.submit import prepare
from src.plan.vote import decide


def _scope(data_dir, records, manifest):
    allowed = set(json.loads((ROOT / "src/plan/splits.json").read_text())["dev"])
    businesses = manifest.get("business_ids")
    legacy_scope = manifest.get("format") == 1 and "business_ids" not in manifest
    if not legacy_scope and (not isinstance(businesses, list) or not businesses
                            or any(not isinstance(b, str) or b not in allowed for b in businesses)
                            or len(set(businesses)) != len(businesses)):
        raise ValueError("run business scope must contain only distinct DEV businesses")
    hashes = manifest.get("questions")
    if (not isinstance(hashes, list) or not hashes or any(not isinstance(h, str) for h in hashes)
            or len(set(hashes)) != len(hashes)):
        raise ValueError("run manifest must pin distinct requested question hashes")
    pool = allowed if legacy_scope else businesses
    questions = [q for q in read_jsonl(data_dir / "questions.jsonl") if q.get("business_id") in pool]
    by_hash = {question_digest(q): q for q in questions}
    if any(h not in by_hash for h in hashes):
        raise ValueError("requested question hashes do not resolve to current DEV inputs")
    questions = [by_hash[h] for h in hashes]
    if legacy_scope:
        businesses = sorted({q["business_id"] for q in questions})
    by_id = {q["id"]: q for q in questions}
    if len(by_id) != len(questions):
        raise ValueError("requested questions have duplicate IDs")
    for qid, rec in records.items():
        if (qid not in by_id or rec.get("business_id") != by_id[qid]["business_id"]
                or question_digest(rec) != question_digest(by_id[qid])
                or rec.get("question_hash", question_digest(rec)) != question_digest(by_id[qid])):
            raise ValueError("pinned records include a foreign or changed DEV question")
    gold = {r["id"]: r for r in read_jsonl(data_dir / "answers.jsonl") if r.get("id") in by_id}
    if set(gold) != set(by_id):
        raise ValueError("missing authoritative DEV reference answers")
    return questions, gold, sorted(businesses), legacy_scope


def _same_answer(before, after):
    if not before or before.get("type") == "abstain":
        return not after or after.get("type") == "abstain"
    return bool(after and score_single_prediction(before, {**after, "alias": []}) == 1
                and score_single_prediction(after, {**before, "alias": []}) == 1)


def _fingerprint_tree(folder, suffixes=None):
    return [[str(p.relative_to(folder)), file_digest(p)] for p in sorted(folder.rglob("*"))
            if p.is_file() and (suffixes is None or p.suffix in suffixes)]


def replay(records_path, data_dir, work_dir, out, *, details=None, successful_only=True):
    records_path, data_dir, work_dir, out = map(Path, (records_path, data_dir, work_dir, out))
    details = Path(details) if details is not None else None
    targets = [out] + ([details] if details else [])
    if len({p.resolve() for p in targets}) != len(targets):
        raise ValueError("aggregate and DEV detail outputs must be separate")
    for p in [work_dir, *targets]:
        if p.resolve().is_relative_to(data_dir.resolve()):
            raise ValueError("replay outputs and cache must be outside source data")
    if any(p.exists() for p in targets):
        raise ValueError("output already exists; choose a new artifact path")
    if work_dir.exists() and (not work_dir.is_dir() or any(work_dir.iterdir())):
        raise ValueError("work-dir must be a fresh or empty cache directory")
    records, manifest = load_run_records(records_path)
    questions, gold, businesses, legacy_scope = _scope(data_dir, records, manifest)
    rulebook = (data_dir / "rulebook.md").read_text(encoding="utf-8")
    comparisons = enabled_comparisons(rulebook)
    calendar = periods.load_calendar(str(data_dir / "calendar.csv"))
    source_files = [data_dir / n for n in ("rulebook.md", "calendar.csv")]
    for b in businesses:
        source_files += sorted(p for p in (data_dir / "data" / b).rglob("*") if p.is_file())
    sources = [[str(p.relative_to(data_dir)), file_digest(p)] for p in sorted(source_files)]
    code_suffixes = {".py", ".md", ".json", ".jsonl"}
    implementation = _fingerprint_tree(ROOT / "src", code_suffixes)
    work_dir.mkdir(parents=True, exist_ok=True)
    dbs, failed = prepare(data_dir, businesses, work_dir, llm=None)
    semantics = {}
    for b in dbs:
        try:
            sem = load_semantic(work_dir / "sem", b)
            if sem.status != "ok":
                raise ValueError(f"semantic status {sem.status}")
            semantics[b] = (sem, NameIndex.from_semantic(sem))
        except Exception as e:
            failed[b] = f"{type(e).__name__}: {e}"
    counters, skipped, recovered = Counter(), Counter(), set()
    recovery_attempts = recovery_successes = changed = historical_vote_mismatches = 0
    replayed, detail_rows, executed_questions = {}, [], []
    for q in questions:
        old = records.get(q["id"])
        samples = actual_samples(old or {})
        counters["actual_saved"] += len(samples)
        cohort = []
        for index, sample in enumerate(samples):
            candidate = {"i": sample.get("i", index), "seed": sample.get("seed"), "answer": None,
                         "status": "skipped", "historically_answered": sample.get("answer") is not None}
            cohort.append(candidate)
            if q["business_id"] in failed:
                reason = "prepare_failed"
            elif successful_only and sample.get("answer") is None:
                reason = "historically_unsuccessful"
            else:
                plans = [p for p in sample.get("plans", []) if isinstance(p, dict)]
                if not plans:
                    reason = "missing_plan"
                else:
                    reason = None
            if reason:
                candidate["skip_reason"] = reason
                skipped[reason] += 1
                continue
            plan = deepcopy(plans[-1])
            candidate["plan"] = plan
            was_failed = sample.get("answer") is None
            recovery_attempts += was_failed
            sem, names = semantics[q["business_id"]]
            try:
                validate(plan, enabled_measures(rulebook, sem.profile), comparisons,
                         fields=enabled_fields(rulebook, sem.profile))
            except (ValueError, TypeError, KeyError, IndexError) as e:
                skipped["validation_failed"] += 1
                candidate.update(skip_reason="validation_failed", error=f"{type(e).__name__}: {e}")
                continue
            if any(leaf.get("type") in {"unsupported", "unanswerable"} for _, leaf in walk_plans(plan)):
                skipped["unsupported"] += 1
                candidate["skip_reason"] = "unsupported"
                continue
            counters["executed"] += 1
            candidate["executed"] = True
            try:
                try:
                    answer = evaluate(plan, sem, names, q["as_of_date"], calendar)
                except Unanswerable as e:
                    answer, error = coerce_answer("unanswerable", str(e))
                    if error:
                        raise ExecError(error)
                candidate.update(answer=answer, status="answered")
                counters["answered"] += 1
                if was_failed:
                    recovery_successes += 1
                    recovered.add(q["id"])
            except Exception as e:
                skipped["execution_failed"] += 1
                candidate.update(skip_reason="execution_failed", error=f"{type(e).__name__}: {e}")
        pred, status = decide(cohort, "norm_fail" if q["business_id"] in failed else "ok")
        if q["business_id"] in failed:
            status = "prepare_failed"
        elif old is None:
            status = "missing_record"
        else:
            old_vote, _ = decide(samples, "norm_fail" if old.get("status") == "norm_fail" else "ok")
            historical_vote_mismatches += not _same_answer(old.get("prediction"), old_vote)
        is_changed = not _same_answer(old.get("prediction") if old else None, pred)
        changed += is_changed
        rec = {"id": q["id"], "business_id": q["business_id"], "prediction": pred, "status": status, "samples": cohort}
        replayed[q["id"]] = rec
        if any(s.get("executed") for s in cohort):
            executed_questions.append(q)
        detail_rows.append({**rec, "historical_prediction": old.get("prediction") if old else None,
                            "output_changed_by_scorer": is_changed})
    report = {
        "format": 1, "counterfactual": True, "mode": "successful-only" if successful_only else "all-plans",
        "caveat": "Frozen historical plans and actual saved sample cohorts on the current executor; not fresh inference, "
                  "not a prompt/intent/retrieval comparison. Missing historical records abstain. Failed-sample recovery is "
                  "separate from the successful-only executor control. Current rule-authorized DSL capabilities are used.",
        "historical_run_id": manifest["run_id"], "historical_config": manifest.get("config"),
        "business_ids": businesses, "requested_question_hashes": manifest["questions"],
        "legacy_business_scope_derived": legacy_scope,
        "paired": paired_report(questions, gold, records, replayed),
        "executed_question_intersection": paired_report(executed_questions, gold, records, replayed),
        "historical_missing_records": len(questions) - len(records), "changed_outputs_by_scorer": changed,
        "historical_vote_mismatches": historical_vote_mismatches,
        "samples": {"actual_saved": counters["actual_saved"], "executed": counters["executed"],
                    "answered": counters["answered"], "skipped": dict(skipped)},
        "failed_sample_recovery": {"attempted_samples": recovery_attempts, "recovered_samples": recovery_successes,
                                   "recovered_questions": len(recovered)},
        "preparation_failures": failed,
        "fingerprints": {"records": str(records_path.resolve()), "records_sha256": file_digest(records_path),
                         "manifest_sha256": file_digest(records_path.with_suffix(".run.json")),
                         "data_dir": str(data_dir.resolve()), "source_files": sources,
                         "dev_reference_digest": digest([gold[q["id"]] for q in questions]),
                         "sources_match_historical": sources == manifest.get("source_files"),
                         "implementation": implementation, "implementation_digest": digest(implementation),
                         "implementation_changed_during_replay": implementation != _fingerprint_tree(ROOT / "src", code_suffixes),
                         "cli_sha256": file_digest(Path(__file__)),
                         "cache_versions": {"source": CACHE_VERSION, "semantic": SEM_VERSION},
                         "work_dir": str(work_dir.resolve()), "cache_files": _fingerprint_tree(work_dir)},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if details:
        details.parent.mkdir(parents=True, exist_ok=True)
        details.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in detail_rows), encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True, help="Pinned DEV JSONL with adjacent .run.json")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/train")
    parser.add_argument("--work-dir", type=Path, required=True, help="Fresh semantic/source cache")
    parser.add_argument("--out", type=Path, required=True, help="New aggregate JSON artifact")
    parser.add_argument("--details", type=Path, help="Optional separate DEV-only detail JSONL")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--successful-only", action="store_true", help="Default: replay only samples with recorded answers")
    modes.add_argument("--all-plans", action="store_true", help="Also replay actual last plans of historically failed samples")
    args = parser.parse_args(argv)
    try:
        replay(args.records, args.data_dir, args.work_dir, args.out, details=args.details,
               successful_only=not args.all_plans)
    except (ValueError, OSError) as e:
        parser.exit(2, f"replay-dev: {e}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
