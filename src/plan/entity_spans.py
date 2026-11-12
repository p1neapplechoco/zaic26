"""Keep date, rank and count numerals separate from literal source identities."""
import re
import unicodedata

from src.normalizer.vn_text import strip_accents


_STRUCTURAL_NUMBERS = tuple(re.compile(pattern) for pattern in (
    r"(?<!\w)\d{1,4}\s*[/.:\-]\s*\d{1,4}(?:\s*[/.:\-]\s*\d{1,4})?(?!\w)",
    r"\b(?:thang|th|t|quy|q|nam|ngay|tuan|thu|gio)\s*\d+\b",
    r"\b(?:top|liet ke)\s+\d+\b",
    r"\b\d+\s+(?:khach(?: hang)?|mat hang|san pham|don(?: hang)?|hoa don|nguoi|mon|luot|phieu|ngay|tuan|thang|nam|gio|phut|giay)\b",
    r"(?<!\w)\d+(?:[.,]\d+)*\s*%",
    r"[<>≤≥=]\s*\d+(?:[.,]\d+)*",
))
_QUOTED = re.compile(r'"([^"\n]*)"|“([^”\n]*)”|\'([^\'\n]*)\'|`([^`\n]*)`')
_NUMERIC_COMPOUND = re.compile(r'(?<!\d)\d+(?:\s*[/.:\-]\s*\d+)+')


def entity_span_allowed(question, start, end, *, field=None, normalized=None):
    """Filter only numeric matches, retaining complete quoted labels and named tables.

    Scope matching inserts spaces and removes punctuation. Numeric characters
    retain their order, so project its match back before interpreting ownership.
    No calendar meaning or model-produced contract is used here.
    """
    view = question if normalized is None else normalized
    value = view[start:end]
    if any(c.isalpha() for c in value) or not any(c.isdecimal() for c in value):
        return True
    if normalized is not None:
        original_digits = [(i, c) for i, c in enumerate(question) if c.isdecimal()]
        normalized_digits = [(i, c) for i, c in enumerate(view) if c.isdecimal()]
        if [c for _, c in original_digits] != [c for _, c in normalized_digits]:
            return False
        positions = [a for (a, _), (b, _) in zip(original_digits, normalized_digits)
                     if start <= b < end]
        if not positions:
            return False
        start, end = positions[0], positions[-1] + 1
    if any(match.start() <= start < end <= match.end() and (start, end) != match.span()
           for match in _NUMERIC_COMPOUND.finditer(question)):
        return False
    if end < len(question) and question[end].isalnum():
        return False
    prefix = unicodedata.normalize('NFC', question[:start]).lower()
    # Accented bàn is an entity noun; bán and ambiguous unaccented ban are not.
    if field == 'table' and re.search(r'(?<!\w)(?:bàn(?:\s+số)?|ban\s+so)\s*$', prefix):
        return True
    if start and question[start - 1].isalnum():
        return False
    for quoted in _QUOTED.finditer(question):
        for group in range(1, 5):
            if quoted[group] is not None:
                left, right = quoted.span(group)
                if left <= start < end <= right and not question[left:start].strip() and not question[end:right].strip():
                    return True
    folded, positions = [], []
    for i, char in enumerate(question):
        part = strip_accents(char).lower()
        folded.extend(part)
        positions.extend([i] * len(part))
    for pattern in _STRUCTURAL_NUMBERS:
        for match in pattern.finditer(''.join(folded)):
            if positions[match.start()] <= start and end <= positions[match.end() - 1] + 1:
                return False
    return True
