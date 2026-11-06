from pathlib import Path

import pandas as pd

from src.agent.llm import LLMClient
from src.agent.runner import DEFAULT_GATE, read_jsonl, scored, summarize
from src.plan.pipeline import PlanConfig
from src.plan.submit import make_pipeline, pending, plan, prepare


def run_split(split_dir: Path, business_ids: list[str], base_url: str, model: str, out_path: Path,
              cfg: PlanConfig, work_dir: Path, workers: int = 16) -> pd.DataFrame:
    """Plan the questions of `business_ids` (resumable via out_path) and score them against the split's answers."""
    split_dir, out_path = Path(split_dir), Path(out_path)
    wanted = set(business_ids)
    questions = [q for q in read_jsonl(split_dir / "questions.jsonl") if q["business_id"] in wanted]
    todo = pending(questions, out_path)
    dbs, _ = prepare(split_dir, {q["business_id"] for q in todo}, work_dir)
    ready = [q for q in todo if q["business_id"] in dbs]
    if ready:
        gold = {a["id"]: a for a in read_jsonl(split_dir / "answers.jsonl")}
        pipe = make_pipeline(split_dir, dbs, work_dir, LLMClient(base_url, model))
        plan(pipe, ready, cfg, out_path, workers, gold=gold)
    ids = {q["id"] for q in questions}
    records = [r for r in read_jsonl(out_path) if r["id"] in ids]
    return summarize(scored(records, DEFAULT_GATE))
