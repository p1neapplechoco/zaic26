"""Bounded source absence certificates. Model text is never source evidence."""
FACTS = frozenset({"customer_address", "customer_gender", "customer_group", "payment_method",
                   "staff", "staff_rating", "cancellation_reason"})

import hashlib
import re
from pathlib import Path

from src.agent.data_layer import _q, connect_ro, load_meta
from src.agent.source_names import declared_files
from src.normalizer.vn_text import strip_accents
from src.plan.readme import parse_readme
from src.plan.roles import column_roles, table_sources

# Deliberately bounded expressions: entity mentions alone do not request an attribute.
LABELS = {
    "customer_address": r"(?:dia chi (?:cua )?khach(?: hang)?|customer address)",
    "customer_gender": r"(?:gioi tinh (?:cua )?khach(?: hang)?|customer gender)",
    "customer_group": r"(?:nhom khach(?: hang)?|customer group)",
    "payment_method": r"(?:(?:hinh thuc|phuong thuc) thanh toan|payment method)",
    "staff": r"(?:nhan vien ban hang|nhan vien phu trach|tho phu trach|selling staff)",
    "staff_rating": r"(?:danh gia nhan vien|diem danh gia (?:cua )?nhan vien|staff rating)",
    "cancellation_reason": r"(?:ly do huy don|nguyen nhan huy don|cancellation reason)",
}
FIELD_PATTERNS = {
    "customer_address": r"(?:address|dia chi)",
    "customer_gender": r"(?:gender|sex|gioi tinh)",
    "customer_group": r"(?:customer group|nhom khach)",
    "payment_method": r"(?:payment method|hinh thuc thanh toan|phuong thuc thanh toan)",
    "staff": r"(?:staff|nhan vien|tho|nguoi ban)",
    "staff_rating": r"(?:rating|danh gia|diem nhan vien)",
    "cancellation_reason": r"(?:cancel.*reason|ly do huy|nguyen nhan huy)",
}
FACT_ROLES = {"customer_address": {"address"}, "customer_gender": {"gender"},
              "customer_group": {"customer_group"}, "payment_method": {"payment_method"},
              "staff": {"staff", "staff_id", "staff_aliases"}, "staff_rating": {"staff_rating"},
              "cancellation_reason": {"cancellation_reason"}}


def _text(value):
    return strip_accents(value).lower()


def _question_span(question, fact):
    text = _text(question)
    # Match a complete attribute request, not an incidental mention in another task.
    request = r"\s*(?:(?:cho biet|liet ke|what is|show) )?" + LABELS[fact] + r"(?: la gi)?[?.]?\s*"
    if len(text) != len(question) or not re.fullmatch(request, text):
        return []
    matches = list(re.finditer(r"\b" + LABELS[fact] + r"\b", text))
    # Negation/disjunction makes scope uncertain; refusing is safer than classifying it.
    if len(matches) != 1 or re.search(r"\b(?:khong can|khong hoi|bo qua|hoac|hay|without|do not)\b", _text(question)):
        return []
    m = matches[0]
    return [{"source": "question", "start": m.start(), "end": m.end(), "text": question[m.start():m.end()]}]


