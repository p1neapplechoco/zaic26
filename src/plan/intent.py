"""Evidence contracts, deliberately conservative about what a question establishes.

Exact source-backed names establish roles. A bounded set of explicit question
phrases establishes semantic contracts; model contracts remain hypotheses.
"""
import json
import re
from copy import deepcopy

from src.plan import periods, schema
from src.plan.semantic import fold
from src.normalizer.vn_text import strip_accents
from src.plan.entity_spans import entity_span_allowed

FIELDS = ("measure", "entities", "period", "unit", "grouping", "operation", "output", "predicates", "comparison")
ENTITY_ROLES = {"item", "item_group", "customer", "customer_group", "staff", "supplier", "channel", "table", "payment_method"}
SOURCE_ROLES = {"item": {"item_name", "item_id"}, "item_group": {"item_group"},
                "customer": {"customer_name", "customer_id", "customer_phone"},
                "customer_group": {"customer_group"}, "staff": {"staff"}, "supplier": {"supplier"},
                "channel": {"channel"}, "table": {"table"}, "payment_method": {"payment_method"}}


def unknown_contract(origin="deterministic"):
    return {"version": 1, "origin": origin, "fields": {
        f: {"state": "unknown", "value": None, "evidence": []} for f in FIELDS}}


def _valid_value(field, value):
    if field == "measure":
        return isinstance(value, str) and value in schema.MEASURES
    if field == "grouping":
        return value is None or isinstance(value, str) and value in schema.BY
    if field == "unit":
        return isinstance(value, str) and bool(value.strip()) or value is None
    if field == "operation":
        return isinstance(value, str) and value in schema.COMPARE | {"aggregate", "ranking", "threshold", "ordered_items"}
    if field == "entities":
        return isinstance(value, list) and bool(value) and all(
            isinstance(v, dict) and isinstance(v.get("value"), str) and isinstance(v.get("role"), str) and v["role"] in ENTITY_ROLES for v in value)
    if field == "predicates":
        try:
            schema._where(value)
            return isinstance(value, list) and bool(value)
        except (ValueError, TypeError, KeyError):
            return False
    if field == "comparison":
        if not isinstance(value, dict) or not isinstance(value.get("kind"), str) or value["kind"] not in schema.COMPARE or set(value) - {"kind", "where", "denom_where"}:
            return False
        try:
            for key in ("where", "denom_where"):
                if key in value:
                    schema._where(value[key])
            return True
        except (ValueError, TypeError, KeyError):
            return False
    if field == "output":
        return isinstance(value, dict) and isinstance(value.get("type"), str) and value["type"] in schema.TYPES - {"unsupported", "unanswerable"} \
            and ("output" not in value or isinstance(value["output"], str) and value["output"] in {"scalar", "key", "value", "table", "count", "share", "items"}) \
            and ("k" not in value or value["k"] is None and value["type"] in {"table", "list"}
                 or isinstance(value["k"], int) and not isinstance(value["k"], bool) and value["k"] >= 1)
    if field == "period":
        if isinstance(value, dict) and "period" in value:
            if set(value) - {"period", "vs"} or not _valid_value("period", value["period"]):
                return False
            vs = value.get("vs")
            return vs in ("previous", "same_period_last_year") if isinstance(vs, str) else _valid_value("period", vs)
        try:
            schema.validate_period(value)
            return True
        except (ValueError, TypeError):
            return False
    return False


def validate_evidence(question, contract, *, origin=None, profile=None, names=None, as_of=None, calendar=None,
                      shift_policy=False, ranking_criteria=None):
    """Discard unsupported assertions and invalid code-point spans, never guess a repair."""
    result = unknown_contract(origin or (contract.get("origin", "model") if isinstance(contract, dict) else "model"))
    deterministic = _question_semantics(question, profile or {}, names=names) if isinstance(question, str) else unknown_contract()
    quantity_proof = _quantity_unit_evidence(question, names, profile or {}, deterministic) if isinstance(question, str) else None
    if isinstance(question, str) and (not quantity_proof or quantity_proof["unit"]["state"] != "known"):
        quantity_proof = _partial_quantity_unit_evidence(question, names, profile or {}, deterministic) or quantity_proof
    phone_proof = _phone_financial_evidence(question, names, profile or {}, deterministic) if isinstance(question, str) else None
    device_proof = _sold_device_evidence(question, names, profile or {}, deterministic) if isinstance(question, str) else None
    debt_proof = _debt_snapshot_count_evidence(question, names, profile or {}, as_of) if isinstance(question, str) else None
    shift_proof = _shift_comparison_evidence(question, names, profile or {}, deterministic, shift_policy)
    tet_proof = _tet_comparison_evidence(question, names, profile or {}, as_of, calendar)
    mtd_proof = _mtd_comparison_evidence(question, names, profile or {}, deterministic, calendar, as_of) if isinstance(question, str) else None
    ranking_proof = _ranking_criterion_evidence(question, names, profile or {}, ranking_criteria)
    ordered_proof = _ordered_month_evidence(question, names, profile or {}, as_of)
    count_proof = _closed_order_count_evidence(question, names, profile or {}, deterministic)
    trusted = {**(quantity_proof or {}), **(phone_proof or {}), **(device_proof or {}), **(debt_proof or {}),
               **(shift_proof or {}), **(tet_proof or {}), **(ranking_proof or {}), **(mtd_proof or {}), **(count_proof or {})}
    workdays = _workday_staff_grouping(question, names, profile or {}, deterministic) if isinstance(question, str) else None
    if workdays is not None:
        trusted["grouping"] = workdays
    for field in _decoded_modifier_vetoes(question, names, profile or {}) if isinstance(question, str) else ():
        trusted[field] = unknown_contract()["fields"][field]
    if deterministic["fields"]["output"].get("required_grouping") == "day":
        trusted.setdefault("output", deterministic["fields"]["output"])
    if ordered_proof:
        result["ordered_clauses"], ordered_fields = ordered_proof
        trusted.update(ordered_fields)
    if isinstance(question, str):
        payment_pair = _ordered_payment_revenue(question, names, profile or {}, deterministic)
        if payment_pair:
            result["ordered_payment_plan"], payment_fields = payment_pair
            trusted.update(payment_fields)
        channel_pair = _ordered_channel_revenue(question, names, profile or {}, deterministic)
        if channel_pair:
            result["ordered_channel_plan"], result["ordered_clauses"], channel_fields = channel_pair
            trusted.update(channel_fields)
    result["fields"].update(trusted)
    if not isinstance(contract, dict) or not isinstance(contract.get("fields"), dict):
        return result
    for field in FIELDS:
        if field in trusted:
            continue  # This atomic original-question proof is independent of model fields.
        entry = contract["fields"].get(field)
        if not isinstance(entry, dict) or entry.get("state") != "known" or not _valid_value(field, entry.get("value")):
            continue
        if field == "period" and "period" in entry["value"] and any(
                isinstance(value, dict) and value.get("kind") == "tet"
                for value in (entry["value"]["period"], entry["value"].get("vs"))):
            continue  # A model span cannot manufacture the closed calendar proof.
        alternatives = entry.get("alternatives", [])
        if not isinstance(alternatives, list) or any(value != entry["value"] for value in alternatives):
            continue
        evidence = entry.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            continue
        spans = []
        valid = True
        for e in evidence:
            if not isinstance(e, dict):
                valid = False
                break
            if e.get("source") == "question":
                start, end = e.get("start"), e.get("end")
                if not isinstance(start, int) or not isinstance(end, int) or isinstance(start, bool) or isinstance(end, bool) \
                        or not 0 <= start < end <= len(question) or question[start:end] != e.get("text"):
                    valid = False
                    break
                spans.append(e)
            elif e.get("source") == "semantic":
                bindings = (profile or {}).get("source_bindings", [])
                pointer = e.get("pointer", "")
                match = re.fullmatch(r"/source_bindings/(\d+)", pointer) if isinstance(pointer, str) else None
                if not match or int(match[1]) >= len(bindings) or not e.get("source_id") \
                        or e["source_id"] not in bindings[int(match[1])].get("source_identities", []):
                    valid = False
                    break
            else:
                valid = False
                break
        if not valid or not spans:
            continue
        if field == "entities" and result["origin"] == "model":
            safe = question_evidence(question, names, profile or {}, as_of=as_of, calendar=calendar,
                                     shift_policy=shift_policy)["fields"]["entities"] if names else {}
            if safe.get("state") != "known" or any(v not in safe["value"] for v in entry["value"]):
                continue
        result["fields"][field] = deepcopy(entry)
        # Argument requirements are independent question facts, never imported annotations.
        result["fields"][field].pop("required_args", None)
        result["fields"][field].pop("required_grouping", None)
        result["fields"][field].pop("exact", None)
        result["fields"][field].pop("sold_device_scope", None)
        result["fields"][field].pop("debt_snapshot_cutoff", None)
        result["fields"][field].pop("shift_scope", None)
        result["fields"][field].pop("tet_comparison_scope", None)
        result["fields"][field].pop("ranking_scope", None)
        result["fields"][field].pop("mtd_comparison", None)
        if field == "unit":
            result["fields"][field].pop("argument", None)
            result["fields"][field].pop("exclusive_argument", None)
            result["fields"][field].pop("unfiltered", None)
            safe = deterministic["fields"]["unit"]
            if safe.get("state") == "known" and fold(str(safe.get("value"))) == fold(str(entry["value"])):
                for key in ("argument", "exclusive_argument", "unfiltered"):
                    if key in safe:
                        result["fields"][field][key] = safe[key]
        if field == "measure" and entry["value"] == "delivery_orders":
            delivery = _delivery_order_evidence(question, names, profile or {}, as_of)
            if delivery and delivery["measure"].get("state") == "known":
                result["fields"][field]["required_args"] = delivery["measure"]["required_args"]
    return result


