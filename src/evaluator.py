"""Official local evaluation metric implementation for Zalo AI Challenge 2026: DataMate.

Calculates Penalized Accuracy (PA) over test sets:
    PA = (1/N) * sum(s_i)
    s_i = +1 if correct
    s_i = 0 if abstain (or missing)
    s_i = -1 if wrong
"""

import json
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple, Union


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
    """Exact match for numeric values (integers or rounded to 2 decimals)."""
    try:
        if isinstance(ref_val, int) or (isinstance(ref_val, float) and ref_val.is_integer()):
            return int(round(float(pred_val))) == int(ref_val)
        return round(float(pred_val), 2) == round(float(ref_val), 2)
    except (ValueError, TypeError):
        return False


def match_percent(pred_val: Any, ref_val: Any) -> bool:
    """Exact match after rounding to 2 decimal places; algebraic sign must be correct."""
    try:
        p = round(float(pred_val), 2)
        r = round(float(ref_val), 2)
        # Sign check (handle -0.0 vs 0.0)
        return p == r
    except (ValueError, TypeError):
        return False


def match_string(pred_val: Any, ref_val: Any, aliases: Optional[List[str]] = None) -> bool:
    """Match string against reference and all accepted alias forms."""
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
    return str(pred_val).strip() == str(ref_val).strip()


def match_boolean(pred_val: Any, ref_val: Any) -> bool:
    """Exact match for boolean values."""
    if isinstance(pred_val, str):
        pred_val = pred_val.strip().lower() in ("true", "1")
    if isinstance(ref_val, str):
        ref_val = ref_val.strip().lower() in ("true", "1")
    return bool(pred_val) is bool(ref_val)


def match_list(pred_val: Any, ref_val: Any) -> bool:
    """Strictly ordered list match, position-by-position."""
    if not isinstance(pred_val, list) or not isinstance(ref_val, list):
        return False
    if len(pred_val) != len(ref_val):
        return False
    for p_elem, r_elem in zip(pred_val, ref_val):
        # Match as number if possible, else string
        if isinstance(r_elem, (int, float)):
            if not match_number(p_elem, r_elem):
                return False
        else:
            if not match_string(p_elem, r_elem):
                return False
    return True


def match_table(pred_val: Any, ref_val: Any) -> bool:
    """Small table match:
    - Columns matched by normalized name; if not matching, by position.
    - Rows matched as a set (order-insensitive).
    - Cells matched by string or number rule.
    """
    if not isinstance(pred_val, dict) or not isinstance(ref_val, dict):
        return False
    p_cols = pred_val.get("columns", [])
    r_cols = ref_val.get("columns", [])
    p_rows = pred_val.get("rows", [])
    r_rows = ref_val.get("rows", [])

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

    # Convert rows to comparable tuples
    def cell_key(val: Any) -> Union[str, float]:
        if isinstance(val, (int, float)):
            return round(float(val), 2)
        return normalize_string(val)

    def row_to_tuple(row: List[Any], mapping: List[int]) -> Tuple[Any, ...]:
        return tuple(cell_key(row[i]) for i in mapping)

    r_set = Counter([row_to_tuple(r, list(range(col_count))) for r in r_rows])
    try:
        p_set = Counter([row_to_tuple(r, col_map) for r in p_rows])
    except IndexError:
        return False

    return p_set == r_set


from collections import Counter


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
        is_correct = match_list(pred_ans, ref_ans)
    elif ref_type == "table":
        is_correct = match_table(pred_ans, ref_ans)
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
            per_type_stats[q_type] = {"total": 0, "correct": 0, "wrong": 0, "abstain": 0}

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
