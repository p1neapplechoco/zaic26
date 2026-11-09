"""Frozen DEV selection, aggregate HOLDOUT confirmation, and public release."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import molab_study as study
from scripts.molab_runtime import HubCheckpoint, copy_complete, experiment_lock
from src.agent.answers import coerce_answer
from src.agent.llm import LLMClient
from src.agent.runner import read_jsonl
from src.plan.eval import run_split
from src.plan.run_identity import build_run_identity, digest, file_digest, require_dev_validation
from src.plan.submit import EXAMPLES, current_records

REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
MODEL = f"gemma-{REVISION[:12]}-{REVISION[:12]}"
STUDY = "v5-submission-2026-11-09"
REPO = "pineapplechoco/zaic26-molab-plan-v4-tools"
SPECS = {"control": {"preset": "tools"}, "compact": {"preset": "tools", "overrides": {"tool_docs": "compact"}},
         "combined": {"preset": "tools", "overrides": {"tool_docs": "compact", "intent_checks": True,
                                                       "source_fact_checks": True, "structured_output": True}}}


def choose_arm(selected, validations):
    """Control must pass; only the preselected optional arm can replace it."""
    control = validations["control"]
    require_dev_validation(control["run_id"], control)
    candidate = validations[selected]
    try:
        require_dev_validation(candidate["run_id"], candidate)
    except RuntimeError:
        return "control"
    return selected if candidate["correct"] - candidate["wrong"] >= control["correct"] - control["wrong"] else "control"


def artifact_info(path, expected_ids):
    rows = [json.loads(line, object_pairs_hook=study._object) for line in Path(path).read_text().splitlines()]
    json.dumps(rows, allow_nan=False)
    if len(set(expected_ids)) != len(expected_ids) or [r.get("id") for r in rows] != expected_ids:
        raise ValueError("submission IDs/count/order do not match released questions")
    for row in rows:
        if row.get("type") == "abstain":
            valid = row == {"id": row["id"], "type": "abstain"}
        else:
            typed, error = coerce_answer(row.get("type"), row.get("reason") if row.get("type") == "unanswerable" else row.get("answer"))
            valid = error is None and row == {"id": row["id"], **(typed or {})}
        if not valid:
            raise ValueError("submission contains an invalid typed answer")
    counts = dict(Counter(r["type"] for r in rows))
    return {"sha256": file_digest(Path(path)), "questions": len(rows), "by_type": counts,
            "abstained": counts.get("abstain", 0), "answered": len(rows) - counts.get("abstain", 0)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("dev", "holdout", "public", "all"), default="all")
    parser.add_argument("--train-dir", type=Path, default=ROOT / "data/train")
    parser.add_argument("--public-dir", type=Path, default=ROOT / "data/public_test")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs/v5-submission")
    args = parser.parse_args(argv)
    out, train = args.output_dir, args.train_dir
    configs, workers = study.experiment_configs(experiments=SPECS), 64
    base_url = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
    if any(os.environ.get(k) != REVISION for k in ("MODEL_REVISION", "TOKENIZER_REVISION")):
        raise RuntimeError("model and tokenizer revisions must equal the frozen revision")
    split = study._read(study.SPLITS_PATH)
    with experiment_lock(out):
        files = {name: out / name for name in ("source-freeze.json", "release-status.json", "dev-selection.json", "holdout-aggregate.json")}
        files["release.py"] = Path(__file__)
        files.update({f"deliverables/{name}": out / "deliverables" / name for name in
                      ("submission.jsonl", "info.json", "config.json", "dev_validation.json", "holdout-aggregate.json")})
        checkpoint = HubCheckpoint(REPO, f"studies/{STUDY}/release", files)
        checkpoint.restore()
        freeze = {"runner": file_digest(Path(__file__)), "provenance": study._provenance(),
                  "protocol": {"study": STUDY, "arms": {n: asdict(c) for n,c in configs.items()},
                               "model": MODEL, "model_revision": REVISION, "tokenizer_revision": REVISION,
                               "workers": workers, "examples_sha256": file_digest(EXAMPLES),
                               "selection": "DEV PA, precision, fewer nondefault fields, samples, name; require eligible control",
                               "adoption": "complete; precision >= .90; selected net points >= fresh control; otherwise control"},
                  "implementation": [[str(p.relative_to(ROOT)), file_digest(p)] for p in sorted((ROOT / "src").rglob("*"))
                                     if p.suffix in {".py", ".md", ".json", ".jsonl"}]}
        if files["source-freeze.json"].exists() and study._read(files["source-freeze.json"]) != freeze:
            raise RuntimeError("release source freeze changed; use the frozen checkout")
        study._write(files["source-freeze.json"], freeze)
        state = study._read(files["release-status.json"]) if files["release-status.json"].exists() else {}
        def status(phase, **values):
            state.update(phase=phase, updated_at=time.time(), **values)
            study._write(files["release-status.json"], state)
        llm = LLMClient(base_url, MODEL)
        served = llm.check_model(os.environ.get("MODEL_PATH") or os.environ.get("MODEL_ID"))
        def identity_for(folder, questions, config, bizs=None):
            return build_run_identity(folder, questions, config, MODEL, examples=EXAMPLES, base_url=base_url,
                                      model_info=served, workers=workers, business_ids=bizs)
        def dev_validation(name, report):
            arm = report["arms"][name]
            validation = study._read(Path(arm["output_dir"]) / "dev_validation.json")
            questions = [q for q in read_jsonl(train / "questions.jsonl") if q["business_id"] in split["dev"]]
            identity = identity_for(train, questions, configs[name], sorted(split["dev"]))
            if len(questions) != 1897 or len(split["dev"]) != 20 or digest(validation["identity"]) != digest(identity):
                raise RuntimeError("full DEV population or identity changed")
            require_dev_validation(identity["run_id"], validation)
            return validation
        try:
            with checkpoint.periodic():
                if args.phase in {"dev", "all"}:
                    status("dev")
                    for attempt in range(3):
                        report = study.run_study(train, out / "dev-study", out / "local", experiments=configs,
                                                base_url=base_url, model=MODEL, workers=workers, examples_path=EXAMPLES,
                                                output_repo=REPO, study_name=STUDY)
                        incomplete = [study._read(Path(a["output_dir"]) / "dev_validation.json") for a in report["arms"].values()
                                      if (Path(a["output_dir"]) / "dev_validation.json").exists()]
                        if not any(v.get(k, 0) for v in incomplete for k in ("missing", "prepare_failed", "solve_failed")):
                            break
                    if not report["arms"]["control"]["eligible"] or report["selected_arm"] is None:
                        raise RuntimeError("fresh control or comparable DEV selection is ineligible")
                    dev_validation("control", report)
                    dev_validation(report["selected_arm"], report)
                    old = study._read(files["dev-selection.json"]) if files["dev-selection.json"].exists() else None
                    if old and (old["selected_arm"] != report["selected_arm"] or
                                any(old["arms"][n]["run_id"] != a["run_id"] for n,a in report["arms"].items())):
                        raise RuntimeError("frozen DEV selection changed")
                    study._write(files["dev-selection.json"], report)
                    status("dev_complete", selected_arm=report["selected_arm"])
                report = study._read(files["dev-selection.json"])
                selected = report["selected_arm"]
                dev_validation("control", report)
                dev_validation(selected, report)
                if args.phase in {"holdout", "all"}:
                    validations, aggregate = {}, {}
                    for name in dict.fromkeys(("control", selected)):
                        status("holdout", arm=name)
                        questions = [q for q in read_jsonl(train / "questions.jsonl") if q["business_id"] in split["holdout"]]
                        identity = identity_for(train, questions, configs[name], split["holdout"])
                        records = out / "local/holdout" / identity["run_id"] / "records.jsonl"
                        study._resume(records, identity, questions)
                        for attempt in range(3):
                            summary = run_split(train, split["holdout"], base_url, MODEL, records, configs[name], out / "local/train", workers, examples_path=EXAMPLES)
                            validation = summary.attrs["validation"]
                            if not any(validation[k] for k in ("missing", "prepare_failed", "solve_failed")):
                                break
                        if len(questions) != 1103 or len(split["holdout"]) != 10 or digest(validation["identity"]) != digest(identity):
                            raise RuntimeError("HOLDOUT population or identity changed")
                        study._write(records.with_name("validation.json"), validation)
                        validations[name] = validation
                        aggregate[name] = {**study._all(summary), "run_id": identity["run_id"],
                                           "historical_PA_delta": validation["PA"] - 899/1103,
                                           "historical_precision_delta": None if validation["precision"] is None else validation["precision"] - 955/1011}
                    approved = choose_arm(selected, validations)
                    study._write(files["holdout-aggregate.json"], {"selected_arm": selected, "approved_arm": approved,
                                 "criterion": "complete; precision >= .90; selected net points >= fresh control; otherwise control", "arms": aggregate})
                    status("holdout_complete", approved_arm=approved)
                if args.phase in {"public", "all"}:
                    gate = study._read(files["holdout-aggregate.json"])
                    approved = gate["approved_arm"]
                    if gate["selected_arm"] != selected or approved not in {"control", selected}:
                        raise RuntimeError("aggregate adoption gate does not match frozen selection")
                    validations = {}
                    questions = [q for q in read_jsonl(train / "questions.jsonl") if q["business_id"] in split["holdout"]]
                    for name in dict.fromkeys(("control", selected)):
                        identity = identity_for(train, questions, configs[name], split["holdout"])
                        saved = out / "local/holdout" / identity["run_id"] / "validation.json"
                        validations[name] = study._read(saved)
                        if digest(validations[name]["identity"]) != digest(identity) or gate["arms"][name]["run_id"] != identity["run_id"]:
                            raise RuntimeError("HOLDOUT gate identity changed; rerun aggregate confirmation")
                    if choose_arm(selected, validations) != approved:
                        raise RuntimeError("saved adoption decision does not match validated HOLDOUT evidence")
                    validation = dev_validation(approved, report)
                    arm = report["arms"][approved]
                    public_questions = read_jsonl(args.public_dir / "questions.jsonl")
                    if len(public_questions) != 1000:
                        raise RuntimeError("full public release must contain 1000 questions")
                    status("public", approved_arm=approved)
                    public = study._public(args.public_dir, Path(arm["output_dir"]), out / "local", arm["checkpoint_prefix"], configs[approved], identity_for,
                                           llm=llm, base_url=base_url, model=MODEL, workers=workers, examples_path=EXAMPLES,
                                           output_repo=REPO, limit=None, checkpoint_seconds=180)
                    if any(r.get("retryable") or r.get("status") in {"prepare_failed", "solve_failed"}
                           for r in current_records(Path(public["work_dir"]) / "records.jsonl").values()):
                        raise RuntimeError("public release contains infrastructure failures")
                    info = artifact_info(public["submission"], [q["id"] for q in public_questions])
                    dest = out / "deliverables"
                    copy_complete(public["submission"], dest / "submission.jsonl")
                    for filename, value in (("info.json", {**info, "public": public, "approved_arm": approved}),
                                            ("config.json", asdict(configs[approved])), ("dev_validation.json", validation),
                                            ("holdout-aggregate.json", gate)):
                        study._write(dest / filename, value)
                    status("complete", public=public, artifact=info)
        except Exception as exc:
            status("failed", failed_phase=state.get("phase"), error=f"{type(exc).__name__}: {exc}")
            raise
        finally:
            checkpoint.flush(final=True)
    return state


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, allow_nan=False))
