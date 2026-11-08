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
                       base_url: str = "", model_info: dict | None = None, workers: int | None = None) -> dict:
    split_dir = Path(split_dir)
    files = {split_dir / name for name in ("rulebook.md", "calendar.csv")}
    for biz in {q["business_id"] for q in questions}:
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
        "format": 1,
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
    precision = validation.get("precision")
    if (validation.get("run_id") != run_id or not isinstance(precision, (int, float))
            or not math.isfinite(precision) or precision < min_precision):
        raise RuntimeError("DEV validation is missing, stale or below the precision gate; run DEV with these settings first")
