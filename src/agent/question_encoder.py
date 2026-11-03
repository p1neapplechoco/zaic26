"""Question normalization with the fine-tuned encoder; per-question confidence is an abstain feature."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from src.normalizer.vn_text import WORD_RE, nfc


def load_encoder(
    model_dir: Optional[str] = None,
    hf_repo: Optional[str] = None,
    device: Optional[str] = None,
):
    """Local folder first, else a (private) Hub repo via HF_TOKEN; None if neither is available."""
    from src.normalizer.encoder_normalizer import EncoderNormalizer

    if model_dir and (Path(model_dir) / "config.json").exists():
        return EncoderNormalizer.from_pretrained(model_dir, device=device)
    if hf_repo:
        from huggingface_hub import snapshot_download

        path = (
            snapshot_download(hf_repo, local_dir=model_dir)
            if model_dir
            else snapshot_download(hf_repo)
        )
        return EncoderNormalizer.from_pretrained(path, device=device)
    return None


def encode_questions(
    encoder, questions: List[Dict], cache_path: Optional[Path] = None
) -> Dict[str, Dict]:
    """id -> {normalized, min_conf, n_changed, ms}. Identity with confidence 1.0 when encoder is None."""
    cache: Dict[str, Dict] = {}
    if cache_path and Path(cache_path).exists():
        cache = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    todo = [q for q in questions if q["id"] not in cache]
    if todo and encoder is None:
        for q in todo:
            cache[q["id"]] = {
                "normalized": None,
                "min_conf": 1.0,
                "n_changed": 0,
                "ms": 0.0,
            }
        return cache
    if todo:
        texts = [nfc(q["question"]) for q in todo]
        matches = [list(WORD_RE.finditer(t)) for t in texts]
        t0 = time.time()
        outputs, confs = encoder.predict_words(
            [[m.group() for m in ms] for ms in matches]
        )
        ms_each = (time.time() - t0) * 1000 / len(todo)
        for q, text, ms, words, conf in zip(todo, texts, matches, outputs, confs):
            parts, last, changed = [], 0, 0
            for m, w in zip(ms, words):
                parts += [text[last : m.start()], w]
                last = m.end()
                changed += w != m.group()
            parts.append(text[last:])
            cache[q["id"]] = {
                "normalized": "".join(parts),
                "min_conf": round(min(conf, default=1.0), 4),
                "n_changed": changed,
                "ms": round(ms_each, 2),
            }
        if cache_path:
            Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
            Path(cache_path).write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8"
            )
    return cache
