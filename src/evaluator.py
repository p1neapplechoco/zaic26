"""Official local evaluation metric implementation for Zalo AI Challenge 2026: DataMate.

Calculates Penalized Accuracy (PA) over test sets:
    PA = (1/N) * sum(s_i)
    s_i = +1 if correct
    s_i = 0 if abstain (or missing)
    s_i = -1 if wrong
"""

import json
import math
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple, Union

# Rulebook §9: each type has one format and a wrong format is wrong, e.g. "4820000" (a string)
# is not a valid number and 1 is not a valid boolean. Numbers match exactly up to float error.
DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def normalize_string(text: Any) -> str:
    """Official 4-step string normalization algorithm:
    1. Unicode NFC normalization.
    2. Lowercase conversion.
    3. Replace every character that is NOT a letter, digit, or whitespace with space.
    4. Strip leading/trailing whitespace and collapse consecutive whitespace runs.
    (Diacritics are preserved).
    """
    if text is None:
        return ""
    s = str(text)
    # Step 1: Unicode NFC
    s = unicodedata.normalize("NFC", s)
    # Step 2: Lowercase
    s = s.lower()
    # Step 3: Replace non-alphanumeric (letters/digits) and non-whitespace with space
    # \w in Python regex includes letters and digits (including Unicode letters like Vietnamese accented characters)
    # We keep characters that are letters (category L*), numbers (category N*), or whitespace (category Z* or \s)
    chars = []
    for char in s:
        cat = unicodedata.category(char)
        if cat.startswith("L") or cat.startswith("N") or char.isspace():
            chars.append(char)
        else:
            chars.append(" ")
    s = "".join(chars)
    # Step 4: Strip and collapse runs of whitespace
    s = re.sub(r"\s+", " ", s).strip()
    return s


def match_number(pred_val: Any, ref_val: Any) -> bool:
    """Exact match of JSON numbers, ignoring only floating-point error."""
    if not is_number(pred_val) or not is_number(ref_val):
        return False
    return math.isclose(pred_val, ref_val, rel_tol=1e-12, abs_tol=1e-6)


def match_percent(pred_val: Any, ref_val: Any) -> bool:
    """Exact match after rounding to 2 decimal places; algebraic sign must be correct."""
    if not is_number(pred_val) or not is_number(ref_val):
        return False
    return round(float(pred_val), 2) == round(float(ref_val), 2)


def match_string(
    pred_val: Any, ref_val: Any, aliases: Optional[List[str]] = None
) -> bool:
    """Match string against reference and all accepted alias forms."""
    if not isinstance(pred_val, str):
        return False
    pred_norm = normalize_string(pred_val)
    ref_norm = normalize_string(ref_val)
    if pred_norm == ref_norm and pred_norm != "":
        return True
    if aliases:
        for alias in aliases:
            if pred_norm == normalize_string(alias) and pred_norm != "":
                return True
    return False


def match_date(pred_val: Any, ref_val: Any) -> bool:
    """Exact match. YYYY-MM-DD or YYYY-MM."""
    if not isinstance(pred_val, str) or not DATE_RE.match(pred_val.strip()):
        return False
    return pred_val.strip() == str(ref_val).strip()


def match_boolean(pred_val: Any, ref_val: Any) -> bool:
    """Exact match for JSON booleans."""
    if isinstance(ref_val, str):
        ref_val = ref_val.strip().lower() == "true"
    return isinstance(pred_val, bool) and pred_val is bool(ref_val)


def _element_aliases(aliases: Any, i: int) -> List[str]:
    """List/table references carry one alias list per element/row."""
    if isinstance(aliases, list) and i < len(aliases) and isinstance(aliases[i], list):
        return [str(a) for a in aliases[i]]
    return []


def match_list(pred_val: Any, ref_val: Any, aliases: Any = None) -> bool:
    """Strictly ordered list match, position-by-position."""
    if not isinstance(pred_val, list) or not isinstance(ref_val, list):
        return False
    if len(pred_val) != len(ref_val):
        return False
    for i, (p_elem, r_elem) in enumerate(zip(pred_val, ref_val)):
        if is_number(r_elem):
            if not match_number(p_elem, r_elem):
                return False
        elif not match_string(p_elem, r_elem, _element_aliases(aliases, i)):
            return False
    return True


