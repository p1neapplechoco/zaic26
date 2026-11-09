"""Evidence contracts, deliberately conservative about what a question establishes.

Exact source-backed names establish roles. A bounded set of explicit question
phrases establishes semantic contracts; model contracts remain hypotheses.
"""
import json
import re
from copy import deepcopy

from src.plan import schema
from src.plan.semantic import fold
from src.normalizer.vn_text import strip_accents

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
            and ("k" not in value or isinstance(value["k"], int) and not isinstance(value["k"], bool) and value["k"] >= 1)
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


def validate_evidence(question, contract, *, origin=None, profile=None, names=None):
    """Discard unsupported assertions and invalid code-point spans, never guess a repair."""
    result = unknown_contract(origin or (contract.get("origin", "model") if isinstance(contract, dict) else "model"))
    if not isinstance(contract, dict) or not isinstance(contract.get("fields"), dict):
        return result
    for field in FIELDS:
        entry = contract["fields"].get(field)
        if not isinstance(entry, dict) or entry.get("state") != "known" or not _valid_value(field, entry.get("value")):
            continue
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
            safe = question_evidence(question, names, profile or {})["fields"]["entities"] if names else {}
            if safe.get("state") != "known" or any(v not in safe["value"] for v in entry["value"]):
                continue
        result["fields"][field] = deepcopy(entry)
    return result


def _question_semantics(question):
    """Small explicit language contracts; ambiguity leaves each field unknown.

    These are independent question facts, never model-produced interpretations.
    Exact offsets are retained; unusual Unicode normalization stays unknown.
    """
    result = unknown_contract()
    text = strip_accents(question).lower()
    if len(text) != len(question) or re.search(r"\b(?:khong can|khong hoi|bo qua|hoac|hay|lan luot|tuong ung)\b", text):
        return result

    def set_field(field, value, matches):
        result["fields"][field] = {"state": "known", "value": value, "evidence": [
            {"source": "question", "start": m.start(), "end": m.end(), "text": question[m.start():m.end()]} for m in matches]}

    metrics = []
    for value, pattern in (("revenue", r"\bdoanh thu\b"), ("qty", r"\bso luong (?:da )?ban\b"),
                           ("order_count", r"\bso (?:luong )?(?:don hang|hoa don)\b")):
        matches = list(re.finditer(pattern, text))
        if matches:
            metrics.append((value, matches))
    modifiers = re.search(r"\b(?:trung binh|binh quan|thuan|loi nhuan|gia von|nhap|ton kho|ty le huy|chia cho|moi (?:don|hoa don|phieu|san pham|mat hang|don vi))\b", text)
    status_scope = re.search(r"\b(?:huy|tra lai|dang giao)\b", text)
    if len(metrics) == 1 and not modifiers and not (metrics[0][0] == "order_count" and status_scope):
        set_field("measure", *metrics[0])
    table = re.search(r"\b(?:lap|tra ve) bang\b", text)
    listing = re.search(r"\b(?:liet ke|tra ve) danh sach\b", text)
    if table and not listing:
        set_field("output", {"type": "table", "output": "table"}, [table])
    elif listing and not table:
        set_field("output", {"type": "list"}, [listing])
    else:
        scalar = re.search(r"\btong (?:doanh thu|so luong (?:da )?ban)\b.*\bla bao nhieu\b", text)
        if scalar and not re.search(r"\b(?:theo|tung|so voi|danh sach|bang|phan tram|ty trong)\b", text):
            set_field("output", {"type": "number", "output": "scalar"}, [scalar])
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
    for m in re.finditer(r"\bthang (0?[1-9]|1[0-2])(?:/| nam )(20\d{2})\b", text):
        found.append((m, {"kind": "month", "month": f"{m[2]}-{int(m[1]):02}"}))
    found.sort(key=lambda pair: pair[0].start())
    # A named period after from/to is an interval boundary, not the whole scope.
    if any(re.search(r"\b(?:tu|den)\s+(?:(?:dau|cuoi)\s+)?$", text[:m.start()]) for m, _ in found):
        found = []
    if len(found) == 1 and not re.search(r"\b(?:so voi|nam truoc|nam sau)\b", text):
        set_field("period", found[0][1], [found[0][0]])
    elif len(found) == 2 and re.fullmatch(r"\s+so voi\s+", text[found[0][0].end():found[1][0].start()]):
        set_field("period", {"period": found[0][1], "vs": found[1][1]}, [m for m, _ in found])
        diff = re.search(r"\bchenh lech bao nhieu\b", text)
        if diff and not re.search(r"\b(?:phan tram|%)", text):
            set_field("operation", "diff", [diff])
    unit = re.search(r"\bquy doi sang don vi (kg|g|lit|ml|ly|cai|hop|thung|vien|chai)\b", text)
    if unit:
        set_field("unit", unit[1], [unit])
    status = re.search(r"\bchi tinh don da hoan thanh\b", text)
    if status:
        set_field("predicates", [{"field": "status", "value": "completed"}], [status])
    denominator = re.search(r"\bchiem bao nhieu phan tram (?:tren )?tong doanh thu(?:[?.]|$)", text)
    if denominator:
        set_field("comparison", {"kind": "share", "denom_where": []}, [denominator])
    return result


