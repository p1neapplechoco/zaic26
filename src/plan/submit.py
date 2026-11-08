import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.agent.data_layer import CACHE_VERSION, prepare_split
from src.agent.llm import LLMClient
from src.agent.runner import read_jsonl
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
                log(f"[prepare] {b} norm_fail: " + "; ".join(c["detail"] for c in sem.checks if not c["passed"]))
        except Exception as e:
            failed[b] = f"{type(e).__name__}: {e}"
            del dbs[b]
    for b, err in failed.items():
        log(f"[prepare] {b} failed: {err}")
    return dbs, failed


def make_pipeline(split_dir, db_paths, work_dir, llm) -> PlanPipeline:
    return PlanPipeline(split_dir, db_paths, Path(work_dir) / "sem", llm, ExamplePool.load(EXAMPLES))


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
            or (records[q["id"]].get("samples")
                and all(s.get("status") == "llm_error" for s in records[q["id"]]["samples"]))]


def plan(pipe, todo, cfg: PlanConfig, records_path, workers: int, gold=None, log=_log, run_id=None) -> None:
    """Solve `todo` in a thread pool; each record is appended to records_path as soon as it completes."""
    records_path = Path(records_path)
    records_path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    if records_path.exists() and records_path.stat().st_size:
        with records_path.open("rb+") as f:  # a cut last line must not swallow the next record
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
    with ThreadPoolExecutor(max_workers=workers) as pool, records_path.open("a", encoding="utf-8") as f:
        futures = {pool.submit(pipe.solve, q, cfg, {}, cfg.n_samples, cfg.temperature): q for q in todo}
        for k, fut in enumerate(as_completed(futures), 1):
            q = futures[fut]
            try:
                rec = fut.result()
            except Exception as e:
                log(f"[plan] {q['id']} crashed: {type(e).__name__}: {e}")
                continue
            rec["data_version"] = DATA_VERSION
            rec["question_hash"] = question_digest(q)
            if run_id is not None:
                rec["run_id"] = run_id
            if gold is not None and q["id"] in gold:
                rec["gold"] = gold[q["id"]]
                rec["correct"] = score_single_prediction(rec["prediction"], gold[q["id"]]) if rec["prediction"] else 0
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                f.flush()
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


def main(argv: list[str] | None = None, llm=None) -> int:
    args = _parse(argv)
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
    cfg = PlanConfig()
    identity = build_run_identity(data_dir, planned, cfg, args.model, examples=EXAMPLES,
                                  base_url=args.base_url, model_info=model_info, workers=args.workers)
    save_run_identity(records_path, identity)
    run_id = identity["run_id"]
    todo = pending(planned, records_path, run_id)
    dbs, failed = prepare(data_dir, {q["business_id"] for q in todo}, work, llm=llm)
    ready = [q for q in todo if q["business_id"] in dbs]
    if ready:
        plan(make_pipeline(data_dir, dbs, work, llm), ready, cfg, records_path, args.workers, run_id=run_id)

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