def _amount_column_spans(question, text, profile, names):
    """Prove one flat named-row request explicitly retains an amount column."""
    amounts = list(re.finditer(r"\bkem(?:\s+theo)?\s+(?:so\s+)?tien\b", text))
    if len(amounts) != 1 or question[amounts[0].start():amounts[0].end()].split()[0].lower() not in {"kèm", "kem"}:
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if names is None or not isinstance(getattr(names, "pairs", None), dict) \
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys() \
            or not isinstance(getattr(names, "staff_aliases", None), dict) \
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ("ckeys", "pmc")) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return None
    rows = list(re.finditer(
        r"\b(?:top|bang(?:\s+top)?|liet\s+ke(?:\s+danh\s+sach)?|(?:tra\s+ve\s+)?danh\s+sach)"
        r"\s+(?:[1-9]\d*|cac|nhung)\s+(khach(?:\s+hang)?|mat\s+hang|san\s+pham|nhan\s+vien|tho)\b", text))
    if len(rows) != 1 or rows[0].end() > amounts[0].start():
        return None
    row, amount = rows[0], amounts[0]
    role = {"khach": "customer", "khach hang": "customer", "mat hang": "item", "san pham": "item",
            "nhan vien": "staff", "tho": "staff"}[" ".join(row[1].split())]
    if role not in (profile.get("fields") or []):
        return None
    residual = text[:row.start()] + " " * len(row[0]) + text[row.end():amount.start()] + " " * len(amount[0]) + text[amount.end():]
    if re.search(r"\b(?:khong|chua|chang|ko|dung|khoi|neu|hoac|hay|va|cung|roi|lan luot|tuong ung|moi|tung|theo|nhom|chi nhanh|phan tram|ty le|cum|ghi lai|ghi chu|chu thich|nhac den|noi den|tieu de)\b|%|[;\n]|[?.](?=\s*\S)", residual):
        return None
    quoted = re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', question)
    if any(q.start() < span.end() and span.start() < q.end() for q in quoted for span in (row, amount)):
        return None
    # Include resolvable identities outside pairs, especially declared staff
    # aliases. Space folding must agree with source lookup without changing spans.
    labels = {_cn(label) if role == "customer" else label for role, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases) for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and any(match.start() < span.end() and span.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", text) for span in (row, amount)):
            return None
    return [row, amount]


def _top_n_output(question, text, profile, names):
    """Prove only named-key output and a cap from one explicit top/list-N request."""
    # Nine ASCII digits bound conversion without a dataset-specific count list.
    rows = list(re.finditer(r"\b(top|liet\s+ke)\s+([1-9][0-9]{0,8})\s+(khach(?:\s+hang)?|mat\s+hang|san\s+pham)\b", text))
    if len(rows) != 1 or len(re.findall(r"\b(?:top|liet\s+ke)\b", text)) != 1:
        return None
    row = rows[0]
    n = int(row[2])
    if n < 2:
        return None
    # A rank used as a subset/value modifier does not request the ranked keys.
    if re.search(r"\b(?:ngoai|tru|con lai|trong|thuoc|cua|tu|dua tren|voi|dau tien|dung dau|cuoi cung|doanh thu|loi nhuan|doanh so|so|tien|no|gia tri|con so|so lieu)\b", text[:row.start()]):
        return None
    proof = [row]
    role = "customer" if row[3].startswith("khach") else "item"
    if row[1] == "top":
        target = "ai" if role == "customer" else "nhung gi"
        named = re.search(r"\bla " + target + r"(?:\s+(?:a|nhi|ha|ta))?\s*[?.]?\s*$", text)
        if not named or named.start() < row.end():
            return None
        proof.append(named)
    else:
        ranking = re.compile(r"\bnhat\b").search(text, row.end())
        if not ranking or re.search(r"\b(?:ai|nao|gi)\b", text[row.end():]):
            return None
        proof.append(ranking)
    outside = list(text)
    for span in proof:
        outside[span.start():span.end()] = " " * len(span[0])
    if re.search(r"\b(?:khach|mat hang|san pham|nhan vien|tho|nguoi)\b", "".join(outside)):
        return None
    # This complete temporal phrase is not a sequential request; no date is inferred.
    residual = re.sub(r"\btuan\s+roi\b", lambda m: " " * len(m[0]), text)
    if re.search(r"\b(?:khong|chua|chang|ko|dung|khoi|neu|hoac|hay|va|cung|roi|lan luot|tuong ung|moi|tung|theo|nhom|chi nhanh|kem|so tien|so no|bao nhieu|bn|bnhiu|tong|trung binh|binh quan|gia tri|chi can|chi lay|bang|cot|so voi|chenh lech|phan tram|ty le|dong hang|bang nhau|cum|ghi lai|ghi chu|chu thich|nhac den|noi den|tieu de|ngoai|tru|so dien thoai|dien thoai|dia chi|email|xep hang|vi tri|cho biet|hien thi|lay)\b|\bthu\s+[0-9]+\b|\btra ve\s+(?:doanh thu|so luong|tien|gia tri|con so|so lieu)\b|%|[,;:\n]|[?.](?=\s*\S)", residual):
        return None
    if any(q.start() < span.end() and span.start() < q.end()
            for q in re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', question) for span in proof):
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if names is None or not isinstance(getattr(names, "pairs", None), dict) \
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys() \
            or not isinstance(getattr(names, "staff_aliases", None), dict) \
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ("ckeys", "pmc")) \
            or role not in (profile.get("fields") or []) or not names.pairs.get(role) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return None
    labels = {_cn(label) if field == "customer" else label for field, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases) for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and any(match.start() < span.end() and span.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", text) for span in proof):
            return None
    return n, proof


def _colloquial_order_count_spans(question, text, profile, names):
    """Bind explicit count nouns only when source identities cannot explain them."""
    count = r"(?:bao nhieu|bnhiu|may|so(?: luong)?|tong(?: cong)?(?: so)?)"
    matches = list(re.finditer(r"\b" + count + r"\s+(?:dh|o\s+do)\b", text))
    if len(matches) != 1:
        return None
    row = matches[0]
    # These new spellings establish no status, delivery, ratio or discourse scope.
    if re.search(r"\b(?:khong|chua|chang|ko|dung|khoi|neu|hoac|hay|va|cung|roi|lan luot|tuong ung|moi|tung|theo|nhom|huy|tra lai|dang giao|giao|van chuyen|dot|luot|trung binh|binh quan|phan tram|ty le|cum|ghi lai|ghi chu|chu thich|nhac den|noi den|tieu de|bao cao|kiem tra)\b|%|[;\n]|[?.](?![0-9])(?=\s*\S)", text):
        return None
    if re.search(r"\b(?:ai|nao|gi|tai sao|vi sao|ky hieu|ma so|so hieu)\b", text):
        return None
    if not (re.match(r"\s*(?:tinh|dem|cho biet)\b", text) or question.rstrip().endswith("?")):
        return None
    if any(q.start() < row.end() and row.start() < q.end()
            for q in re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', question)):
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if names is None or not isinstance(getattr(names, "pairs", None), dict) \
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys() \
            or not isinstance(getattr(names, "staff_aliases", None), dict) \
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ("ckeys", "pmc")) \
            or "order_count" not in (profile.get("measures") or []) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") for b in bindings) \
            or not any("order_id" in b.get("roles", {}).values() for b in bindings):
        return None
    labels = {_cn(label) if role == "customer" else label for role, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases)
                  for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    # NameIndex ignores punctuation during lookup. Replace it one character at
    # a time here so a full SKU alias can overlap the original count span.
    identity_text = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and any(match.start() < row.end() and row.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", identity_text)):
            return None
    # Model lookup additionally ignores spaces between letters and digits.
    from src.plan.model_identity import model_key
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(re.escape(char) for char in key)
        if key and any(match.start() < row.end() and row.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", model_text)):
            return None
    return matches


def _closed_order_sources(names, profile, measure, field=None):
    from src.plan.names import RAW
    if (names is None or measure not in (profile.get("measures") or ()) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources")
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))):
        return []
    bindings = profile.get("source_bindings") or []
    if any(not isinstance(b, dict) or not isinstance(b.get("roles"), dict) or not b.get("source_identities")
           or any(not isinstance(s, dict) or any(not isinstance(s.get(k), str) or not s[k]
                  for k in ("declared", "extracted", "identity", "transform")) for s in b["source_identities"])
           for b in bindings):
        return []
    required = {"order_id", "ordered_at"} | ({field} if field else set())
    return [(i, b) for i, b in enumerate(bindings) if required <= set(b["roles"].values())
            and (measure != "revenue" or {"amount", "order_total", "order_gross"} & set(b["roles"].values()))]


def _request_identity_collision(question, names, excluded=None):
    from src.plan.names import NameIndex
    from src.plan.semantic import _cn
    from src.plan.scope import _matches
    from src.plan.model_identity import model_key
    literals = [(_cn(label) if role == "customer" else label, key)
                for role, pairs in names.pairs.items() if role != excluded
                for label, key in pairs if isinstance(label, str) and label]
    literals.extend((_cn(key), key) for key in names.ckeys)
    literals.extend((label, label) for values in (names.pmc, names.staff_aliases) for label in values)
    if _matches(question, "literal", NameIndex({"literal": literals}, set(), set())):
        return True
    text = strip_accents(question).lower()
    return any(key and re.search(r"(?<!\w)" + r"[\W_]*".join(map(re.escape, key)) + r"(?!\w)", text)
               for label, _ in names.pairs["model"] if (key := model_key(label)))


def _closed_order_count_evidence(question, names, profile, base):
    """One scalar count; decode only count/time tokens and retain original quotes."""
    from src.normalizer.vn_text import LEXICON, telex_decode
    if not isinstance(question, str):
        return None
    sources = _closed_order_sources(names, profile, "order_count")
    text = strip_accents(question).lower()
    if (not sources or len(text) != len(question) or any(c in question for c in "\r\n;\"'“”‘’`")
            or re.search(r"\b(?:đừng|chớ)\b", question.lower())):
        return None
    period = deepcopy(base["fields"]["period"])
    spans = period["evidence"] if period["state"] == "known" and "period" not in period["value"] else []
    aliases = [(m, LEXICON[m[0]][0]) for m in re.finditer(r"\b\w+\b", text)
               if m[0] in LEXICON and len(LEXICON[m[0]]) == 1 and LEXICON[m[0]][0] in {"hôm qua", "hôm nay"}]
    if len(spans) + len(aliases) != 1:
        return None
    canonical = question
    if aliases:
        match, reading = aliases[0]
        spans = [{"source": "question", "start": match.start(), "end": match.end(), "text": question[match.start():match.end()]}]
        period = {"state": "known", "value": {"kind": "yesterday" if reading == "hôm qua" else "today"}, "evidence": spans}
        canonical = question[:match.start()] + reading + question[match.end():]
    span, = spans
    remaining = " ".join((text[:span["start"]] + " " + text[span["end"]:]).split()).strip(" ,")
    raw = " ".join((question[:span["start"]] + " " + question[span["end"]:]).lower().split()).strip(" ,")
    # Folding may locate the grammar, but an explicitly different accented word
    # cannot own a count/command token (for example, a night is not a request to count).
    spellings = {"so": "số", "don": "đơn", "co": "có", "tinh": "tính", "dem": "đếm", "biet": "biết",
                 "tong": "tổng", "cong": "cộng", "nhieu": "nhiêu", "may": "mấy", "la": "là"}
    if any(word != strip_accents(word) and word != spellings.get(strip_accents(word))
           for word in re.findall(r"\b\w+\b", raw)):
        return None
    words = re.findall(r"\b[a-z]+\b", remaining)
    choices = lambda values: "(?:" + "|".join(map(re.escape, sorted(values, key=lambda v: (-len(v), v)))) + ")"
    counts = {"so", "bao nhieu", "bnhiu", "may", "nhieu"} | {w for w in words if telex_decode(w) == "số"}
    nouns = {"bill", "don"} | {w for w in words if telex_decode(w) == "đơn"}
    exists = {"co"} | {w for w in words if telex_decode(w) == "có"}
    match = re.fullmatch(r"(?:(?P<command>tinh|dem|cho biet) )?(?:" + choices(exists) + r" )?"
        r"(?:(?:tong(?: cong)?) )?(?P<count>" + choices(counts) + r") (?P<noun>" + choices(nouns) + r")"
        r"(?: (?P<ask>(?:la )?(?:bao nhieu|bnhiu|bn|nhieu)))?\s*[?.!]?", remaining)
    if not match or not (match["noun"] == "bill" or match["noun"] != "don" or match["count"] not in {"so", "bao nhieu", "bnhiu", "may", "nhieu"}):
        return None
    if match["count"] == "nhieu" and "nhiêu" not in question.lower() and not match["ask"]:
        return None
    if not (match["command"] or match["ask"] or match["count"] in {"bao nhieu", "bnhiu", "may", "nhieu"}):
        return None
    for word in words:
        reading = telex_decode(word)
        if reading in {"số", "đơn", "có"}:
            canonical = re.sub(r"(?<!\w)" + re.escape(word) + r"(?!\w)", reading, canonical, flags=re.I)
    if _request_identity_collision(question, names) or _request_identity_collision(canonical, names):
        return None
    proof = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": s}
                 for i, b in sources for s in b["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": proof}
    return {"measure": entry("order_count"), "period": period, "grouping": entry(None), "operation": entry("aggregate"),
            "output": entry({"type": "number", "output": "scalar"}), "predicates": {**entry([]), "exact": True}}


def _relative_month_spans(question, text, profile, names):
    """Prove only an explicit temporal use of the short relative month phrase."""
    matches = list(re.finditer(r"\bth[ \t]+nay\b", text))
    if len(matches) != 1:
        return None
    row = matches[0]
    before = text[:row.start()]
    if not (re.fullmatch(r"\s*(?:trong\s+)?", before)
            or re.search(r"\b(?:trong|vao|doanh thu|so don(?: hang)?)\s+$", before)):
        return None
    if not re.search(r"\b(?:doanh thu|ban|mua|tra no|thu no|so don(?: hang)?|ton kho|nhap|xuat|sua|hoa hong)\b", text):
        return None
    if "," in before + re.sub(r"^\s*,", "", text[row.end():], count=1):
        return None
    if re.match(r"\s*(?:[,:/\-–—]\s*)?(?:\(|\[)?\s*\d{4}\b", text[row.end():]):
        return None
    # The new abbreviation does not establish discourse, interval or fiscal scope.
    if re.search(r"\b(?:khong|chua|chang|ko|dung|khoi|neu|hoac|hay|va|lan luot|tuong ung|tu|den|toi|so voi|cum|ghi chu|chu thich|ky hieu|ma|ten|nhac den|noi den|tieu de|bao cao|kiem tra|nghia|viet tat|la ai|la gi|tai chinh|tai khoa|nien do|fiscal|ngan sach|chu ky|ke toan|quy uoc|lich)\b|[;\n]|[?.](?![0-9])(?=\s*\S)", text):
        return None
    residual = text[:row.start()] + " " * len(row[0]) + text[row.end():]
    if re.search(r"\b(?:thang|quy|nam|ngay|tuan|hom|hnay|tet|th|ytd)\b|\b(?:t|q)\s*\d|\d\s*[/\-]\s*\d", residual):
        return None
    if not (question.rstrip().endswith("?") or re.match(r"\s*(?:tinh|dem|cho biet|xem)\b", text)):
        return None
    if any(match.start() < row.end() and row.start() < match.end() for match in re.finditer(
            r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'|‘[^’\n]*’|`[^`\n]*`|«[^»\n]*»', question)):
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if names is None or not isinstance(getattr(names, "pairs", None), dict) \
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys() \
            or not isinstance(getattr(names, "staff_aliases", None), dict) \
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ("ckeys", "pmc")) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") for b in bindings):
        return None
    labels = {_cn(label) if role == "customer" else label for role, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases)
                  for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    identity_text = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and any(match.start() < row.end() and row.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", identity_text)):
            return None
    from src.plan.model_identity import model_key
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(re.escape(char) for char in key)
        if key and any(match.start() < row.end() and row.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", model_text)):
            return None
    return matches


def _counted_group_output(question, text, profile, names, period_entry):
    """A single cardinal group request; unavailable or ambiguous sources stay unknown."""
    count = r"(?:bao nhieu|bnhiu|may|so(?: luong)?|tong(?: cong)?(?: so)?)"
    noun = r"(khach(?: hang)?|ngay|mat hang|san pham)"
    counts = list(re.finditer(r"\b" + count + r"\s+" + noun + r"\b", text))
    counts += list(re.finditer(r"\bdem\s+" + noun + r"\b", text))
    if len(counts) != 1:
        return None
    row = counts[0]
    role = "customer" if row[1].startswith("khach") else "day" if row[1] == "ngay" else "item"
    patterns = {
        "customer": (r"\b(?:con (?:cong )?no|chua tra het no|thieu tien)\b", "debt_left", {"customer_id", "customer_name", "customer_phone"}),
        "day": (r"\b(?P<day_metric>doanh thu|dthu)\b(?:\s+(?:dat\s+)?(?:tu|tren|hon|duoi|it nhat|lon hon|nho hon)\s+"
                r"|\s*(?:dat\b\s*)?(?P<day_symbol>>=|<=|[≥≤<>])\s*)[0-9]+(?:[.,][0-9]+)*"
                r"(?:\s*(?:dong|vnd|trieu|nghin|ngan|k|tr|d)\b)?(?:\s+tro\s+(?:len|xuong))?\b", "revenue", {"ordered_at"}),
        "item": (r"\b(?:het hang|dut hang|ton kho (?:bang )?0(?![0-9.,]))\b", "stock", {"item_id", "item_name"}),
    }
    pattern, measure, raw_roles = patterns[role]
    qualifiers = list(re.finditer(pattern, text))
    if len(qualifiers) != 1:
        return None
    qualifier = qualifiers[0]
    # The qualifier belongs to the counted group, not another subject in the clause.
    connectors = {"customer": "co|dang|con|van", "day": "co|dat", "item": "co|dang|con|bi"}
    if qualifier.start() >= row.end():
        bridge = re.compile(r"\s*(?:(?:" + connectors[role] + r")\s+){0,2}").fullmatch(text, row.end(), qualifier.start())
    elif role == "item" and qualifier.end() <= row.start():
        bridge = re.compile(r"\s*(?:co\s+)?").fullmatch(text, qualifier.end(), row.start())
    else:
        return None
    if bridge is None:
        return None
    proof = [row, qualifier] + ([bridge] if bridge[0].strip() else [])
    command = re.match(r"\s*(?:tinh(?!\s+(?:den|toi)\b)|dem|cho biet)\b", text)
    cardinal = re.search(r"\b(?:la\s+)?(?:bao nhieu|bnhiu|may)(?:\s+nguoi)?\s*[?.!]?\s*$", text)
    nominal = re.match(r"(?:so|tong)\b", row[0])
    if nominal and not (command or cardinal):
        return None
    query = command or (cardinal if nominal else None)
    if query and not (row.start() <= query.start() and query.end() <= row.end()):
        proof.append(query)
    new_day = role == "day" and (qualifier["day_metric"] == "dthu" or qualifier["day_symbol"] is not None)
    if new_day:
        # Only the new alias/operator family gains this proof. Explicitly different
        # accented grammar words cannot borrow the folded count/qualifier reading.
        raw = list(question.lower())
        for e in period_entry.get("evidence", []) if period_entry.get("state") == "known" else []:
            if e.get("source") == "question":
                start, end = e["start"], e["end"]
                raw[start:end] = " " * (end - start)
                proof.append(re.compile(re.escape(text[start:end])).match(text, start, end))
        canonical = set("số lượng tổng cộng nhiêu mấy đếm ngày có tính đến tới biết của cửa hàng còn đang vẫn đã bị là được với tại vào hết cuối tiệm đạt từ trên hơn dưới ít nhất lớn nhỏ đồng triệu nghìn ngàn đ trở lên xuống".split())
        if any(word != strip_accents(word) and word not in canonical for word in re.findall(r"[^\W\d_]+", "".join(raw))):
            return None
    # Only one positive request remains after its predicate and known time spans.
    # Unknown residue is not another inferred clause or a metalinguistic question.
    residual = list(text)
    for match in proof:
        residual[match.start():match.end()] = " " * len(match[0])
    if period_entry.get("state") == "known":
        for entry in period_entry.get("evidence", []):
            if entry.get("source") == "question":
                residual[entry["start"]:entry["end"]] = " " * (entry["end"] - entry["start"])
    for i in range(min(row.start(), qualifier.start())):
        if residual[i] == ",":
            residual[i] = " "
    remaining = "".join(residual).strip().rstrip("?.!").strip()
    neutral = r"(?:tinh\s+(?:den|toi)|cua\s+hang|co|con|dang|van|da|bi|la|duoc|cua|voi|tai|trong|vao|den|toi|het|cuoi|ngay|tiem|shop)"
    if remaining and not re.fullmatch(neutral + r"(?:\s+" + neutral + r")*", remaining):
        return None
    if any(match.start() < q.end() and q.start() < match.end()
           for q in re.finditer(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', question) for match in proof):
        return None
    return _counted_group_source(question, text, profile, names, role, measure, raw_roles, proof)


def _counted_group_source(question, text, profile, names, role, measure, raw_roles, proof):
    """Existing complete source inventory and literal-identity proof, shared by root counts."""
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if names is None or not isinstance(getattr(names, "pairs", None), dict) \
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys() \
            or not isinstance(getattr(names, "staff_aliases", None), dict) \
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ("ckeys", "pmc")) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources") \
            or measure not in (profile.get("measures") or []) \
            or role != "day" and role not in (profile.get("fields") or []):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") for b in bindings):
        return None
    sources = [(i, b) for i, b in enumerate(bindings) if raw_roles & set(b.get("roles", {}).values())]
    if not sources:
        return None
    labels = {_cn(label) if field == "customer" else label for field, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases)
                  for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    identity_text = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and any(match.start() < span.end() and span.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", identity_text) for span in proof):
            return None
    from src.plan.model_identity import model_key
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(re.escape(char) for char in key)
        if key and any(match.start() < span.end() and span.start() < match.end()
                for match in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", model_text) for span in proof):
            return None
    source_proof = [{"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                    for i, binding in sources for identity in binding["source_identities"]]
    return role, proof, source_proof



def _root_calendar_day_count(question, text, profile, names, period_entry):
    """Own a single root cardinal request; only its result grain is established."""
    if len(question) != len(text) or period_entry.get("state") != "known" \
            or period_entry.get("value", {}).get("kind") != "month":
        return None
    evidence = [e for e in period_entry.get("evidence", []) if e.get("source") == "question"]
    if len(evidence) != 1:
        return None
    period = evidence[0]
    # Reuse independently resolved temporal syntax and the existing sale predicate
    # vocabulary; no arbitrary prefix, subordinate text or trailing residue is erased.
    temporal = re.escape(text[period["start"]:period["end"]])
    frame = re.fullmatch(
        r"\s*co\s+(?:bao nhieu|may)\s+ngay\s+trong\s+" + temporal
        + r"\s+(?:cua hang|tiem|shop)\s+ban(?: ra)?(?: duoc| dc)?\s+"
          r"(?:tu|tren|hon|it nhat|lon hon)\s*([0-9]+(?:[.,][0-9]+)*)"
          r"\s*(?:dong|vnd|d)(?:\s+tro len)?\s*[?.!]?\s*", text)
    if not frame or not any(c in "123456789" for c in frame[1]):
        return None
    proof = _counted_group_source(question, text, profile, names, "day", "revenue", {"ordered_at"}, [frame])
    if not proof:
        return None
    return {"state": "known", "value": {"type": "number", "output": "count"}, "required_grouping": "day",
            "evidence": [{"source": "question", "start": frame.start(), "end": frame.end(),
                          "text": question[frame.start():frame.end()]}] + proof[2]}


def _modifier_word(word, canonical):
    """Read one original token, keeping explicit accents and ambiguous aliases literal."""
    from src.normalizer.vn_text import LEXICON, telex_decode
    raw = word.lower()
    if raw in {canonical, strip_accents(canonical)}:
        return True
    if raw != strip_accents(raw):
        return False
    readings = set(LEXICON.get(raw, ()))
    if decoded := telex_decode(raw):
        readings.add(decoded)
    return readings == {canonical}


def _modifier_name_spans(question, names, profile, start, end):
    """None is incomplete/ambiguous inventory; observed local names are not grammar."""
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    from src.plan.model_identity import model_key
    if (names is None or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))
            or profile.get("source_errors") or profile.get("unmatched_declared_sources")
            or not profile.get("source_bindings") or any(not b.get("source_identities") or not isinstance(b.get("roles"), dict) for b in profile["source_bindings"])):
        return None
    text = strip_accents(question).lower(); model_text = question.casefold()
    if len(text) != len(question) or len(model_text) != len(question):
        return None
    identity_text = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    labels = [(role, _cn(label) if role == "customer" else label, key)
              for role, pairs in names.pairs.items() for label, key in pairs if isinstance(label, str) and label]
    labels += [("customer", _cn(key), key) for key in names.ckeys]
    labels += [("payment_method", key, key) for key in names.pmc]
    labels += [("staff", key, key) for key in names.staff_aliases]
    matches, identities = [], set()
    for role, label, key in labels:
        literal = r"\s+".join(map(re.escape, fold(label).split()))
        for m in re.finditer(r"(?<!\w)" + literal + r"(?!\w)", identity_text) if literal else ():
            if m.start() < end and start < m.end() and entity_span_allowed(question, m.start(), m.end(), field=role, normalized=identity_text):
                matches.append(m.span()); identities.add((role, key))
    for label, key in names.pairs["model"]:
        if canonical := model_key(label):
            for m in re.finditer(r"(?<!\w)" + r"[\W_]*".join(map(re.escape, canonical)) + r"(?!\w)", model_text):
                if m.start() < end and start < m.end():
                    matches.append(m.span()); identities.add(("model", key))
    return None if len(identities) > 1 else matches


def _decoded_modifier_vetoes(question, names, profile):
    """Only withhold a shorter reading; never certify a decoded quarter or average."""
    text = strip_accents(question).lower(); vetoes = set()
    if len(text) != len(question):
        return vetoes
    months = list(re.finditer(r"(?<![\w/\-])(?:(thang\s+|th\s*|t\s*))?(0?[1-9]|1[0-2])(?:\s*[/\-]\s*|\s+nam\s+)(20\d{2}|\d{2})(?![\w/\-])", text))
    if len(months) == 1 and not months[0][1]:
        month = months[0]; prefix = re.search(r"\b([^\W\d_]+)[ \t]*$", question[:month.start()])
        if prefix and prefix[1].lower() not in {"quý", "quy", "q"} and _modifier_word(prefix[1], "quý"):
            # A name-like prefix still cannot independently own an uncued month.
            # Explicit month markers were already separated above.
            vetoes.add("period")
    heads = list(re.finditer(r"\bdoanh thu\b", text))
    if len(heads) == 1:
        head = heads[0]; phrase = re.match(r'''[ \t]+(?P<quote>["'“‘`«]?)([^\W\d_]+)[ \t]+([^\W\d_]+)[ \t]+([^\W\d_]+)[ \t]+([^\W\d_]+)\b''', question[head.end():])
        expected = ("bình", "quân", "mỗi", "đơn")
        words = phrase.groups()[1:] if phrase else ()
        if phrase and all(_modifier_word(raw, value) for raw, value in zip(words, expected)) \
                and any(raw.lower() not in {value, strip_accents(value)} for raw, value in zip(words, expected)):
            spans = _modifier_name_spans(question, names, profile, head.start(), head.end() + phrase.end())
            left, right = head.end() + phrase.start(2), head.end() + phrase.end(5)
            closing = {'"': '"', "'": "'", '“': '”', '‘': '’', '`': '`', '«': '»'}.get(phrase['quote'])
            quoted_name = closing and question[head.end()+phrase.end():].lstrip(' \t').startswith(closing)
            if not quoted_name or spans is None or (left, right) not in spans:
                vetoes.add("measure")
    return vetoes


def _workday_staff_grouping(question, names, profile, base):
    """Prove only the staff association of one explicit per-staff workdays ask."""
    text = strip_accents(question).lower()
    count = r"(?:bao nhieu|bnhiu|may|so (?:luong )?|tong (?:cong )?(?:so )?)"
    heads = list(re.finditer(r"\b(?:" + count + r"\s*ngay (?:lam viec|di lam)|lam (?:viec )?" + count + r"\s*ngay)\b", text))
    sep = r'''[ \t"'“”‘’`«»]+'''
    cues = list(re.finditer(r"\bcua" + sep + "tung" + sep + "(?:tho|nhan" + sep + r"vien)\b", text))
    if not heads or not cues:
        return None
    unknown = unknown_contract()["fields"]["grouping"]
    if len(text) != len(question):
        return unknown
    grouping = base["fields"]["grouping"]
    quotes = list(re.finditer(r'''"[^"\n]*"|“[^”\n]*”|'[^'\n]*'|‘[^’\n]*’|`[^`\n]*`|«[^»\n]*»''', question))
    independent = grouping["state"] == "known" and all(
        e["source"] != "question" or all(e["end"] <= span.start() or span.end() <= e["start"] for span in heads + cues)
        for e in grouping["evidence"])
    if independent and all(any(q.start() <= span.start() and span.end() <= q.end() for q in quotes) for span in heads + cues):
        return deepcopy(grouping)
    if len(heads) != 1 or len(cues) != 1:
        return unknown
    head, cue = heads[0], cues[0]
    quoted = any(q.start() < span.end() and span.start() < q.end() for q in quotes for span in (head, cue))
    collisions = _modifier_name_spans(question, names, profile, head.start(), cue.end()) \
        if isinstance(getattr(names, "pairs", None), dict) else None
    note = re.search(r"(?:^|[?.!;\n])[^?.!;\n]*\b(?:cum|ghi chu|chu thich|tieu de|nhac den|noi den|giai thich|luu y)\b[^?.!;\n]*$", text[:head.start()])
    # A quoted/source-owned operand or note cannot erase another grouping proof.
    if independent and (quoted or collisions or note):
        return deepcopy(grouping)
    measure = base["fields"]["measure"]
    if measure["state"] != "known" or measure["value"] != "active_days" or len(measure["evidence"]) != 1 \
            or (measure["evidence"][0].get("start"), measure["evidence"][0].get("end")) != head.span() \
            or not re.fullmatch(r"[ \t]+", text[head.end():cue.start()]) or quoted or note \
            or not re.fullmatch(r"cua[ \t]+tung[ \t]+(?:tho|nhan[ \t]+vien)", cue[0]):
        return unknown
    if not isinstance(getattr(names, "pairs", None), dict) or "staff" not in (profile.get("fields") or ()):
        return unknown
    sources = _closed_order_sources(names, profile, "active_days", "staff")
    if not sources:
        return unknown
    if collisions is None or collisions:
        return unknown
    remaining, original = list(text), list(question)
    spans = [(head.start(), cue.end())]
    for field in ("period", "output"):
        if base["fields"][field]["state"] == "known":
            spans.extend((e["start"], e["end"]) for e in base["fields"][field]["evidence"] if e["source"] == "question")
    for start, end in spans:
        remaining[start:end] = " " * (end - start); original[start:end] = " " * (end - start)
    if not re.fullmatch(r"\s*(?:(?:cho biet|tinh|dem)\s*)?(?:co\s*)?(?:trong\s*)?[,\s]*(?:la bao nhieu)?\s*[?.!]?\s*", "".join(remaining)):
        return unknown
    spellings = {strip_accents(w): w for w in "bao nhiêu bnhiu mấy số lượng tổng cộng ngày làm việc đi của từng thợ nhân viên cho biết tính đếm trong có là".split()}
    words = re.findall(r"[^\W\d_]+", (question[head.start():cue.end()] + " " + "".join(original)).lower())
    if any(word not in {strip_accents(word), spellings.get(strip_accents(word))} for word in words):
        return unknown
    proof = [{"source": "question", "start": head.start(), "end": cue.end(), "text": question[head.start():cue.end()]}]
    proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": s}
                 for i, binding in sources for s in binding["source_identities"])
    return {"state": "known", "value": "staff", "evidence": proof}


def _question_semantics(question, profile=None, *, names=None):
    """Small explicit language contracts; ambiguity leaves each field unknown.

    These are independent question facts, never model-produced interpretations.
    Exact offsets are retained; unusual Unicode normalization stays unknown.
    """
    result = unknown_contract()
    text = strip_accents(question).lower()
    # Opposite directions ask for one signed change, rather than alternative metrics.
    ambiguity = re.sub(r"\b(?:tang|cao|nhieu|hon) hay (?:giam|thap|it|kem)\b", "", text)
    if len(text) != len(question) or re.search(r"\b(?:khong can|khong hoi|bo qua|hoac|hay|lan luot|tuong ung)\b", ambiguity):
        return result

    def set_field(field, value, matches):
        result["fields"][field] = {"state": "known", "value": value, "evidence": [
            {"source": "question", "start": m.start(), "end": m.end(), "text": question[m.start():m.end()]} for m in matches]}

    metrics = []
    count = r"(?:bao nhieu|bnhiu|may|so (?:luong )?|tong (?:cong )?(?:so )?)"
    order = r"(?:don(?: hang)?|hoa don)"
    colloquial_orders = _colloquial_order_count_spans(question, text, profile or {}, names)
    threshold_order = r"(?:" + order + r"|dh|o\s+do)" if colloquial_orders else order
    negated = re.search(r"\b(?:khong|chua|chang|ko)\b", text)
    for value, pattern in (("revenue", r"\bdoanh thu\b"), ("qty", r"\bso luong (?:da )?ban\b"),
                           ("order_count", r"\b" + count + r"\s*" + order + r"\b"),
                           ("active_days", r"\b(?:" + count + r"\s*ngay (?:lam viec|di lam)|lam (?:viec )?" + count + r"\s*ngay)\b")):
        matches = list(re.finditer(pattern, text))
        if value == "revenue":
            # In "how many orders with revenue >= X", revenue is a filter attribute.
            matches = [m for m in matches if not (
                re.search(r"\b" + threshold_order + r"(?: (?:co|voi))?\s*$", text[:m.start()])
                and re.match(r"\s*(?:tu|tren|duoi|it nhat|toi da|lon hon|nho hon|[<>])", text[m.end():]))]
            if re.search(r"\b" + count + r"\s*(?:ngay|bua|tuan|thang|khach hang|mat hang|nhan vien)\b", text):
                matches = []  # The requested output counts groups, not their money.
        if matches:
            metrics.append((value, matches))
    if colloquial_orders:
        metrics.append(("order_count", colloquial_orders))
    diligence = re.search(r"\b(?:nhan vien|tho)\b.*?\bcham chi nhat\b", text)
    if diligence:
        metrics.append(("active_days", [diligence]))
    ticket = re.search(r"\b" + count + r"\s*(?:phieu|luot)(?: sua(?: xe)?)?\b", text)
    if ticket and not re.search(r"\b(?:nhap|xuat|thu|chi|kho|khach|bao hanh)\b", text) \
            and ((profile or {}).get("ticket_ledger") or re.search(r"\b(?:phieu|luot) sua(?: xe)?\b", text)):
        metrics.append(("order_count", [ticket]))
    repeated = re.search(r"\b" + count + r"\s*(?:chiec )?(?:bien so|xe)\b.*?\b(?:it nhat|tu) (?:2|hai) (?:lan|phieu)\b", text)
    paid = re.search(r"\b(?:thu tien|tra tien)\b", text)
    if repeated and ((profile or {}).get("ticket_ledger") or paid) \
            and not re.search(r"\b(?:bao hanh|doanh thu|so luong ban)\b", text):
        metrics = [("repeat_plates", [repeated])]
    spending = re.search(r"\b(?:nhap|cat) hang\b", text)
    if spending and re.search(r"\b(?:tien|dong)\b", text) and not re.search(
            r"\b(?:trung binh|binh quan|moi|tung|va|so voi|chenh|ton kho|gia nhap|gia von)\b|%", text):
        metrics.append(("import_total", [spending]))
    sale_units = r"ly|dia|lon|noi|chai|goi|vien|cai|hop|thung|binh|cuon|kg|lit"
    units = list(re.finditer(r"\b(?:bao nhieu|bnhiu|may|bn) (" + sale_units + r")\b", text))
    abbreviated_unit = len(units) == 1 and text[units[0].start():units[0].start() + 3] == "bn "
    unit_list = abbreviated_unit and re.search(
        r"\b(?:" + sale_units + r")\s*[,;/]\s*(?:(?:bao nhieu|bnhiu|may|bn) )?(?:" + sale_units + r")\b", text)
    # The short abbreviation can be a source identity; a missing index cannot disambiguate it.
    unit_identity_overlap = abbreviated_unit and (names is None or any(
        match.start() < units[0].end() and units[0].start() < match.end()
        for pairs in names.pairs.values() for label, _ in pairs if isinstance(label, str) and label
        for match in re.finditer(r"(?<!\w)" + re.escape(label) + r"(?!\w)", question, re.IGNORECASE)))
    quantity_source = ("qty" in ((profile or {}).get("measures") or ()) and not
                       ((profile or {}).get("source_errors") or (profile or {}).get("unmatched_declared_sources")))
    if len(units) == 1 and not unit_list and not unit_identity_overlap and quantity_source and not negated and re.search(r"\bban(?: ra)?(?: duoc| dc)?\b", text) \
            and not re.search(r"\b(?:nhap|va|so voi|moi|tung|tru)\b", text):
        unit = units[0]
        set_field("unit", question[unit.start(1):unit.end(1)], [unit])
        result["fields"]["unit"]["argument"] = "base_unit"
        metrics.append(("qty", [unit]))
    if (diligence or repeated) and re.search(r"\bva\b", text):
        metrics = []
    if len({value for value, _ in metrics}) == 1 and len(metrics) > 1:
        metrics = [(metrics[0][0], [m for _, matches in metrics for m in matches])]
    modifiers = re.search(r"\b(?:trung binh|binh quan|thuan|loi nhuan|gia von|nhap|ton kho|ty le huy|chia cho|ban chiu|phai tra|den han|tra gop|moi (?:don|hoa don|phieu|san pham|mat hang|don vi))\b", text)
    status_scope = re.search(r"\b(?:huy|tra lai|dang giao)\b", text)
    if len(metrics) == 1 and (not modifiers or metrics[0][0] == "import_total") and not negated and not (metrics[0][0] == "order_count" and status_scope):
        set_field("measure", *metrics[0])
    table = re.search(r"\b(?:lap|tra ve) bang\b", text)
    listing = re.search(r"\b(?:liet ke|tra ve) danh sach\b", text)
    amount_columns = _amount_column_spans(question, text, profile or {}, names)
    if amount_columns:
        set_field("output", {"type": "table", "output": "table"}, amount_columns)
    elif table and not listing:
        set_field("output", {"type": "table", "output": "table"}, [table])
    elif listing and not table:
        set_field("output", {"type": "list"}, [listing])
    else:
        scalar = re.search(r"\btong (?:doanh thu|so luong (?:da )?ban)\b.*\bla bao nhieu\b", text)
        if scalar and not re.search(r"\b(?:theo|tung|so voi|danh sach|bang|phan tram|ty trong)\b", text):
            set_field("output", {"type": "number", "output": "scalar"}, [scalar])
    percent = re.search(r"\b(?:bao nhieu|bnhiu|may)\s*(?:%|phan tram\b)", text)
    if percent and not negated and not table and not listing and not re.search(
            r"\b(?:moi|tung|danh sach|bang)\b", text):
        set_field("output", {"type": "percent"}, [percent])
    all_staff = re.search(r"\b(?:moi|tat ca(?: cac)?|toan bo(?: cac)?) (?:tho|nhan vien)\b", text)
    commission = re.search(r"\bhoa hong\b", text)
    if all_staff and commission and re.search(r"\bbang\b", text) and not negated \
            and not re.search(r"\btop\b|\b\d+ (?:tho|nhan vien)\b", text):
        set_field("output", {"type": "table", "output": "table", "k": None}, [all_staff, commission])
    winner = re.search(r"\b(?:ai|(?:khach(?: hang)?|nhan vien|tho|mat hang|san pham) nao)\b.*?\bnhat\b", text)
    multiple = re.search(r"\b(?:top|nhung|cac|va|danh sach|bang)\b|\b\d+ (?:khach|nhan vien|tho|mat hang|san pham)\b", text)
    if winner and not multiple and not negated and not percent:
        set_field("output", {"type": "string", "output": "key", "k": 1}, [winner])
    groups = []
    for value, phrase in (("item", "mat hang"), ("staff", "nhan vien"), ("customer", "khach hang"),
                          ("day", "ngay"), ("month", "thang")):
        m = re.search(r"\btheo tung " + phrase + r"\b", text)
        if m:
            groups.append((value, m))
    if len(groups) == 1:
        set_field("grouping", groups[0][0], [groups[0][1]])
    found = []
    for kind, phrase in (("this_month", "thang nay"), ("last_month", "thang truoc"),
                         ("this_week", "tuan nay"), ("last_week", "tuan truoc"),
                         ("today", "hom nay"), ("yesterday", "hom qua")):
        found.extend((m, {"kind": kind}) for m in re.finditer(r"\b" + phrase + r"\b", text))
    for m in re.finditer(r"(?<![\w/\-])(?:(thang\s+|th\s*|t\s*))?(0?[1-9]|1[0-2])(?:\s*[/\-]\s*|\s+nam\s+)(20\d{2}|\d{2})(?![\w/\-])", text):
        # A day prefix or a short m/d without a month marker is ambiguous.
        if re.search(r"\b(?:ngay|quy|q)\s*$", text[:m.start()]) or not m[1] and len(m[3]) == 2 and int(m[3]) <= 12:
            continue
        year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        found.append((m, {"kind": "month", "month": f"{year:04}-{int(m[2]):02}"}))
    for m in re.finditer(r"\b(?:quy\s*|q\s*)([1-4])(?:\s*[/\-]\s*|\s+nam\s+)(20\d{2}|\d{2})(?![\w/\-])", text):
        year = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
        found.append((m, {"kind": "quarter", "q": int(m[1]), "year": year}))
    for pattern, iso_order in ((r"(?<![\w/\-])(\d{1,2})/(\d{1,2})/(20\d{2})(?![\w/\-])", False),
                               (r"(?<![\w/\-])(20\d{2})-(\d{2})-(\d{2})(?![\w/\-])", True)):
        for m in re.finditer(pattern, text):
            year, month, day = (int(m[1]), int(m[2]), int(m[3])) if iso_order else (int(m[3]), int(m[2]), int(m[1]))
            value = {"kind": "day", "date": f"{year:04}-{month:02}-{day:02}"}
            if _valid_value("period", value):
                found.append((m, value))
    found.sort(key=lambda pair: pair[0].start())
    # A named period after from/to is an interval boundary, not the whole scope.
    if any(re.search(r"\b(?:tu|den|toi)(?:\s+(?:dau|cuoi|het|ngay)){0,3}\s+$", text[:m.start()])
            or re.search(r"\bket thuc(?:\s+(?:o|vao))?\s+$", text[:m.start()]) for m, _ in found) \
            or re.search(r"\b(?:doi|thay doi|tang|giam) gia\b", text) \
            or re.search(r"\b(?:dau nam|nam nay|\d+ ngay (?:gan nhat|vua qua|qua)|thang sau|tuan sau|(?:den|toi|het) (?:het )?hnay)\b", text) \
            or len(list(re.finditer(r"\b(?:thang\s+|th\s*|t\s*)(?:0?[1-9]|1[0-2])\b", text))) > len(found):
        found = []
    if len(found) == 1 and not re.search(r"\b(?:so voi|nam truoc|nam sau)\b", text):
        set_field("period", found[0][1], [found[0][0]])
    elif len(found) == 2 and re.fullmatch(r"\s+so voi\s+", text[found[0][0].end():found[1][0].start()]):
        current, prior = found[0][1], found[1][1]
        anchored = current.get("kind") == "month" and prior == {"kind": "last_month"}
        # A bare prior month follows the requested month; another clause or an
        # explicit execution-time frame does not establish that ownership.
        ambiguous = re.search(r'''["“”‘’'`«»;\n]|[?.!](?=\s*\S)|\b(?:hien tai|thoi diem|ngay|hom|hnay|nay|dong thoi|sau do)\b''', text)
        if not anchored or not ambiguous:
            set_field("period", {"period": current, "vs": "previous" if anchored else prior}, [m for m, _ in found])
        diff = re.search(r"\bchenh lech bao nhieu\b", text)
        if diff and not re.search(r"\b(?:phan tram|%)", text):
            set_field("operation", "diff", [diff])
    if not found and result["fields"]["period"]["state"] == "unknown":
        relative_month = _relative_month_spans(question, text, profile or {}, names)
        if relative_month:
            set_field("period", {"kind": "this_month"}, relative_month)
    unit = re.search(r"\bquy doi sang don vi (kg|g|lit|ml|ly|cai|hop|thung|vien|chai)\b", text)
    if unit:
        set_field("unit", unit[1], [unit])
    status = re.search(r"\bchi tinh don da hoan thanh\b", text)
    if status:
        set_field("predicates", [{"field": "status", "value": "completed"}], [status])
    denominator = re.search(r"\bchiem bao nhieu phan tram (?:tren )?tong doanh thu(?:[?.]|$)", text)
    if denominator:
        set_field("comparison", {"kind": "share", "denom_where": []}, [denominator])
    if result["fields"]["output"]["state"] == "unknown":
        top_n = _top_n_output(question, text, profile or {}, names)
        if top_n:
            n, proof = top_n
            set_field("output", {"type": "list", "output": "key", "k": n}, proof)
    if result["fields"]["output"]["state"] == "unknown":
        counted = _counted_group_output(question, text, profile or {}, names, result["fields"]["period"])
        if counted:
            role, proof, source_proof = counted
            grouping = result["fields"]["grouping"]
            if grouping["state"] == "unknown" or grouping["value"] == role:
                set_field("output", {"type": "number", "output": "count"}, proof)
                result["fields"]["output"]["evidence"].extend(source_proof)
                if grouping["state"] == "unknown":
                    set_field("grouping", role, proof)
                    result["fields"]["grouping"]["evidence"].extend(source_proof)
    if result["fields"]["output"]["state"] == "unknown":
        root_count = _root_calendar_day_count(question, text, profile or {}, names, result["fields"]["period"])
        if root_count:
            result["fields"]["output"] = root_count
    for field in _decoded_modifier_vetoes(question, names, profile or {}):
        result["fields"][field] = unknown_contract()["fields"][field]
    workdays = _workday_staff_grouping(question, names, profile or {}, result)
    if workdays is not None:
        result["fields"]["grouping"] = workdays
    return result


def _quantity_unit_source(question, names, profile, text):
    """Share the existing complete unit-domain and literal-identity proof."""
    from src.plan.names import RAW
    domain = getattr(names, "quantity_unit_roles", None)
    if (names is None or not isinstance(getattr(names, "pairs", None), dict)
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))
            or "qty" not in (profile.get("measures") or ()) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources") or not isinstance(domain, dict)
            or domain.get("complete") is not True
            or any(not isinstance(domain.get(key), dict) for key in ("base", "native", "declared"))):
        return None
    if any(not isinstance(unit, str) or not unit or not isinstance(items, set) or not items
           or any(not isinstance(item, str) or not item for item in items)
           for key in ("base", "native", "declared") for unit, items in domain[key].items()):
        return None
    members = set().union(*domain["base"].values())
    native = set().union(*domain["native"].values())
    declared = set().union(*domain["declared"].values())
    if not members or sum(map(len, domain["base"].values())) != len(members) or native != members or declared - members:
        return None
    bindings = profile.get("source_bindings") or []
    if not isinstance(bindings, list) or any(not isinstance(b, dict) or not isinstance(b.get("roles"), dict)
                                           or not b["roles"] for b in bindings):
        return None
    catalogs = [(i, b) for i, b in enumerate(bindings)
                if {"unit", "base_unit"} & set(b.get("roles", {}).values())
                and {"item_id", "item_name"} & set(b.get("roles", {}).values())
                and not {"order_id", "qty", "import_id"} & set(b.get("roles", {}).values())]
    if not catalogs or any(not b.get("source_identities") for b in bindings):
        return None
    # Literal names/codes/aliases use the same punctuation/accent treatment as lookup.
    from src.plan.semantic import _cn
    labels = {_cn(label) if role == "customer" else label for role, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, getattr(names, "staff_aliases", {}))
                  for label in values if isinstance(label, str) and label)
    identity_text = "".join(c if c.isalnum() or c.isspace() else " " for c in text)
    for label in labels:
        literal = r"\s+".join(re.escape(word) for word in fold(label).split())
        if literal and re.search(r"(?<!\w)" + literal + r"(?!\w)", identity_text):
            return None
    from src.plan.model_identity import model_key
    model_text = question.casefold()
    if len(model_text) != len(question):
        return None
    if any(model_key(label) and re.search(r"(?<!\w)" + r"[\W_]*".join(re.escape(c) for c in model_key(label)) + r"(?!\w)", model_text)
           for label, _ in names.pairs["model"]):
        return None
    return domain, catalogs


