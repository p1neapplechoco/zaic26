"""Worked-example pool: masked-question retrieval over stored DEV plans."""
import json
import re
from pathlib import Path

from src.normalizer.vn_text import strip_accents
from src.plan.schema import PlanError, validate


def mask(question: str, entities=()) -> str:
    text = strip_accents(question).lower()
    for value in sorted({strip_accents(str(x)).lower() for x in entities if x}, key=lambda x: (-len(x), x)):
        text = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", "@entity", text)
    return re.sub(r"\d+", "#", text)


def _entities(plan: dict):
    for where in (plan.get("where") or [], (plan.get("compare") or {}).get("where") or []):
        for w in where:
            if w["field"] in {"item", "item_group", "customer", "customer_group", "staff", "supplier", "channel"}:
                yield from (w["value"] if isinstance(w["value"], list) else [w["value"]])
    for child in plan.get("items") or []:
        yield from _entities(child)
    if other := (plan.get("compare") or {}).get("other"):
        yield from _entities(other)


def plan_measures(plan: dict) -> set[str]:
    if "items" in plan:
        return set().union(*(plan_measures(s) for s in plan["items"]))
    own = {plan["measure"]} if plan.get("measure") else set()
    other = (plan.get("compare") or {}).get("other")
    return own | (plan_measures(other) if other else set())


def _tokens(question: str, entities=()) -> set[str]:
    return set(mask(question, entities).split())


class ExamplePool:
    def __init__(self, rows: list[dict]):
        self.rows = rows
        self._tok = [_tokens(r["question"], _entities(r["plan"])) for r in rows]

    @classmethod
    def load(cls, path) -> "ExamplePool":
        text = Path(path).read_text(encoding="utf-8")
        return cls([json.loads(line) for line in text.splitlines() if line.strip()])

    def pick(self, question: str, business_id: str, k: int = 2, enabled: set[str] | None = None,
             candidates=(), comparisons: set[str] | None = None) -> list[dict]:
        q = _tokens(question, (c["value"] for c in candidates))
        scored = []
        for row, tok in zip(self.rows, self._tok):
            if row["business_id"] == business_id or row["plan"]["type"] == "unanswerable":
                continue
            if enabled is not None and not plan_measures(row["plan"]) <= enabled:
                continue
            if comparisons is not None:
                try:
                    validate(row["plan"], enabled, comparisons)
                except PlanError:
                    continue
            union = q | tok
            scored.append((-(len(q & tok) / len(union) if union else 0.0), row["question"], row))
        scored.sort(key=lambda s: s[:2])
        return [s[2] for s in scored[:k]]
