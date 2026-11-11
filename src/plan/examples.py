"""Worked-example pool: masked-question retrieval over stored DEV plans."""
import hashlib
import json
import re
from pathlib import Path

from src.normalizer.vn_text import strip_accents
from src.plan.schema import PlanError, validate
from src.plan.intent import plan_operation, plan_output, walk_plans
from src.plan.json_schema import validate_surface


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
             candidates=(), comparisons: set[str] | None = None, *, policy="lexical", intent=None,
             allowed_businesses=None, audit=None, fields=None, extended_tools=None, profile=None) -> list[dict]:
        if policy not in {"lexical", "intent"}:
            raise ValueError("unknown retrieval policy")
        q = _tokens(question, (c["value"] for c in candidates))
        known = intent_tags(intent or {}) if policy == "intent" else {}
        scored = []
        for index, (row, tok) in enumerate(zip(self.rows, self._tok)):
            if row["business_id"] == business_id or (allowed_businesses is not None and row["business_id"] not in allowed_businesses):
                continue
            if any(leaf.get("type") in {"unsupported", "unanswerable"} for _, leaf in walk_plans(row["plan"])):
                continue
            if enabled is not None and not plan_measures(row["plan"]) <= enabled:
                continue
            if comparisons is not None or fields is not None or extended_tools is not None:
                try:
                    validate(row["plan"], enabled, comparisons, fields=fields)
                    if extended_tools is not None:
                        validate_surface(row["plan"], extended_tools, profile=profile)
                except PlanError:
                    continue
            union = q | tok
            lexical = len(q & tok) / len(union) if union else 0.0
            tags = plan_tags(row["plan"])
            matched = sorted(key for key, values in known.items() if tags[key] & values)
            score = lexical + len(matched) / 4
            details = {"business_id": row["business_id"], "row_index": index,
                       "row_digest": hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                       "lexical": lexical, "matched_dimensions": matched, "known_dimensions": sorted(known), "score": score}
            scored.append((-score, row["question"], index, row, details))
        scored.sort(key=lambda s: s[:3])
        chosen = scored[:k]
        if audit is not None:
            audit.extend(s[4] for s in chosen)
        return [s[3] for s in chosen]


def plan_tags(plan):
    tags = {key: set() for key in ("measure", "role", "output", "operation")}
    for _, leaf in walk_plans(plan):
        if leaf.get("measure"):
            tags["measure"].add(leaf["measure"])
        if leaf.get("by"):
            tags["role"].add(leaf["by"])
        scopes = [leaf.get("where") or []]
        scopes += [(leaf.get("compare") or {}).get(key) or [] for key in ("where", "denom_where")]
        tags["role"].update(w["field"] for scope in scopes for w in scope)
        output = plan_output(leaf)
        tags["output"].add((output["type"], output["output"]))
        tags["operation"].add(plan_operation(leaf))
    return tags


def intent_tags(intent):
    tags = {}
    for field, entry in intent.get("fields", {}).items():
        if entry.get("state") != "known":
            continue
        value = entry["value"]
        if field in {"measure", "operation"}:
            tags[field] = {value}
        elif field == "entities":
            tags.setdefault("role", set()).update(e["role"] for e in value)
        elif field == "grouping" and value is not None:
            tags.setdefault("role", set()).add(value)
        elif field == "output" and "output" in value:
            tags["output"] = {(value["type"], value["output"])}
    return tags
