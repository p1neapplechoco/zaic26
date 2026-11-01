"""Answer typing: coerce the model's (type, value) into the one valid submission format per type."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Dict, Optional, Tuple

from src.evaluator import DATE_RE, is_number

ANSWER_TYPES = (
    "number",
    "percent",
    "string",
    "date",
    "boolean",
    "list",
    "table",
    "unanswerable",
)
_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")


def _parse_value(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\s*|\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text.strip('"').strip()


def _number(value: Any, decimals: int = 2) -> Optional[float]:
    if isinstance(value, str) and _NUM_RE.match(value.strip()):
        value = float(value.strip())
    if not is_number(value):
        return None
    if isinstance(value, float) and abs(value - round(value)) < 1e-9:
        return int(round(value))
    if isinstance(value, int):
        return value
    return round(value, decimals)


def _date(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = (
        value.strip()[:10]
        if re.match(r"^\d{4}-\d{2}-\d{2}[ T]", value.strip())
        else value.strip()
    )
    if not DATE_RE.match(text):
        return None
    parts = [int(p) for p in text.split("-")]
    try:
        date(parts[0], parts[1], parts[2] if len(parts) == 3 else 1)
    except ValueError:
        return None
    return text


def _scalar(value: Any) -> Any:
    num = _number(value)
    if num is not None and not isinstance(value, str):
        return num
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def coerce_answer(
    answer_type: str, raw_value: Any
) -> Tuple[Optional[Dict], Optional[str]]:
    """({'type', 'answer'} submission fields, None) or (None, error message for the model)."""
    t = (answer_type or "").strip().lower()
    if t not in ANSWER_TYPES:
        return None, f"TYPE must be one of {', '.join(ANSWER_TYPES)}"
    if t == "unanswerable":
        reason = raw_value if isinstance(raw_value, str) else ""
        return {"type": "unanswerable", "reason": reason.strip()[:300]}, None
    value = _parse_value(raw_value)
    if t in ("number", "percent"):
        num = _number(value)
        if num is None:
            return (
                None,
                "VALUE must be a plain JSON number (no units, no thousands separators, no %)",
            )
        return {"type": t, "answer": num}, None
    if t == "string":
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        if not isinstance(value, str) or not value.strip():
            return None, "VALUE must be one name copied exactly from the data"
        return {"type": t, "answer": value.strip()}, None
    if t == "date":
        d = _date(value)
        if d is None:
            return (
                None,
                'VALUE must be "YYYY-MM-DD" (or "YYYY-MM" when the question asks for a month)',
            )
        return {"type": t, "answer": d}, None
    if t == "boolean":
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            value = value.strip().lower() == "true"
        if not isinstance(value, bool):
            return None, "VALUE must be true or false"
        return {"type": t, "answer": value}, None
    if t == "list":
        if not isinstance(value, list) or not value:
            return None, "VALUE must be a non-empty JSON array"
        items = [_scalar(v) for v in value]
        if any(v is None for v in items):
            return None, "list elements must be numbers or non-empty names"
        return {"type": t, "answer": items}, None
    # table
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("columns"), list)
        or not isinstance(value.get("rows"), list)
    ):
        return None, 'VALUE must be {"columns": [...], "rows": [[...], ...]}'
    cols = [str(c) for c in value["columns"]]
    rows = []
    for r in value["rows"]:
        if not isinstance(r, list) or len(r) != len(cols):
            return None, "every row must be a list with one cell per column"
        cells = [_scalar(v) for v in r]
        if any(c is None for c in cells):
            return None, "table cells must be numbers or non-empty names"
        rows.append(cells)
    if not rows:
        return None, "table has no rows"
    return {"type": t, "answer": {"columns": cols, "rows": rows}}, None
