from pathlib import Path

import pandas as pd

from src.agent.llm import LLMClient
from src.agent.runner import DEFAULT_GATE, question_category, read_jsonl, scored, summarize
from src.evaluator import score_single_prediction
from src.plan.pipeline import PlanConfig
from src.plan.run_identity import build_run_identity, save_run_identity
from src.plan.submit import EXAMPLES, current_records, make_pipeline, pending, plan, prepare


def run_split(split_dir: Path, business_ids: list[str], base_url: str, model: str, out_path: Path,
              cfg: PlanConfig, work_dir: Path, workers: int = 16) -> pd.DataFrame:
    """Plan the questions of `business_ids` (resumable via out_path) and score them against the split's answers."""
    split_dir, out_path = Path(split_dir), Path(out_path)
    wanted = set(business_ids)
    questions = [q for q in read_jsonl(split_dir / "questions.jsonl") if q["business_id"] in wanted]
    gold = {a["id"]: a for a in read_jsonl(split_dir / "answers.jsonl")}
    llm = LLMClient(base_url, model)
    model_info = llm.check_model() if hasattr(llm, "check_model") else {}
    identity = build_run_identity(split_dir, questions, cfg, model, examples=EXAMPLES,
                                  base_url=base_url, model_info=model_info, workers=workers)
    save_run_identity(out_path, identity)
    run_id = identity["run_id"]
    todo = pending(questions, out_path, run_id)
    dbs, _ = prepare(split_dir, {q["business_id"] for q in todo}, work_dir, llm=llm)
    ready = [q for q in todo if q["business_id"] in dbs]
    if ready:
        pipe = make_pipeline(split_dir, dbs, work_dir, llm)
        plan(pipe, ready, cfg, out_path, workers, gold=gold, run_id=run_id)
    ids = {q["id"] for q in questions}
    records = [r for qid, r in current_records(out_path, run_id).items() if qid in ids]
    df = scored(records, DEFAULT_GATE)
    seen = set(df["id"]) if len(df) else set()
    # Real submissions abstain on questions that never produced a record (failed build, crashed solve).
    absent = [q for q in questions if q["id"] in gold and q["id"] not in seen]
    if absent:
        rows = [{"id": q["id"], "business_id": q["business_id"], "category": question_category(q["question"]),
                 "answer_type": gold[q["id"]]["type"],
                 "score": score_single_prediction({"id": q["id"], "type": "abstain"}, gold[q["id"]]),
                 "answered": False, "latency_s": float("nan")} for q in absent]
        df = pd.concat([df, pd.DataFrame(rows)], ignore_index=True)
    out = summarize(df)
    out["missing"] = len(absent)
    return out
