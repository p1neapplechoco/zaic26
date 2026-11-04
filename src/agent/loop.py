"""Agent loop: fixed text action format, bounded turns, execution-guided repair, verbatim logging."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence

from src.agent.answers import ANSWER_TYPES, coerce_answer
from src.agent.data_layer import detailed_profile
from src.agent.llm import LLMClient
from src.agent.sandbox import Sandbox

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]

PROTOCOL = """You are a careful data analyst for a Vietnamese small business. Answer the owner's question \
using ONLY the business data in a read-only DuckDB database, following the rulebook below exactly.

## How to act
Every reply contains exactly ONE action and nothing after it:
{thought_line}ACTION: <run_sql | run_python | profile_schema | final_answer>
then, for run_sql / run_python / profile_schema, one fenced code block:
```sql
SELECT ...
```
- run_sql: one DuckDB SQL query. Quote Vietnamese column names with double quotes, e.g. "Ngày bán".
- run_python: Python code; `sql(query)` returns a pandas DataFrame, `con` is the DuckDB connection, `pd`/`np` are imported. Use print() to see values.
- profile_schema: the code block holds one table name; returns more distinct values and sample rows.
- final_answer: no code block, instead exactly two lines:
TYPE: <{types}>
VALUE: <JSON value>
After each action you receive an OBSERVATION. Never write an OBSERVATION yourself.

## Answer format (wrong format = wrong answer)
- number: JSON number, no units/separators. Money is an integer number of VND (round to đồng). Other averages round to 2 decimals.
- percent: the percentage number rounded to 2 decimals (12.4% -> 12.4); decreases are negative.
- string: one name copied exactly from the data, with correct Vietnamese diacritics.
- date: "YYYY-MM-DD"; "YYYY-MM" when the question asks for a month.
- boolean: true or false.
- list: JSON array in the order the question asks (one element is still an array); rankings descending, ties by code ascending.
- table: {{"columns": [...], "rows": [[...], ...]}}; first column is the entity name, then the measures in the order asked.
- unanswerable: when the released data cannot answer (period entirely outside the data range, or the data does not record the needed information). VALUE is a short reason string. Missing data is not 0.

## Working rules
- Each table's "cleaning notes" list added columns: `<col>__date` / `<col>__num` hold parsed values of messy text \
columns, `<col>__order` gives each line its order's date, `_status` is the order state \
(completed/cancelled/returned/shipping/unknown), `_row_kind` marks subtotal/note/header rows and `_dup` marks repeated \
lines of one order. Use these columns (filter `_row_kind = 'data' AND NOT _dup`) instead of re-parsing raw text; \
look at the raw column only to check a doubtful value.
- Check the exact values of status/category columns before filtering (see the profile); match names exactly.
- Records dated after "today" (as_of_date) have not happened yet for questions about today/now.
- Verify the result is plausible before answering; if a query fails, fix it.
- The question may be noisy (typos, missing accents, slang). An automatically normalized version and entity \
matches from the data may be given; they can be wrong, so check them against the data.

