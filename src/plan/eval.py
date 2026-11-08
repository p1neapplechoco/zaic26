import math
from pathlib import Path

import pandas as pd

from src.agent.llm import LLMClient
from src.agent.runner import DEFAULT_GATE, question_category, read_jsonl, scored, summarize
from src.evaluator import score_single_prediction
from src.plan.pipeline import PlanConfig
from src.plan.run_identity import build_run_identity, save_run_identity
from src.plan.submit import EXAMPLES, current_records, make_pipeline, pending, plan, prepare, record_prepare_failures


def run_split(split_dir: Path, business_ids: list[str], base_url: str, model: str, out_path: Path,
              cfg: PlanConfig, work_dir: Path, workers: int = 16, *, examples_path=None) -> pd.DataFrame:
    """Plan the questions of `business_ids` (resumable via out_path) and score them against the split's answers."""
    split_dir, out_path = Path(split_dir), Path(out_path)
    wanted = set(business_ids)
    questions = [q for q in read_jsonl(split_dir / "questions.jsonl") if q["business_id"] in wanted]
    gold = {a["id"]: a for a in read_jsonl(split_dir / "answers.jsonl")}
    llm = LLMClient(base_url, model)
    model_info = llm.check_model() if hasattr(llm, "check_model") else {}
    identity = build_run_identity(split_dir, questions, cfg, model, examples=examples_path or EXAMPLES,
                                  base_url=base_url, model_info=model_info, workers=workers, business_ids=business_ids)
    save_run_identity(out_path, identity)
    run_id = identity["run_id"]
    todo = pending(questions, out_path, run_id)
    no_questions = wanted - {q["business_id"] for q in questions}
    dbs, failed = prepare(split_dir, {q["business_id"] for q in todo} | no_questions, work_dir, llm=llm)
    ready = record_prepare_failures(todo, dbs, failed, out_path, run_id=run_id, gold=gold)
    if ready:
        pipe = make_pipeline(split_dir, dbs, work_dir, llm, **({"examples_path": examples_path} if examples_path is not None else {}))
        plan(pipe, ready, cfg, out_path, workers, gold=gold, run_id=run_id)
    ids = {q["id"] for q in questions}
    records = [r for qid, r in current_records(out_path, run_id).items() if qid in ids]
    records = [{**r, "gold": gold[r["id"]]} for r in records if r["id"] in gold]
    df = scored(records, DEFAULT_GATE)
    seen = set(df["id"]) if len(df) else set()
    # Missing records remain visible even if a run was interrupted before recording a terminal outcome.
    absent = [q for q in questions if q["id"] in gold and q["id"] not in seen]
    if absent:
        rows = [{"id": q["id"], "business_id": q["business_id"], "category": question_category(q["question"]),
                 "answer_type": gold[q["id"]]["type"],
                 "score": score_single_prediction({"id": q["id"], "type": "abstain"}, gold[q["id"]]),
                 "answered": False, "latency_s": float("nan")} for q in absent]
        df = pd.concat([df, pd.DataFrame(rows)], ignore_index=True)
    out = summarize(df)
    if out.empty:
        out = pd.DataFrame([{"n": 0, "correct": 0, "wrong": 0, "PA": float("nan"),
                             "precision": float("nan"), "coverage": float("nan"), "latency_s": float("nan")}], index=["all"])

    def metrics(frame, qs, recs):
        row = summarize(frame).loc["all"].to_dict() if len(frame) else {
            "n": 0, "correct": 0, "wrong": 0, "PA": float("nan"),
            "precision": float("nan"), "coverage": float("nan"), "latency_s": float("nan")}
        row = {k: (float(v) if math.isfinite(v) else None) for k, v in row.items()}
        for key in ("n", "correct", "wrong"):
            row[key] = int(row[key] or 0)
        row.update(expected_questions=len(qs), recorded_questions=len(recs),
                   missing=len(qs) - len(recs), prepare_failed=sum(r["status"] == "prepare_failed" for r in recs),
                   solve_failed=sum(r["status"] == "solve_failed" for r in recs))
        row["abstained"] = row["n"] - row["correct"] - row["wrong"]
        return row

    for rec in records:
        if rec["status"] == "prepare_failed":
            failed[rec["business_id"]] = rec.get("error", "preparation failed")
    prepared = (set(dbs) | {r["business_id"] for r in records}) - set(failed)
    per_business = {}
    for biz in sorted(wanted):
        qs = [q for q in questions if q["business_id"] == biz]
        recs = [r for r in records if r["business_id"] == biz]
        frame = df[df["business_id"] == biz] if len(df) else df
        per_business[biz] = {**metrics(frame, qs, recs), "prepared": biz in prepared}
    all_metrics = metrics(df, questions, records)
    all_metrics.update(expected_businesses=len(wanted), prepared_businesses=len(wanted & prepared))
    for key, value in all_metrics.items():
        out[key] = value
    out.attrs["validation"] = {"format": 2, "run_id": run_id, "identity": identity, "config": identity["config"],
                               "business_ids": sorted(wanted), "business_preparation_failures": failed,
                               "per_business": per_business, **all_metrics}
    return out
