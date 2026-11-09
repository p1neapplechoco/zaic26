"""Repeatable, identity-scoped Molab studies using the existing plan APIs."""
import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import re
import subprocess
import sys
import zipfile
from dataclasses import asdict
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.agent.llm import LLMClient
from src.agent.runner import read_jsonl
from src.plan import submit
from src.plan.eval import run_split
from src.plan.experiments import comparability, preset_config
from src.plan.pipeline import PlanConfig
from src.plan.run_identity import build_run_identity, digest, file_digest, question_digest, require_dev_validation
from scripts.molab_runtime import HubCheckpoint, copy_complete, experiment_lock

ROOT = Path(__file__).resolve().parents[1]
SPLITS_PATH = ROOT / "src" / "plan" / "splits.json"


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value) or ".." in value:
        raise ValueError("study and experiment names must be safe, nonempty path components")
    return value


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _mapping(value):
    value = json.loads(value, object_pairs_hook=_object) if isinstance(value, str) else value
    if not isinstance(value, dict):
        raise TypeError("expected a JSON object")
    return value


def experiment_configs(preset="tools", overrides=None, experiments=None):
    """Parse an ordered arm mapping; every arm owns a distinct PlanConfig."""
    specs = _mapping(experiments) if experiments is not None else {_name(preset): {"preset": preset, "overrides": overrides if overrides is not None else {}}}
    if not specs:
        raise ValueError("experiments cannot be empty")
    configs = {}
    defaults = asdict(PlanConfig())
    for name, spec in specs.items():
        _name(name)
        if isinstance(spec, PlanConfig):
            config = PlanConfig(**asdict(spec))
        else:
            spec = _mapping(spec)
            if set(spec) - {"preset", "overrides"}:
                raise ValueError(f"unknown experiment fields: {name}")
            config = preset_config(spec.get("preset", preset), **_mapping(spec.get("overrides", {})))
        for key, value in asdict(config).items():
            default = defaults[key]
            if isinstance(default, bool) and type(value) is not bool:
                raise TypeError(f"{key} must be boolean")
            if type(default) is int and (type(value) is not int or value < (1 if key in {"n_samples", "max_tokens"} else 0)):
                raise ValueError(f"invalid {key}")
            if type(default) is float and (type(value) not in {int, float} or not math.isfinite(value) or value < 0):
                raise ValueError(f"invalid {key}")
        configs[name] = config
    return configs


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _resume(records, identity, questions):
    manifest = records.with_suffix(".run.json")
    if records.exists():
        copy_complete(records, records)
    if records.exists() or manifest.exists():
        if not manifest.is_file() or digest(_read(manifest)) != digest(identity):
            raise ValueError("resume manifest does not match the expected run identity")
        expected = {q["id"]: question_digest(q) for q in questions}
        if any(r.get("run_id") != identity["run_id"] or r.get("id") not in expected
               or r.get("question_hash") != expected[r["id"]] for r in read_jsonl(records)):
            raise ValueError("resume records do not match the expected run identity")


def _provenance():
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip())
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = None, None
    packages = {}
    for package in ("pandas", "huggingface-hub", "openai", "duckdb"):
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    return {"git_commit": commit, "git_dirty": dirty, "helpers": {name: file_digest(ROOT / "scripts" / name) for name in ("molab_study.py", "molab_runtime.py")}, "packages": packages}


def _snapshot(path, identity, provenance, examples):
    sources = {f"src/{name}": (ROOT / "src" / name, expected) for name, expected in identity["implementation"]}
    sources.update({f"scripts/{name}": (ROOT / "scripts" / name, expected) for name, expected in provenance["helpers"].items()})
    if examples.resolve() not in {source.resolve() for source, _ in sources.values()}:
        sources["examples/selected.jsonl"] = (examples, identity["examples"])
    payloads = {}
    secrets = [value.encode() for key in ("HF_TOKEN", "GH_TOKEN") if (value := os.environ.get(key))]
    for name, (source, expected) in sources.items():
        payload = source.read_bytes()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise RuntimeError(f"source changed while capturing code snapshot: {name}")
        if any(secret in payload for secret in secrets):
            raise RuntimeError(f"secret value found in code snapshot source: {name}")
        payloads[name] = payload
    temporary = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in payloads.items():
            archive.writestr(name, payload)
    temporary.replace(path)


def _all(summary):
    return json.loads(summary.to_json(orient="index"))["all"]


