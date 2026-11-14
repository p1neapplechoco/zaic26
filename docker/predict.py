"""Offline judge adapter around the byte-exact V45 planner.

The shell entrypoint and timing notebook share this runner. No evaluation labels
or saved predictions are loaded; source preparation deliberately uses llm=None.
"""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import random
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
RELEASE = json.loads(Path(__file__).with_name("release.json").read_text())
BASE_URL = "http://127.0.0.1:8000/v1"


def discover_data(root):
    root = Path(root)
    candidates = [path for path in (root, root / "private_test", root / "public_test")
                  if (path / "questions.jsonl").is_file()]
    if len(candidates) != 1:
        raise ValueError("expected exactly one questions.jsonl split under " + str(root))
    return candidates[0]


def load_questions(split, *, with_timings=False):
    questions, ids, read_times = [], set(), {}
    with (Path(split) / "questions.jsonl").open(encoding="utf-8") as stream:
        while True:
            started = time.monotonic()
            line = stream.readline()
            if not line:
                break
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("question row must be an object")
            for key in ("id", "business_id", "question"):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError("invalid question field: " + key)
            if not re.fullmatch(r"[\w.-]+", row["id"]) or row["id"] in {".", "..", "timings"}:
                raise ValueError("unsafe question id")
            if row["id"] in ids:
                raise ValueError("duplicate question id: " + row["id"])
            if not re.fullmatch(r"[\w.-]+", row["business_id"]) or row["business_id"] in {".", ".."}:
                raise ValueError("unsafe business id")
            ids.add(row["id"])
            questions.append({key: row[key] for key in ("id", "business_id", "question", "as_of_date") if key in row})
            read_times[row["id"]] = time.monotonic() - started
    if not questions:
        raise ValueError("questions.jsonl is empty")
    return (questions, read_times) if with_timings else questions


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n")
    temporary.replace(path)


def verify_source():
    manifest = json.loads((ROOT / "RELEASE.json").read_text())
    for name, expected in manifest["files"].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError("frozen V45 file changed: " + name)
    if manifest["source_freeze_sha256"] != RELEASE["source_freeze_sha256"]:
        raise RuntimeError("wrong V45 source freeze")


@contextmanager
def model_resources(logs):
    """Own a loopback-only local vLLM service and include verification in load time."""
    started = time.monotonic()
    weights = Path(os.environ.get("MODEL_PATH", "/code/saved_models/gemma"))
    for name, expected in RELEASE["model_files"].items():
        path = weights / name
        if not path.is_file():
            raise FileNotFoundError("missing local model weights/asset: " + str(path))
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if path.stat().st_size != expected["bytes"] or digest != expected["sha256"]:
            raise RuntimeError("local model checksum mismatch: " + name)
    verify_source()
    sys.path.insert(0, str(ROOT))
    from src.agent.llm import LLMClient

    try:
        with socket.create_connection(("127.0.0.1", 8000), timeout=1):
            raise RuntimeError("port 8000 already in use; refusing an unowned model service")
    except OSError:
        pass
    logs = Path(logs)
    logs.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", str(weights),
               "--host", "127.0.0.1", "--port", "8000", "--served-model-name", RELEASE["served_model_name"],
               "--dtype", "bfloat16", "--tensor-parallel-size", os.environ.get("TENSOR_PARALLEL_SIZE", "2"),
               "--max-model-len", str(RELEASE["max_model_len"]),
               "--max-num-seqs", str(RELEASE["server_max_num_seqs"]),
               "--reasoning-parser", "gemma4", "--enable-prefix-caching", "--seed", "0"]
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    with (logs / "vllm.log").open("a") as stream:
        process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT,
                                   env=env, start_new_session=True)
        try:
            client = LLMClient(BASE_URL, RELEASE["served_model_name"])
            deadline = time.monotonic() + float(os.environ.get("MODEL_LOAD_TIMEOUT", "2400"))
            while True:
                if process.poll() is not None:
                    raise RuntimeError("vLLM exited; see " + str(logs / "vllm.log"))
                try:
                    client.check_model(str(weights))
                    break
                except Exception:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("model loading timed out; see " + str(logs / "vllm.log"))
                    time.sleep(2)
            elapsed = time.monotonic() - started
            print(f"model_load_seconds={elapsed:.3f}", flush=True)
            yield client, elapsed
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=10)
                except ProcessLookupError:
                    pass