def _mtd_comparison_evidence(question, names, profile, base, calendar, as_of):
    """One closed revenue MTD versus prior-month-prefix request, never an answer proof."""
    if re.search(r'(?<!\w)chớ(?!\w)', question, re.IGNORECASE):
        return None
    text = strip_accents(question).lower()
    if (len(text) != len(question) or as_of is None or names is None
            or not isinstance(getattr(names, 'pairs', None), dict)
            or base['fields']['measure']['value'] != 'revenue'
            or base['fields']['output']['value'] != {'type': 'percent'}
            or 'revenue' not in (profile.get('measures') or ()) or profile.get('source_errors')
            or profile.get('unmatched_declared_sources')):
        return None
    if re.search(r'''["“”‘’'`«»]|\b(?:khong|chua|chang|ko|dung|khoi|neu|hoac|va|nhung|ghi chu)\b|[;\n]|[?.](?=\s*\S)''', text):
        return None
    patterns = [r'\btu dau thang nay den(?: het)? (?:ngay hom nay|hom nay|hnay|bua nay)\b',
                r'\bcung ky(?: cua)? thang (?:truoc|roi)\b', r'\b(?:doanh thu|dthu)\b',
                r'\b(?:tang (?:hay )?giam|hon (?:hay )?kem|thay doi)\b',
                r'\b(?:bao nhieu|may|nhieu|bnhiu)\s*(?:%|phan tram)(?!\w)']
    groups = [list(re.finditer(pattern, text)) for pattern in patterns]
    if any(len(group) != 1 for group in groups):
        return None
    spans = [group[0] for group in groups]
    current, prior, metric, change, _ = spans
    links = list(re.finditer(r'\bso voi\b', text))
    if prior.start() < current.start():
        if (len(links) != 1 or links[0].end() > prior.start()
                or text[links[0].end():prior.start()].strip()
                or not prior.end() <= metric.start() < metric.end() <= current.start()):
            return None
    elif links:
        if len(links) != 1 or not current.end() <= links[0].start() < links[0].end() <= prior.start():
            return None
    elif not (change[0] in {'hon hay kem', 'hon kem'}
              and current.end() <= change.start() < change.end() <= prior.start()):
        return None
    residual = list(text)
    request_prefix = re.match(r'^\s*xem\s+giup\s+', text)
    if request_prefix:
        residual[:request_prefix.end()] = ' ' * request_prefix.end()
    for match in spans:
        residual[match.start():match.end()] = ' ' * len(match[0])
    residual = re.sub(r'\b(?:so|voi|tinh|cho|minh|hoi|cua|hang|toan|tiem|shop|quan|la|co|duoc|cac|ngay|nhi|ha|vay|a|nhe)\b', '', ''.join(residual))
    if re.search(r'[^\s,?.!:]', residual):
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    from src.plan.model_identity import model_key
    if (not (set(RAW) | {'item', 'customer', 'job', 'payment_method'}) <= names.pairs.keys()
            or not isinstance(getattr(names, 'staff_aliases', None), dict)
            or any(not isinstance(getattr(names, attr, None), (set, list, tuple)) for attr in ('ckeys', 'pmc'))):
        return None
    labels = {_cn(label) if role == 'customer' else label for role, pairs in names.pairs.items()
              for label, _ in pairs if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases)
                  for label in values if isinstance(label, str) and label)
    labels.update(_cn(key) for key in names.ckeys if isinstance(key, str))
    identity_text = ''.join(c if c.isalnum() or c.isspace() else ' ' for c in text)
    for label in labels:
        literal = r'\s+'.join(map(re.escape, fold(label).split()))
        if literal and re.search(r'(?<!\w)' + literal + r'(?!\w)', identity_text):
            return None
    for label, _ in names.pairs['model']:
        key = model_key(strip_accents(label))
        if key and re.search(r'(?<!\w)' + r'[\W_]*'.join(map(re.escape, key)) + r'(?!\w)', text):
            return None
    bindings = profile.get('source_bindings') or []
    if (not bindings or any(not isinstance(b, dict) or not isinstance(b.get('roles'), dict)
                           or not b.get('source_identities') for b in bindings)):
        return None
    sources = [(i, b) for i, b in enumerate(bindings) if 'ordered_at' in b['roles'].values()]
    if not sources:
        return None
    period = {'kind': 'this_month'}
    try:
        start, end = periods.resolve(period, as_of, calendar)
        prior_start, prior_end = periods.previous(period, as_of, calendar)
        if not (start <= end and prior_start <= prior_end < start):
            return None
    except (schema.PlanError, TypeError, ValueError, AttributeError, OverflowError):
        return None
    evidence = [{'source': 'question', 'start': 0, 'end': len(question), 'text': question}]
    evidence.extend({'source': 'semantic', 'pointer': f'/source_bindings/{i}', 'source_id': identity}
                    for i, b in sources for identity in b['source_identities'])
    entry = lambda value: {'state': 'known', 'value': value, 'evidence': deepcopy(evidence)}
    return {'period': entry({'period': period, 'vs': 'previous'}),
            'measure': entry('revenue'), 'comparison': entry({'kind': 'pct_change'}),
            'grouping': entry(None), 'operation': entry('pct_change'),
            'output': entry({'type': 'percent', 'output': 'scalar'}),
            'predicates': {**entry([]), 'exact': True, 'mtd_comparison': True}}


