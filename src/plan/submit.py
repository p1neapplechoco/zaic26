import argparse
import json
import os
import sys
from pathlib import Path


def _parse(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--log-dir", required=True)
    ap.add_argument("--work-dir", default="/tmp/plan_work")
    ap.add_argument("--base-url", default=os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1"))
    ap.add_argument("--model", default=os.environ.get("MODEL_NAME", "gemma"))
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--stub", action="store_true")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None, llm=None) -> int:
    args = _parse(argv)
    if not args.stub:
        raise NotImplementedError("planning pipeline arrives in Task 12")
    questions = [json.loads(l) for l in Path(args.data_dir, "questions.jsonl").read_text().splitlines() if l.strip()]
    out, logs = Path(args.output), Path(args.log_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        for q in questions:
            f.write(json.dumps({"id": q["id"], "type": "abstain"}, ensure_ascii=False) + "\n")
            log = {"question_id": q["id"], "answer": None, "elapsed_time": 0.0, "trace": {"stub": True}}
            (logs / f"{q['id']}.json").write_text(json.dumps(log, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
