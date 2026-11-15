"""Complete explicit-total request evidence for the isolated V45 candidate."""
import re

from src.normalizer.vn_text import strip_accents
from src.plan import schema
from src.plan.model_identity import model_key
from src.plan.names import RAW
from src.plan.semantic import _cn, fold

# These quantities already have independent original-V45 measure proofs.
_METRICS = {
    "revenue": r"doanh thu",
    "qty": r"so luong (?:da )?ban",
    "order_count": r"(?:so )?(?:don(?: hang)?|hoa don)",
    "import_total": r"(?:so )?tien (?:nhap|cat) hang",
}
_ENTITY_WORDS = {"item": r"(?:mat hang|san pham)", "customer": r"khach(?: hang)?",
                 "staff": r"(?:nhan vien|tho)", "supplier": r"nha cung cap", "table": r"ban",
                 "item_group": r"nhom (?:hang|san pham)", "customer_group": r"nhom khach(?: hang)?",
                 "channel": r"kenh", "payment_method": r"phuong thuc thanh toan"}


def _spans(question, entry):
    """Validate consumed question offsets; semantic pointers are not consumed text."""
    evidence = entry.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return None
    result = []
    for span in evidence:
        if not isinstance(span, dict):
            return None
        if span.get("source") == "semantic":
            continue
        start, end = span.get("start"), span.get("end")
        if (span.get("source") != "question" or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(question) or question[start:end] != span.get("text")):
            return None
        result.append((start, end))
    return result or None


def total_evidence(question, names, profile, base):
    """Prove one explicit total; absent/rate/mixed/unexplained wording adds no entry.

    ``base`` is the caller's independently derived original-question contract,
    including any separately validated period extension, never model annotations.
    """
    from src.plan.intent import _question_semantics, SOURCE_ROLES

    if not isinstance(question, str) or not isinstance(profile, dict) or not isinstance(base, dict):
        return None
    text = strip_accents(question).lower()
    if (len(text) != len(question) or any(c in text for c in '\n;"“”\'‘’')
            or any('\ue000' <= c <= '\uf8ff' for c in text)):
        return None
    # Modifiers cannot become request evidence by being swallowed by a scope span.
    if re.search(r"\b(?:trung binh|binh quan|moi|tung|khong|chua|chang|ko|dung|khoi|bo qua|hoac|hay|va|lan luot|tuong ung)\b", text):
        return None
    pairs = getattr(names, "pairs", None)
    bindings = profile.get("source_bindings")
    fields = base.get("fields")
    if (not isinstance(pairs, dict) or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= pairs.keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))
            or profile.get("source_errors") or profile.get("unmatched_declared_sources")
            or not isinstance(bindings, list) or not bindings
            or any(not isinstance(b, dict) or not b.get("source_identities") or not isinstance(b.get("roles"), dict) for b in bindings)
            or not isinstance(fields, dict)):
        return None
    original = _question_semantics(question, profile, names=names)["fields"]["measure"]
    measure = original.get("value")
    supplied = fields.get("measure", {})
    if (original.get("state") != "known" or measure not in _METRICS or measure not in (profile.get("measures") or ())
            or supplied.get("state") != "known" or supplied.get("value") != measure):
        return None
    scopes, period_spans, entity_spans = [], [], []
    period = fields.get("period", {})
    if period.get("state") == "known":
        try:
            schema.validate_period(period.get("value"))
        except (schema.PlanError, TypeError, ValueError):
            return None
        period_spans = _spans(question, period)
        if not period_spans or len(period_spans) != 1:
            return None
        scopes.append((*period_spans[0], '\ue000', r"(?:(?:trong|vao)\s+)?\ue000"))
    entities = fields.get("entities", {})
    if entities.get("state") == "known":
        entity_spans = _spans(question, entities)
        values = entities.get("value")
        if not entity_spans or not isinstance(values, list) or len(values) != len(entity_spans):
            return None
        for i, (start, end) in enumerate(entity_spans, 1):
            value = question[start:end]
            matching = [e for e in values if isinstance(e, dict) and e.get("value") == value]
            if len(matching) != 1 or matching[0].get("role") not in _ENTITY_WORDS:
                return None
            role = matching[0]["role"]
            if role not in (profile.get("fields") or ()) or not any(set(b["roles"].values()) & SOURCE_ROLES[role] for b in bindings):
                return None
            resolved = []
            for candidate in pairs.keys() & schema.FIELDS:
                try:
                    identities = names.resolve(candidate, value)
                except schema.PlanError as error:
                    if str(error).startswith(f"{candidate} ambiguous:"):
                        return None
                    continue
                if len(identities) != 1:
                    return None
                resolved.append(candidate)
            if resolved != [role]:
                return None
            token = chr(0xe000 + i)
            scopes.append((start, end, token, r"(?:(?:cua|cho|tai|o)\s+)?(?:" + _ENTITY_WORDS[role] + r"\s+)?" + token))
    scopes.sort()
    if any(left[1] > right[0] for left, right in zip(scopes, scopes[1:])):
        return None
    # Every literal identity outside a proved entity is a competing reading.
    labels = {_cn(label) if role == "customer" else label for role, entries in pairs.items()
              for label, _ in entries if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases) for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    identity_text = ''.join(c if c.isalnum() or c.isspace() else ' ' for c in text)
    for label in labels:
        literal = r"\s+".join(map(re.escape, fold(label).split()))
        for hit in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", identity_text) if literal else ():
            if any(start <= hit.start() < hit.end() <= end for start, end in entity_spans):
                continue
            if label.isdecimal() and any(start <= hit.start() < hit.end() <= end for start, end in period_spans):
                continue
            return None
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    for label, _ in pairs["model"]:
        key = model_key(label)
        literal = r"(?<!\w)" + r"[\W_]*".join(map(re.escape, key)) + r"(?!\w)"
        if key and (re.search(literal, model_text) or re.search(literal, text)):
            return None
    for start, end, token, _ in reversed(scopes):
        text = text[:start] + " " + token + " " + text[end:]
    scope = "(?:" + "|".join(s[3] for s in scopes) + ")" if scopes else r"(?!)"
    around = r"(?:\s*" + scope + r"\s*,?)*\s*"
    metric = _METRICS[measure]
    total = r"(?:tong (?:cong )?" + metric + "|" + metric + around + r"tong cong)"
    frame = (r"\s*(?:(?:tinh|cho (?:toi )?biet|giup toi tinh)\s+)?" + around + total + around
             + r"(?:(?:la\s+)?bao nhieu(?:\s+(?:tien|dong))?)?\s*[?.!]?\s*")
    if not re.fullmatch(frame, text):
        return None
    return {"state": "known", "value": "period_total", "evidence": [
        {"source": "question", "start": 0, "end": len(question), "text": question}]}