def _quantity_unit_evidence(question, names, profile, base):
    """One scalar native-unit cohort or explicit conversion, with no unexplained scope."""
    text = strip_accents(question).lower()
    cohort = re.search(r"\b(?:cong (?:moi|tat ca(?: cac)?) mat hang (?:tinh theo|co don vi co ban)"
                       r"|tinh tat ca(?: cac)? mat hang ban theo)\b", text)
    if not cohort and not re.search(r"\bquy doi sang don vi\b", text):
        return None
    unknown = {"unit": unknown_contract()["fields"]["unit"]} if cohort else None
    if len(text) != len(question) or cohort and re.search(r"\bmỗi\b", question.lower()):
        return unknown
    source = _quantity_unit_source(question, names, profile, text)
    if source is None:
        return unknown
    domain, catalogs = source
    period = base["fields"]["period"]
    masked = list(text)
    if period.get("state") == "known" and "period" not in period.get("value", {}):
        for span in period["evidence"]:
            if span.get("source") == "question":
                masked[span["start"]:span["end"]] = " " * (span["end"] - span["start"])
    text = "".join(masked)
    proof, role = None, "unit"
    if cohort:
        if period.get("state") != "known" or "period" in period.get("value", {}):
            return unknown
        units = "|".join(re.escape(u) for u in sorted(domain["base"], key=len, reverse=True))
        if not units:
            return unknown
        proof = re.fullmatch(r"\s*cong (?:moi|tat ca(?: cac)?) mat hang (?P<explicit>tinh theo|co don vi co ban) "
                             r"(?P<unit>" + units + r")\s*,?\s*ban(?: ra)?(?: duoc| dc)? (?:bao nhieu|bnhiu|may|bn) "
                             r"(?P<output>" + units + r")\s*[?.!]?\s*", text)
        if not proof:
            proof = re.fullmatch(r"\s*(?:ngay\s+)?ban(?: ra)?(?: duoc| dc)? (?:bao nhieu|bnhiu|may|bn) "
                                 r"(?P<output>" + units + r")\s*,\s*tinh tat ca(?: cac)? mat hang "
                                 r"(?P<explicit>ban theo) (?P<unit>" + units + r")\s*[?.!]?\s*", text)
        if not proof or proof["unit"] != proof["output"]:
            return unknown
        unit = proof["unit"]
        members = domain["base"][unit]
        if not members or (proof["explicit"] != "co don vi co ban" and
                (domain["native"].get(unit, set()) | domain["declared"].get(unit, set())) - members):
            return unknown
        role = "base_unit"
    else:
        proof = re.fullmatch(r"\s*tong so luong (?:da )?ban\s*,?\s*quy doi sang don vi "
                             r"(?P<unit>kg|g|lit|ml|ly|cai|hop|thung|vien|chai)(?: la bao nhieu)?\s*[?.!]?\s*", text)
        if not proof:
            return None
    evidence = [{"source": "question", "start": proof.start(), "end": proof.end(), "text": question[proof.start():proof.end()]}]
    i, binding = catalogs[0]
    evidence.append({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": binding["source_identities"][0]})
    entry = lambda value: {"state": "known", "value": value, "evidence": deepcopy(evidence)}
    result = {"unit": {**entry(proof["unit"]), "argument": role, "exclusive_argument": True, "unfiltered": True}}
    if cohort:
        result.update(measure=entry("qty"), grouping=entry(None), operation=entry("aggregate"),
                      output=entry({"type": "number", "output": "scalar"}), period=deepcopy(period))
    return result


def _partial_quantity_unit_evidence(question, names, profile, base):
    """Retain an explicit native-unit obligation without proving a whole plan."""
    text = strip_accents(question).lower()
    if (base["fields"]["unit"]["state"] == "known" or len(text) != len(question)
            or re.search(r"[\"'`“”‘’]|\bmỗi\b", question.lower())):
        return None
    frame = (r"\bcong (?:moi|tat ca(?: cac)?) (?:mon|mat hang|san pham) "
             r"(?P<explicit>tinh theo|co don vi co ban)")
    if not re.search(frame + r"\b", text):
        return None
    source = _quantity_unit_source(question, names, profile, text)
    if source is None:
        return None
    domain, catalogs = source
    units = "|".join(re.escape(u) for u in sorted(domain["base"], key=len, reverse=True))
    scopes = list(re.finditer(frame + r" (?P<unit>" + units + r")\b", text))
    if len(scopes) != 1:
        return None
    scope = scopes[0]
    outside = text[:scope.start()] + " " * (scope.end() - scope.start()) + text[scope.end():]
    if (re.search(r"\b(?:khong|chua|chang|ko|dung|hoac|hay|va|so voi|lan luot|tuong ung|moi|tung|"
                  r"doanh thu|tien|gia|loi nhuan|trung binh|binh quan|quy doi|khach|nhan vien|nhom|"
                  r"size|ban qua|theo|don|nhap|ton kho|dong thoi|cum tu|trong cau|"
                  r"giai thich|giai nghia|vi du)\b|%", outside)
            or not re.search(r"\bban(?: ra)?(?: duoc| dc)?\b", outside)):
        return None
    counts = list(re.finditer(r"\b(?:so(?: luong)?|bao nhieu|bnhiu|may|bn) (" + units + r")\b", outside))
    unit = scope["unit"]
    if len(counts) != 1 or counts[0][1] != unit:
        return None
    if (scope["explicit"] != "co don vi co ban" and
            (domain["native"].get(unit, set()) | domain["declared"].get(unit, set())) - domain["base"][unit]):
        return None
    i, binding = catalogs[0]
    return {"unit": {"state": "known", "value": unit, "argument": "base_unit", "evidence": [
        {"source": "question", "start": scope.start(), "end": scope.end(),
         "text": question[scope.start():scope.end()]},
        {"source": "semantic", "pointer": f"/source_bindings/{i}",
         "source_id": binding["source_identities"][0]},
    ]}}


def _delivery_order_evidence(question, names, profile, as_of):
    """Bind a completed minimum-batch predicate to the existing order-cohort tool.

    This is deliberately narrower than ordinary order counting. Missing source
    proof or unresolved delivery semantics withhold the generic count contract.
    """
    text = strip_accents(question).lower()
    if len(text) != len(question):
        return None
    # Quoted notes and source names cannot establish a delivery predicate.
    text = re.sub(r'"[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\'', lambda m: " " * len(m[0]), text)
    if names is not None:
        for pairs in names.pairs.values():
            for label, _ in pairs:
                if not isinstance(label, str) or not label:
                    continue
                literal = strip_accents(label).lower()
                for m in list(re.finditer(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", text)):
                    delivery_name = re.search(r"\b(?:giao|cho|van chuyen)\b.*\b(?:dot|luot)\b", literal)
                    if delivery_name or re.search(r"\b(?:khach(?: hang)?|mat hang|san pham|nhan vien|tho|nha cung cap|ban)\s*$", text[:m.start()]):
                        text = text[:m.start()] + " " * len(m[0]) + text[m.end():]
    base = _question_semantics(text, profile)["fields"]["measure"]
    hint = re.search(r"\b(?:giao|cho|van chuyen)\b[^?.;\n]{0,80}\b(?:dot|luot)\b", text)
    if not hint or base.get("value") != "order_count":
        return None
    unknown = {"measure": {"state": "unknown", "value": None, "evidence": []}}
    if re.search(r"\b(?:khong|chua|chang|ko|dang|nhap|hoac|hay|hon|dung|moi|tung|theo|liet ke|danh sach|bang|va)\b", text):
        return unknown
    if re.search(r"\b(?:bao nhieu|bnhiu|may|so(?: luong)?)\s+(?:dot|luot|lan)\b", text):
        return unknown
    completed = list(re.finditer(r"\bda (?:duoc )?(?:giao|cho|van chuyen)\b", text))
    minimum = list(re.finditer(r"\b(it nhat|tu|thanh)\s+([1-9]\d{0,3})\s+(?:dot|luot)(?:\s+tro len)?\b", text))
    month = r"(?:thang\s*|th\s*|t\s*)(0?[1-9]|1[0-2])(?:\s*[/\-]\s*|\s+nam\s+)(20\d{2})(?![\w/\-])"
    cohorts = list(re.finditer(r"\b(?:don(?: hang)?|hoa don)\s+(?:dat|lap)\s+(" + month + r")", text))
    months = list(re.finditer(r"(?<![\w/\-])" + month, text))
    if len(completed) != 1 or len(minimum) != 1 or len(cohorts) != 1 or len(months) != 1:
        return unknown
    done, threshold, cohort = completed[0], minimum[0], cohorts[0]
    if len(re.findall(r"\b\d+\s+(?:dot|luot)\b", text)) != 1 \
            or re.search(r"\b(?:toi da|duoi|khong qua|den\s+\d+|toi\s+\d+)\b", text):
        return unknown
    if cohort.end() > done.start() or done.end() > threshold.start() or text[done.end():threshold.start()].strip() \
            or threshold[1] == "thanh" and not threshold[0].endswith("tro len"):
        return unknown
    residual = text[:cohort.start()] + " " * len(cohort[0]) + text[cohort.end():]
    residual = re.sub(r"\b(?:tinh\s+)?(?:toi|den)\s+(?:hom nay|hnay)\b", "", residual)
    if re.search(r"\b(?:hom|hnay|ngay|tuan|thang|quy|nam|truoc|sau|mai|nay)\b", residual):
        return unknown
    # The tool uses the caller's as-of date; an additional explicit date/window
    # cannot silently be treated as that cutoff or as the placement cohort.
    if re.search(r"(?<!\d)\d{1,2}/\d{1,2}/20\d{2}\b|\b20\d{2}-\d{2}-\d{2}\b", text) \
            or not _valid_value("period", {"kind": "day", "date": as_of}):
        return unknown
    if profile.get("delivery_recorded") is not True or profile.get("deliveries_unreadable") is not False \
            or "delivery_batches" not in (profile.get("measures") or ()) \
            or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return unknown
    bindings = [(i, b) for i, b in enumerate(profile.get("source_bindings") or [])
                if {"order_id", "delivery_date", "delivery_batch"} <= set(b.get("roles", {}).values())]
    if len(bindings) != 1:
        return unknown
    i, binding = bindings[0]
    identities = binding.get("source_identities") or []
    if len(identities) != 1 or not isinstance(identities[0], dict) or identities[0].get("transform") != "exact":
        return unknown
    def entry(value, matches):
        return {"state": "known", "value": value, "evidence": [
            {"source": "question", "start": m.start(), "end": m.end(), "text": question[m.start():m.end()]}
            for m in matches]}
    measure = entry("delivery_orders", [cohort, done, threshold])
    measure["evidence"].append({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identities[0]})
    measure["required_args"] = {"min_batches": int(threshold[2])}
    return {"measure": measure,
            "period": entry({"kind": "month", "month": f"{cohort[3]}-{int(cohort[2]):02}"}, [cohort]),
            "output": entry({"type": "number", "output": "scalar"}, [cohort, threshold])}


def _phone_financial_evidence(question, names, profile, base):
    """Bind one unscoped sale-period amount or order share to its recorded role."""
    text = strip_accents(question).lower()
    if len(text) != len(question) or any(c in text for c in '\n\r;'):
        return None
    period = base["fields"]["period"]
    if period["state"] == "unknown":
        relative = list(re.finditer(r"\b(?:th[ \t]+nay|thang[ \t]+ni)\b", text))
        if len(relative) != 1:
            return None
        start, end = relative[0].span()
        period = {"state": "known", "value": {"kind": "this_month"}, "evidence": [
            {"source": "question", "start": start, "end": end, "text": question[start:end]}]}
    if "period" in period["value"] or len(period["evidence"]) != 1:
        return None
    span = period["evidence"][0]
    if re.fullmatch(r"\d{1,2}\s*[/\-]\s*\d{2}", span["text"]):
        return None  # A bare short month can also name a day.
    start, end = span["start"], span["end"]
    preposition = re.search(r"\b(?:trong|vao)\s+$", text[:start])
    request = text[:preposition.start() if preposition else start] + " " + text[end:]
    request = " ".join(request.split()).strip(" ,?")
    request = re.sub(r"\s+(?:a|nhi|ha|vay|z)$", "", request)

    ask = r"(?:bao nhieu|bnhiu|may|nhieu)"
    incoming = r"(?:thu(?: lai)? may cu(?: cua khach)?|thu mua may cu cua khach)"
    order = r"(?:don(?: hang)?|hoa don|dh)"
    pct = rf"{ask}\s*(?:%|phan tram)"
    credit = rf"(?:tien|gia tri) {incoming}(?: (?:da )?tru vao (?:cac )?{order})?"
    tradein_total = rf"(?:(?:tong|cong)(?: cac khoan)? {credit}|{credit} cong lai)(?:,? (?:(?:la|duoc|het) )?{ask}(?: tien)?)?"
    event = rf"{order} co thu(?: lai)? may cu(?: cua khach)?"
    share = rf"(?:{event} chiem {pct} (?:trong |tren )?tong (?:so )?{order}|{pct} {event})"
    deductions = r"tru (?:tien )?(?:bot|giam gia) va (?:tien )?(?:thu(?: lai)? may cu|may cu thu lai)"
    payable = (rf"(?:tong tien khach phai tra(?: (?:la )?{ask})?|khach phai tra(?: tiem)? "
               rf"(?:tong(?: cong)?|het) {ask}(?: tien)?)")
    payable = rf"(?:(?:cac )?{order} ban ra {deductions} thi {payable}|{payable}(?:,? sau khi {deductions})?)"
    for measure, pattern in (("tradein_total", tradein_total), ("order_count", share), ("customer_pays", payable)):
        if re.fullmatch(pattern, request):
            break
    else:
        return None

    from src.plan.names import RAW
    from src.plan.semantic import _cn
    bindings = profile.get("source_bindings") or []
    if (measure not in (profile.get("measures") or []) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources") or not bindings
            or any(not b.get("source_identities") for b in bindings)
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, k, None), (set, list, tuple)) for k in ("ckeys", "pmc"))):
        return None

    def proven_bindings(capability, required):
        cap = (profile.get("capabilities") or {}).get(capability, {})
        sources = cap.get("sources") or []
        if cap.get("status") not in {"available", "empty"} or len(sources) != 1:
            return []
        source = sources[0]
        columns = source.get("columns") or {}
        return [(i, binding) for i, binding in enumerate(bindings)
                if source.get("table") == binding.get("table")
                and all((binding.get("roles") or {}).get(columns.get(role)) == role for role in required)
                and all(isinstance(identity, dict) and all(isinstance(identity.get(key), str) and identity[key]
                                                         for key in ("extracted", "declared", "identity", "transform"))
                        for identity in binding["source_identities"])]

    sale_roles = {"order_id", "ordered_at", "qty", "imei", "amount"}
    sales = [(i, b) for i, b in proven_bindings("devices", sale_roles)
             if {"item_name", "item_id"} & set(b["roles"].values())]
    if len(sales) != 1:
        return None
    sale_i, sale = sales[0]
    source_proof = [(sale_i, sale)]
    if measure == "customer_pays":
        if "order_total" not in sale["roles"].values():
            return None
    else:
        if "tradein" not in (profile.get("fields") or []) or "tradein_total" not in profile["measures"]:
            return None
        trade_roles = {"order_id", "tradein"}
        inline = [i for i, _ in proven_bindings("tradeins", trade_roles) if i == sale_i]
        if not inline:
            linked = proven_bindings("tradeins", trade_roles | {"incoming_imei"})
            if len(linked) != 1:
                return None
            source_proof.extend(linked)

    # In the closed grammar, the used-item group words can only occur in an
    # incoming-event or deduction phrase. A label in another role is ambiguous.
    labels = {fold(_cn(label) if role == "customer" else label)
              for role, pairs in names.pairs.items() for label, _ in pairs
              if isinstance(label, str) and label and not (role == "item_group" and fold(label) == "may cu")}
    labels.update(fold(_cn(label)) for label in names.ckeys)
    labels.update(fold(label) for label in (*names.pmc, *names.staff_aliases))
    question_words = re.sub(r"[^\w\s]", " ", text)
    for label in labels:
        words = re.findall(r"\w+", label)
        if words and re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)", question_words):
            return None
    from src.plan.model_identity import model_key
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(re.escape(char) for char in key)
        if key and re.search(r"(?<!\w)" + literal + r"(?!\w)", question.casefold()):
            return None

    evidence = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    evidence.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                    for i, binding in source_proof for identity in binding["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": evidence}
    is_share = measure == "order_count"
    predicates = [{"field": "tradein", "value": True}] if is_share else []
    fields = {
        "period": period, "measure": entry(measure), "grouping": entry(None),
        "operation": entry("share" if is_share else "aggregate"),
        "output": entry({"type": "percent" if is_share else "number", "output": "scalar"}),
        "predicates": {**entry(predicates), "exact": True},
    }
    if is_share:
        fields["comparison"] = entry({"kind": "share", "denom_where": []})
    return fields