def question_evidence(question, names, profile):
    result = _question_semantics(question)
    # Missing sources can hide a same-name identity in another role: absence is not evidence.
    if names is None or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return result
    bindings = profile.get("source_bindings") or []
    if not bindings or any(not b.get("source_identities") for b in bindings):
        return result
    mentioned = {}
    for role, pairs in names.pairs.items():
        if role not in ENTITY_ROLES:
            continue
        for label, key in pairs:
            if not isinstance(label, str) or not label:
                continue
            for match in re.finditer(r"(?<!\w)" + re.escape(label) + r"(?!\w)", question, re.IGNORECASE):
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


def _predicate_identity(predicate):
    field, op, value = predicate.get("field"), predicate.get("op", "eq"), predicate.get("value")
    if field in ENTITY_ROLES:
        value = value.casefold() if isinstance(value, str) else [v.casefold() if isinstance(v, str) else v for v in value] if isinstance(value, list) else value
    return field, op, json.dumps(value, ensure_ascii=False, sort_keys=True)


def _filter_identities(filters):
    return {_predicate_identity(predicate) for predicate in filters or []}


def check_intent(plan, contract):
    findings = []
    for field, entry in contract.get("fields", {}).items():
        if entry.get("state") != "known":
            continue
        expected = entry["value"]
        for path, leaf in walk_plans(plan):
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
                matches = _filter_identities(expected) <= _filter_identities(actual)
                findings.append({"field": field, "state": "match" if matches else "contradiction", "expected": expected,
                                 "actual": actual, "evidence": entry["evidence"], "plan_path": path})
                continue
            if field == "period" and "period" in expected and ".compare.other" in path:
                continue
            actual = {"measure": leaf.get("measure"), "period": leaf.get("period"),
                      "unit": (leaf.get("args") or {}).get("base_unit", (leaf.get("args") or {}).get("unit")),
                      "grouping": leaf.get("by"), "operation": plan_operation(leaf), "output": plan_output(leaf),
                      "comparison": leaf.get("compare") or {}}.get(field)
            if field == "period" and "period" in expected:
                compare = leaf.get("compare") or {}
                actual = {"period": leaf.get("period"), "vs": (compare["other"].get("period") if "other" in compare else compare.get("vs", "previous")) if compare.get("kind") in {"diff", "pct_change"} else None}
            if field == "comparison":
                # An omitted denominator denotes the complete population in the executor.
                actual = {**actual, **{k: actual.get(k) or [] for k in ("where", "denom_where") if k in expected}}
            if field == "comparison":
                matches = all(_filter_identities(actual.get(k)) == _filter_identities(v) if k in {"where", "denom_where"}
                              else actual.get(k) == v for k, v in expected.items())
            elif field == "period":
                matches = _period_identity(expected) == _period_identity(actual)
            elif field == "unit" and isinstance(expected, str) and isinstance(actual, str):
                matches = fold(expected) == fold(actual)
            else:
                matches = all(actual.get(k) == v for k, v in expected.items()) if field == "output" else actual == expected
            findings.append({"field": field, "state": "match" if matches else "contradiction", "expected": expected,
                             "actual": actual, "evidence": entry["evidence"], "plan_path": path})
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
