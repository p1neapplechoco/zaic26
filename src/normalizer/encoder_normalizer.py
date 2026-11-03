"""Fine-tuned encoder that normalizes slang, regional words, Telex artifacts and missing accents.

Training uses only the train split (rule: test sets must not be used for training).
"""

from __future__ import annotations

import json
import random
import sqlite3
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd
import torch
from torch.utils.data import DataLoader
from transformers import (
    AutoModelForTokenClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

from src.normalizer.vn_text import KEEP, WORD_RE, LabelSpace, Pair, looks_clean, nfc

SHARED = "_shared"


# ---------------------------------------------------------------------------
# Corpus collection
# ---------------------------------------------------------------------------


def _text_values(series: pd.Series, limit: int) -> List[str]:
    values = series.dropna().astype(str).str.strip().unique()[: limit * 5]
    return [nfc(v) for v in values if 2 < len(v) <= 120 and looks_clean(v)][:limit]


def _table_texts(biz_dir: Path, per_column: int) -> List[str]:
    texts: List[str] = []
    for path in sorted(biz_dir.iterdir()):
        suffix = path.suffix.lower()
        try:
            if suffix == ".csv":
                frames = [pd.read_csv(path, dtype=str, encoding="utf-8-sig")]
            elif suffix in (".xlsx", ".xls"):
                frames = list(pd.read_excel(path, sheet_name=None, dtype=str).values())
            elif suffix in (".sqlite", ".db", ".sqlite3"):
                con = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
                tables = [
                    r[0]
                    for r in con.execute(
                        "select name from sqlite_master where type='table'"
                    )
                ]
                frames = [
                    pd.read_sql(f'select * from "{t}" limit 200000', con)
                    for t in tables
                ]
                con.close()
            else:
                continue
        except Exception as exc:  # one unreadable file should not stop collection
            print(f"  skip {path.name}: {exc}")
            continue
        for frame in frames:
            texts.extend(str(c) for c in frame.columns if looks_clean(str(c)))
            for col in frame.columns:
                if not pd.api.types.is_numeric_dtype(frame[col]):
                    texts.extend(_text_values(frame[col], per_column))
    return list(dict.fromkeys(texts))


def collect_corpus(
    split_dir: Path, per_column: int = 300, with_tables: bool = True
) -> Dict[str, Dict[str, List[str]]]:
    """Clean (accented) Vietnamese text grouped as {business_id: {source: [texts]}}."""
    split_dir = Path(split_dir)
    corpus: Dict[str, Dict[str, List[str]]] = {}

    def add(biz: str, source: str, text: str) -> None:
        if looks_clean(text):
            corpus.setdefault(biz, {}).setdefault(source, []).append(nfc(text))

    questions = [
        json.loads(l)
        for l in (split_dir / "questions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if l.strip()
    ]
    biz_of = {q["id"]: q["business_id"] for q in questions}
    for q in questions:
        add(q["business_id"], "question", q["question"])

    answers_path = split_dir / "answers.jsonl"
    if answers_path.exists():
        for line in answers_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            a = json.loads(line)
            value = a.get("answer")
            cells = value if isinstance(value, list) else [value]
            if isinstance(value, dict):
                cells = [c for row in value.get("rows", []) for c in row]
            for cell in cells + list(a.get("alias") or []):
                if isinstance(cell, str):
                    add(biz_of.get(a["id"], SHARED), "answer", cell)

    for line in (split_dir / "rulebook.md").read_text(encoding="utf-8").splitlines():
        add(SHARED, "rulebook", line)

    for biz_dir in sorted(p for p in (split_dir / "data").iterdir() if p.is_dir()):
        readme = biz_dir / "README.md"
        if readme.exists():
            for line in readme.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                add(biz_dir.name, "readme", line)
        if with_tables:
            t0 = time.time()
            for text in _table_texts(biz_dir, per_column):
                add(biz_dir.name, "table", text)
            print(
                f"  {biz_dir.name}: {len(corpus.get(biz_dir.name, {}).get('table', []))} table texts ({time.time() - t0:.0f}s)"
            )
    return corpus


def merge_sources(
    corpus: Dict[str, Dict[str, List[str]]], businesses: Sequence[str]
) -> Dict[str, List[str]]:
    merged: Dict[str, List[str]] = {}
    for biz in businesses:
        for source, texts in corpus.get(biz, {}).items():
            merged.setdefault(source, []).extend(texts)
    return merged


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class EncoderNormalizer:
    def __init__(
        self,
        model,
        tokenizer,
        space: LabelSpace,
        max_len: int = 128,
        device: Optional[str] = None,
    ):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = model.to(self.device)
        self.tokenizer = tokenizer
        self.space = space
        self.max_len = max_len
        self._pieces: Dict[str, List[int]] = {}

    @classmethod
    def from_base(
        cls, model_name: str, space: LabelSpace, **kwargs
    ) -> "EncoderNormalizer":
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        model = AutoModelForTokenClassification.from_pretrained(
            model_name,
            num_labels=len(space.labels),
            id2label=dict(enumerate(space.labels)),
            label2id=space.label2id,
            ignore_mismatched_sizes=True,
        )
        return cls(model, tokenizer, space, **kwargs)

    @classmethod
    def from_pretrained(cls, path: str, **kwargs) -> "EncoderNormalizer":
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        model = AutoModelForTokenClassification.from_pretrained(
            path, local_files_only=True
        )
        labels = [model.config.id2label[i] for i in range(model.config.num_labels)]
        return cls(model, tokenizer, LabelSpace(labels), **kwargs)

    def save(self, path: str) -> None:
        self.model.save_pretrained(path)
        self.tokenizer.save_pretrained(path)

    # -- features ----------------------------------------------------------

    def _word_pieces(self, word: str) -> List[int]:
        pieces = self._pieces.get(word)
        if pieces is None:
            pieces = self.tokenizer(word, add_special_tokens=False)["input_ids"] or [
                self.tokenizer.unk_token_id
            ]
            self._pieces[word] = pieces
        return pieces

    def encode(
        self, words: Sequence[str], labels: Optional[Sequence[Optional[str]]] = None
    ) -> Dict[str, List[int]]:
        """Token ids plus, per word, the index of its first sub-token (-1 if truncated)."""
        ids = [self.tokenizer.cls_token_id]
        starts: List[int] = []
        for word in words:
            pieces = self._word_pieces(word)
            if len(ids) + len(pieces) >= self.max_len:
                starts.append(-1)
                continue
            starts.append(len(ids))
            ids.extend(pieces)
        ids.append(self.tokenizer.sep_token_id)
        feature = {"input_ids": ids, "starts": starts}
        if labels is not None:
            token_labels = [-100] * len(ids)
            for start, label in zip(starts, labels):
                if start >= 0 and label is not None:
                    token_labels[start] = self.space.label2id[label]
            feature["labels"] = token_labels
        return feature

    def featurize_pairs(self, pairs: Sequence[Pair]) -> List[Dict[str, List[int]]]:
        features = []
        for noisy, targets in pairs:
            labels = [self.space.label_for(w, t) for w, t in zip(noisy, targets)]
            features.append(self.encode(noisy, labels))
        return features

    def _collate(
        self, features: Sequence[Dict[str, List[int]]]
    ) -> Dict[str, torch.Tensor]:
        width = max(len(f["input_ids"]) for f in features)
        pad = self.tokenizer.pad_token_id
        batch = {
            "input_ids": torch.tensor(
                [
                    f["input_ids"] + [pad] * (width - len(f["input_ids"]))
                    for f in features
                ]
            ),
            "attention_mask": torch.tensor(
                [
                    [1] * len(f["input_ids"]) + [0] * (width - len(f["input_ids"]))
                    for f in features
                ]
            ),
        }
        if "labels" in features[0]:
            batch["labels"] = torch.tensor(
                [f["labels"] + [-100] * (width - len(f["labels"])) for f in features]
            )
        return batch

    # -- training ----------------------------------------------------------

    def train(
        self,
        pairs: Sequence[Pair],
        epochs: int = 3,
        batch_size: int = 64,
        lr: float = 5e-5,
        warmup_ratio: float = 0.06,
        weight_decay: float = 0.01,
        seed: int = 42,
        log_every: int = 200,
        eval_fn=None,
    ) -> List[float]:
        torch.manual_seed(seed)
        features = self.featurize_pairs(pairs)
        loader = DataLoader(
            features,
            batch_size=batch_size,
            shuffle=True,
            collate_fn=self._collate,
            generator=torch.Generator().manual_seed(seed),
        )
        optimizer = torch.optim.AdamW(
            self.model.parameters(), lr=lr, weight_decay=weight_decay
        )
        total = epochs * len(loader)
        scheduler = get_linear_schedule_with_warmup(
            optimizer, int(warmup_ratio * total), total
        )
        use_amp = self.device.startswith("cuda")
        scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
        losses: List[float] = []
        step = 0
        for epoch in range(epochs):
            self.model.train()
            running, t0 = 0.0, time.time()
            for batch in loader:
                batch = {k: v.to(self.device) for k, v in batch.items()}
                with torch.autocast(
                    device_type="cuda", dtype=torch.float16, enabled=use_amp
                ):
                    loss = self.model(**batch).loss
                optimizer.zero_grad(set_to_none=True)
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                scheduler.step()
                step += 1
                running += loss.item()
                losses.append(loss.item())
                if step % log_every == 0:
                    print(
                        f"epoch {epoch + 1} step {step}/{total} loss {running / log_every:.4f} ({time.time() - t0:.0f}s)"
                    )
                    running = 0.0
            if eval_fn is not None:
                print(f"epoch {epoch + 1} eval:", eval_fn(self))
        return losses

    # -- inference ---------------------------------------------------------

    @torch.no_grad()
    def predict_words(
        self, batch_words: Sequence[Sequence[str]], batch_size: int = 128
    ) -> Tuple[List[List[str]], List[List[float]]]:
        """Normalized words and the model's probability (among plausible candidates) for each."""
        self.model.eval()
        outputs: List[List[str]] = []
        confidences: List[List[float]] = []
        for i in range(0, len(batch_words), batch_size):
            chunk = batch_words[i : i + batch_size]
            features = [self.encode(words) for words in chunk]
            batch = {k: v.to(self.device) for k, v in self._collate(features).items()}
            with torch.autocast(
                device_type="cuda",
                dtype=torch.float16,
                enabled=self.device.startswith("cuda"),
            ):
                logits = self.model(**batch).logits.float()
            for row, (words, feature) in enumerate(zip(chunk, features)):
                out_words, out_conf = [], []
                for word, start in zip(words, feature["starts"]):
                    cands = sorted(self.space.candidates(word))
                    if start < 0 or len(cands) == 1:
                        out_words.append(word)
                        out_conf.append(1.0)
                        continue
                    ids = torch.tensor(
                        [self.space.label2id[c] for c in cands], device=logits.device
                    )
                    probs = logits[row, start, ids].softmax(-1)
                    best = int(probs.argmax())
                    out_words.append(self.space.resolve(word, cands[best]))
                    out_conf.append(float(probs[best]))
                outputs.append(out_words)
                confidences.append(out_conf)
        return outputs, confidences

    def normalize(self, texts: Sequence[str], min_confidence: float = 0.0) -> List[str]:
        """Rewrite each text in place, keeping punctuation/spacing; low-confidence edits are skipped."""
        texts = [nfc(t) for t in texts]
        matches = [list(WORD_RE.finditer(t)) for t in texts]
        outputs, confidences = self.predict_words(
            [[m.group() for m in ms] for ms in matches]
        )
        results = []
        for text, ms, words, confs in zip(texts, matches, outputs, confidences):
            parts, last = [], 0
            for m, word, conf in zip(ms, words, confs):
                parts.append(text[last : m.start()])
                parts.append(word if conf >= min_confidence else m.group())
                last = m.end()
            parts.append(text[last:])
            results.append("".join(parts))
        return results


def business_split(
    businesses: Sequence[str], n_val: int, seed: int = 42
) -> Tuple[List[str], List[str]]:
    shuffled = sorted(businesses)
    random.Random(seed).shuffle(shuffled)
    return sorted(shuffled[n_val:]), sorted(shuffled[:n_val])


__all__ = [
    "EncoderNormalizer",
    "collect_corpus",
    "merge_sources",
    "business_split",
    "SHARED",
    "KEEP",
]
