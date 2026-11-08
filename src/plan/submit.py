import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.agent.data_layer import CACHE_VERSION, prepare_split
from src.agent.llm import LLMClient
from src.agent.runner import question_category, read_jsonl
from src.evaluator import score_single_prediction
from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from src.plan.run_identity import build_run_identity, question_digest, save_run_identity
from src.plan.semantic import SEM_VERSION, build_semantic

EXAMPLES = Path(__file__).with_name("examples.jsonl")
DATA_VERSION = f"{CACHE_VERSION}:{SEM_VERSION}"


def _parse(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--log-dir", required=True)
    ap.add_argument("--work-dir", default="/tmp/plan_work")
    ap.add_argument("--base-url", default=os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1"))
    ap.add_argument("--model", default=os.environ.get("MODEL_NAME", "gemma"))
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--stub", action="store_true")
    ap.add_argument("--preset", choices=("source-only", "tools", "planner", "v4"), default=None)
    ap.add_argument("--config-json", default=None, help="JSON PlanConfig overrides for the selected preset")
    ap.add_argument("--examples", type=Path, default=None)
    return ap.parse_args(argv)


def _log(msg):
    print(msg, file=sys.stderr, flush=True)


def prepare(split_dir, bizs, work_dir, log=_log, llm=None):
    """DuckDB + semantic layer per business -> ({biz: db_path} of those that built, {biz: error})."""
    split_dir, work_dir = Path(split_dir), Path(work_dir)
    bizs = sorted(bizs)
    failed: dict[str, str] = {}
    try:
        dbs = prepare_split(split_dir, work_dir / "db", bizs, workers=4) if bizs else {}
    except Exception as e:
        log(f"[prepare] batch failed, retrying per business: {type(e).__name__}: {e}")
        dbs = {}
        for b in bizs:  # one bad business must not sink the rest
            try:
                dbs.update(prepare_split(split_dir, work_dir / "db", [b], workers=1))
            except Exception as e:
                failed[b] = f"{type(e).__name__}: {e}"
    for b in list(dbs):
        readme = split_dir / "data" / b / "README.md"
        try:
            sem = build_semantic(b, dbs[b], readme.read_text(encoding="utf-8") if readme.exists() else "",
                                 work_dir / "sem", llm=llm, metadata_dir=work_dir / "metadata")
            if sem.status != "ok":
                failed[b] = "norm_fail: " + "; ".join(c["detail"] for c in sem.checks if not c["passed"])
                del dbs[b]
        except Exception as e:
            failed[b] = f"{type(e).__name__}: {e}"
            del dbs[b]
    for b in bizs:
        if b not in dbs and b not in failed:
            failed[b] = "preparation returned no database"
    for b, err in failed.items():
        log(f"[prepare] {b} failed: {err}")
    return dbs, failed


def make_pipeline(split_dir, db_paths, work_dir, llm, *, examples_path=None) -> PlanPipeline:
    return PlanPipeline(split_dir, db_paths, Path(work_dir) / "sem", llm, ExamplePool.load(examples_path or EXAMPLES))


def current_records(records_path, run_id=None):
    records = {r["id"]: r for r in read_jsonl(records_path)}
    current = {qid: r for qid, r in records.items() if r.get("data_version") == DATA_VERSION
               and (run_id is None or r.get("run_id") == run_id)}
    if len(current) != len(records):
        _log(f"[resume] ignoring {len(records) - len(current)} stale records; data version is {DATA_VERSION}")
    return current


def pending(questions, records_path, run_id=None):
    # a question whose every sample hit an LLM error never reached the model: retry it (the newer record wins)
    records = current_records(records_path, run_id)
    return [q for q in questions if q["id"] not in records
            or question_digest(q) != records[q["id"]].get("question_hash", question_digest(records[q["id"]]))
            or records[q["id"]].get("retryable", False)
            or (records[q["id"]].get("samples")
                and all(s.get("status") == "llm_error" for s in records[q["id"]]["samples"]))]


def terminal_failure(question, status, error, *, samples=None):
    """An infrastructure failure abstains visibly and may be retried on resume."""
    return {**question, "category": question_category(question.get("question", "")),
            "prediction": None, "status": status, "error": error, "retryable": True,
            "features": {"exec_failure": True, "invalid": False, "empty_result": False, "enc_min_conf": 1.0},
            "samples": samples or [{"status": status, "errors": [error]}], "latency_s": 0.0}


def append_records(records_path, records, *, run_id=None, gold=None):
    """Append stamped terminal records, keeping a truncated previous tail separate."""
    records_path = Path(records_path)
    records_path.parent.mkdir(parents=True, exist_ok=True)
    if records_path.exists() and records_path.stat().st_size:
        with records_path.open("rb+") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
    with records_path.open("a", encoding="utf-8") as f:
        for record in records:
            rec = {**record, "data_version": DATA_VERSION, "question_hash": question_digest(record)}
            if run_id is not None:
                rec["run_id"] = run_id
            if gold is not None and rec["id"] in gold:
                rec["gold"] = gold[rec["id"]]
                rec["correct"] = score_single_prediction(rec["prediction"], rec["gold"]) if rec["prediction"] else 0
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            f.flush()


def record_prepare_failures(questions, dbs, failed, records_path, *, run_id=None, gold=None):
    failures = []
    for q in questions:
        if q["business_id"] not in dbs:
            error = failed.setdefault(q["business_id"], "preparation returned no database")
            failures.append(terminal_failure(q, "prepare_failed", error))
    append_records(records_path, failures, run_id=run_id, gold=gold)
    return [q for q in questions if q["business_id"] in dbs]


def plan(pipe, todo, cfg: PlanConfig, records_path, workers: int, gold=None, log=_log, run_id=None) -> None:
    """Solve in a thread pool; append an answer or failure for every completed question."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(pipe.solve, q, cfg, {}, cfg.n_samples, cfg.temperature): q for q in todo}
        for k, fut in enumerate(as_completed(futures), 1):
            q = futures[fut]
            try:
                rec = {**q, **fut.result()}
                samples = rec.get("samples") or []
                if samples and all(s.get("status") == "llm_error" for s in samples):
                    error = "; ".join(e for sample in samples for e in sample.get("errors", [])) or "all samples hit LLM errors"
                    rec = {**rec, **terminal_failure(q, "solve_failed", error, samples=samples),
                           "latency_s": rec.get("latency_s", 0.0)}
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                log(f"[plan] {q['id']} crashed: {error}")
                rec = terminal_failure(q, "solve_failed", error)
            append_records(records_path, [rec], run_id=run_id, gold=gold)
            if k % 25 == 0 or k == len(todo):
                log(f"[plan] {k}/{len(todo)}")


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, default=str), encoding="utf-8")


def _stub(questions, out: Path, logs: Path) -> None:
    with out.open("w") as f:
        for q in questions:
            f.write(json.dumps({"id": q["id"], "type": "abstain"}, ensure_ascii=False) + "\n")
            _write_json(logs / f"{q['id']}.json",
                        {"question_id": q["id"], "answer": None, "elapsed_time": 0.0, "trace": {"stub": True}})


def main(argv: list[str] | None = None, llm=None, *, cfg=None, examples_path=None) -> int:
    args = _parse(argv)
    if cfg is not None and (args.preset is not None or args.config_json is not None):
        raise ValueError("supply explicit cfg or CLI preset/config, not both")
    if cfg is None:
        from src.plan.experiments import preset_config
        cfg = preset_config(args.preset or os.environ.get("PLAN_PRESET", "source-only"),
                            **json.loads(args.config_json or os.environ.get("PLAN_OVERRIDES", "{}")))
    examples_path = examples_path or args.examples or os.environ.get("EXAMPLES_PATH")
    data_dir, work = Path(args.data_dir), Path(args.work_dir)
    questions = [json.loads(l) for l in (data_dir / "questions.jsonl").read_text().splitlines() if l.strip()]
    out, logs = Path(args.output), Path(args.log_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    if args.stub:
        _stub(questions, out, logs)
        return 0

    planned = questions if args.limit is None else questions[: args.limit]
    records_path = work / "records.jsonl"
    llm = llm or LLMClient(args.base_url, args.model)
    try:
        model_info = llm.check_model(os.environ.get("MODEL_PATH") or os.environ.get("MODEL_ID")) if hasattr(llm, "check_model") else {}
    except Exception as e:
        _log(f"[model] preflight failed: {type(e).__name__}: {e}")
        return 2
    identity = build_run_identity(data_dir, planned, cfg, args.model, examples=examples_path or EXAMPLES,
                                  base_url=args.base_url, model_info=model_info, workers=args.workers)
    save_run_identity(records_path, identity)
    run_id = identity["run_id"]
    todo = pending(planned, records_path, run_id)
    dbs, failed = prepare(data_dir, {q["business_id"] for q in todo}, work, llm=llm)
    ready = record_prepare_failures(todo, dbs, failed, records_path, run_id=run_id)
    if ready:
        pipe = make_pipeline(data_dir, dbs, work, llm, **({"examples_path": examples_path} if examples_path is not None else {}))
        plan(pipe, ready, cfg, records_path, args.workers, run_id=run_id)

    records = current_records(records_path, run_id)
    planned_ids = {q["id"] for q in planned}
    tmp = out.with_name(out.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for q in questions:
            rec = records.get(q["id"]) if q["id"] in planned_ids else None
            pred = rec["prediction"] if rec else None
            f.write(json.dumps({"id": q["id"], **pred} if pred else {"id": q["id"], "type": "abstain"},
                               ensure_ascii=False) + "\n")
            if rec:
                entry = {"question_id": q["id"], "answer": pred or None, "elapsed_time": rec["latency_s"],
                         "status": rec["status"], "trace": rec["samples"]}
                if "error" in rec:
                    entry["error"] = rec["error"]
            elif q["id"] not in planned_ids:
                entry = {"question_id": q["id"], "answer": None, "elapsed_time": 0.0, "status": "not_planned", "trace": {}}
            else:
                err = failed.get(q["business_id"])
                entry = {"question_id": q["id"], "answer": None, "elapsed_time": 0.0,
                         "status": "prepare_failed" if err else "error", "trace": {"error": err} if err else {}}
            _write_json(logs / f"{q['id']}.json", entry)
    os.replace(tmp, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
