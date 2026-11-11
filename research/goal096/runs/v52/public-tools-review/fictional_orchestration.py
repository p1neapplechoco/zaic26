"""Independent CPU-only main-flow witnesses using 1000 invented questions.

All production imports, model calls, dataset/reference reads and scoring are stubbed.
The runner, sealed ledger functions and output journal checks are real.
"""
import builtins
from contextlib import redirect_stdout
from dataclasses import asdict, make_dataclass
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent / "public-tools/full_public.py"
spec = importlib.util.spec_from_file_location("independent_public_runner", RUNNER)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
real_write_rows = runner.write_rows
real_check_canonical = runner.check_canonical
Config = make_dataclass("Config", [(name, object) for name in (
    "extended_tools", "intent_checks", "source_fact_checks", "n_samples", "max_repairs")])


def witness(mode):
    with tempfile.TemporaryDirectory(prefix="v52-fictional-review-") as temporary:
        root = Path(temporary)
        split = root / "data/public_test"
        split.mkdir(parents=True)
        questions = [{"id": f"invented-{i}", "business_id": f"invented-biz-{i % 14}",
                      "question": f"Invented question {i}", "as_of_date": "2030-01-01"}
                     for i in range(1000)]
        real_write_rows(split / "questions.jsonl", questions)
        config = root / "config.json"
        config.write_text(json.dumps(dict(extended_tools=True, intent_checks=True,
            source_fact_checks=True, n_samples=3, max_repairs=2)))
        freeze = root / "freeze.json"
        freeze.write_text("{}")
        out = root / "out"
        state = {"snapshot_calls": 0, "plan_todos": [], "scorer_imports": 0,
                 "score_calls": 0, "canonical_passed": False}

        def file_digest(path):
            path = Path(path)
            if path.name == "submission.jsonl" and path.parent.name == "public_test_answers_double_checked":
                return runner.REFERENCE_SHA256
            return hashlib.sha256(str(path).encode()).hexdigest()

        def snapshot(_root, _split, _work, _businesses, _freeze, paths, **_kwargs):
            state["snapshot_calls"] += 1
            return {"fixed": {str(p): file_digest(p) for p in paths},
                    "source": "changed" if mode == "changed_frozen" and state["snapshot_calls"] > 1 else "fixed"}

        def pin_manifest(records_path, identity, **_kwargs):
            path = records_path.with_suffix(".run.json")
            if path.exists():
                assert json.loads(path.read_text()) == identity
                return False
            runner.write_json(path, identity)
            return True

        def plan(_pipe, todo, _cfg, journal, _workers, *, gold, log, run_id):
            assert gold is None
            state["plan_todos"].append([q["id"] for q in todo])
            with journal.open("a") as stream:
                for q in todo:
                    if mode == "missing" and q["id"] == "invented-999":
                        continue
                    row = {**q, "run_id": run_id, "data_version": "8:36",
                           "question_hash": runner.strict_records.__globals__["digest"](q),
                           "status": "ok", "prediction": {"type": "number", "answer": 1}, "samples": []}
                    if mode in {"unknown_infra", "exhausted_resume"} and q["id"] == "invented-0":
                        row.update(status="solve_failed", prediction=None,
                            error="TimeoutError: invented" if mode == "exhausted_resume" else "ValueError: invented")
                    if mode == "answer_failed_sample" and q["id"] == "invented-0":
                        row["samples"] = [{"status": "llm_error", "errors": ["TimeoutError: invented"]}]
                    stream.write(json.dumps(row) + "\n")

        def write_rows(path, rows):
            if mode == "corrupt_canonical" and path.name == "records.jsonl":
                rows = json.loads(json.dumps(rows))
                rows[0]["prediction"]["answer"] = 2
            return real_write_rows(path, rows)

        def check_canonical(*args):
            real_check_canonical(*args)
            state["canonical_passed"] = True

        def score_files(*_args, **_kwargs):
            assert state["snapshot_calls"] >= 2 and state["canonical_passed"]
            state["score_calls"] += 1
            return {"details": [], "all": {"n": 1000, "PA": 1}}

        class LLMClient:
            def __init__(self, *_args): pass
            def check_model(self, expected): return {"root": expected}

        modules = {}
        for name in ("src", "src.agent", "src.plan", "src.agent.llm", "src.plan.pipeline",
                     "src.plan.semantic", "src.plan.submit", "src.plan.run_identity", "scripts", "scripts.score_public"):
            module = modules[name] = ModuleType(name)
            module.__path__ = []
        modules["src"].__file__ = str(root / "src/__init__.py")
        modules["src.agent.llm"].LLMClient = LLMClient
        modules["src.plan.pipeline"].PlanConfig = Config
        modules["src.plan.semantic"].SEM_VERSION = 36
        submit = modules["src.plan.submit"]
        submit.EXAMPLES, submit.DATA_VERSION = root / "fictional-examples.jsonl", "8:36"
        submit.make_pipeline, submit.plan = lambda *_args: object(), plan
        identity = modules["src.plan.run_identity"]
        identity.build_run_identity = lambda *_args, **_kwargs: {"run_id": "unused", "fictional": True}
        identity.file_digest = file_digest
        identity.digest = runner.strict_records.__globals__["digest"]
        modules["scripts.score_public"].score_files = score_files
        original_import = builtins.__import__

        def record_import(name, *args, **kwargs):
            if name == "scripts.score_public": state["scorer_imports"] += 1
            return original_import(name, *args, **kwargs)

        argv = ["--root", str(root), "--parent", str(root), "--work", str(root / "work"),
                "--out", str(out), "--config", str(config), "--freeze", str(freeze), "--workers", "32",
                "--server-max-num-seqs", "48", "--infra-retries", "2"]
        errors = []
        with patch.dict(sys.modules, modules), patch.dict("os.environ"), \
             patch.multiple(runner, artifact_snapshot=snapshot, validate_prepared=lambda *_args: {},
                            pin_manifest=pin_manifest, write_rows=write_rows, check_canonical=check_canonical), \
             patch("builtins.__import__", record_import), redirect_stdout(io.StringIO()):
            for _ in range(2 if mode == "exhausted_resume" else 1):
                try:
                    assert runner.main(argv) == 0
                except RuntimeError as error:
                    errors.append(str(error))
        if mode in {"success", "answer_failed_sample"}:
            assert not errors and state["scorer_imports"] == state["score_calls"] == 1
            assert len(state["plan_todos"]) == 1
            assert json.loads((out / "metrics.json").read_text())["strict_terminal_journal_verified"] is True
        else:
            assert errors and state["scorer_imports"] == state["score_calls"] == 0
        if mode == "exhausted_resume":
            assert len(errors) == 2 and len(state["plan_todos"]) == 3
            history = runner.read(out / "attempt-records.jsonl")
            assert sum(row["id"] == "invented-0" for row in history) == 3
        return {"mode": mode, "status": "PASS", "plan_passes": len(state["plan_todos"]),
                "scorer_imports": state["scorer_imports"], "score_calls": state["score_calls"], "errors": errors}


if __name__ == "__main__":
    results = [witness(mode) for mode in ("missing", "unknown_infra", "changed_frozen",
        "corrupt_canonical", "exhausted_resume", "success", "answer_failed_sample")]
    (HERE / "fictional-orchestration.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))
