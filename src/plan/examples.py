"""Worked-example pool: masked-question retrieval over stored DEV plans."""
import json
import re
from pathlib import Path

from src.normalizer.vn_text import strip_accents


def mask(question: str) -> str:
    return re.sub(r"\d+", "#", strip_accents(question).lower())


def plan_measures(plan: dict) -> set[str]:
    if "items" in plan:
        return set().union(*(plan_measures(s) for s in plan["items"]))
    return {plan["measure"]} if plan.get("measure") else set()


def _tokens(question: str) -> set[str]:
    return set(mask(question).split())


class ExamplePool:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self._tok = [_tokens(r["question"]) for r in rows]

    @classmethod
    def load(cls, path) -> "ExamplePool":
        text = Path(path).read_text(encoding="utf-8")
        return cls([json.loads(line) for line in text.splitlines() if line.strip()])

    def pick(self, question: str, business_id: str, k: int = 2, enabled: set[str] | None = None) -> list[dict]:
        q = _tokens(question)
        scored = []
        for row, tok in zip(self.rows, self._tok):
            if row["business_id"] == business_id or row["plan"]["type"] == "unanswerable":
                continue
            if enabled is not None and not plan_measures(row["plan"]) <= enabled:
                continue
            union = q | tok
            scored.append((-(len(q & tok) / len(union) if union else 0.0), row["question"], row))
        scored.sort(key=lambda s: s[:2])
        return [s[2] for s in scored[:k]]