def _sold_device_evidence(question, names, profile, base):
    """Bind a complete original request to the reconciled sold-device population."""
    scope = getattr(names, "sold_device_scope", None)
    period = base["fields"]["period"]
    if (not scope or profile.get("source_errors") or profile.get("unmatched_declared_sources")
            or period["state"] != "known" or "period" in period["value"]
            or len(period["evidence"]) != 1 or any(c in question for c in "\n\r;")):
        return None
    span = period["evidence"][0]
    if re.fullmatch(r"\d{1,2}\s*[/\-]\s*\d{2}", span["text"]):
        return None
    text = strip_accents(question).lower()
    marker = re.search(r"\b(?:trong|vao)\s+$", text[:span["start"]])
    left = marker.start() if marker else span["start"]
    tail = question[span["end"]:].lstrip()
    separator = "" if tail.startswith(",") else " "
    original = " ".join((question[:left].rstrip() + separator + tail).split()).strip(" ,?.!")
    request = strip_accents(original).lower()
    if len(request) != len(original) or not re.search(r"\b(?:may|chiec|dien thoai)\b", request):
        return None
    request = re.sub(r"\s+(?:a|nha|nhi|ha|vay|z|roi|the|giup minh)$", "", request)

    ask = r"(?:bao nhieu|bnhiu|may|nhieu)"
    sell = r"(?:tiem )?(?:da )?ban(?: ra)?(?: duoc| dc)?"
    all_devices = r"(?:chiec )?(?:may|dien thoai|may dien thoai)"
    both = r"(?:(?:tinh|gop) )?ca may moi (?:va|voi|lan) may cu"
    no_accessory = r"(?:khong|ko) (?:tinh|ke) phu kien"
    total = rf"{sell} (?:tat ca )?{ask} {all_devices}(?:,? (?:{both}|{no_accessory}))?"
    model = (rf"(?:{sell} {ask} (?:chiec|may) (?P<target>.+)|"
             rf"(?P<before>.+) {sell} {ask} (?:chiec|may))")
    share = (rf"(?:may|dien thoai) (?P<target>.+?) chiem {ask}\s*(?:%|phan tram) "
             rf"(?:(?:tren|trong) )?tong (?:so )?(?:may|dien thoai)(?: ban ra)?")
    ranking = (r"(?:top )?(?P<k>[1-9]\d?) dong may (?:nao )?ban(?: duoc| dc)? nhieu may nhat"
               r"(?:,? xep tu (?:cao xuong thap|nhieu den it))?")
    average = (rf"(?:(?:{no_accessory}|(?:tiem )?ban dien thoai,? {both}),? )?"
               rf"trung binh (?:moi|mot|1) (?:may(?: dt| dien thoai)?|dien thoai) "
               rf"(?:gia {ask}|ban(?: duoc| dc)? {ask} tien)")
    for shape, pattern in (("total", total), ("share", share), ("ranking", ranking), ("average", average), ("model", model)):
        if match := re.fullmatch(pattern, request):
            break
    else:
        return None

    if ((shape in {"model", "ranking"} and not scope["model_partition"])
            or (shape == "share" and not scope["brands_complete"])):
        return None
    measure = "avg_unit_revenue" if shape == "average" else "qty"
    bindings = profile.get("source_bindings") or []
    if (measure not in (profile.get("measures") or ())
            or any(i >= len(bindings) or bindings[i] != binding for i, binding in scope["bindings"].items())):
        return None
    target_role = {"model": "model_line", "share": "brand"}.get(shape)
    target_span = None
    target_filter = None
    if target_role:
        target_span = match.span("before" if match.groupdict().get("before") else "target")
        try:
            value, = names.resolve(target_role, original[slice(*target_span)])
        except (schema.PlanError, ValueError):
            return None
        target_filter = {"field": target_role, "value": value}

    from src.plan.model_identity import model_key
    from src.plan.semantic import _cn
    aliases = [(role, _cn(label) if role == "customer" else label)
               for role, pairs in names.pairs.items() for label, _ in pairs if isinstance(label, str) and label]
    aliases.extend(("other", value) for value in (*names.ckeys, *names.pmc, *names.staff_aliases))
    words = re.sub(r"[^\w\s]", " ", request)
    full_words = re.sub(r"[^\w\s]", " ", text)
    for role, label in aliases:
        key = fold(label)
        if not key or role == "item_group" and key in {"may moi", "may cu", "phu kien"}:
            continue
        pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, key.split())) + r"(?!\w)"
        if role == "model":
            literal = r"[\W_]*".join(map(re.escape, model_key(label)))
            if literal and re.search(r"(?<!\w)" + literal + r"(?!\w)", question.casefold()):
                return None
        if any(hit.start() < span["end"] and left < hit.end() for hit in re.finditer(pattern, full_words)):
            return None
        for hit in re.finditer(pattern, words):
            if (target_span is not None and target_span[0] <= hit.start() <= hit.end() <= target_span[1]
                    and role in {target_role, "brand"}):
                continue
            return None

    groups = {"field": "item_group", "op": "in", "value": scope["groups"]}
    where = [target_filter] if shape == "model" else [groups]
    alternate = [target_filter, groups] if shape == "model" else [] if shape == "ranking" else None
    if shape == "share":
        where.append(target_filter)
    evidence = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    evidence.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                    for i in scope["bindings"] for identity in bindings[i]["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": evidence}
    output = ({"type": "list", "output": "key", "k": int(match["k"])} if shape == "ranking" else
              {"type": "percent" if shape == "share" else "number", "output": "scalar"})
    proof = {
        "period": period, "measure": entry(measure), "output": entry(output),
        "grouping": entry("model_line" if shape == "ranking" else None),
        "operation": entry({"ranking": "ranking", "share": "share"}.get(shape, "aggregate")),
        "predicates": {**entry(where), "exact": True, "sold_device_scope": {
            "equivalent_where": alternate, "pick_order": "desc" if shape == "ranking" else None}},
    }
    if shape == "share":
        proof["comparison"] = entry({"kind": "share", "denom_where": [groups]})
    return proof


def _debt_snapshot_count_evidence(question, names, profile, as_of):
    """Bind one whole request for customers still owing at the current cutoff."""
    if as_of is None or "debt_left" not in (profile.get("measures") or []):
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question):
        return None
    date_prefix = r"(?:(?:tinh )?(?:den|toi) het ngay|tinh (?:den|toi) ngay)"
    date_value = r"(?P<day>[0-9]{1,2})/(?P<month>[0-9]{1,2})/(?P<year>20[0-9]{2})"
    count = r"(?:bao nhieu|bnhiu|may)"
    customer = r"khach(?: hang)?"
    positive = (r"(?:(?:con (?:(?:cong|du) )?no)(?: (?:voi )?(?:cua hang|tiem))?"
                r"|chua tra het no|no chua tra xong|(?:con )?thieu tien (?:tiem|cua hang))")
    frames = (
        rf"(?:(?:tiem|cua hang) )?(?:co |con )?{count} {customer} {positive}",
        rf"(?:so|so luong|tong so) {customer} {positive} la {count}(?: nguoi)?",
        rf"(?P<command>dem) (?:cac )?{customer} {positive} (?:duoc )?(?:{count}|nhieu) nguoi",
    )
    request = re.fullmatch(rf"{date_prefix} {date_value},? (?:{'|'.join(frames)})(?: (?:a|nhi|ha|z|nhe))?\??", text)
    if not request or (request['command'] and question[slice(*request.span('command'))].lower() not in {"đếm", "dem"}):
        return None
    try:
        cutoff = periods._date(f"{request['year']}-{int(request['month']):02}-{int(request['day']):02}")
        if cutoff != periods._date(as_of):
            return None
    except (TypeError, ValueError):
        return None
    cutoff = cutoff.isoformat()

    from src.plan.names import NameIndex, RAW
    from src.plan.semantic import _cn
    bindings = profile.get("source_bindings") or []
    if ("customer" not in (profile.get("fields") or []) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources") or not bindings
            or any(not b.get("source_identities") for b in bindings)
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, k, None), (set, list, tuple)) for k in ("ckeys", "pmc"))):
        return None
    evidence = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    for i, binding in enumerate(bindings):
        roles = set((binding.get("roles") or {}).values())
        if not ({"order_id", "ordered_at"} <= roles and {"customer_id", "customer_name", "customer_phone"} & roles):
            continue
        # The advertised debt measure already includes validated note-derived balances.
        if "debt_left" not in roles and not ("order_total" in roles and {"paid", "note"} & roles):
            continue
        identities = binding["source_identities"]
        if not all(isinstance(identity, dict) and all(isinstance(identity.get(k), str) and identity[k]
                   for k in ("extracted", "declared", "identity", "transform")) for identity in identities):
            return None
        evidence.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                        for identity in identities)
    if len(evidence) == 1:
        return None

    from src.plan.scope import _matches
    literal_pairs = [(_cn(label) if role == "customer" else label, key)
                     for role, pairs in names.pairs.items() for label, key in pairs
                     if isinstance(label, str) and label]
    literal_pairs.extend((_cn(key), key) for key in names.ckeys)
    literal_pairs.extend((label, label) for label in (*names.pmc, *names.staff_aliases))
    literals = NameIndex({"literal": literal_pairs}, set(), set())
    if _matches(question, "literal", literals):
        return None
    from src.plan.model_identity import model_key
    for label, _ in names.pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(re.escape(char) for char in key)
        if key and re.search(r"(?<!\w)" + literal + r"(?!\w)", question.casefold()):
            return None

    entry = lambda value: {"state": "known", "value": value, "evidence": evidence}
    return {"measure": entry("debt_left"), "period": entry({"kind": "until", "date": cutoff}),
            "grouping": entry("customer"), "output": entry({"type": "number", "output": "count"}),
            "predicates": {**entry([]), "exact": True, "debt_snapshot_cutoff": cutoff}}