def verify_source_fact(question, fact, *, db_path, readme_text, profile):
    """Return an auditable certificate; only ``absent`` authorizes an answer.

    Initial absence proof accepts an entire, global README no-recording sentence.
    All declared sources must be bound and readable, with no opaque/raw note columns.
    Raw field presence overrides that sentence, even if the semantic profile omits it.
    """
    cert = {"fact": fact, "question_evidence": [], "source_evidence": [], "decision": "unknown", "reason": "unproven"}

    def done(decision, reason):
        cert.update(decision=decision, reason=reason)
        return cert

    if not isinstance(fact, str) or fact not in FACTS:
        return done("unknown", "unsupported_fact")
    cert["question_evidence"] = _question_span(question, fact)
    if not cert["question_evidence"]:
        return done("unbound", "original_question_does_not_request_fact")
    if not db_path or not readme_text or profile.get("source_errors") or profile.get("unmatched_declared_sources"):
        return done("unknown", "incomplete_source_contract")
    caps = profile.get("capabilities", {})
    if any(isinstance(c, dict) and c.get("status") in {"error", "unknown"} for c in caps.values()):
        return done("unknown", "source_capability_error")
    try:
        db_path = Path(db_path)
        if not db_path.is_file():
            return done("unknown", "unreadable_source")
        meta = load_meta(db_path)
        digest = hashlib.sha256(readme_text.encode()).hexdigest()
        if not any(isinstance(f, list) and len(f) == 3 and f[0] == "README.md" and f[2] == digest
                   for f in meta.get("fingerprint", [])):
            return done("unknown", "source_contract_fingerprint_mismatch")
        declared = set(declared_files(readme_text))
        tables = [t for t in meta["tables"] if t["name"] != "calendar"]
        identities = [i for t in tables for i in t.get("source_identities", [])]
        if (not tables or not declared or meta.get("unmatched_declared_sources") or
                any(not t.get("source_identities") for t in tables) or
                any(not i.get("declared") for i in identities) or
                {i["declared"] for i in identities} != declared):
            return done("unknown", "incomplete_source_inventory")
        if any(Path(i["extracted"]).suffix.lower() not in {".csv", ".xlsx", ".xls", ".sqlite", ".db", ".sqlite3"} for i in identities):
            return done("unknown", "free_text_source")
        columns = {}
        con = connect_ro(db_path)
        try:
            actual_tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()} - {"calendar"}
            if actual_tables != {t["name"] for t in tables}:
                return done("unknown", "source_inventory_mismatch")
            for t in tables:
                cursor = con.execute(f'SELECT * FROM {_q(t["name"])}')
                quality = t.get("quality", {})
                generated = {"_source", "_sheet", "_row_kind"}
                if quality.get("original_row_identity_column") == "_original_row_hash":
                    generated.add("_original_row_hash")
                for section in ("columns", "order_dates"):
                    for info in quality.get(section, {}).values():
                        generated.update(info[key] for key in ("canonical", "unit_column") if key in info)
                # Only metadata-declared canonical columns are derived. A raw name
                # containing underscores can still carry the requested fact.
                columns[t["name"]] = [c[0] for c in cursor.description if c[0] not in generated]
                count = 0
                while batch := cursor.fetchmany(4096):
                    count += len(batch)
                if count != t["rows"]:
                    return done("unknown", "source_row_count_mismatch")
                cert["source_evidence"].append({"source": "raw_inventory", "table": t["name"], "rows": count,
                                                "columns": columns[t["name"]], "identities": t["source_identities"]})
        finally:
            con.close()
        readme = parse_readme(readme_text)
        roles = column_roles(readme, columns, table_sources(meta))
        declared_by_table = {t["name"]: {i["declared"] for i in t["source_identities"]} for t in tables}
        opaque = False
        for table, cols in columns.items():
            documented = {c["column"] for c in readme["columns"] if c["file"] in declared_by_table[table] and c["description"]}
            for column in cols:
                role = roles.get(table, {}).get(column)
                if role in FACT_ROLES[fact] or re.search(r"\b" + FIELD_PATTERNS[fact] + r"\b", _text(column.replace("_", " "))):
                    cert["source_evidence"].append({"source": "raw_field", "table": table, "column": column, "role": role})
                    return done("present", "recorded_field_overrides_absence_claim")
                if column not in documented or role in {None, "note"} or re.search(r"\b(?:note|comment|ghi chu|noi dung|description)\b", _text(column)):
                    opaque = True
        # A coarse role such as customer_name must not hide another fact recorded
        # in that same cell. Descriptions are part of the source contract too.
        for column in readme["columns"]:
            description = _text(column["description"])
            if (re.search(r"\b" + FIELD_PATTERNS[fact] + r"\b", description.replace("_", " ")) or
                    re.search(r"\b(?:ghi chung|thong tin khac|tu do|tuy y|free text|ghi chu)\b", description)):
                cert["source_evidence"].append({"source": "README_column", **column})
                return done("unknown", "documented_fact_or_mixed_content")
        if opaque:
            return done("unknown", "opaque_or_free_text_columns")
        # Whole-line matching excludes scoped/qualified negatives (e.g. only in 2025).
        pattern = r"\s*(?:-\s*)?(?:du lieu|he thong|cua hang) khong (?:ghi|luu|ghi nhan) " + LABELS[fact] + r"[.]?\s*"
        for line_no, line in enumerate(readme_text.splitlines(), 1):
            if re.fullmatch(pattern, _text(line)):
                cert["source_evidence"].append({"source": "README.md", "line": line_no, "text": line, "sha256": digest})
                return done("absent", "explicit_global_absence_with_complete_readable_inventory")
        return done("unknown", "no_explicit_absence_proof")
    except Exception as exc:
        cert["source_evidence"].append({"source": "read_error", "error_type": type(exc).__name__})
        return done("unknown", "unreadable_or_malformed_source")