def infer(split, questions, logs, client):
    from src.plan.pipeline import PlanConfig
    from src.plan.submit import prepare, make_pipeline, plan, record_prepare_failures, current_records

    cfg = PlanConfig(**json.loads((ROOT / "candidate-config.json").read_text()))
    with tempfile.TemporaryDirectory(prefix="v45-") as directory:
        work = Path(directory)
        journal = work / "records.jsonl"
        started = time.monotonic()
        dbs, failed = prepare(split, {q["business_id"] for q in questions}, work, llm=None)
        ready = record_prepare_failures(questions, dbs, failed, journal)
        pipe = make_pipeline(split, dbs, work, client)
        preparation_seconds = time.monotonic() - started
        started = time.monotonic()
        todo = ready
        for _ in range(3):  # Same two additional infrastructure retries as the evaluated runner.
            if not todo:
                break
            plan(pipe, todo, cfg, journal, RELEASE["workers"])
            records = current_records(journal)
            todo = [q for q in ready if records[q["id"]].get("retryable") or
                    any(s.get("status") == "llm_error" for s in records[q["id"]].get("samples", []))]
        prediction_seconds = time.monotonic() - started
        records = current_records(journal)
        history = [json.loads(line) for line in journal.read_text().splitlines()]
        elapsed = {q["id"]: sum(r.get("latency_s", 0) for r in history if r["id"] == q["id"]) for q in questions}
        # Keep planner attempts for diagnosis, never consume them as future input.
        (logs / "records.jsonl").write_text(journal.read_text(), encoding="utf-8")
        return records, elapsed, preparation_seconds, prediction_seconds, bool(failed or todo)


def run(stub=False, data_dir="/data", result_dir="/result", output_name="submission.jsonl", resources=None):
    if output_name not in {"submission.jsonl", "jupyter_submission.jsonl"}:
        raise ValueError("unsupported output filename")
    random.seed(0)
    started = time.monotonic()
    split = discover_data(data_dir)
    questions, read_times = load_questions(split, with_timings=True)
    read_seconds = time.monotonic() - started
    result = Path(result_dir)
    logs = result / ("logs" if output_name == "submission.jsonl" else "jupyter_logs")
    logs.mkdir(parents=True, exist_ok=True)
    if stub:
        records = {q["id"]: {"prediction": None, "status": "stub", "samples": []} for q in questions}
        elapsed = {q["id"]: 0.0 for q in questions}
        load_seconds = prepare_seconds = predict_seconds = 0.0
        infrastructure_failure = False
        print("STUB: interface smoke only; no model inference", flush=True)
    else:
        with nullcontext(resources) if resources is not None else model_resources(logs) as (client, load_seconds):
            records, elapsed, prepare_seconds, predict_seconds, infrastructure_failure = infer(split, questions, logs, client)
    output = result / output_name
    temporary = output.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for q in questions:
            record = records[q["id"]]
            prediction = record.get("prediction")
            stream.write(json.dumps({"id": q["id"], **(prediction or {"type": "abstain"})}, ensure_ascii=False, allow_nan=False) + "\n")
            write_json(logs / (q["id"] + ".json"), {"question_id": q["id"], "answer": prediction,
                       "elapsed_time": elapsed[q["id"]] + read_times[q["id"]],
                       "status": record["status"], "trace": record["samples"]})
    temporary.replace(output)
    timing = {"stub": stub, "n": len(questions), "model_load_seconds": load_seconds,
              "question_read_seconds": read_seconds, "source_preparation_seconds": prepare_seconds,
              "prediction_seconds": predict_seconds,
              "total_seconds": time.monotonic() - started + (load_seconds if resources is not None else 0),
              "infrastructure_failure": infrastructure_failure}
    write_json(logs / "timings.json", timing)
    print(json.dumps(timing), flush=True)
    if infrastructure_failure:
        raise RuntimeError("infrastructure failures remain; inspect per-question logs; output contains abstentions")
    return output


if __name__ == "__main__":
    def stop(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=os.environ.get("DATA_DIR", "/data"))
    parser.add_argument("--result-dir", default=os.environ.get("RESULT_DIR", "/result"))
    parser.add_argument("--output-name", default="submission.jsonl")
    parser.add_argument("--stub", action="store_true", default=os.environ.get("PLAN_STUB") == "1")
    run(**vars(parser.parse_args()))