# Rulebook
{rulebook}
"""

BUSINESS = """# Business {biz}
## README
{readme}
{metadata}
## Database tables (DuckDB). Table `calendar` maps solar dates to the lunar calendar.
{profile}
"""

METADATA = """
## Business metadata
Built once from the README and the tables, then checked with queries on the data (results below). It maps the \
rulebook's concepts (order, status, revenue, base unit, customer, ...) to this shop's columns: use it to pick tables, \
keys and filters, and verify any entry marked ⚠ before relying on it.
{card}
"""


@dataclass
class AgentConfig:
    question_mode: str = "both"  # raw | normalized | both
    thought_mode: str = "off"  # off | thought | full
    grounding: bool = True
    metadata: bool = False
    max_turns: int = 10
    max_repairs: int = 3
    max_tokens: int = 1024
    max_tokens_thinking: int = 6144


def system_prompt(
    cfg: AgentConfig, rulebook: str, biz: str, readme: str, profile: str, metadata_card: str = ""
) -> str:
    thought_line = (
        "THOUGHT: <one sentence: what you will do next and why>\n"
        if cfg.thought_mode == "thought"
        else ""
    )
    head = PROTOCOL.format(
        thought_line=thought_line,
        types=" | ".join(ANSWER_TYPES),
        rulebook=rulebook.strip(),
    )
    metadata = METADATA.format(card=metadata_card.strip()) if metadata_card else ""
    return (
        head + "\n" + BUSINESS.format(biz=biz, readme=readme.strip(), metadata=metadata, profile=profile)
    )


def date_hints(as_of: str) -> str:
    d = date.fromisoformat(as_of)
    monday = d - timedelta(days=d.weekday())
    last_month_end = d.replace(day=1) - timedelta(days=1)
    return "\n".join(
        [
            f"- hôm nay (today): {d} ({WEEKDAYS[d.weekday()]}); hôm qua: {d - timedelta(days=1)}",
            f"- tuần này: {monday} .. {d}; tuần trước: {monday - timedelta(days=7)} .. {monday - timedelta(days=1)}",
            f"- tháng này: {d.replace(day=1)} .. {d}; tháng trước (cả tháng): {last_month_end.replace(day=1)} .. {last_month_end}",
            f"- từ đầu năm: {d.replace(month=1, day=1)} .. {d}",
        ]
    )


def user_prompt(
    cfg: AgentConfig, q: Dict, normalized: Optional[str], entities: List[Dict], links: Sequence[str] = ()
) -> str:
    lines = [f"as_of_date: {q['as_of_date']}", date_hints(q["as_of_date"]), ""]
    if cfg.question_mode in ("raw", "both") or not normalized:
        lines.append(f"Question (as typed by the owner): {q['question']}")
    if cfg.question_mode == "normalized" and normalized:
        lines.append(f"Question: {normalized}")
    elif cfg.question_mode == "both" and normalized and normalized != q["question"]:
        lines.append(f"Question (auto-normalized, may contain errors): {normalized}")
    if entities:
        lines.append("\nPossible entity matches in the data (exact spellings; verify):")
        lines += [
            f"- {e['value']!r} in {', '.join(e['where'])} (score {e['score']})"
            for e in entities
        ]
    if links:
        lines.append("\nLinked names from the business metadata (how each is written in the data):")
        lines += list(links)
    return "\n".join(lines)


_ACTION_RE = re.compile(r"ACTION:\s*([a-z_]+)", re.I)
_CODE_RE = re.compile(r"```[a-zA-Z]*\n?(.*?)```", re.S)
_THOUGHT_RE = re.compile(r"THOUGHT:\s*(.+)")
_TYPE_RE = re.compile(r"TYPE:\s*([a-zA-Z_]+)")
_VALUE_RE = re.compile(r"VALUE:\s*(.*)", re.S)


def parse_action(text: str) -> Dict:
    m = _ACTION_RE.search(text)
    t = _TYPE_RE.search(text)
    if m:
        action, head, rest = m.group(1).lower(), text[: m.start()], text[m.end() :]
    elif t and _VALUE_RE.search(text):
        # With thinking on, Gemma often writes the ACTION line only inside its reasoning.
        action, head, rest = "final_answer", text[: t.start()], text
    else:
        return {
            "error": "No `ACTION:` line found. Reply with exactly one action in the required format."
        }
    thought = _THOUGHT_RE.search(head)
    out = {"action": action, "thought": thought.group(1).strip() if thought else None}
    if action == "final_answer":
        t, v = _TYPE_RE.search(rest), _VALUE_RE.search(rest)
        if not t or not v:
            return {
                **out,
                "error": "final_answer needs a `TYPE:` line and a `VALUE:` line.",
            }
        value = v.group(1).strip()
        value = re.split(r"\n\s*(?:ACTION|OBSERVATION|THOUGHT):", value)[0].strip()
        return {**out, "type": t.group(1), "value": value}
    if action not in ("run_sql", "run_python", "profile_schema"):
        return {**out, "error": f"Unknown action {action!r}."}
    code = _CODE_RE.search(rest)
    if code:
        body = code.group(1).strip()
    elif action == "profile_schema":
        body = rest.strip().splitlines()[0] if rest.strip() else ""
    else:
        return {
            **out,
            "error": "Put the code in one fenced code block after the ACTION line.",
        }
    return {**out, "code": body}


def run_episode(
    llm: LLMClient,
    sandbox: Sandbox,
    db_path,
    cfg: AgentConfig,
    system: str,
    user: str,
    temperature: float = 0.0,
    seed: Optional[int] = None,
) -> Dict:
    """One agent run. Returns the typed answer (or None), status, features and every message verbatim."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    steps: List[Dict] = []
    thinking = cfg.thought_mode == "full"
    max_tokens = cfg.max_tokens_thinking if thinking else cfg.max_tokens
    repairs, last_empty, status, answer = 0, False, "max_turns", None
    llm_time, tokens = 0.0, 0
    for turn in range(cfg.max_turns):
        try:
            reply = llm.chat(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                thinking=thinking,
                seed=seed,
                stop=["OBSERVATION:", "\nObservation:"],
            )
        except Exception as e:
            steps.append({"turn": turn, "llm_error": f"{type(e).__name__}: {e}"})
            status = "llm_error"
            break
        llm_time += reply["latency_s"]
        tokens += reply["completion_tokens"] or 0
        parsed = parse_action(reply["content"])
        step = {"turn": turn, "reply": reply, "parsed": parsed}
        steps.append(step)
        messages.append({"role": "assistant", "content": reply["content"]})

        if "error" in parsed:
            feedback, ok = parsed["error"], False
        elif parsed["action"] == "final_answer":
            typed, err = coerce_answer(parsed["type"], parsed["value"])
            if typed is not None:
                answer, status = typed, "answered"
                step["typed"] = typed
                break
            feedback, ok = f"Invalid final answer: {err}", False
        else:
            if parsed["action"] == "run_sql":
                res = sandbox.run_sql(parsed["code"])
            elif parsed["action"] == "run_python":
                res = sandbox.run_python(parsed["code"])
            else:
                res = {
                    "ok": True,
                    "output": detailed_profile(db_path, parsed["code"]),
                    "empty": False,
                }
            step["observation"] = res
            ok = res["ok"]
            feedback = (
                res["output"]
                if ok
                else f"ERROR: {res['output']}\nFix the problem and try again."
            )
            if ok:
                last_empty = res.get("empty", False)
                if last_empty:
                    feedback += (
                        "\n(empty result: check filters, exact values and date ranges)"
                    )
        if ok:
            repairs = 0
        else:
            repairs += 1
            if repairs > cfg.max_repairs:
                status = (
                    "invalid_answer"
                    if parsed.get("action") == "final_answer"
                    else "exec_failure"
                )
                break
        if turn == cfg.max_turns - 2:
            feedback += "\nYou have one turn left: give your final_answer now."
        messages.append({"role": "user", "content": f"OBSERVATION:\n{feedback}"})
    return {
        "status": status,
        "answer": answer,
        "empty_result": bool(
            answer and last_empty and answer["type"] != "unanswerable"
        ),
        "n_turns": len(steps),
        "llm_time_s": round(llm_time, 2),
        "completion_tokens": tokens,
        "messages": messages,
        "steps": steps,
    }