def match_table(pred_val: Any, ref_val: Any, aliases: Any = None) -> bool:
    """Small table match:
    - Columns matched by normalized name; if not matching, by position.
    - Rows matched as a set (order-insensitive).
    - Cells matched by string or number rule; row aliases apply to that row's name cells.
    """
    if not isinstance(pred_val, dict) or not isinstance(ref_val, dict):
        return False
    p_cols = pred_val.get("columns", [])
    r_cols = ref_val.get("columns", [])
    p_rows = pred_val.get("rows", [])
    r_rows = ref_val.get("rows", [])

    if not isinstance(p_cols, list) or not isinstance(p_rows, list):
        return False
    if any(not isinstance(r, list) or len(r) != len(p_cols) for r in p_rows):
        return False
    if len(p_rows) != len(r_rows):
        return False
    if len(p_cols) != len(r_cols):
        return False

    col_count = len(r_cols)
    # Check column mappings
    norm_p_cols = [normalize_string(c) for c in p_cols]
    norm_r_cols = [normalize_string(c) for c in r_cols]

    col_map = list(range(col_count))
    if norm_p_cols == norm_r_cols:
        col_map = list(range(col_count))
    elif set(norm_p_cols) == set(norm_r_cols):
        col_map = [norm_p_cols.index(c) for c in norm_r_cols]

    # Any accepted spelling/code of a row's name maps onto that row's reference spelling.
    canonical: Dict[str, str] = {}
    for i, row in enumerate(r_rows):
        names = [normalize_string(v) for v in row if isinstance(v, str)]
        if names:
            for alias in _element_aliases(aliases, i):
                canonical.setdefault(normalize_string(alias), names[0])

    def cell_key(val: Any) -> Tuple[str, Any]:
        if is_number(val):
            return ("n", round(float(val), 6))
        if isinstance(val, str):
            norm = normalize_string(val)
            return ("s", canonical.get(norm, norm))
        return ("x", repr(val))

    def row_to_tuple(row: List[Any], mapping: List[int]) -> Tuple[Any, ...]:
        return tuple(cell_key(row[i]) for i in mapping)

    r_set = Counter([row_to_tuple(r, list(range(col_count))) for r in r_rows])
    try:
        p_set = Counter([row_to_tuple(r, col_map) for r in p_rows])
    except (IndexError, TypeError):
        return False

    return p_set == r_set


def score_single_prediction(pred: Optional[Dict[str, Any]], ref: Dict[str, Any]) -> int:
    """Scores a single question prediction:
    Returns:
        +1: Correct
         0: Abstain
        -1: Wrong
    """
    # Missing prediction is scored as abstain
    if pred is None:
        return 0

    pred_type = pred.get("type")
    ref_type = ref.get("type")

    # Explicit abstain is scored as 0
    if pred_type == "abstain":
        return 0

    # Rulebook §7: a non-string `reason` makes the line unreadable, scored as blank.
    if (
        pred_type == "unanswerable"
        and "reason" in pred
        and not isinstance(pred["reason"], str)
    ):
        return 0

    # Type mismatch is automatically wrong
    if pred_type != ref_type:
        return -1

    # Unanswerable reference
    if ref_type == "unanswerable":
        # Any answer given to an unanswerable question counts as wrong;
        # correct if and only if predicted type is unanswerable
        return 1 if pred_type == "unanswerable" else -1

    # If predicted is unanswerable but reference is answerable
    if pred_type == "unanswerable":
        return -1

    pred_ans = pred.get("answer")
    ref_ans = ref.get("answer")
    aliases = ref.get("alias", [])

    is_correct = False
    if ref_type == "number":
        is_correct = match_number(pred_ans, ref_ans)
    elif ref_type == "percent":
        is_correct = match_percent(pred_ans, ref_ans)
    elif ref_type == "string":
        is_correct = match_string(pred_ans, ref_ans, aliases)
    elif ref_type == "date":
        is_correct = match_date(pred_ans, ref_ans)
    elif ref_type == "boolean":
        is_correct = match_boolean(pred_ans, ref_ans)
    elif ref_type == "list":
        is_correct = match_list(pred_ans, ref_ans, aliases)
    elif ref_type == "table":
        is_correct = match_table(pred_ans, ref_ans, aliases)
    else:
        is_correct = False

    return 1 if is_correct else -1


def evaluate_dataset(
    predictions_path_or_dict: Union[str, Dict[str, Dict[str, Any]]],
    references_path: str,
) -> Dict[str, Any]:
    """Evaluates a predictions JSONL file or dictionary against ground truth references.

    Returns detailed statistics including Penalized Accuracy (PA), per-type metrics,
    counts of correct, wrong, and abstained questions.
    """
    # Load references
    references = {}
    with open(references_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                item = json.loads(line)
                references[item["id"]] = item

    # Load predictions
    if isinstance(predictions_path_or_dict, str):
        predictions = {}
        with open(predictions_path_or_dict, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    item = json.loads(line)
                    predictions[item["id"]] = item
    else:
        predictions = predictions_path_or_dict

    total_q = len(references)
    scores = []
    correct_count = 0
    wrong_count = 0
    abstain_count = 0

    per_type_stats = {}

    for qid, ref in references.items():
        q_type = ref.get("type", "unknown")
        if q_type not in per_type_stats:
            per_type_stats[q_type] = {
                "total": 0,
                "correct": 0,
                "wrong": 0,
                "abstain": 0,
            }

        pred = predictions.get(qid)
        s = score_single_prediction(pred, ref)
        scores.append(s)

        per_type_stats[q_type]["total"] += 1
        if s == 1:
            correct_count += 1
            per_type_stats[q_type]["correct"] += 1
        elif s == 0:
            abstain_count += 1
            per_type_stats[q_type]["abstain"] += 1
        else:
            wrong_count += 1
            per_type_stats[q_type]["wrong"] += 1

    pa = sum(scores) / total_q if total_q > 0 else 0.0

    return {
        "penalized_accuracy": round(pa, 6),
        "total_questions": total_q,
        "correct": correct_count,
        "wrong": wrong_count,
        "abstain": abstain_count,
        "correct_rate": round(correct_count / total_q, 4) if total_q else 0,
        "wrong_rate": round(wrong_count / total_q, 4) if total_q else 0,
        "abstain_rate": round(abstain_count / total_q, 4) if total_q else 0,
        "per_type_stats": per_type_stats,
    }
