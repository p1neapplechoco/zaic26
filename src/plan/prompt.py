"""LLM messages for the plan DSL: system rules + DSL cut to enabled measures, user profile/candidates/examples, plan extraction."""
import json
import re
from functools import lru_cache
from pathlib import Path

from src.plan.schema import PlanError

HEAD = ("You turn a Vietnamese business question into one JSON query plan in the DSL below. A fixed executor runs the "
        "plan over the shop's normalised data; you never see data rows, only the profile.\n\n")

OUTPUT = """## Output contract
Optionally reason briefly first, then finish with exactly one ```json block holding the plan and nothing after it.
If the DSL cannot express the question, or a needed name was not found, answer {"type":"unsupported","reason":"..."}.
Never write an `unanswerable` plan: even if the shop may not record the information or the period may lie outside the data, still write the measure plan; the executor checks the data and answers `unanswerable` itself.

## Rules
- Relative time words (hôm nay, hôm qua, tuần này/trước, tháng này/trước, N ngày qua, từ đầu năm, Tết) always map to the relative period kinds; never compute those dates yourself. Explicit dates and months stay as written.
- Copy names exactly from "Name candidates" or the profile; never shorten or invent one.
- Add only the filters the question states; the executor already applies the rulebook (cancelled/returned orders, walk-in customers).
- Preserve the requested measure, entity role, unit, period and output shape during repairs. If an operation is unsupported, use unsupported; do not substitute revenue for price, orders for delivery batches, a product for a product group, or customers for staff.
- A repair ledger records tickets, not individual goods: lượt/phiếu counts use order_count; money per ticket uses avg_order_value. A mechanic is staff even when the shop records no customers.
- A single named winner uses string with by and pick.output=key (date or number for time keys). Multiple names/top-k names use list with by and pick.output=key. Aggregate counts use number with the requested count measure; counts of qualifying groups use by and pick.output=count. A requested table of names and amounts uses table with by and pick.output=table. Do not add amounts or columns that were not requested.
- Shorthand: dthu = doanh thu, hqua = hôm qua, T3/2026 = tháng 3/2026, sl = số lượng."""

_MEASURE_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|")


_REWORD = [
    ("date|string|list|table|boolean|unanswerable", "date|string|list|table|boolean"),
    ('- `{"type": "unanswerable", "reason": "…"}`: written by the spec writer (info not recorded).\n'
     "  The executor also returns unanswerable when the period lies entirely outside the business's data\n  range",
     "- `unanswerable` is never written in a plan: the executor returns it when the shop does not record the measure\n"
     "  or the period lies entirely outside the business's data range"),
    ("`unsupported` (abstain) in the oracle; `unanswerable` only when\n  the data does not record the information.",
     "`unsupported`."),
    ("Not implemented in v1 (the writer marks such questions `unsupported`):",
     "Questions the language cannot express → `unsupported`, e.g."),
    ("## Resolved in v1 (were open)", "## Edge cases"),
    (" (unit-tested only;\n  dev specs used as-of dates at the data end)", ""),
    (' ("Tiền hàng", 7/7 dev specs)', ' ("Tiền hàng")'),
    ("`unsupported` (abstain) in the oracle;", "`unsupported`;"),
]


@lru_cache(maxsize=1)
def _dsl() -> list[str]:
    text = (Path(__file__).with_name("dsl.md")).read_text(encoding="utf-8")
    for old, new in _REWORD:
        text = text.replace(old, new)
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("## Shape"))
    cut = next(i for i, l in enumerate(lines) if l.startswith("## Parser side"))
    out = ["# Query plan DSL", ""]
    for l in lines[start:cut]:
        if l.startswith("- Oracle only:") or l.startswith("  DSL type, scored as abstain"):
            continue
        out.append(l)
    return out


def dsl_text(enabled: set[str], comparisons: set[str] | None = None) -> str:
    out, in_table, in_compare, skip = [], False, False, False
    for l in _dsl():
        if l.startswith("## "):
            in_table = l.startswith("## Measures")
            in_compare, skip = l.startswith("## Comparison"), False
        if in_compare and l.startswith("- "):
            kind = re.match(r"^- `\{kind: (\w+)", l)
            skip = bool(kind and comparisons is not None and kind[1] not in comparisons)
        if skip:
            continue
        m = _MEASURE_ROW.match(l) if in_table else None
        if m and m.group(1) not in {"measure", "---"} and not m.group(1).startswith("---"):
            if not set(m.group(1).split(" / ")) & enabled:
                continue
        out.append(l)
    return "\n".join(out).rstrip()


def _j(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)


def build_messages(question: str, as_of: str, sem, enabled: set[str], candidates: list[dict], examples: list[dict],
                   comparisons: set[str] | None = None, *, structured_output: bool = False, intent=None, fields=None) -> list[dict]:
    profile = dict(sem.profile)
    if fields is not None:
        profile["fields"] = [f for f in profile.get("fields", []) if f in fields]
    profile["recorded_measures"] = sorted(set(profile.get("measures", [])) & enabled)
    profile["measures"] = sorted(enabled)
    profile["ledger_grain"] = "ticket" if profile.get("ticket_ledger") else "order" if sem.no_items else "order_line"
    if comparisons is not None:
        profile["comparisons"] = sorted(comparisons)
    cands = "\n".join(f"- {_j(c['value'])} (in: {', '.join(c.get('where', []))})" for c in candidates) or "(none)"
    parts = ["## Business profile\n" + _j(profile), "## Name candidates\n" + cands, "## Examples"]
    for i, e in enumerate(examples, 1):
        parts.append(f"### Example {i}\nQuestion: {e['question']}\nAs-of date: {e['as_of_date']}\n```json\n{_j(e['plan'])}\n```")
    parts.append(f"## Your task\nQuestion: {question}\nAs-of date: {as_of}")
    output = OUTPUT
    if structured_output:
        output = output.replace("Optionally reason briefly first, then finish with exactly one ```json block holding the plan and nothing after it.",
                                "Finish with exactly one bare JSON object holding the plan and nothing else in the final channel.")
    if intent is not None:
        parts.append("## Established intent evidence\n" + _j(intent))
    system = HEAD + dsl_text(enabled, comparisons) + "\n\n" + output
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def repair_message(error: str, *, structured_output: bool = False) -> dict:
    form = "one bare JSON object" if structured_output else "one ```json block"
    return {"role": "user", "content": f"The plan failed: {error}. Return a corrected plan in {form}."}


_FENCE = re.compile(r"```json\s*(.*?)```", re.DOTALL)


def _last_object(text: str) -> str | None:
    last, i = None, 0
    while (i := text.find("{", i)) != -1:
        depth, in_str, esc, end = 0, False, False, None
        for j in range(i, len(text)):
            c = text[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end is None:
            i += 1
        else:
            last, i = text[i:end + 1], end + 1
    return last


def extract_plan(text: str, *, structured_output: bool = False) -> dict:
    fences = _FENCE.findall(text)
    raw = text if structured_output else (fences[-1] if fences else _last_object(text))
    if raw is None:
        raise PlanError("no JSON plan found")
    try:
        plan = json.loads(raw)
    except ValueError as e:
        raise PlanError(f"invalid JSON: {e}") from e
    if not isinstance(plan, dict):
        raise PlanError("invalid JSON: the plan must be an object")
    return plan
