"""Independent proof of one explicit inclusive rolling-day request."""
import datetime as dt
import re

from src.normalizer.vn_text import strip_accents
from src.plan import periods, schema
from src.plan.model_identity import model_key
from src.plan.names import RAW
from src.plan.semantic import _cn, fold


_ROLLING = re.compile(
    r"(?<![\w.,+/\-−–—])(?P<n>[1-9][0-9]{0,8})\s+ngay\s+"
    r"(?:gan\s+nhat|(?:vua\s+)?qua(?:\s*,\s*|\s+)(?:tinh(?:\s+ca)?|ke\s+ca)\s+hom\s+nay)(?!\w)")
_QUOTES = re.compile(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'|‘[^’\n]*’|`[^`\n]*`|«[^»\n]*»')


def rolling_evidence(question, names, profile, as_of, calendar=None):
    """Return an atomic period proof and its newly owned question span, or None."""
    if not isinstance(question, str) or not isinstance(profile, dict):
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question):
        return None
    matches = list(_ROLLING.finditer(text))
    if len(matches) != 1:
        return None
    row = matches[0]
    unquoted = _QUOTES.sub(lambda match: " " * len(match[0]), question)
    if (any(q.start() < row.end() and row.start() < q.end() for q in _QUOTES.finditer(question))
            or any(char in unquoted for char in "\"'“”‘’`«»")
            or re.search(r"\b(?:chả|chớ)\b", question, re.IGNORECASE)):
        return None
    if re.search(r"\b(?:khong|chua|chang|cha|cho\s+(?:tinh|hoi)|dau\s+co\s+hoi|ko|dung|khoi|bo qua|hoac|hay|neu|lan luot|tuong ung|"
                 r"ghi chu|chu thich|nhac den|noi den|tieu de|viet tat|cum|nghia|gia su|va|roi|dong thoi)\b|[;\r\n]|[?.!](?=\s*\S)", text):
        return None
    price_change = r"(?:doi|thay doi|tang|giam|dieu chinh)"
    if re.search(r"\b" + price_change + r" gia\b|\bgia(?: ban)?(?: duoc)? " + price_change + r"\b", text):
        return None
    before = text[:row.start()]
    if re.search(r"(?:[+\-−–—/]\s*|[0-9]\s*[.,]?\s+)$", before):
        return None
    if re.search(r"\b(?:tu|den|toi|hon|tren|duoi|khoang|xap xi|it nhat|toi da|nho hon|lon hon)\s+$", before):
        return None
    remaining = text[:row.start()] + " " * len(row[0]) + text[row.end():]
    # A daily grouping or denominator does not introduce another date window.
    remaining = re.sub(r"\b(?:theo\s+(?:tung\s+)?ngay|(?:moi|tung|hang)\s+ngay)\b", " ", remaining)
    if re.search(r"\b(?:ngay|hom|hnay|tuan|thang|quy|nam|tet|ytd|truoc|sau|ke tu|tu khi|tu luc|tinh tu|tinh den|tinh toi|den luc|toi luc|ket thuc|bat dau|so voi)\b"
                 r"|\b(?:ngay|tuan|thang|quy|nam|th|t|q)\s*[0-9]|[0-9]\s*[/\-]\s*[0-9]", remaining):
        return None
    if (names is None or not isinstance(getattr(names, "pairs", None), dict)
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))
            or profile.get("source_errors") or profile.get("unmatched_declared_sources")):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not isinstance(binding, dict) or not isinstance(binding.get("roles"), dict)
                           or not binding.get("source_identities") for binding in bindings):
        return None
    labels = [(role, _cn(label) if role == "customer" else label)
              for role, pairs in names.pairs.items() for label, _ in pairs if isinstance(label, str) and label]
    labels.extend(("other", label) for values in (names.ckeys, names.pmc, names.staff_aliases)
                  for label in values if isinstance(label, str) and label)
    labels.extend(("customer", _cn(label)) for label in names.ckeys if isinstance(label, str) and label)
    words = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    for role, label in labels:
        literal = r"\s+".join(map(re.escape, fold(label).split()))
        if not literal:
            continue
        for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", words):
            if not (match.start() < row.end() and row.start() < match.end()):
                continue
            # A table's bare numeric label is syntax only at this count occurrence.
            if role == "table" and re.fullmatch(r"[0-9]+", label) and match.span() == row.span("n"):
                continue
            return None
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(map(re.escape, key))
        if key and any(match.start() < row.end() and row.start() < match.end()
                       for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", model_text)):
            return None
    value = {"kind": "last_n_days", "n": int(row["n"])}
    try:
        start, end = periods.resolve(value, as_of, calendar)
        if type(start) is not dt.date or type(end) is not dt.date or start > end:
            return None
    except (schema.PlanError, TypeError, ValueError, OverflowError):
        return None
    span = {"source": "question", "start": row.start(), "end": row.end(), "text": question[row.start():row.end()]}
    return {"state": "known", "value": value, "evidence": [span],
            "owned_span": {"start": row.start(), "end": row.end()}}