def _tet_comparison_evidence(question, names, profile, as_of, calendar):
    """Own one complete signed comparison of two named Tết calendar periods."""
    if not isinstance(question, str) or as_of is None or calendar is None:
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question) or any(char in text for char in "\r\n;"):
        return None
    year = r"(?:nay|truoc|trc|[1-9]\d{3})"
    request = re.fullmatch(
        r"\s*(?:(?:tinh|cho biet)\s+)?(?:doanh thu|dthu)\s+"
        rf"tet\s+nam\s+(?P<current>{year})\s+(?:so\s+(?:voi|vs)|vs)\s+"
        rf"tet\s+nam\s+(?P<base>{year})\s+(?:thay doi|tang hay giam)\s+"
        r"(?:bao nhieu|bnhiu|may)\s*(?:%|phan tram)\s*[?.!]?\s*", text)
    if request is None:
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if (names is None or "revenue" not in (profile.get("measures") or ())
            or "pct_change" not in profile.get("comparisons", ["pct_change"])
            or profile.get("source_errors") or profile.get("unmatched_declared_sources")
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not isinstance(binding, dict) or not isinstance(binding.get("roles"), dict)
            or not binding["roles"] or not binding.get("source_identities")
            or any(not isinstance(identity, dict) or any(not isinstance(identity.get(key), str) or not identity[key]
                for key in ("declared", "extracted", "identity", "transform")) for identity in binding["source_identities"])
            for binding in bindings):
        return None
    sources = [(i, binding) for i, binding in enumerate(bindings)
               if {"order_id", "ordered_at", "amount"} <= set(binding["roles"].values())]
    if not sources:
        return None
    labels = {fold(_cn(label) if role == "customer" else label)
              for role, pairs in names.pairs.items() for label, _ in pairs if isinstance(label, str) and label}
    labels.update(fold(_cn(label)) for label in names.ckeys)
    labels.update(fold(label) for label in (*names.pmc, *names.staff_aliases))
    words = re.sub(r"[^\w\s]", " ", text)
    if any(label and re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, label.split())) + r"(?!\w)", words)
           for label in labels):
        return None
    try:
        today = periods._date(as_of)
        pair = [{"kind": "tet", "year": int(token) if token.isdigit() else today.year - (token in {"truoc", "trc"})}
                for token in (request["current"], request["base"])]
        if any(start > end for start, end in (periods.resolve(value, today, calendar) for value in pair)):
            return None
    except (schema.PlanError, TypeError, ValueError, KeyError, AttributeError):
        return None
    proof = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                 for i, binding in sources for identity in binding["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": deepcopy(proof)}
    return {"measure": entry("revenue"), "period": entry({"period": pair[0], "vs": pair[1]}),
            "grouping": entry(None), "operation": entry("pct_change"),
            "output": entry({"type": "percent", "output": "scalar"}),
            "predicates": {**entry([]), "tet_comparison_scope": True}}


def _shift_comparison_evidence(question, names, profile, base, approved):
    """Prove one signed comparison of afternoon sales against morning sales."""
    if (approved is not True or not isinstance(question, str)
            or getattr(names, "order_hours_complete", False) is not True
            or "shift" not in (profile.get("fields") or []) or profile.get("ticket_ledger")
            or profile.get("source_errors") or profile.get("unmatched_declared_sources")):
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question) or "\n" in text or "\r" in text or "ca chieu" not in text or "ca sang" not in text:
        return None
    periods_found = list(re.finditer(
        r"(?<![\w./-])(?:(?P<label>thang\s+|th\s*|t\s*)?(?P<month>0?[1-9]|1[0-2])"
        r"(?P<separator>\s*[/\-]\s*|\s+nam\s+)(?P<year>20[0-9]{2})|tuan\s+(?:truoc|roi))"
        r"(?![\w./-])", text))
    if len(periods_found) != 1:
        return None
    span = periods_found[0]
    if span["month"] and span["separator"].strip() == "nam" and not span["label"]:
        return None
    period = ({"kind": "month", "month": f"{span['year']}-{int(span['month']):02}"}
              if span["month"] else {"kind": "last_week"})
    known = base["fields"]["period"]
    if known["state"] == "known" and _period_identity(known["value"]) != period:
        return None
    intro = r"(?:(?:tinh|cho biet) )?"
    measure_words = r"doanh thu|dthu|so(?: luong)? don(?: hang)?|so dh"
    before = " ".join(text[:span.start()].split())
    if before and not re.fullmatch(r"(?:tinh|cho biet)|" + intro + f"(?:{measure_words})(?: ca chieu)?", before):
        return None
    remaining = " ".join((text[:span.start()] + " " + text[span.end():]).split())
    if not before:
        remaining = remaining.removeprefix(",").lstrip()
    request = re.fullmatch(
        intro + f"(?P<measure>{measure_words})"
        r" ca chieu (?:(?:cao hay thap|nhieu hay it) hon ca sang|hon(?: hay kem)? ca sang"
        r"|so voi ca sang chenh|so ca sang chenh|chenh(?: so voi)? ca sang)"
        r" (?:bao nhieu|bnhiu|may) *(?:%|phan tram)(?: (?:vay|nhi|ha|z|nhe))?\s*\??", remaining)
    if request is None:
        return None
    measure = "revenue" if request["measure"] in {"doanh thu", "dthu"} else "order_count"
    if measure not in (profile.get("measures") or []):
        return None

    from src.plan.model_identity import model_key
    from src.plan.names import RAW
    from src.plan.semantic import _cn

    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") for b in bindings):
        return None
    order_sources = [(i, b) for i, b in enumerate(bindings)
                     if {"order_id", "ordered_at"} <= set((b.get("roles") or {}).values())]
    if len(order_sources) != 1:
        return None
    index, source = order_sources[0]
    # The fallback software-creation timestamp does not establish an order clock.
    if ("created_at" in source["roles"].values() or not all(
            isinstance(identity, dict) and all(isinstance(identity.get(k), str) and identity[k]
                                             for k in ("identity", "declared", "extracted", "transform"))
            for identity in source["source_identities"])):
        return None
    pairs = getattr(names, "pairs", {})
    if (not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= pairs.keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)):
        return None
    labels = {_cn(label) if role == "customer" else label for role, entries in pairs.items()
              for label, _ in entries if isinstance(label, str) and label}
    labels.update(label for values in (names.ckeys, names.pmc, names.staff_aliases) for label in values if isinstance(label, str))
    words = f" {fold(question)} "
    if any(key and f" {key} " in words for key in map(fold, labels)):
        return None
    for label, _ in pairs["model"]:
        key = model_key(label)
        literal = r"[\W_]*".join(map(re.escape, key))
        if key and re.search(r"(?<!\w)" + literal + r"(?!\w)", question.casefold()):
            return None
    evidence = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    evidence.extend({"source": "semantic", "pointer": f"/source_bindings/{index}", "source_id": identity}
                    for identity in source["source_identities"])

    def entry(value):
        return {"state": "known", "value": value, "evidence": evidence}

    return {
        "period": {**entry(period), "evidence": [{"source": "question", "start": span.start(), "end": span.end(),
                                                 "text": question[span.start():span.end()]}]},
        "measure": entry(measure), "grouping": entry(None), "operation": entry("pct_vs"),
        "output": entry({"type": "percent", "output": "scalar"}),
        "predicates": {**entry([{"field": "shift", "value": "afternoon"}]), "shift_scope": True},
        "comparison": {**entry({"kind": "pct_vs", "where": [{"field": "shift", "value": "morning"}]}),
                       "shift_scope": True},
    }


PAYMENT_PAIR_METHODS = ("tien mat", "chuyen khoan", "vi dien tu", "ghi no", "cash", "transfer",
                        "ewallet", "cod", "debt", "ck")


def _ordered_payment_revenue(question, names, profile, base):
    """Prove two order-method revenue amounts and their requested output order."""
    if (names is None or "payment_method" not in (profile.get("fields") or ())
            or "revenue" not in (profile.get("measures") or ()) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources") or any(c in question for c in "\r\n")):
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question):
        return None
    period = base["fields"]["period"]
    if period["state"] == "unknown" and (cue := re.search(r"\blan luot\b", text)):
        # The general parser withholds on ordered requests. Only the whole pair below
        # can authorize the period obtained by masking this cue.
        masked = question[:cue.start()] + " " * len(cue[0]) + question[cue.end():]
        period = _question_semantics(masked, profile, names=names)["fields"]["period"]
    if period["state"] != "known" or "period" in period["value"] or len(period["evidence"]) != 1:
        return None
    span, = period["evidence"]
    if span.get("source") != "question":
        return None
    request = " ".join((text[:span["start"]] + " " + text[span["end"]:]).split()).strip(" ,")
    method = "(?:" + "|".join((*PAYMENT_PAIR_METHODS, "tm")) + ")"
    sale = r"(?:cac |nhung )?{noun}(?: hang)? (?:tra|thanh toan)(?: bang)? {method}"
    first = sale.format(noun=r"(?P<first_order>[a-z]+)", method=rf"(?P<first>{method})")
    second = sale.format(noun=r"(?P<second_order>[a-z]+)", method=rf"(?P<second>{method})")
    match = re.fullmatch(
        rf"(?:(?:cho )?(?:minh|mik) hoi(?: xiu)?,? )?(?:(?P<lead>doanh thu|dthu) )?{first} "
        rf"(?:va|voi) (?:(?:doanh thu|dthu) )?{second},? (?:moi loai|lan luot|tung ben) "
        r"(?:(?P<tail>doanh thu|dthu) )?(?:la )?(?:bao nhieu|bnhiu|bn)(?: tien| dong)?(?: vay| nhi| nha)?[?.]?",
        request,
    )
    if not match or not (match["lead"] or match["tail"]):
        return None

    from src.normalizer.vn_text import LEXICON, telex_decode
    from src.plan.names import NameIndex, RAW
    from src.plan.scope import _matches
    from src.plan.semantic import _cn, _pm

    if any(word != "don" and telex_decode(word) != "đơn" for word in (match["first_order"], match["second_order"])):
        return None
    declared = profile.get("source_bindings") or ()
    if any(not isinstance(b.get("roles"), dict) for b in declared):
        return None
    bindings = [(i, b) for i, b in enumerate(declared)
                if {"order_id", "ordered_at", "payment_method"} <= set(b["roles"].values())
                and set(b["roles"].values()) & {"amount", "order_total", "order_gross"}]
    if len(bindings) != 1 or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= names.pairs.keys():
        return None
    index, binding = bindings[0]
    identities = binding.get("source_identities") or []
    if not identities or not all(isinstance(identity, dict) and all(
            isinstance(identity.get(key), str) and identity[key]
            for key in ("declared", "extracted", "identity", "transform")) for identity in identities):
        return None
    recorded = names.pairs["payment_method"]
    keys = []
    for value in (match["first"], match["second"]):
        key = _pm(LEXICON[value][0] if value == "tm" else value)
        literal_keys = {mapped for label, mapped in recorded if fold(label) == value}
        recorded_labels = {fold(label) for label, mapped in recorded if mapped == key}
        simple_labels = {label for label in PAYMENT_PAIR_METHODS if _pm(label) == key}
        if key not in names.pmc or not recorded_labels or recorded_labels - simple_labels or literal_keys - {key}:
            return None
        keys.append(key)
    if keys[0] == keys[1]:
        return None

    literals = [(_cn(label) if role == "customer" else label, key)
                for role, pairs in names.pairs.items() if role != "payment_method"
                for label, key in pairs if isinstance(label, str) and label]
    literals.extend((_cn(key), key) for key in names.ckeys)
    literals.extend((label, label) for label in getattr(names, "staff_aliases", {}))
    if _matches(question, "literal", NameIndex({"literal": literals}, set(), set())):
        return None

    evidence = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    evidence.extend({"source": "semantic", "pointer": f"/source_bindings/{index}", "source_id": identity}
                    for identity in identities)
    plan = {"type": "list", "items": [
        {"type": "number", "measure": "revenue", "period": deepcopy(period["value"]),
         "where": [{"field": "payment_method", "value": key}]} for key in keys]}
    fields = {field: {"state": "known", "value": value, "evidence": evidence} for field, value in {
        "measure": "revenue", "grouping": None, "operation": "ordered_items",
        "output": {"type": "list", "output": "items"},
    }.items()}
    return plan, {**fields, "period": period}


def _ordered_channel_revenue(question, names, profile, base):
    """A closed two-channel amount request; source keys own each child filter."""
    if not isinstance(question, str):
        return None
    sources = _closed_order_sources(names, profile, "revenue", "channel")
    text = strip_accents(question).lower()
    if (len(sources) != 1 or "channel" not in (profile.get("fields") or ()) or len(text) != len(question)
            or any(c in question for c in "\r\n;\"'“”‘’`") or re.search(r"\b(?:đừng|chớ)\b", question.lower())):
        return None
    period = base["fields"]["period"]
    if period["state"] == "unknown" and (cue := re.search(r"\blan luot\b", text)):
        masked = question[:cue.start()] + " " * len(cue[0]) + question[cue.end():]
        period = _question_semantics(masked, profile, names=names)["fields"]["period"]
    if period["state"] != "known" or "period" in period["value"] or len(period["evidence"]) != 1:
        return None
    span, = period["evidence"]
    recorded = names.pairs["channel"]
    # A period token inside an observed channel name cannot supply a date while
    # the remainder of that name supplies a shorter channel operand.
    if any(m.start() < span["end"] and span["start"] < m.end()
           for label, _ in recorded if isinstance(label, str) and fold(label)
           for m in re.finditer(r"(?<!\w)" + r"[\W_]+".join(map(re.escape, fold(label).split())) + r"(?!\w)", text)):
        return None
    request = " ".join((text[:span["start"]] + " " + text[span["end"]:]).split()).strip(" ,:")
    raw = " ".join((question[:span["start"]] + " " + question[span["end"]:]).lower().split()).strip(" ,:")
    labels = {fold(label) for label, _ in recorded if isinstance(label, str) and label}
    if "phone" in labels:
        labels.add("dien thoai")
    if getattr(names, "counter_channel", None) is not None:
        labels.update({"tai quay", "quay"})
    if not labels:
        return None
    label = "(?:" + "|".join(re.escape(v) for v in sorted(labels, key=lambda v: (-len(v), v))) + ")"
    channel = r"(?:(?:cac |nhung )?don(?: hang)? ban )?(?:(?:qua|tai|kenh) )?{label}"
    match = re.fullmatch(r"(?:so )?(?:doanh thu|dthu) " + channel.format(label="(?P<first>" + label + ")")
        + r" (?:va|voi) (?:(?:doanh thu|dthu) )?" + channel.format(label="(?P<second>" + label + ")")
        + r"\s*[, :]?\s*(?P<cue>moi ben|moi loai|lan luot|tung ben) (?:la )?(?:bao nhieu|bnhiu|bn)(?: nhi| vay| nha)?[?.!]?", request)
    if not match:
        return None
    grammar = raw
    for part in ("second", "first"):
        start, end = match.span(part)
        grammar = grammar[:start] + " " * (end - start) + grammar[end:]
    spellings = {"cac": "các", "nhung": "những", "don": "đơn", "hang": "hàng", "ban": "bán", "tai": "tại",
                 "kenh": "kênh", "va": "và", "voi": "với", "moi": "mỗi", "ben": "bên", "loai": "loại",
                 "lan": "lần", "luot": "lượt", "tung": "từng", "la": "là", "nhieu": "nhiêu", "nhi": "nhỉ", "vay": "vậy"}
    if any(word != strip_accents(word) and word != spellings.get(strip_accents(word))
           for word in re.findall(r"\b\w+\b", grammar)):
        return None
    keys = []
    for value in (match["first"], match["second"]):
        hits = {key for label, key in recorded if fold(label) == value}
        if value == "dien thoai":
            hits.update(key for label, key in recorded if fold(label) == "phone")
        if value in {"tai quay", "quay"} and getattr(names, "counter_channel", None) is not None:
            hits.add(names.counter_channel)
        if len(hits) != 1:
            return None
        keys.append(next(iter(hits)))
    if keys[0] == keys[1] or _request_identity_collision(question + " " + " ".join(keys), names, "channel"):
        return None
    proof = [{"source": "question", "start": 0, "end": len(question), "text": question}]
    proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": s}
                 for i, b in sources for s in b["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": proof}
    items = [{"type": "number", "measure": "revenue", "period": deepcopy(period["value"]),
              "where": [{"field": "channel", "value": key}]} for key in keys]
    fields = {"measure": entry("revenue"), "period": period, "grouping": entry(None),
              "operation": entry("ordered_items"), "output": entry({"type": "list", "output": "items"})}
    clauses = {"origin": "deterministic", "evidence": proof, "items": [{"fields": {
        **fields, "operation": entry("aggregate"), "output": entry({"type": "number", "output": "scalar"}),
        "predicates": {**entry(item["where"]), "exact": True}}} for item in items]}
    return {"type": "list", "items": items}, clauses, fields


def counter_revenue_share_month(question):
    """One positive monthly counter-sales share of the shop's revenue."""
    if any(char in question for char in "\r\n"):
        return None
    text = " ".join(strip_accents(question).lower().split())
    request = re.fullmatch(
        r"(?:hoi nhanh,? )?(?:th(?:ang)? *)?(?P<month>0?[1-9]|1[0-2])"
        r"(?: */ *| *- *| nam )(?P<year>[1-9]\d{3}),? "
        r"(?:(?:doanh thu|dthu|tien) )?(?:cac )?don ban tai quay chiem "
        r"(?:bao nhieu|bnhiu|bn|may) *(?:%|phan tram) tong (?:doanh thu|dthu)"
        r"(?: ca thang| (?:cua|kua) (?:shop|tiem)(?: (?:minh|mik))?)?"
        r"(?: vay| luon| a| nha)?[?.]?",
        text,
    )
    if request:
        return f"{request['year']}-{int(request['month']):02d}"
    return None


