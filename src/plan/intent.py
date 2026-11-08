"""Evidence contracts, deliberately conservative about what a question establishes.

Exact source-backed names can establish role contradictions. Other meanings are
unknown unless supplied as validated contracts; model contracts remain hypotheses.
"""
import json
import re
from copy import deepcopy

from src.plan import schema
from src.plan.semantic import fold

FIELDS = ("measure", "entities", "period", "unit", "grouping", "operation", "output")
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
    if field == "output":
        return isinstance(value, dict) and isinstance(value.get("type"), str) and value["type"] in schema.TYPES - {"unsupported", "unanswerable"} \
            and isinstance(value.get("output"), str) and value["output"] in {"scalar", "key", "value", "table", "count", "share", "items"} \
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


def question_evidence(question, names, profile):
    result = unknown_contract()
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
    return result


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
            if field in {"output", "operation"} and path != "$":
                continue
            if "items" in leaf and field not in {"output", "operation"}:
                continue
            actual = {"measure": leaf.get("measure"), "period": leaf.get("period"),
                      "unit": (leaf.get("args") or {}).get("base_unit", (leaf.get("args") or {}).get("unit")),
                      "grouping": leaf.get("by"), "operation": plan_operation(leaf), "output": plan_output(leaf)}.get(field)
            if field == "period" and "period" in expected:
                compare = leaf.get("compare") or {}
                actual = {"period": leaf.get("period"), "vs": compare.get("vs", "previous") if compare.get("kind") in {"diff", "pct_change"} else None}
            if field == "unit" and isinstance(expected, str) and isinstance(actual, str):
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
