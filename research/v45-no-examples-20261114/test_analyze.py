"""Wholly fictional, assert-based offline controls; no benchmark data/model calls."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import zlib

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def write(path, value, rows=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in value) if rows
                    else json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def fixture(base):
    source = base / "source"
    with tarfile.open(REPO / "research/v45-goal/v45-source-1313961b8c12.tar.gz") as archive:
        for member in archive:
            assert member.isfile() and not Path(member.name).is_absolute() and ".." not in Path(member.name).parts
            target = source / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.extractfile(member).read())
    cfg_path = source / "research/v45-goal/candidate-config.json"
    cfg = json.loads(cfg_path.read_text())
    freeze = json.loads((source / "research/v45-goal/source-freeze.json").read_text())
    impl = [[k[4:], v] for k, v in sorted(freeze.items()) if k.startswith("src/")]
    questions = [{"id": f"fiction_{i:04}", "business_id": f"fiction_biz_{i % 14:02}",
                  "question": "Fictional total?", "as_of_date": "2026-11-01"} for i in range(1000)]
    q_path, ref_path, historical = (base / n for n in ("questions.jsonl", "reference.jsonl", "historical.jsonl"))
    write(q_path, questions, True)
    refs = [{"id": q["id"], "type": "number", "answer": 1} for q in questions]
    write(ref_path, refs, True)
    old = copy.deepcopy(refs)
    old[0]["answer"] = 0
    write(historical, old, True)
    for arm, k in (("zero", 0), ("control", 2)):
        run = base / arm
        config_path = cfg_path if k else base / "zero-config.json"
        config = {**cfg, "n_examples": k}
        if not k:
            write(config_path, config)
        before = {"source": {f"src/{n}": h for n, h in impl}, "prepared_root": "/fiction/prepared",
                  "prepared": {"db/fiction.duckdb": "a" * 64}, "context_fingerprints": {},
                  "source_inputs": {"/fiction/raw.csv": "b" * 64},
                  "fixed": {str(config_path): sha(config_path), str(q_path): sha(q_path),
                            str(ref_path): sha(ref_path)}}
        manifest = {"format": 2, "business_ids": sorted({q["business_id"] for q in questions}),
                    "questions": [digest(q) for q in questions], "source_files": [["raw.csv", "b" * 64]],
                    "implementation": impl, "examples": freeze["src/plan/examples.jsonl"], "config": config,
                    "runtime": {"workers": 32, "TENSOR_PARALLEL_SIZE": "1"},
                    "model": {"requested": "gemma-43c9d014b231-43c9d014b231",
                              "revision": "43c9d014b231474fa7212dbb48a762566c2b255d",
                              "tokenizer_revision": "43c9d014b231474fa7212dbb48a762566c2b255d",
                              "served": {"id": "gemma-43c9d014b231-43c9d014b231", "root": "/fiction/gemma"}},
                    "full_public": {"runner_sha256": "9c05350096cfef215061ca3117801d8da0a1148c81f9486a0eb99b6be441af1e",
                                    "reference_used_only_after_all_terminal": True, "infra_retry_passes": 2,
                                    "server_max_num_seqs_declared": 48, "frozen_artifacts": before}}
        manifest["run_id"] = digest(manifest)
        records = []
        for i, q in enumerate(questions):
            prediction = {"type": "number", "answer": 0 if not k and i == 0 else 1}
            if not k and i == 1:
                prediction = None
            samples = [{"i": s, "seed": zlib.crc32(f"{q['id']}|{s}".encode()), "status": "answered",
                        "example_audit": [] if not k else [{"row_digest": "f" * 64}],
                        "messages": [{"role": "user", "content": "## Examples\n\n" +
                                      ("### Example 1\nQuestion: Fictional demonstration\n" if k else "") +
                                      "## Your task\nQuestion: Fictional total?"}],
                        "errors": [], "attempts": [{"finish_reason": "stop", "mode": "initial",
                                                    "prompt_tokens": 100, "completion_tokens": 10,
                                                    "call_error": None}]} for s in range(2)]
            if i == 999:
                # Supported source-only answers can legitimately avoid model samples.
                samples = []
            records.append({**q, "run_id": manifest["run_id"], "question_hash": digest(q),
                            "data_version": "8:36", "prediction": prediction,
                            "status": "agreement" if prediction else "all_failed", "samples": samples})
        write(run / "records.run.json", manifest)
        write(run / "records.jsonl", records, True)
        write(run / "attempt-records.jsonl", records, True)
        write(run / "submission.jsonl", [{"id": r["id"], **(r["prediction"] or {"type": "abstain"})}
                                        for r in records], True)
        write(run / "frozen-artifacts.before.json", before)
        write(run / "frozen-artifacts.after.json", {"unchanged": True, **before})
        write(run / "metrics.json", {"run_id": manifest["run_id"], "n": 1000, "expected_questions": 1000,
                                     "all_terminal_noninfra": True, "infrastructure_record_ids": [],
                                     "frozen_artifacts_unchanged": True, "inference_reference_blind": True,
                                     "manifest_sha256": sha(run / "records.run.json"), "config": config,
                                     "records_sha256": sha(run / "records.jsonl"),
                                     "submission_sha256": sha(run / "submission.jsonl"), "wall_s_this_invocation": 123.0})
    return SimpleNamespace(source=source, zero=base / "zero", control=base / "control",
                           historical=historical, questions=q_path, reference=ref_path, out=base / "out")


def refused(module, args, text):
    try:
        module.analyze(args)
    except (ValueError, RuntimeError) as error:
        assert text in str(error), str(error)
    else:
        raise AssertionError("invalid evidence was accepted: " + text)


def main():
    assert (HERE / "analyze.py").is_file(), "offline analysis helper has not been implemented"
    spec = importlib.util.spec_from_file_location("v45_ablation_analysis", HERE / "analyze.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="fictional-", dir=HERE) as folder:
        args = fixture(Path(folder))
        # Only fixture reference/prediction pins differ; real frozen source/scorer gates remain intact.
        module.REFERENCE_SHA = sha(args.reference)
        module.HISTORICAL_SHA = sha(args.historical)
        result = module.analyze(args)
        assert result["runs"]["zero"]["all"] == {"n": 1000, "correct": 998, "wrong": 1, "abstain": 1, "PA": .997}
        assert result["runs"]["control"]["all"]["PA"] == 1.0
        assert result["runs"]["historical"]["all"]["PA"] == .998
        pair = result["paired"]["zero_vs_control"]
        assert pair["signed_delta"] == -3 and pair["transitions"] == {"C->A": 1, "C->C": 998, "C->W": 1}
        assert len(result["wrong_and_abstain_details"]["zero"]) == 2
        assert result["runs"]["zero"]["telemetry"]["logical_calls"] == 1998
        assert result["runs"]["control"]["example_audit"]["nonempty_samples"] == 1998
        assert result["provenance"]["protected_unchanged"] is True
        assert (args.out / "ANALYSIS.json").is_file() and (args.out / "REPORT.md").is_file()
        print("PASS: frozen scorer, paired arithmetic, telemetry, and reports")
        args.out = Path(folder) / "refused-out"
        baseline = json.loads((args.zero / "records.jsonl").read_text().splitlines()[0])
        raw = (args.zero / "records.jsonl").read_text()
        bad = copy.deepcopy(baseline)
        bad["samples"][0]["example_audit"] = [{"row_digest": "c" * 64}]
        (args.zero / "records.jsonl").write_text(json.dumps(bad) + "\n" + "\n".join(raw.splitlines()[1:]) + "\n")
        refused(module, args, "zero example audit")
        (args.zero / "records.jsonl").write_text(raw)
        print("PASS: injected zero-arm example refuses before scoring")
        control_paths = [args.control / name for name in ("records.jsonl", "attempt-records.jsonl", "metrics.json")]
        control_original = {path: path.read_text() for path in control_paths}
        control_rows = [json.loads(line) for line in control_original[control_paths[0]].splitlines()]
        control_rows[0]["samples"][0]["example_audit"] = []
        control_rows[0]["samples"][0]["messages"][0]["content"] = "## Examples\n\n## Your task\nQuestion: Fictional total?"
        for path in control_paths[:2]:
            write(path, control_rows, True)
        metrics = json.loads(control_original[control_paths[2]])
        metrics["records_sha256"] = sha(control_paths[0])
        write(control_paths[2], metrics)
        refused(module, args, "control sample has no retrieved example")
        for path, text in control_original.items():
            path.write_text(text)
        print("PASS: nominal two-example control with an empty treatment refuses")
        (args.zero / "records.jsonl").write_text("\n".join(raw.splitlines()[:-1]) + "\n")
        refused(module, args, "1000")
        (args.zero / "records.jsonl").write_text(raw)
        print("PASS: partial run refuses")
        for field, value, message in (("retryable", True, "infrastructure"), ("question_hash", "0" * 64, "question")):
            bad = {**baseline, field: value}
            (args.zero / "records.jsonl").write_text(json.dumps(bad) + "\n" + "\n".join(raw.splitlines()[1:]) + "\n")
            refused(module, args, message)
        (args.zero / "records.jsonl").write_text(raw)
        print("PASS: infrastructure and foreign-question records refuse")
        manifest_path = args.zero / "records.run.json"
        original_manifest = manifest_path.read_text()
        changed = json.loads(original_manifest)
        changed["config"]["temperature"] = .7
        write(manifest_path, changed)
        refused(module, args, "configuration")
        manifest_path.write_text(original_manifest)
        print("PASS: extra treatment/configuration difference refuses")
        before_path = args.zero / "frozen-artifacts.before.json"
        original_before = before_path.read_text()
        changed = json.loads(original_before)
        changed["prepared"]["db/fiction.duckdb"] = "0" * 64
        write(before_path, changed)
        refused(module, args, "snapshot")
        before_path.write_text(original_before)
        print("PASS: prepared-context drift refuses")
        module.REFERENCE_SHA = "0" * 64
        refused(module, args, "reference SHA")
        assert not args.out.exists()
        print("PASS: reference pin mismatch refuses without output")
        module.REFERENCE_SHA = sha(args.reference)
        # Coherent substitution in both arms defeats mere cross-arm equality.
        for run in (args.zero, args.control):
            manifest = json.loads((run / "records.run.json").read_text())
            manifest["full_public"]["runner_sha256"] = "0" * 64
            manifest["run_id"] = digest({k: v for k, v in manifest.items() if k != "run_id"})
            write(run / "records.run.json", manifest)
            for name in ("records.jsonl", "attempt-records.jsonl"):
                rows = [json.loads(line) for line in (run / name).read_text().splitlines()]
                for row in rows:
                    row["run_id"] = manifest["run_id"]
                write(run / name, rows, True)
            metrics = json.loads((run / "metrics.json").read_text())
            metrics.update(run_id=manifest["run_id"], manifest_sha256=sha(run / "records.run.json"),
                           records_sha256=sha(run / "records.jsonl"))
            write(run / "metrics.json", metrics)
        refused(module, args, "runner")
        assert not args.out.exists()
        print("PASS: coherent matched runner substitution refuses")
    print("10 focused fictional controls passed")


if __name__ == "__main__":
    main()
