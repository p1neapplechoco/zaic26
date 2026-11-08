"""Content fingerprints for resumable structured runs, independent of cache filenames."""
import hashlib
import json
import math
import os
from dataclasses import asdict
from pathlib import Path


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                                     default=str).encode()).hexdigest()


def question_digest(question: dict) -> str:
    return digest({k: question.get(k) for k in ("id", "business_id", "question", "as_of_date")})


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_run_identity(split_dir: Path, questions: list[dict], cfg, model: str, *, examples: Path,
                       base_url: str = "", model_info: dict | None = None, workers: int | None = None,
                       business_ids: list[str] | None = None) -> dict:
    split_dir = Path(split_dir)
    files = {split_dir / name for name in ("rulebook.md", "calendar.csv")}
    businesses = sorted(set(business_ids) if business_ids is not None else {q["business_id"] for q in questions})
    for biz in businesses:
        folder = split_dir / "data" / biz
        if folder.is_dir():
            files.update(p for p in folder.rglob("*") if p.is_file())
    src = Path(__file__).resolve().parents[1]
    implementation = sorted(p for p in src.rglob("*") if p.suffix in {".py", ".md", ".json", ".jsonl"})
    local_model = os.environ.get("MODEL_PATH") or (model_info or {}).get("root")
    local_model = Path(local_model) if local_model else None
    model_files = None
    if local_model is not None and local_model.is_dir():
        suffixes = {".safetensors", ".bin", ".gguf", ".pt", ".pth", ".json", ".model", ".txt", ".jinja", ".tiktoken"}
        model_files = [[str(p.relative_to(local_model)), file_digest(p)]
                       for p in sorted(local_model.rglob("*")) if p.is_file() and p.suffix in suffixes]
    manifest = {
        "format": 2,
        "business_ids": businesses,
        "questions": [question_digest(q) for q in questions],
        "source_files": [[str(p.relative_to(split_dir)), file_digest(p) if p.is_file() else None]
                         for p in sorted(files)],
        "implementation": [[str(p.relative_to(src)), file_digest(p)] for p in implementation],
        "examples": file_digest(Path(examples)),
        "config": asdict(cfg),
        "runtime": {"workers": workers, **{k: os.environ.get(k) for k in
                    ("TENSOR_PARALLEL_SIZE", "MAX_MODEL_LEN", "VLLM_ATTENTION_BACKEND")}},
        "model": {"requested": model, "endpoint": base_url, "served": model_info or {},
                  "local_files": model_files,
                  "revision": os.environ.get("MODEL_REVISION"),
                  "tokenizer_revision": os.environ.get("TOKENIZER_REVISION")},
    }
    return {**manifest, "run_id": digest(manifest)}


def save_run_identity(records_path: Path, manifest: dict) -> None:
    path = Path(records_path).with_suffix(".run.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def require_dev_validation(run_id: str, validation: dict, min_precision: float = 0.9) -> None:
    """Require compatible, fully recorded DEV evidence without infrastructure failures."""
    message = "DEV validation is missing, stale, incomplete, failed preparation/solving or below the precision gate; run DEV with these settings first"

    count_keys = ("n", "expected_questions", "recorded_questions", "missing", "prepare_failed", "solve_failed",
                  "correct", "wrong", "abstained")

    def complete(metrics):
        if not isinstance(metrics, dict) or any(type(metrics.get(k)) is not int or metrics[k] < 0 for k in count_keys):
            return False
        n, correct, wrong = metrics["n"], metrics["correct"], metrics["wrong"]
        answered = correct + wrong
        expected = {"PA": (correct - wrong) / n if n else None,
                    "coverage": answered / n if n else None,
                    "precision": correct / answered if answered else None}
        for key, ratio in expected.items():
            value = metrics.get(key)
            if key not in metrics or (ratio is None and value is not None):
                return False
            if ratio is not None and (not isinstance(value, (int, float)) or isinstance(value, bool)
                                      or not math.isfinite(value)
                                      or not math.isclose(value, ratio, rel_tol=1e-9, abs_tol=1e-12)):
                return False
        return (metrics["expected_questions"] == metrics["recorded_questions"] == n
                and metrics["missing"] == metrics["prepare_failed"] == metrics["solve_failed"] == 0
                and answered + metrics["abstained"] == n)

    if not isinstance(validation, dict):
        raise RuntimeError(message)
    identity = validation.get("identity")
    if (validation.get("format") != 2 or validation.get("run_id") != run_id
            or not isinstance(identity, dict) or identity.get("format") != 2
            or identity.get("run_id") != run_id
            or digest({k: v for k, v in identity.items() if k != "run_id"}) != run_id
            or not isinstance(identity.get("config"), dict) or not identity["config"]
            or validation.get("config") != identity["config"]
            or not complete(validation)
            or validation["correct"] + validation["wrong"] == 0
            or validation["correct"] / (validation["correct"] + validation["wrong"]) < min_precision):
        raise RuntimeError(message)
    businesses = validation.get("business_ids")
    per_business = validation.get("per_business")
    questions = identity.get("questions")
    if (not isinstance(businesses, list) or not businesses or any(not isinstance(b, str) for b in businesses)
            or len(set(businesses)) != len(businesses) or businesses != identity.get("business_ids")
            or not isinstance(questions, list) or not questions
            or validation["expected_questions"] != len(questions)
            or any(type(validation.get(k)) is not int for k in ("expected_businesses", "prepared_businesses"))
            or validation.get("expected_businesses") != len(businesses)
            or validation.get("prepared_businesses") != len(businesses)
            or validation.get("business_preparation_failures") != {}
            or not isinstance(per_business, dict) or set(per_business) != set(businesses)
            or any(not complete(row) or row.get("prepared") is not True for row in per_business.values())):
        raise RuntimeError(message)
    for key in count_keys:
        if sum(row[key] for row in per_business.values()) != validation[key]:
            raise RuntimeError(message)