def _ordered_month_evidence(question, names, profile, as_of):
    """One fully consumed monthly scalar sequence; every child owns its period."""
    if not isinstance(question, str) or as_of is None:
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question) or any(char in text for char in '\n\r;'):
        return None
    month_token = r"(?:thang\s+|th\s*|t\s*)(?:1[0-2]|0?[1-9])(?!\d)(?:/(?:20\d{2}))?"
    rolling = re.fullmatch(r"(?P<metric>doanh thu|dthu)\s+(?P<count>\d{1,2})\s+thang\s+(?:lien nhau|lien tiep)\s+"
        r"ket thuc(?: o| vao)?\s+(?P<anchor>" + month_token + r")\s+la\s+(?:bao nhieu|bnhiu)\s+moi thang\s*,\s*"
        r"tu thang (?P<first>cu|moi) den thang (?P<last>cu|moi)[?.!]?", text)
    enumerated = re.fullmatch(r"(?P<metric>doanh thu|dthu)\s+(?P<months>" + month_token
        + r"(?:\s*,\s*" + month_token + r"){1,11})\s+moi thang(?: duoc)?\s+(?:bao nhieu|bnhiu|nhieu)(?: z| vay| nhi)?[?.!]?", text)
    if not rolling and not enumerated:
        return None
    match = rolling or enumerated
    parser = re.compile(r"(?:thang\s+|th\s*|t\s*)(?P<month>1[0-2]|0?[1-9])(?!\d)(?:/(?P<year>20\d{2}))?")

    def resolve_month(token):
        parsed = parser.fullmatch(token)
        period = {"kind": "month", "month": int(parsed["month"])}
        if parsed["year"]:
            period["year"] = int(parsed["year"])
        start, _ = periods.resolve(period, as_of, None)
        return f"{start.year:04}-{start.month:02}"

    try:
        if rolling:
            count = int(rolling["count"])
            if not 2 <= count <= 12 or rolling["first"] == rolling["last"]:
                return None
            end = resolve_month(rolling["anchor"])
            year, month = map(int, end.split("-"))
            ordinal = year * 12 + month - 1
            months = [f"{value // 12:04}-{value % 12 + 1:02}" for value in range(ordinal - count + 1, ordinal + 1)]
            if rolling["first"] == "moi":
                months.reverse()
            spans = [rolling.span(key) for key in ("metric", "count", "anchor", "first", "last")]
        else:
            tokens = list(parser.finditer(enumerated["months"]))
            if len({bool(token["year"]) for token in tokens}) != 1:
                return None
            months = [resolve_month(token[0]) for token in tokens]
            if len(set(months)) != len(months):
                return None
            offset = enumerated.start("months")
            spans = [enumerated.span("metric")] + [(offset + token.start(), offset + token.end()) for token in tokens]
    except (schema.PlanError, TypeError, ValueError):
        return None
    from src.plan.names import RAW
    from src.plan.semantic import _cn
    if (names is None or "revenue" not in (profile.get("measures") or ()) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources")
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not isinstance(binding, dict) or not isinstance(binding.get("roles"), dict)
            or not binding["roles"] or not binding.get("source_identities")
            or any(not isinstance(identity, dict) or any(not isinstance(identity.get(key), str) or not identity[key]
                for key in ("declared", "extracted", "identity", "transform")) for identity in binding["source_identities"])
            for binding in bindings):
        return None
    sources = [(i, binding) for i, binding in enumerate(bindings)
               if {"order_id", "ordered_at", "amount"} <= set(binding["roles"].values())]
    if not sources:
        return None
    labels = {fold(_cn(label) if role == "customer" else label)
              for role, pairs in names.pairs.items() for label, _ in pairs if isinstance(label, str) and label}
    labels.update(fold(_cn(label)) for label in names.ckeys)
    labels.update(fold(label) for label in (*names.pmc, *names.staff_aliases))
    words = re.sub(r"[^\w\s]", " ", text)
    if any(label and re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, label.split())) + r"(?!\w)", words) for label in labels):
        return None
    proof = [{"source": "question", "start": start, "end": end, "text": question[start:end]} for start, end in spans]
    proof.append({"source": "question", "start": 0, "end": len(question), "text": question})
    proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                 for i, binding in sources for identity in binding["source_identities"])
    entry = lambda value: {"state": "known", "value": value, "evidence": deepcopy(proof)}
    children = [{"fields": {"measure": entry("revenue"), "period": entry({"kind": "month", "month": month}),
                 "grouping": entry(None), "operation": entry("aggregate"), "output": entry({"type": "number", "output": "scalar"}),
                 "predicates": {**entry([]), "exact": True}}} for month in months]
    fields = unknown_contract()["fields"]
    fields.update(measure=entry("revenue"), operation=entry("ordered_items"), output=entry({"type": "list", "output": "items"}))
    return {"origin": "deterministic", "items": children, "evidence": proof}, fields


def _ranking_criterion_evidence(question, names, profile, criteria):
    """Close two reviewed customer criteria only when the entire request is consumed."""
    if not isinstance(question, str) or not isinstance(criteria, dict) or not criteria:
        return None
    text = strip_accents(question).lower()
    if len(text) != len(question) or any(c in text for c in '\r\n;'):
        return None
    labels = ("Khách trung thành nhất", "Khách hay đổi ý nhất")
    if not any(label in criteria and re.search(r"\b" + re.escape(
            strip_accents(label).lower().removeprefix("khach ")) + r"\b", text) for label in labels):
        return None
    from src.plan.names import RAW
    from src.plan.rules import ranking_criterion_source
    from src.plan.semantic import _cn
    if (names is None or profile.get("source_errors") or profile.get("unmatched_declared_sources")
            or "customer" not in (profile.get("fields") or ())
            or not (set(RAW) | {"item", "customer", "job", "payment_method"}) <= getattr(names, "pairs", {}).keys()
            or not isinstance(getattr(names, "staff_aliases", None), dict)
            or any(not isinstance(getattr(names, key, None), (set, list, tuple)) for key in ("ckeys", "pmc"))):
        return None
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not isinstance(b, dict) or not isinstance(b.get("roles"), dict) or not b["roles"]
            or not b.get("source_identities") or any(not isinstance(identity, dict) or any(
                not isinstance(identity.get(key), str) or not identity[key]
                for key in ("declared", "extracted", "identity", "transform")) for identity in b["source_identities"])
            for b in bindings):
        return None
    sales = [(i, b) for i, b in enumerate(bindings) if {"order_id", "ordered_at"} <= set(b["roles"].values())
             and {"customer_id", "customer_name", "customer_phone"} & set(b["roles"].values())]
    if not sales:
        return None
    # Literal names can contain the policy's words, including names in another role.
    identities = {fold(_cn(label) if role == "customer" else label)
              for role, pairs in names.pairs.items() for label, _ in pairs if isinstance(label, str) and label}
    identities.update(fold(_cn(label)) for label in names.ckeys)
    identities.update(fold(label) for label in (*names.pmc, *names.staff_aliases))
    words = re.sub(r"[^\w\s]", " ", text)
    if any(label and re.search(r"(?<!\w)" + r"\s+".join(map(re.escape, label.split())) + r"(?!\w)", words)
           for label in identities):
        return None
    matches = []
    for label in labels:
        template = (criteria or {}).get(label)
        if not template or template["measure"] not in (profile.get("measures") or ()):
            continue
        attribute = re.escape(strip_accents(label).lower().removeprefix("khach "))
        spans = list(re.finditer(r"\b" + attribute + r"\b", text))
        if len(spans) != 1:
            continue
        criterion, = spans
        # Mask only the approved label's internal 'hay'; external alternatives stay ambiguous.
        masked = question[:criterion.start()] + " " * len(criterion[0]) + question[criterion.end():]
        period = _question_semantics(masked, profile, names=names)["fields"]["period"]
        if period["state"] != "known" or "period" in period["value"] or len(period["evidence"]) != 1:
            continue
        time = period["evidence"][0]
        start, end = time["start"], time["end"]
        if re.fullmatch(r"\d{1,2}\s*[/\-]\s*\d{2}", time["text"]):
            continue  # Bare short month/day is not a closed period.
        preposition = re.search(r"\b(?:trong|vao)\s+$", text[:start])
        request = " ".join((text[:preposition.start() if preposition else start] + " " + text[end:]).split()).strip(" ,?.!")
        cohort = r"(?:trong (?:so |cac )?khach(?: hang)?,? )?"
        winner = (rf"(?:khach(?: hang)? nao {attribute}|(?:ai|nguoi nao)(?: la)? (?:khach(?: hang)? )?{attribute}"
                  rf"|khach(?: hang)? {attribute} la ai)")
        if not re.fullmatch(cohort + winner + r"(?: cua (?:cua hang|tiem|shop))?", request):
            continue
        proof = [{"source": "question", "start": criterion.start(), "end": criterion.end(),
                  "text": question[criterion.start():criterion.end()]},
                 {"source": "question", "start": 0, "end": len(question), "text": question},
                 ranking_criterion_source(label)]
        proof.extend({"source": "semantic", "pointer": f"/source_bindings/{i}", "source_id": identity}
                     for i, binding in sales for identity in binding["source_identities"])
        entry = lambda value: {"state": "known", "value": value, "evidence": deepcopy(proof)}
        args = deepcopy(template.get("args", {}))
        matches.append({"measure": {**entry(template["measure"]), "required_args": args},
            "period": period, "grouping": entry(template["by"]), "operation": entry("ranking"),
            "output": entry({"type": template["type"], "output": "key", "k": 1}),
            "predicates": {**entry([]), "exact": True, "ranking_scope": {"args": args, "pick": deepcopy(template["pick"])}}})
    return matches[0] if len(matches) == 1 else None


def source_plan(question, names, contract):
    """Build a plan from a closed, deterministic question and source binding."""
    if not contract or contract["origin"] != "deterministic":
        return None
    if contract["fields"]["predicates"].get("mtd_comparison"):
        # A request proof does not certify complete source projection.
        return None
    if payment_plan := contract.get("ordered_channel_plan") or contract.get("ordered_payment_plan"):
        return payment_plan
    fields = contract["fields"]
    predicates = fields["predicates"]
    comparison = fields["comparison"]
    unit = fields["unit"]
    ranking = predicates.get("ranking_scope")
    if (ranking and predicates["state"] == "known" and predicates.get("exact") is True and not predicates["value"]
            and all(fields[key]["state"] == "known" for key in ("measure", "period", "grouping", "operation", "output"))
            and fields["operation"]["value"] == "ranking" and fields["grouping"]["value"] == "customer"
            and fields["output"]["value"] == {"type": "string", "output": "key", "k": 1}):
        return {"type": fields["output"]["value"]["type"], "measure": fields["measure"]["value"],
                **({"args": deepcopy(ranking["args"])} if ranking["args"] else {}),
                "period": fields["period"]["value"], "by": fields["grouping"]["value"], "pick": deepcopy(ranking["pick"])}
    if (unit.get("exclusive_argument") is True and unit.get("unfiltered") is True
            and unit.get("argument") == "base_unit" and unit["state"] == "known"
            and all(fields[key]["state"] == "known" for key in ("measure", "period", "grouping", "operation", "output"))
            and fields["measure"]["value"] == "qty" and fields["grouping"]["value"] is None
            and fields["operation"]["value"] == "aggregate"
            and fields["output"]["value"] == {"type": "number", "output": "scalar"}):
        return {"type": "number", "measure": "qty", "args": {"base_unit": unit["value"]},
                "period": fields["period"]["value"]}
    if predicates.get("shift_scope") is True and comparison.get("shift_scope") is True:
        return {"type": "percent", "measure": fields["measure"]["value"],
                "period": fields["period"]["value"], "where": predicates["value"],
                "compare": comparison["value"]}
    if predicates.get("exact") is True:
        keys = ("measure", "period", "grouping", "output")
        if not all(fields[key]["state"] == "known" for key in keys):
            return None
        measure, period, grouping, output = (fields[key]["value"] for key in keys)
        plan = {"type": output["type"], "measure": measure, "period": period,
                "where": predicates["value"]}
        if predicates.get("debt_snapshot_cutoff"):
            return {**plan, "by": grouping, "pick": {"output": "count"}}
        if predicates.get("sold_device_scope") or measure in {"tradein_total", "customer_pays", "order_count"}:
            operation = fields["operation"]["value"]
            if operation == "aggregate":
                return plan
            if operation == "share" and comparison["state"] == "known":
                return {**plan, "compare": comparison["value"]}
            if operation == "ranking" and predicates.get("sold_device_scope"):
                return {**plan, "by": grouping,
                        "pick": {"output": "key", "order": "desc", "k": output["k"]}}
    channel = getattr(names, "counter_channel", None)
    if channel is not None and getattr(names, "counter_channel_aliases", ()):
        month = counter_revenue_share_month(question)
        if month:
            return {"type": "percent", "measure": "revenue",
                    "period": {"kind": "month", "month": month},
                    "where": [{"field": "channel", "value": channel}],
                    "compare": {"kind": "share"}}
    return None


def question_evidence(question, names, profile, *, as_of=None, calendar=None, shift_policy=False, ranking_criteria=None):
    result = _question_semantics(question, profile, names=names)
    mtd = _mtd_comparison_evidence(question, names, profile, result, calendar, as_of)
    if mtd:
        result["fields"].update(mtd)
        return result
    tet_comparison = _tet_comparison_evidence(question, names, profile, as_of, calendar)
    if tet_comparison:
        result["fields"].update(tet_comparison)
        return result
    ordered = _ordered_month_evidence(question, names, profile, as_of)
    if ordered:
        result["ordered_clauses"], result["fields"] = ordered
        return result
    count = _closed_order_count_evidence(question, names, profile, result)
    if count:
        result["fields"].update(count)
        return result
    channel_pair = _ordered_channel_revenue(question, names, profile, result)
    if channel_pair:
        result["ordered_channel_plan"], result["ordered_clauses"], fields = channel_pair
        result["fields"].update(fields)
        return result
    ranking = _ranking_criterion_evidence(question, names, profile, ranking_criteria)
    if ranking:
        result["fields"].update(ranking)
        return result
    quantity_unit = _quantity_unit_evidence(question, names, profile, result)
    if not quantity_unit or quantity_unit["unit"]["state"] != "known":
        quantity_unit = _partial_quantity_unit_evidence(question, names, profile, result) or quantity_unit
    if quantity_unit:
        result["fields"].update(quantity_unit)
    delivery = _delivery_order_evidence(question, names, profile, as_of)
    if delivery:
        result["fields"].update(delivery)
    phone_financial = _phone_financial_evidence(question, names, profile, result)
    if phone_financial:
        result["fields"].update(phone_financial)
        return result  # The closed request has no independent item/entity scope.
    sold_device = _sold_device_evidence(question, names, profile, result)
    if sold_device:
        result["fields"].update(sold_device)
        return result
    debt_snapshot = _debt_snapshot_count_evidence(question, names, profile, as_of)
    if debt_snapshot:
        result["fields"].update(debt_snapshot)
        return result
    shift_comparison = _shift_comparison_evidence(question, names, profile, result, shift_policy)
    if shift_comparison:
        result["fields"].update(shift_comparison)
        return result
    payment_pair = _ordered_payment_revenue(question, names, profile, result)
    if payment_pair:
        result["ordered_payment_plan"], payment_fields = payment_pair
        result["fields"].update(payment_fields)
        return result
    # Missing sources can hide a same-name identity in another role: absence is not evidence.
    if names is None or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return result
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") or not isinstance(b.get("roles"), dict) for b in bindings):
        return result
    counter_aliases = getattr(names, "counter_channel_aliases", ())
    counter_month = counter_revenue_share_month(question) if counter_aliases else None
    mentioned = {}
    for role, pairs in names.pairs.items():
        if role not in ENTITY_ROLES:
            continue
        for label, key in pairs:
            if not isinstance(label, str) or not label:
                continue
            if role == "channel" and counter_aliases and fold(label) in counter_aliases and counter_month is None:
                continue
            numeric = any(c.isdecimal() for c in label) and not any(c.isalpha() for c in label)
            edge = r"\d" if numeric else r"\w"
            for match in re.finditer(r"(?<!" + edge + r")" + re.escape(label) + r"(?!" + edge + r")", question, re.IGNORECASE):
                if not entity_span_allowed(question, match.start(), match.end(), field=role):
                    continue
                entry = mentioned.setdefault((match.start(), match.end()), {"roles": set(), "keys": set()})
                entry["roles"].add(role)
                entry["keys"].add((role, key))
    values, evidence = [], []
    for (start, end), entry in sorted(mentioned.items()):
        if len(entry["roles"]) != 1 or len(entry["keys"]) != 1:
            continue
        # The executor can resolve another role through canonical/accent folding.
        # A literal match alone therefore cannot prove that role is unique.
        resolved = {}
        ambiguous = False
        value = question[start:end]
        for candidate_role in names.pairs:
            if candidate_role not in schema.FIELDS:
                continue
            try:
                identities = names.resolve(candidate_role, value)
            except schema.PlanError as error:
                if str(error).startswith(f"{candidate_role} ambiguous:"):
                    ambiguous = True
                continue
            if len(identities) != 1:
                ambiguous = True
            if identities:
                resolved[candidate_role] = identities
        if ambiguous or len(resolved) != 1:
            continue
        role = next(iter(entry["roles"]))
        if role not in resolved:
            continue
        refs = [(i, b) for i, b in enumerate(bindings) if set(b.get("roles", {}).values()) & SOURCE_ROLES[role]]
        if not refs:
            continue
        values.append({"value": question[start:end], "role": role})
        evidence.append({"source": "question", "start": start, "end": end, "text": question[start:end]})
        for i, binding in refs:
            evidence.append({"source": "semantic", "pointer": f"/source_bindings/{i}",
                             "source_id": binding["source_identities"][0]})
    if values:
        result["fields"]["entities"] = {"state": "known", "value": values, "evidence": evidence}
        _entity_comparison(question, values, evidence, result)
    return result