def _flush_study(checkpoints, report, path):
    errors = []
    for arm in report["arms"].values():
        arm.pop("checkpoint_error", None)
        _write(Path(arm["output_dir"]) / "status.json", arm)
    for name, checkpoint in checkpoints.items():
        arm = report["arms"][name]
        _write(path, report)
        try:
            checkpoint.flush(final=True)
            # A commit cannot contain its own SHA; the local report is the upload receipt.
            arm["last_hf_revision"] = checkpoint.last_revision
        except Exception as exc:
            arm["checkpoint_error"] = f"{type(exc).__name__}: {exc}"
            _write(Path(arm["output_dir"]) / "status.json", arm)
            errors.append(name)
    _write(path, report)
    if errors:
        raise RuntimeError(f"final checkpoint failed for experiment arms: {', '.join(errors)}")


def _public(public_dir, arm_dir, local_dir, prefix, cfg, identity_for, *, llm, base_url, model, workers, examples_path, output_repo, limit, checkpoint_seconds):
    questions = read_jsonl(public_dir / "questions.jsonl")
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise ValueError("public questions must have unique IDs")
    for q in questions:
        _name(q["id"])
    planned = questions if limit is None else questions[:limit]
    identity = identity_for(public_dir, planned, cfg)
    public_id = digest({"identity": identity, "limit": limit})
    work = local_dir / prefix / "public" / public_id
    out = arm_dir / "public" / public_id
    records, submission = work / "records.jsonl", out / "submission.jsonl"
    info = {"run_id": public_id, "identity": identity, "limit": limit, "expected_ids": [q["id"] for q in questions],
            "complete_public": limit is None, "preview": limit is not None,
            "absent_source_businesses": sorted({q["business_id"] for q in planned if not (public_dir / "data" / q["business_id"]).exists()})}
    files = {"records.jsonl": records, "run.json": records.with_suffix(".run.json"), "submission.jsonl": submission, "info.json": out / "info.json"}
    files.update({f"logs/{q['id']}.json": out / "logs" / f"{q['id']}.json" for q in questions})
    checkpoint = HubCheckpoint(output_repo, f"{prefix}/public/{public_id}", files, checkpoint_seconds)
    checkpoint.restore()
    _resume(records, identity, planned)
    if (out / "info.json").exists():
        saved = _read(out / "info.json")
        if any(saved.get(key) != value for key, value in info.items()):
            raise ValueError("public resume metadata does not match its source/limit identity")
    _write(out / "info.json", info)
    argv = ["--data-dir", str(public_dir), "--output", str(submission), "--log-dir", str(out / "logs"), "--work-dir", str(work),
            "--base-url", base_url, "--model", model, "--workers", str(workers)]
    if limit is not None:
        argv += ["--limit", str(limit)]
    error = None
    try:
        with checkpoint.periodic():
            for attempt in range(3):
                rc = submit.main(argv, llm=llm, cfg=cfg, examples_path=examples_path)
                if records.with_suffix(".run.json").is_file() and digest(_read(records.with_suffix(".run.json"))) != digest(identity):
                    raise RuntimeError("public model/source identity changed during inference")
                current = submit.current_records(records, identity["run_id"])
                failures = [q["id"] for q in planned if q["id"] not in current or
                            ((current[q["id"]].get("retryable") or current[q["id"]].get("status") in {"prepare_failed", "solve_failed"})
                             and not (current[q["id"]].get("status") == "prepare_failed" and q["business_id"] in info["absent_source_businesses"]))]
                if rc == 0 and not failures:
                    break
            else:
                raise RuntimeError("public inference has missing records or unresolved infrastructure failures after three attempts")
            lines = [json.loads(line, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"nonfinite public JSON: {value}")))
                     for line in submission.read_text(encoding="utf-8").splitlines()]
            if [row.get("id") for row in lines] != info["expected_ids"]:
                raise RuntimeError("public submission IDs do not match the released question order")
            json.dumps(lines, allow_nan=False)
            info["status"] = "complete"
            _write(out / "info.json", info)
    except Exception as exc:
        error = exc
        _write(out / "info.json", {**info, "status": "failed", "error": f"{type(exc).__name__}: {exc}"})
    finally:
        checkpoint.flush(final=True)
    if error:
        raise error
    return {"run_id": public_id, "status": "complete", "work_dir": str(work), "submission": str(submission),
            "output_repo": output_repo, "hf_revision": checkpoint.last_revision,
            "checkpoint_prefix": checkpoint.prefix if hasattr(checkpoint, "prefix") else f"{prefix}/public/{public_id}",
            "absent_source_businesses": info["absent_source_businesses"], "limit": limit,
            "complete_public": info["complete_public"], "preview": info["preview"]}


