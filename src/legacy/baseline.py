"""Baseline agent pipeline for DataMate competition.

Follows official Rule 8 specifications:
- Accepts --data-dir (mounted test set)
- Writes --output (submission.jsonl)
- Writes per-question audit logs to --log-dir
"""

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict

# Ensure src can be imported
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.legacy.data_loader import DataLoader


def setup_logger(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(log_dir / "pipeline.log", encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def solve_question(question_item: Dict[str, Any], loader: DataLoader) -> Dict[str, Any]:
    """Inference logic for a single question.

    Returns answer dictionary in competition format:
    {"id": ..., "type": ..., "answer": ...}
    or {"id": ..., "type": "abstain"}
    """
    qid = question_item["id"]
    biz_id = question_item.get("business_id")
    question_text = question_item.get("question", "")
    as_of_date = question_item.get("as_of_date", "")

    # For now, baseline defaults to 'abstain' to protect against -1 penalty
    # until agentic models / rules are executed
    # You can plug in model inference, duckdb/pandas SQL executor, or prompt-based routing here.
    return {
        "id": qid,
        "type": "abstain",
    }


def main():
    parser = argparse.ArgumentParser(description="DataMate Baseline Inference Pipeline")
    parser.add_argument(
        "--data-dir",
        default="data/public_test",
        help="Path to the test set split directory (e.g. /data or data/public_test)",
    )
    parser.add_argument(
        "--output",
        default="results/submission.jsonl",
        help="Output submission.jsonl path (default: results/submission.jsonl)",
    )
    parser.add_argument(
        "--log-dir",
        default="results/logs",
        help="Directory to write per-question and execution logs (default: results/logs)",
    )

    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    output_path = Path(args.output)
    log_dir = Path(args.log_dir)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    setup_logger(log_dir)

    logging.info(f"Initializing DataLoader on {data_dir}...")
    loader = DataLoader(data_dir)

    questions = loader.get_questions()
    logging.info(f"Loaded {len(questions)} questions from {loader.questions_path}")

    start_total_time = time.time()
    predictions = []

    for idx, q in enumerate(questions):
        t0 = time.time()
        qid = q["id"]

        ans = solve_question(q, loader)
        elapsed = time.time() - t0

        predictions.append(ans)

        # Write per-question log as mandated by Rule 8
        question_log = {
            "question_id": qid,
            "business_id": q.get("business_id"),
            "question": q.get("question"),
            "as_of_date": q.get("as_of_date"),
            "final_answer": ans,
            "elapsed_time_sec": round(elapsed, 4),
            "trace": "Baseline abstention / placeholder reasoning.",
        }

        with open(log_dir / f"{qid}.json", "w", encoding="utf-8") as f_qlog:
            json.dump(question_log, f_qlog, ensure_ascii=False, indent=2)

        if (idx + 1) % 100 == 0 or (idx + 1) == len(questions):
            logging.info(f"Processed {idx + 1}/{len(questions)} questions...")

    # Write output submission.jsonl
    with open(output_path, "w", encoding="utf-8") as f_out:
        for p in predictions:
            f_out.write(json.dumps(p, ensure_ascii=False) + "\n")

    total_elapsed = time.time() - start_total_time
    logging.info(
        f"Completed {len(predictions)} questions in {total_elapsed:.2f}s. "
        f"Saved to {output_path}"
    )


if __name__ == "__main__":
    main()