def _entity_comparison(question, entities, evidence, result):
    """Only explicit, ordered same-role comparisons establish numerator/base filters."""
    if len(entities) != 2 or entities[0]["role"] != entities[1]["role"]:
        return
    role = entities[0]["role"]
    role_word = {"staff": "nhan vien", "customer": "khach hang", "item": "mat hang"}.get(role)
    if not role_word:
        return
    first, second = (re.escape(strip_accents(e["value"]).lower()) for e in entities)
    prefix = r"doanh thu cua " + role_word + " " + first + " "
    endings = [("pct_vs", "where", r"so voi " + role_word + " " + second + r" tang bao nhieu phan tram[?]?"),
               ("share", "denom_where", r"chiem bao nhieu phan tram trong tong doanh thu cua " + role_word + " " + second + r"[?]?")]
    for kind, scope, ending in endings:
        if re.fullmatch(prefix + ending, strip_accents(question).lower().strip()):
            numerator = {"field": role, "value": entities[0]["value"]}
            denominator = {"field": role, "value": entities[1]["value"]}
            proof = evidence + [{"source": "question", "start": 0, "end": len(question), "text": question}]
            result["fields"]["comparison"] = {"state": "known", "value": {"kind": kind, scope: [denominator]}, "evidence": proof}
            result["fields"]["predicates"] = {"state": "known", "value": [numerator], "evidence": proof}
            result["fields"]["output"] = {"state": "known", "value": {"type": "percent", "output": "scalar"}, "evidence": proof}


def walk_plans(plan, path="$"):
    yield path, plan
    for i, child in enumerate(plan.get("items") or []):
        yield from walk_plans(child, f"{path}.items[{i}]")
    other = (plan.get("compare") or {}).get("other")
    if isinstance(other, dict):
        yield from walk_plans(other, path + ".compare.other")


def plan_output(plan):
    t, by, pick = plan.get("type"), plan.get("by"), plan.get("pick") or {}
    if "items" in plan:
        return {"type": t, "output": "items"}
    output = pick.get("output") or ({"table": "table", "list": "key", "number": "value", "percent": "value"}.get(t, "key") if by else "scalar")
    if t == "string" and by in {"day", "week", "month"} and output == "key":
        t = "date"
    out = {"type": t, "output": output}
    if by:
        out["k"] = pick.get("k", 1 if t in {"number", "percent", "date", "string"} else None)
    return out


def plan_operation(plan):
    if "items" in plan:
        return "ordered_items"
    if plan.get("compare"):
        return plan["compare"]["kind"]
    if plan.get("having"):
        return "threshold"
    return "ranking" if plan.get("by") else "aggregate"


def _period_identity(period):
    """Canonicalize only equivalent explicit month representations, not guesses."""
    if not isinstance(period, dict):
        return period
    if "period" in period:
        return {key: _period_identity(value) for key, value in period.items()}
    result = dict(period)
    if period.get("kind") == "month":
        month, year = period.get("month"), period.get("year")
        if type(month) is int and type(year) is int and 1 <= month <= 12:
            result["month"] = f"{year:04}-{month:02}"
            result.pop("year", None)
        elif isinstance(month, str):
            match = re.fullmatch(r"(\d{4})-(\d{1,2})", month)
            if match and 1 <= int(match[2]) <= 12 and (year is None or year == int(match[1])):
                result["month"] = f"{int(match[1]):04}-{int(match[2]):02}"
                result.pop("year", None)
    return result


def _period_matches(expected, actual, leaf, as_of, calendar):
    """Compare the date scopes the executor uses, with no model interpretation."""
    if _period_identity(expected) == _period_identity(actual):
        return True
    if as_of is None:
        return False
    # These measures read a snapshot at the cutoff, ignoring the range start.
    snapshot = leaf.get("measure") in {
        "stock", "stock_big", "stock_value", "debt_left", "debt_age", "instalments_due", "instalments_left",
        "instalments_overdue", "instalments_matured", "overdue_customers", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"}

    def scope(value, base=None):
        if value is None and snapshot:
            value = {"kind": "until", "date": periods._date(as_of).isoformat()}
        if value == "previous":
            start, end = periods.previous(base, as_of, calendar)
        elif value == "same_period_last_year":
            start, end = periods.last_year(base, as_of, calendar)
        else:
            start, end = periods.resolve(value, as_of, calendar)
        end = min(end, periods._date(as_of))
        return end if snapshot else (start, end)

    try:
        if isinstance(expected, dict) and "period" in expected:
            return isinstance(actual, dict) and "period" in actual \
                and scope(expected["period"]) == scope(actual["period"]) \
                and scope(expected.get("vs"), expected["period"]) == scope(actual.get("vs"), actual["period"])
        return scope(expected) == scope(actual)
    except (schema.PlanError, TypeError, ValueError, KeyError):
        return False


def _predicate_identity(predicate):
    field, op, value = predicate.get("field"), predicate.get("op", "eq"), predicate.get("value")
    if field in ENTITY_ROLES:
        value = value.casefold() if isinstance(value, str) else [v.casefold() if isinstance(v, str) else v for v in value] if isinstance(value, list) else value
    return field, op, json.dumps(value, ensure_ascii=False, sort_keys=True)


def _filter_identities(filters):
    return {_predicate_identity(predicate) for predicate in filters or []}


def _device_filter_identities(filters):
    """Canonicalize only equivalent source predicates for a proved device scope."""
    from src.plan.semantic import _attribute_key
    result = set()
    for predicate in filters or []:
        field, op, value = predicate["field"], predicate.get("op", "eq"), predicate["value"]
        if field == "item_group" and op in {"eq", "in"}:
            values = value if op == "in" else [value]
            if all(isinstance(v, str) for v in values):
                result.add((field, "members", frozenset(map(fold, values))))
                continue
        if field in {"model_line", "brand"} and op == "eq" and isinstance(value, str):
            result.add((field, op, _attribute_key(value)))
            continue
        result.add(_predicate_identity(predicate))
    return result


def _shift_operand(filters, value):
    if len(filters or ()) != 1:
        return False
    predicate = filters[0]
    return predicate.get("field") == "shift" and (predicate.get("op", "eq"), predicate.get("value")) in (
        ("eq", value), ("in", [value]))


def check_intent(plan, contract, *, as_of=None, calendar=None):
    ordered = contract.get("ordered_clauses")
    if isinstance(ordered, dict) and ordered.get("origin") == "deterministic":
        children = ordered.get("items") or []
        actual = plan.get("items")
        if (plan.get("type") != "list" or set(plan) != {"type", "items"} or not isinstance(actual, list)
                or len(actual) != len(children) or not children):
            return [{"field": "ordered_clauses", "state": "contradiction", "plan_path": "$",
                     "expected_length": len(children), "actual_length": len(actual) if isinstance(actual, list) else None,
                     "evidence": ordered.get("evidence", [])}]
        root_fields = {key: entry for key, entry in contract.get("fields", {}).items() if key in {"output", "operation"}}
        findings = check_intent(plan, {"fields": root_fields}, as_of=as_of, calendar=calendar)
        for i, (leaf, clause) in enumerate(zip(actual, children, strict=True)):
            if not isinstance(leaf, dict) or "items" in leaf or leaf.get("type") in {"unsupported", "unanswerable", "list", "table"}:
                findings.append({"field": "ordered_clauses", "state": "contradiction", "plan_path": f"$.items[{i}]",
                                 "expected": "one scalar answer", "actual": leaf.get("type") if isinstance(leaf, dict) else None,
                                 "evidence": ordered.get("evidence", [])})
                continue
            inherited = {key: entry for key, entry in contract.get("fields", {}).items() if key not in {"output", "operation"}}
            owned = {key: entry for key, entry in clause.get("fields", {}).items() if entry.get("state") == "known"}
            effective = {"fields": {**inherited, **owned}}
            for finding in check_intent(leaf, effective, as_of=as_of, calendar=calendar):
                path = finding.get("plan_path", "$")
                findings.append({**finding, "plan_path": f"$.items[{i}]" + path[1:]})
        return findings
    findings = []
    device_scope = contract.get("fields", {}).get("predicates", {}).get("sold_device_scope")
    filter_keys = _device_filter_identities if device_scope else _filter_identities
    for field, entry in contract.get("fields", {}).items():
        if entry.get("state") != "known":
            continue
        expected = entry["value"]
        for path, leaf in walk_plans(plan):
            if leaf.get("type") in {"unsupported", "unanswerable"}:
                continue
            if field == "entities":
                scopes = [("where", leaf.get("where") or [])]
                compare = leaf.get("compare") or {}
                scopes += [("compare." + key, compare.get(key) or []) for key in ("where", "denom_where")]
                for scope, filters in scopes:
                    for i, w in enumerate(filters):
                        if w["field"] not in ENTITY_ROLES:
                            continue
                        values = w["value"] if isinstance(w.get("value"), list) else [w.get("value")]
                        for entity in expected:
                            if any(isinstance(v, str) and v.casefold() == entity["value"].casefold() for v in values):
                                findings.append({"field": field, "state": "match" if w["field"] == entity["role"] else "contradiction",
                                                 "expected": entity["role"], "actual": w["field"], "evidence": entry["evidence"],
                                                 "plan_path": f"{path}.{scope}[{i}]"})
                continue
            if field in {"output", "operation", "comparison"} and path != "$":
                continue
            if "items" in leaf and field not in {"output", "operation"}:
                continue
            if field == "predicates":
                actual = leaf.get("where") or []
                expected_filters, actual_filters = filter_keys(expected), filter_keys(actual)
                matches = expected_filters <= actual_filters
                scope = {}
                if entry.get("shift_scope") is True:
                    matches = (_shift_operand(actual, "afternoon")
                               and not any(leaf.get(key) for key in ("args", "having", "pick")))
                    scope = {"exact": True}
                elif entry.get("tet_comparison_scope") is True:
                    matches = (not actual and not any(leaf.get(key) for key in ("args", "having", "pick"))
                               and not set(leaf.get("compare") or {}) - {"kind", "vs"})
                    scope = {"exact": True}
                elif entry.get('mtd_comparison') is True:
                    compare = leaf.get('compare') or {}
                    matches = (expected_filters == actual_filters and not any(leaf.get(key) for key in
                               ('args', 'by', 'having', 'pick', 'items'))
                               and compare.get('kind') == 'pct_change' and not set(compare) - {'kind', 'vs'})
                    scope = {'exact': True}
                elif entry.get("exact") is True:
                    equivalent = device_scope.get("equivalent_where") if device_scope else None
                    same = expected_filters == actual_filters or equivalent is not None and filter_keys(equivalent) == actual_filters
                    ranking = entry.get("ranking_scope")
                    expected_args = ranking["args"] if ranking else {}
                    matches = (same and (leaf.get("args") or {}) == expected_args
                               and not set(leaf.get("compare") or {}) - {"kind", "denom_where"})
                    scope = {"expected_args": expected_args, "actual_args": leaf.get("args") or {}, "exact": True}
                    if ranking:
                        pick = leaf.get("pick") or {}
                        matches = matches and not leaf.get("compare") and not leaf.get("having") and (
                            {"order": pick.get("order", "desc"), "k": pick.get("k", 1), "output": pick.get("output", "key")} == ranking["pick"])
                    if device_scope and device_scope["pick_order"]:
                        order = (leaf.get("pick") or {}).get("order", "desc")
                        matches = matches and order == device_scope["pick_order"]
                        scope.update(expected_order=device_scope["pick_order"], actual_order=order)
                    cutoff = entry.get("debt_snapshot_cutoff")
                    if cutoff is not None:
                        try:
                            start, end = periods.resolve(leaf.get("period") or {"kind": "all"}, as_of, calendar)
                            actual_cutoff = end.isoformat() if start is None or start <= end else None
                        except (schema.PlanError, TypeError, ValueError, KeyError):
                            actual_cutoff = None
                        # The debt executor already filters positive orders before grouping.
                        having = leaf.get("having")
                        allowed_having = (None, {"op": "gt", "value": 0})
                        matches = (matches and cutoff == actual_cutoff and not leaf.get("compare")
                                   and having in allowed_having)
                        scope.update(expected_cutoff=cutoff, actual_cutoff=actual_cutoff,
                                     allowed_having=allowed_having, actual_having=having)
                findings.append({"field": field, "state": "match" if matches else "contradiction", "expected": expected,
                                 "actual": actual, "evidence": entry["evidence"], "plan_path": path, **scope})
                continue
            if field == "period" and "period" in expected and ".compare.other" in path:
                continue
            actual = {"measure": leaf.get("measure"), "period": leaf.get("period"),
                      "unit": (leaf.get("args") or {}).get("base_unit", (leaf.get("args") or {}).get("unit")),
                      "grouping": leaf.get("by"), "operation": plan_operation(leaf), "output": plan_output(leaf),
                      "comparison": leaf.get("compare") or {}}.get(field)
            if field == "unit" and actual is None and entry.get("argument") == "base_unit" and not entry.get("unfiltered") and any(
                    w["field"] in {"item", "item_group", "size", "brand", "ingredient", "rx", "model_line"}
                    for w in leaf.get("where") or []):
                # An exact source scope may already select only this unit; its units
                # are not established by the question contract alone.
                findings.append({"field": field, "state": "unknown", "expected": expected, "actual": actual,
                                 "evidence": entry["evidence"], "plan_path": path,
                                 "reason": "selected item base units require source proof"})
                continue
            if field == "period" and "period" in expected:
                compare = leaf.get("compare") or {}
                actual = {"period": leaf.get("period"), "vs": (compare["other"].get("period") if "other" in compare else compare.get("vs", "previous")) if compare.get("kind") in {"diff", "pct_change"} else None}
            if field == "comparison":
                # An omitted denominator denotes the complete population in the executor.
                actual = {**actual, **{k: actual.get(k) or [] for k in ("where", "denom_where") if k in expected}}
            if field == "comparison":
                if entry.get("shift_scope") is True:
                    matches = (set(actual) == {"kind", "where"} and actual["kind"] == "pct_vs"
                               and _shift_operand(actual["where"], "morning"))
                else:
                    matches = all(filter_keys(actual.get(k)) == filter_keys(v) if k in {"where", "denom_where"}
                                  else actual.get(k) == v for k, v in expected.items())
            elif field == "period":
                matches = _period_matches(expected, actual, leaf, as_of, calendar)
            elif field == "measure":
                # Counting order groups after a revenue threshold still returns orders.
                count_groups = (leaf.get("pick") or {}).get("output") == "count"
                matches = actual == expected
                if count_groups and actual in {"revenue", "qty", "gross_profit", "order_count"}:
                    matches = expected == "order_count" and actual == "order_count" and leaf.get("by") == "order"
                matches = matches or (
                    expected == "order_count" and actual == "revenue" and leaf.get("type") == "number"
                    and leaf.get("by") == "order" and count_groups
                    and bool(leaf.get("having")) and not leaf.get("compare")
                    and not (leaf.get("args") or {}).get("per_day"))
                if entry.get("required_args"):
                    required = entry["required_args"]
                    arguments = leaf.get("args") or {}
                    matches = matches and all(arguments.get(k) == v for k, v in required.items())
                    if not matches and actual == expected:
                        actual = {"measure": actual, "args": arguments}
            elif field == "unit" and isinstance(expected, str) and isinstance(actual, str):
                matches = fold(expected) == fold(actual)
                argument = entry.get("argument")
                if argument in {"base_unit", "unit"}:
                    arguments = leaf.get("args") or {}
                    matches = matches and argument in arguments
                    if entry.get("exclusive_argument"):
                        matches = matches and set(arguments) == {argument}
            else:
                matches = all(actual.get(k) == v for k, v in expected.items()) if field == "output" else actual == expected
            if field == "output" and entry.get("required_grouping"):
                matches = matches and leaf.get("by") == entry["required_grouping"]
            if field == "unit" and entry.get("unfiltered") and leaf.get("where"):
                matches = False
            finding = {"field": field, "state": "match" if matches else "contradiction"}
            if field == "unit" and entry.get("argument") == "base_unit" and not matches:
                # Explain the existing key requirement before bounded feedback
                # can truncate the evidence. Matching decisions stay unchanged.
                arguments = leaf.get("args") or {}
                finding.update(expected_argument="base_unit", actual_argument=(
                    "base_unit" if "base_unit" in arguments else "unit" if "unit" in arguments else None),
                    reason="base-unit selection requires args.base_unit; args.unit requests conversion")
            if field == "unit" and entry.get("argument") == "unit" and "unit" not in (leaf.get("args") or {}):
                finding.update(expected_argument="unit", actual_argument="base_unit" if "base_unit" in (leaf.get("args") or {}) else None,
                               reason="target conversion requires args.unit; args.base_unit selects a cohort")
            if field == "unit" and entry.get("exclusive_argument"):
                arguments = leaf.get("args") or {}
                argument = entry.get("argument")
                if set(arguments) != {argument}:
                    finding.update(expected_argument=argument, actual_argument="+".join(sorted(arguments)) or None,
                                   reason=f"this single total requires only args.{argument}; extra arguments change the requested quantity")
            if field == "unit" and entry.get("unfiltered") and leaf.get("where"):
                finding.update(expected_scope="all_items", actual_scope="filtered",
                               reason="the whole unit request establishes no item or other filter; retain the complete requested cohort")
            finding.update(expected=expected, actual=actual, evidence=entry["evidence"], plan_path=path)
            findings.append(finding)
    return findings


def extraction_messages(question, as_of, profile):
    return [{"role": "system", "content": (
        "Extract an evidence contract from the original question. Return one bare JSON object with fields. "
        "Each field is {state:known|unknown,value:...,evidence:[{source:question,start:int,end:int,text:str}]}. "
        "Offsets are code points in the exact question. Unknown or ambiguous meanings MUST stay unknown. "
        "Allowed fields: measure (DSL measure), entities ([{value,role}]), period (DSL period), unit (string), "
        "period may also be {period:DSL period,vs:DSL period|previous|same_period_last_year} for a comparison base. "
        "grouping (DSL by), operation (aggregate|ranking|threshold|ordered_items|comparison kind), "
        "output ({type,output:scalar|key|value|table|count|share|items,k?:integer}). "
        "Your interpretation is a hypothesis, never proof. Do not invent entities or infer absent information." )},
        {"role": "user", "content": json.dumps({"question": question, "as_of_date": as_of,
             "profile": profile, "measures": sorted(schema.MEASURES), "groupings": sorted(schema.BY),
             "periods": {k: sorted(v) for k, v in schema.PERIOD_KEYS.items()}, "comparisons": sorted(schema.COMPARE)}, ensure_ascii=False)}]