def run_study(train_dir, output_dir, local_dir, *, experiments, base_url, model, workers=32, examples_path=None,
              output_repo, study_name="molab-plan", dev_businesses=None, run_dev=True, run_holdout=False,
              public_dir=None, public_limit=None, checkpoint_seconds=180):
    """Run named DEV arms, select one whole eligible arm, then explicitly requested phases."""
    _name(study_name)
    configs = experiment_configs(experiments=experiments)
    train_dir, output_dir, local_dir = Path(train_dir), Path(output_dir), Path(local_dir)
    splits = _read(SPLITS_PATH)
    canonical = sorted(splits["dev"])
    businesses = canonical if dev_businesses is None else sorted(set(dev_businesses))
    if not businesses or any(b not in canonical for b in businesses):
        raise ValueError("DEV businesses must be a nonempty subset of canonical DEV")
    if businesses != canonical and (run_holdout or public_dir is not None):
        raise ValueError("a DEV subset cannot authorize production; use full DEV")
    if type(workers) is not int or workers < 1 or (public_limit is not None and (type(public_limit) is not int or public_limit < 1)):
        raise ValueError("workers and public limit must be positive integers")
    examples = Path(examples_path or submit.EXAMPLES)
    report = {"study_name": study_name, "output_repo": output_repo, "arms": {}, "selected_arm": None, "dev_businesses": businesses}
    with experiment_lock(output_dir):
        owner = output_dir / ".study.json"
        if owner.exists() and _read(owner).get("study_name") != study_name:
            raise ValueError("output directory belongs to study with a different name")
        _write(owner, {"study_name": study_name})
        llm = LLMClient(base_url, model)
        served = llm.check_model(os.environ.get("MODEL_PATH") or os.environ.get("MODEL_ID"))

        def identity_for(folder, questions, config, bizs=None):
            return build_run_identity(folder, questions, config, model, examples=examples, base_url=base_url,
                                      model_info=served, workers=workers, business_ids=bizs)

        questions = [q for q in read_jsonl(train_dir / "questions.jsonl") if q["business_id"] in businesses]
        identities, checkpoints = {}, {}
        for name, config in configs.items():
            identity = identity_for(train_dir, questions, config, businesses)
            identities[name] = identity
            arm_dir = output_dir / name / identity["run_id"]
            prefix = f"studies/{study_name}/{name}/{identity['run_id']}"
            arm = {"run_id": identity["run_id"], "output_dir": str(arm_dir), "checkpoint_prefix": prefix,
                   "config": asdict(config), "eligible": False}
            report["arms"][name] = arm
            files = {filename: arm_dir / filename for filename in ("dev.jsonl", "dev.run.json", "dev_validation.json", "dev_summary.csv", "config.json", "status.json", "provenance.json", "code_snapshot.zip", "holdout_summary.json")}
            files["study.json"] = output_dir / f"{study_name}.json"
            checkpoint = HubCheckpoint(output_repo, prefix, files, checkpoint_seconds)
            checkpoints[name] = checkpoint
            try:
                checkpoint.restore()
                _resume(arm_dir / "dev.jsonl", identity, questions)
                _write(arm_dir / "config.json", asdict(config))
                provenance = _provenance()
                _snapshot(arm_dir / "code_snapshot.zip", identity, provenance, examples)
                _write(arm_dir / "provenance.json", provenance)
                with checkpoint.periodic():
                    if run_dev:
                        summary = run_split(train_dir, businesses, base_url, model, arm_dir / "dev.jsonl", config,
                                            local_dir / "train", workers, examples_path=examples_path)
                        validation = summary.attrs["validation"]
                        _write(arm_dir / "dev_validation.json", validation)
                        summary.to_csv(arm_dir / "dev_summary.csv")
                        arm["summary"] = _all(summary)
                    else:
                        validation = _read(arm_dir / "dev_validation.json")
                        arm["summary"] = {key: validation.get(key) for key in ("n", "correct", "wrong", "PA", "precision", "coverage")}
                    if digest(validation.get("identity")) != digest(identity):
                        raise RuntimeError("DEV model/source identity changed during inference")
                    require_dev_validation(identity["run_id"], validation)
                    arm["eligible"] = True
                    arm["status"] = "eligible"
            except Exception as exc:
                arm.update(status="ineligible", error=f"{type(exc).__name__}: {exc}")
            finally:
                _write(arm_dir / "status.json", arm)
                _write(output_dir / f"{study_name}.json", report)
                try:
                    checkpoint.flush(final=True)
                except Exception as exc:
                    arm["checkpoint_error"] = f"{type(exc).__name__}: {exc}"
                    _write(arm_dir / "status.json", arm)
                    _write(output_dir / f"{study_name}.json", report)
        first = next(iter(identities.values()))
        report["comparability"] = {name: comparability(first, identity) for name, identity in identities.items()}
        comparable = all(row["same_inputs_and_runtime"] and not row["implementation_changed"] for row in report["comparability"].values())
        eligible = [name for name, arm in report["arms"].items() if arm["eligible"]] if comparable else []
        if not comparable:
            report["error"] = "experiment inputs/model/runtime changed; arms cannot be selected together"
        if eligible:
            defaults = asdict(PlanConfig())
            def rank(name):
                arm, config = report["arms"][name], asdict(configs[name])
                return (-arm["summary"]["PA"], -arm["summary"]["precision"], sum(config[k] != v for k, v in defaults.items()), config["n_samples"], name)
            report["selected_arm"] = min(eligible, key=rank)
        selected = report["selected_arm"]
        _flush_study(checkpoints, report, output_dir / f"{study_name}.json")
        if run_holdout or public_dir is not None:
            if selected is None:
                raise RuntimeError("no eligible comparable arm passed full DEV validation")
            config, arm = configs[selected], report["arms"][selected]
            full_questions = [q for q in read_jsonl(train_dir / "questions.jsonl") if q["business_id"] in canonical]
            full_identity = identity_for(train_dir, full_questions, config, canonical)
            require_dev_validation(full_identity["run_id"], _read(Path(arm["output_dir"]) / "dev_validation.json"))
            if run_holdout:
                held_questions = [q for q in read_jsonl(train_dir / "questions.jsonl") if q["business_id"] in splits["holdout"]]
                held_identity = identity_for(train_dir, held_questions, config, splits["holdout"])
                records = local_dir / arm["checkpoint_prefix"] / "holdout" / held_identity["run_id"] / "holdout.jsonl"
                _resume(records, held_identity, held_questions)
                summary = run_split(train_dir, splits["holdout"], base_url, model, records, config, local_dir / "train", workers, examples_path=examples_path)
                report["holdout"] = _all(summary)
                _write(Path(arm["output_dir"]) / "holdout_summary.json", report["holdout"])
                _write(output_dir / f"{study_name}.json", report)
                checkpoints[selected].flush(final=True)
                validation = summary.attrs["validation"]
                if digest(validation.get("identity")) != digest(held_identity):
                    raise RuntimeError("HOLDOUT model/source identity changed during inference")
                require_dev_validation(held_identity["run_id"], validation)
            if public_dir is not None:
                report["public"] = _public(Path(public_dir), Path(arm["output_dir"]), local_dir, arm["checkpoint_prefix"], config, identity_for,
                                            llm=llm, base_url=base_url, model=model, workers=workers, examples_path=examples_path,
                                            output_repo=output_repo, limit=public_limit, checkpoint_seconds=checkpoint_seconds)
        _write(output_dir / f"{study_name}.json", report)
        if run_holdout or public_dir is not None:
            _flush_study(checkpoints, report, output_dir / f"{study_name}.json")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("train-dir", "local-dir", "output-repo", "model"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--output-dir", required=True, help="dedicated output directory owned by this study name")
    parser.add_argument("--base-url", default=os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1"))
    parser.add_argument("--study-name", default="molab-plan")
    parser.add_argument("--preset", default="tools")
    parser.add_argument("--overrides", default="{}", help="JSON PlanConfig overrides")
    parser.add_argument("--experiments", help="JSON mapping of named preset/overrides objects")
    parser.add_argument("--dev-businesses", help="comma-separated canonical DEV business IDs")
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--examples-path", type=Path)
    parser.add_argument("--checkpoint-seconds", type=float, default=180)
    parser.add_argument("--skip-dev", action="store_true")
    parser.add_argument("--run-holdout", action="store_true")
    parser.add_argument("--public-dir", type=Path)
    parser.add_argument("--public-limit", type=int)
    args = vars(parser.parse_args(argv))
    args["experiments"] = experiment_configs(args.pop("preset"), args.pop("overrides"), args["experiments"])
    args["dev_businesses"] = args["dev_businesses"].split(",") if args["dev_businesses"] else None
    args["run_dev"] = not args.pop("skip_dev")
    print(json.dumps(run_study(**args), ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
