"""Bounded observed-source spellings for a failed lookup; never identity evidence."""
import ast
import hashlib
import json
import re
import unicodedata

from src.evaluator import normalize_string
from src.plan.intent import walk_plans
from src.plan.schema import PlanError


def _wire(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _editable(value):
    return isinstance(value, str) and 5 <= len(value) <= 80 and sum(c.isalpha() for c in value) >= 5 and all(
        c.isalpha() or c.isspace() or unicodedata.combining(c) for c in value)


def _one_edit(left, right):
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        changed = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
        return len(changed) == 1 or len(changed) == 2 and changed[1] == changed[0] + 1 and \
            left[changed[0]] == right[changed[1]] and left[changed[1]] == right[changed[0]]
    if len(left) > len(right):
        left, right = right, left
    i = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), len(left))
    return left[i:] == right[i + 1:]


def build_lookup_advice(observed, error, plan, attempt_index, lookup):
    if not isinstance(error, PlanError) or not isinstance(plan, dict):
        return None
    match = re.fullmatch(r"(item|job) not found: (.{1,512})", str(error))
    if not match:
        return None
    field, raw = match.groups()
    try:
        value = ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return None
    if not _editable(value) or not observed.get(field) or lookup(field, value):
        return None
    occurrences = []
    try:
        for path, leaf in walk_plans(plan):
            compare = leaf.get("compare") or {}
            for scope, filters in [("where", leaf.get("where") or [])] + [
                    ("compare." + key, compare.get(key) or []) for key in ("where", "denom_where")]:
                for i, w in enumerate(filters):
                    if not isinstance(w, dict) or w.get("field") != field:
                        continue
                    values = w.get("value") if isinstance(w.get("value"), list) else [w.get("value")]
                    occurrences += [(f"{path}.{scope}[{i}]", w.get("op", "eq") == "eq" and
                                     isinstance(w.get("value"), str)) for v in values if v == value]
        plan_hash = hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    except (AttributeError, TypeError, RecursionError, ValueError):
        return None
    if len(occurrences) != 1 or not occurrences[0][1]:
        return None  # One diagnostic must identify one original failed filter.
    ranked = []
    left = normalize_string(value)
    for label, key, source in observed[field]:
        if not _editable(label):
            continue
        right = normalize_string(label)
        spacing = left.replace(" ", "") == right.replace(" ", "")
        if spacing or _one_edit(left, right):
            ranked.append((0 if spacing else 1, key, label, source))
    if not ranked:
        return None
    nearest = min(row[0] for row in ranked)
    ranked = sorted(set(row for row in ranked if row[0] == nearest))
    if len({key for _, key, _, _ in ranked}) != 1:
        return None
    payload = {"trust": "UNTRUSTED", "binding": "unresolved", "attempt_index": attempt_index,
               "plan_sha256": plan_hash, "field": field, "filter_path": occurrences[0][0],
               "original_value": value, "candidates": []}
    seen = set()
    for _, _, label, source in sorted(ranked, key=lambda row: (row[2], row[3])):
        if label in seen:
            continue
        seen.add(label)
        trial = {**payload, "candidates": payload["candidates"] + [{"label": label, "source": source}]}
        if len(_wire(trial)) <= 600:
            payload = trial
        if len(payload["candidates"]) == 3:
            break
    return payload if payload["candidates"] else None
