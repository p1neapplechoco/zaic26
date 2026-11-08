"""Structured business metadata: rulebook concepts bound to this business's tables, verified against the data.

Built once per business: Gemma reads the README and the table profile and fills a fixed JSON template; every
`table.column` it names must exist, and each claim is checked with a query. The result is rendered as a compact
card for the agent prompt, plus entity links (shorthand, aliases, units) used by grounding.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from src.agent.data_layer import _q, connect_ro, load_meta, schema_profile
from src.agent.grounding import Grounder, _fold
from src.normalizer.fuzzy_normalizer import EntityMatcher

VERSION = 3
INDUSTRIES = ("cafe", "pharmacy", "building_materials", "mother_baby", "motorbike_repair", "phone_shop", "other")
ROLES = (
    "sales_lines", "sales_orders", "order_header", "payments", "returns", "debt_book", "installments", "deliveries",
    "imports", "import_lines", "stock_ledger", "stock_snapshot", "catalog", "unit_conversion", "legend", "customers",
    "staff", "promotions", "expenses", "price_history", "lots", "warranty", "repair_tickets", "trade_in", "shifts",
    "calendar", "other",
)
STATUSES = ("completed", "cancelled", "returned", "shipping")

# Keys whose values are `table.column` references (validated), and keys whose values are table names.
REF_KEYS = {
    "order_key", "header_key", "item", "column", "returns_key", "line_revenue", "order_discount", "shipping_fee",
    "vat", "order_payable", "payment_amount", "payment_date", "payment_order_key", "quantity", "unit",
    "base_quantity", "cost_on_line", "catalog_cost", "import_amount", "price_history", "order_date", "order_time",
    "product_name", "product_code", "product_group", "brand", "size", "active_ingredient", "prescription_flag",
    "customer_code", "customer_name", "staff", "channel", "payment_method", "short", "full", "category", "used_in",
    "name", "alias", "factor", "base_unit", "text", "from", "to",
}
REF_LIST_KEYS = {"order_level_columns", "fill_down_columns"}
TABLE_KEYS = {"table", "lines", "header"}
NUMERIC_MEASURES = (
    "line_revenue", "order_discount", "shipping_fee", "vat", "order_payable", "payment_amount", "quantity",
    "base_quantity", "cost_on_line", "catalog_cost", "import_amount",
)

TEMPLATE = """{
  "industry": "cafe | pharmacy | building_materials | mother_baby | motorbike_repair | phone_shop | other",
  "data_until": "YYYY-MM-DD, last day with data (README), or null",
  "recorded": {"customer_codes": false, "customer_names": false, "staff": false, "time_of_day": false,
               "cost_price": false, "channels": false, "payment_methods": false, "imports": false,
               "stock": false, "expenses": false, "debt": false},
  "not_recorded": ["information an owner might ask about that this shop does not record"],
  "tables": [{"table": "exact table name", "role": "ROLE", "row_is": "what one row is", "is_sales": true}],
  "orders": {"lines": "table with one row per sold item line (or per order)", "order_key": "table.column or null",
             "row_is_order": false, "header": "table with one row per order, or null", "header_key": "table.column or null",
             "item": "table.column naming the item on each sales line",
             "order_level_columns": ["table.column holding an order-level value repeated on its lines"],
             "fill_down_columns": ["table.column left blank on later lines of an order"]},
  "status": {"source": "column | notes | returns_table | none", "column": "table.column or null",
             "values": {"raw value or note text as written in the data": "completed | cancelled | returned | shipping"},
             "default": "status when the column/note says nothing, e.g. completed",
             "returns_key": "table.column of the order id in a returns table, or null"},
  "measures": {"line_revenue": "table.column, line amount after line discount", "order_discount": "table.column or null",
               "shipping_fee": "table.column or null", "vat": "table.column or null",
               "non_product_lines": [{"column": "table.column", "pattern": "text marking the line", "kind": "voucher | points | shipping | service_fee | other", "in_revenue": false}],
               "order_payable": "table.column, amount the customer must pay for the whole order, or null",
               "payment_amount": "table.column or null", "payment_date": "table.column or null",
               "payment_order_key": "table.column or null",
               "quantity": "table.column", "unit": "table.column or null",
               "base_quantity": "table.column already in base units, or null",
               "cost_on_line": "table.column, cost per sold unit on the sales line, or null",
               "catalog_cost": "table.column or null", "import_amount": "table.column or null",
               "price_history": "table.column or null"},
  "time": {"order_date": "table.column", "order_time": "table.column with time of day, or null", "year_from_sheet": false},
  "dimensions": {"product_name": "table.column", "product_code": "table.column or null",
                 "product_group": "table.column or null", "brand": "table.column or null", "size": "table.column or null",
                 "active_ingredient": "table.column or null", "prescription_flag": "table.column or null",
                 "customer_code": "table.column or null", "customer_name": "table.column or null",
                 "walk_in_label": "text used for walk-in customers, or null", "staff": "table.column or null",
                 "channel": "table.column or null", "channel_values": {"raw value": "meaning"},
                 "payment_method": "table.column or null",
                 "payment_values": {"raw value": "cash | transfer | cod | debt | ewallet | card | installment | other"}},
  "lookups": {"legends": [{"short": "table.column", "full": "table.column", "category": "table.column or null", "used_in": "table.column where the short forms are written"}],
              "aliases": [{"name": "table.column", "alias": "table.column", "separator": ","}],
              "unit_conversion": {"item": "table.column", "unit": "table.column or null", "factor": "table.column or null",
                                  "base_unit": "table.column or null", "text": "table.column with text like '1 thùng = 4 bịch', or null"},
              "joins": [{"from": "table.column", "to": "table.column", "by": "code | name"}]},
  "industry_bindings": {"industry rule name from rulebook section 6": "how it maps to this data"}
}"""

PROMPT = """You document the data of one Vietnamese small business ({biz}) so that an analyst can answer the owner's \
questions with SQL, following the competition rulebook. Read the README and the table profile, then fill the JSON \
template below.

Rules:
- Every column reference is a string "table.column" with the exact DuckDB table and column names from the profile. \
Prefer cleaned columns (`<col>__date`, `<col>__num`, `_status`) when the profile lists them.
- ROLE is one of: {roles}.
- State only what the README or the data shows; use null (or an empty list) when unknown. Do not guess.
- `status.values` and `dimensions.*_values` map raw values exactly as written in the data to their meaning.
- Value overlaps below are computed from the data and hint at legends, catalogs and join keys.
- Output only the JSON object.

# README
{readme}

# Value overlaps (share of a column's distinct values found in a lookup column)
{overlaps}

# Tables
{profile}

# JSON template
{template}
"""


def _ref(value) -> Optional[Tuple[str, str]]:
    if not isinstance(value, str) or "." not in value:
        return None
    table, col = value.split(".", 1)
    table, col = table.strip().strip('"').strip(), col.strip().strip('"').strip()
    return (table, col) if table and col else None


def table_columns(db_path: Path) -> Dict[str, List[str]]:
    con = connect_ro(db_path)
    try:
        return {t["name"]: [c for c, *_ in con.execute(f"DESCRIBE {_q(t['name'])}").fetchall()]
                for t in load_meta(db_path)["tables"]}
    finally:
        con.close()


def _norm_value(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().lower()


def value_overlaps(db_path: Path, max_lookup_rows: int = 5000, min_share: float = 0.3, top: int = 20) -> List[Dict]:
    """Columns whose distinct values mostly appear in a column of a small (lookup-like) table."""
    con = connect_ro(db_path)
    try:
        tables = [t for t in load_meta(db_path)["tables"] if t["name"] != "calendar"]
        values: Dict[Tuple[str, str], set] = {}
        for t in tables:
            for col, dtype, *_ in con.execute(f"DESCRIBE {_q(t['name'])}").fetchall():
                if dtype != "VARCHAR" or col.startswith("_"):
                    continue
                n = con.execute(f"SELECT approx_count_distinct({_q(col)}) FROM {_q(t['name'])}").fetchone()[0]
                if 3 <= (n or 0) <= 20000:
                    rows = con.execute(f"SELECT DISTINCT {_q(col)} FROM {_q(t['name'])} WHERE {_q(col)} IS NOT NULL").fetchall()
                    vals = {_norm_value(v) for (v,) in rows}
                    # Names only: amounts and dates stored as text overlap by accident.
                    if sum(sum(ch.isalpha() for ch in v) >= 3 for v in vals) >= 0.5 * len(vals):
                        values[(t["name"], col)] = vals
    finally:
        con.close()
    small = {t["name"] for t in tables if t.get("rows", 0) <= max_lookup_rows}
    out = []
    for (ta, ca), va in values.items():
        if ta not in small or len(va) > max_lookup_rows:
            continue
        for (tb, cb), vb in values.items():
            if tb == ta:
                continue
            share = len(vb & va) / len(vb)
            if share >= min_share:
                out.append({"column": f"{tb}.{cb}", "lookup": f"{ta}.{ca}", "share": round(share, 2), "distinct": len(vb)})
    out.sort(key=lambda o: (-o["share"], -o["distinct"]))
    return out[:top]


def metadata_prompt(biz: str, readme: str, profile: str, overlaps: List[Dict]) -> str:
    lines = [f"- {o['column']} ({o['distinct']} distinct): {o['share']:.0%} found in {o['lookup']}" for o in overlaps]
    return PROMPT.format(biz=biz, roles=", ".join(ROLES), readme=readme.strip() or "(no README)",
                         overlaps="\n".join(lines) or "(none)", profile=profile, template=TEMPLATE)



def compact_schema_profile(db_path: Path) -> str:
    """Describe each schema family once while retaining every exact table.column reference."""
    con = connect_ro(db_path)
    try:
        families = {}
        for table in load_meta(db_path)["tables"]:
            columns = tuple((c, dtype) for c, dtype, *_ in con.execute(f"DESCRIBE {_q(table['name'])}").fetchall())
            families.setdefault(columns, []).append(table)
        parts = []
        for columns, tables in families.items():
            parts.append("Schema family: " + ", ".join(f"{c} {dtype}" for c, dtype in columns))
            for table in tables:
                parts.append(f"### {table['name']} ({table['source']}; sheet {table.get('sheet')}; {table['rows']} rows)")
                parts.append("References: " + "; ".join(f"{table['name']}.{c}" for c, _ in columns))
                if table.get("notes"):
                    parts.append("Cleaning: " + "; ".join(table["notes"]))
        return "\n".join(parts)
    finally:
        con.close()

def extract_json(text: str) -> Tuple[Optional[Dict], Optional[str]]:
    text = re.sub(r"```(?:json)?", "", text or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None, "no JSON object found"
    try:
        obj = json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        return None, f"invalid JSON: {e}"
    return (obj, None) if isinstance(obj, dict) else (None, "top level is not an object")


def validate(raw: Dict, columns: Dict[str, List[str]]) -> Tuple[Dict, List[Dict]]:
    """Drop references to tables/columns that do not exist and values outside the fixed vocabularies."""
    rejected: List[Dict] = []

    def ref_ok(value, path):
        r = _ref(value)
        if r and r[0] in columns and r[1] in columns[r[0]]:
            return f"{r[0]}.{r[1]}"
        rejected.append({"path": path, "value": value})
        return None

    def walk(x, path, key=""):
        if isinstance(x, dict):
            return {k: walk(v, f"{path}.{k}" if path else k, k) for k, v in x.items()}
        if isinstance(x, list):
            items = [walk(v, f"{path}[{i}]", key) for i, v in enumerate(x)]
            return [v for v in items if v is not None] if key in REF_LIST_KEYS else items
        if x is None or not isinstance(x, str) or x.strip().lower() in ("", "null", "none"):
            return None if isinstance(x, str) else x
        if key in REF_KEYS or key in REF_LIST_KEYS:
            return ref_ok(x, path)
        if key in TABLE_KEYS:
            if x in columns:
                return x
            rejected.append({"path": path, "value": x})
            return None
        return x

    meta = walk(raw, "")
    if meta.get("industry") not in INDUSTRIES:
        meta["industry"] = "other"
    meta["tables"] = [t for t in meta.get("tables") or [] if isinstance(t, dict) and t.get("table")]
    for t in meta["tables"]:
        if t.get("role") not in ROLES:
            t["role"] = "other"
    status = meta.get("status") or {}
    if isinstance(status.get("values"), dict):
        status["values"] = {k: v for k, v in status["values"].items() if v in STATUSES}
    return meta, rejected


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _col(ref: str) -> Tuple[str, str]:
    t, c = _ref(ref)
    return _q(t), _q(c)


def _norm_sql(col: str) -> str:
    return (f"CASE WHEN TRY_CAST({col} AS DOUBLE) IS NOT NULL THEN CAST(TRY_CAST({col} AS DOUBLE) AS VARCHAR) "
            f"ELSE lower(trim(CAST({col} AS VARCHAR))) END")


def _coverage_sql(src: str, lookups: Sequence[str]) -> str:
    st, sc = _col(src)
    parts = " UNION ".join(f"SELECT {_norm_sql(c)} v FROM {t}" for t, c in map(_col, lookups))
    return (f"WITH u AS (SELECT DISTINCT {_norm_sql(sc)} v FROM {st} WHERE {sc} IS NOT NULL), "
            f"l AS ({parts}) SELECT count(*), count(*) FILTER (WHERE v IN (SELECT v FROM l)) FROM u")


def verify(meta: Dict, db_path: Path) -> List[Dict]:
    """One query per checkable claim; each check records its SQL and result."""
    checks: List[Dict] = []
    con = connect_ro(db_path)

    def check(cid: str, claim: str, sql: str, judge: Callable, describe: Callable):
        try:
            res = con.execute(sql).fetchone()
            checks.append({"id": cid, "claim": claim, "sql": sql, "passed": bool(judge(res)), "result": describe(res)})
        except Exception as e:  # a bad claim must not stop the other checks
            checks.append({"id": cid, "claim": claim, "sql": sql, "passed": False, "result": f"error: {type(e).__name__}: {str(e)[:160]}"})

    orders, status, measures = meta.get("orders") or {}, meta.get("status") or {}, meta.get("measures") or {}
    lookups, time = meta.get("lookups") or {}, meta.get("time") or {}
    try:
        key = orders.get("order_key")
        if key:
            t, c = _col(key)
            row_is_order = bool(orders.get("row_is_order"))
            check("orders.order_key", f"{key} identifies orders",
                  f"SELECT count(*), count({c}), count(DISTINCT {c}) FROM {t}",
                  lambda r: r[2] >= 2 and r[1] >= 0.5 * r[0] and (r[2] >= 0.98 * r[1] if row_is_order else r[2] <= r[1]),
                  lambda r: f"{r[0]} rows, {r[1]} with a key, {r[2]} distinct orders ({r[1] / max(r[2], 1):.2f} lines/order)")
            for ref in orders.get("order_level_columns") or []:
                if _ref(ref)[0] != _ref(key)[0]:
                    continue
                _, oc = _col(ref)
                check(f"orders.order_level_columns:{ref}", f"{ref} is constant within an order",
                      f"SELECT count(*), count(*) FILTER (WHERE n > 1) FROM (SELECT {c}, count(DISTINCT {oc}) n FROM {t} WHERE {c} IS NOT NULL GROUP BY 1)",
                      lambda r: r[1] <= 0.05 * max(r[0], 1), lambda r: f"{r[1]} of {r[0]} orders have more than one value")
            raw_cols = [x for x in table_columns(db_path)[_ref(key)[0]] if not x.startswith("_") and "__" not in x]
            cols = ", ".join(_q(x) for x in raw_cols)
            check("orders.duplicate_lines", f"exact duplicate lines in {_ref(key)[0]} (same order, every cell equal)",
                  f"SELECT (SELECT count(*) FROM {t}) - (SELECT count(*) FROM (SELECT DISTINCT {cols} FROM {t}))",
                  lambda r: True, lambda r: f"{r[0]} duplicate lines (count once, rulebook §8)")
        col = status.get("column")
        values = status.get("values") or {}
        if col and values:
            t, c = _col(col)
            notes = status.get("source") == "notes"
            for raw, meaning in values.items():
                lit = str(raw).replace("'", "''")
                cond = f"{c} ILIKE '%{lit}%'" if notes else f"CAST({c} AS VARCHAR) = '{lit}'"
                check(f"status.values:{raw}", f"{col} {'contains' if notes else '='} {raw!r} means {meaning}",
                      f"SELECT count(*) FROM {t} WHERE {cond}", lambda r: r[0] > 0, lambda r: f"{r[0]} rows")
        if status.get("returns_key") and key:
            check("status.returns_key", f"{status['returns_key']} refers to orders in {key}",
                  _coverage_sql(status["returns_key"], [key]), lambda r: r[0] and r[1] >= 0.8 * r[0],
                  lambda r: f"{r[1]} of {r[0]} returned order ids found")
        for name in NUMERIC_MEASURES:
            ref = measures.get(name)
            if ref:
                t, c = _col(ref)
                check(f"measures.{name}", f"{ref} is numeric ({name})",
                      f"SELECT count({c}), count(TRY_CAST({c} AS DOUBLE)) FROM {t}",
                      lambda r: r[0] and r[1] >= 0.9 * r[0], lambda r: f"{r[1]} of {r[0]} values numeric")
        for i, line in enumerate(measures.get("non_product_lines") or []):
            if isinstance(line, dict) and line.get("column") and line.get("pattern"):
                t, c = _col(line["column"])
                lit = str(line["pattern"]).replace("'", "''")
                check(f"measures.non_product_lines[{i}]", f"{line['column']} has '{line['pattern']}' lines ({line.get('kind')})",
                      f"SELECT count(*) FROM {t} WHERE CAST({c} AS VARCHAR) ILIKE '%{lit}%'",
                      lambda r: r[0] > 0, lambda r: f"{r[0]} lines")
        if time.get("order_date"):
            t, c = _col(time["order_date"])
            check("time.order_date", f"{time['order_date']} is the order date",
                  f"SELECT count({c}), count(TRY_CAST({c} AS DATE)), min(TRY_CAST({c} AS DATE)), max(TRY_CAST({c} AS DATE)) FROM {t}",
                  lambda r: r[0] and r[1] >= 0.9 * r[0], lambda r: f"{r[1]} of {r[0]} parse as dates, {r[2]} .. {r[3]}")
        for i, lg in enumerate(lookups.get("legends") or []):
            if isinstance(lg, dict) and lg.get("used_in") and (lg.get("short") or lg.get("full")):
                forms = [x for x in (lg.get("short"), lg.get("full")) if x]
                check(f"lookups.legends[{i}]", f"{lg['used_in']} is written with the legend {' / '.join(forms)}",
                      _coverage_sql(lg["used_in"], forms), lambda r: r[0] and r[1] >= 0.5 * r[0],
                      lambda r: f"{r[1]} of {r[0]} distinct values covered")
        for i, j in enumerate(lookups.get("joins") or []):
            if isinstance(j, dict) and j.get("from") and j.get("to"):
                check(f"lookups.joins[{i}]", f"{j['from']} joins {j['to']}", _coverage_sql(j["from"], [j["to"]]),
                      lambda r: r[0] and r[1] >= 0.8 * r[0], lambda r: f"{r[1]} of {r[0]} distinct values found")
    finally:
        con.close()
    return checks


# ---------------------------------------------------------------------------
# Entity links and the prompt card
# ---------------------------------------------------------------------------


def entity_links(meta: Dict, db_path: Path, max_conversions: int = 4) -> List[Dict]:
    """name -> how it is written in the sales table, aliases and attributes, from legends/catalog/unit tables."""
    links: Dict[str, Dict] = {}
    lookups, dims = meta.get("lookups") or {}, meta.get("dimensions") or {}
    con = connect_ro(db_path)

    def entry(name) -> Dict:
        name = str(name).strip()
        return links.setdefault(name, {"name": name, "written_as": {}, "aliases": [], "attrs": {}})

    def fetch(refs: Sequence[Optional[str]]) -> List[tuple]:
        refs = [r for r in refs if r]
        tables = {_ref(r)[0] for r in refs}
        if len(tables) != 1:
            return []
        cols = ", ".join(_col(r)[1] for r in refs)
        return con.execute(f"SELECT DISTINCT {cols} FROM {_q(tables.pop())} WHERE {_col(refs[0])[1]} IS NOT NULL").fetchall()

    try:
        for lg in lookups.get("legends") or []:
            if not isinstance(lg, dict) or not lg.get("full"):
                continue
            used = set()
            if lg.get("used_in"):
                t, c = _col(lg["used_in"])
                used = {str(v).strip() for (v,) in con.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL").fetchall()}
            refs = [lg["full"], lg.get("short"), lg.get("category")]
            for row in fetch(refs):
                full = row[0]
                short = row[1] if lg.get("short") else None
                cat = row[-1] if lg.get("category") else None
                e = entry(full)
                if short:
                    e["aliases"].append(str(short).strip())
                    if str(short).strip() in used:
                        e["written_as"][lg["used_in"]] = str(short).strip()
                if str(full).strip() in used:
                    e["written_as"][lg["used_in"]] = str(full).strip()
                if cat is not None:
                    e["attrs"]["category"] = str(cat)
        for al in lookups.get("aliases") or []:
            if isinstance(al, dict) and al.get("name") and al.get("alias"):
                sep = al.get("separator") or ","
                for name, alias in fetch([al["name"], al["alias"]]):
                    entry(name)["aliases"] += [a.strip() for a in str(alias).split(sep) if a and a.strip()]
        attr_refs = {k: dims.get(k) for k in ("product_group", "brand", "size", "active_ingredient", "prescription_flag")}
        name_ref = dims.get("product_name")
        same = [k for k, r in attr_refs.items() if r and name_ref and _ref(r)[0] == _ref(name_ref)[0]]
        if same:
            for row in fetch([name_ref] + [attr_refs[k] for k in same]):
                e = entry(row[0])
                e["attrs"].update({k: str(v) for k, v in zip(same, row[1:]) if v is not None})
        uc = lookups.get("unit_conversion") or {}
        if isinstance(uc, dict) and uc.get("item"):
            keys = [k for k in ("unit", "factor", "base_unit", "text") if uc.get(k)]
            for row in fetch([uc["item"]] + [uc[k] for k in keys]):
                got = dict(zip(keys, row[1:]))
                desc = got.get("text") or " ".join(f"{k}={v}" for k, v in got.items() if v is not None)
                conv = entry(row[0])["attrs"].setdefault("conversion", [])
                if desc and len(conv) < max_conversions:
                    conv.append(str(desc))
    finally:
        con.close()
    out = []
    for e in links.values():
        e["aliases"] = sorted({a for a in e["aliases"] if a and a != e["name"]})
        if e["written_as"] or e["aliases"] or e["attrs"]:
            out.append(e)
    return out


def _drop_empty(x):
    if isinstance(x, dict):
        d = {k: _drop_empty(v) for k, v in x.items()}
        return {k: v for k, v in d.items() if v not in (None, "", [], {})}
    if isinstance(x, list):
        return [v for v in (_drop_empty(i) for i in x) if v not in (None, "", [], {})]
    return x


def render_card(meta: Dict, checks: List[Dict], links: List[Dict], max_chars: int = 6000) -> str:
    lines: List[str] = []

    def dump(obj, indent):
        pad = "  " * indent
        for k, v in obj.items():
            if isinstance(v, dict):
                lines.append(f"{pad}{k}:")
                dump(v, indent + 1)
            elif isinstance(v, list):
                lines.append(f"{pad}{k}:")
                lines.extend(f"{pad}  - " + (json.dumps(i, ensure_ascii=False) if isinstance(i, (dict, list)) else str(i)) for i in v)
            else:
                lines.append(f"{pad}{k}: {v}")

    dump(_drop_empty(meta), 0)
    if checks:
        lines.append("checks (queries on the data; ⚠ = do not rely on it without checking):")
        lines += [f"  {'✓' if c['passed'] else '⚠'} {c['claim']}: {c['result']}" for c in checks]
    if links:
        lines.append(f"entity links: {len(links)} names with shorthand, aliases or units; matches are listed with the question")
    text = "\n".join(lines)
    return text if len(text) <= max_chars else text[: max_chars - 1] + "…"


class EntityLinks:
    """Finds linked entities for a question (via grounding hits or alias/shorthand mentions)."""

    def __init__(self, links: List[Dict]):
        self.links = links
        self.by_form: Dict[str, int] = {}
        for i, link in enumerate(links):
            for form in [link["name"], *link["aliases"], *link["written_as"].values()]:
                self.by_form.setdefault(_fold(form), i)
        self.forms = sorted({f for link in links for f in [link["name"], *link["aliases"]]})
        self.matcher = EntityMatcher(self.forms) if self.forms else None

    def annotate(self, texts: Sequence[str], entities: Sequence[Dict], top_k: int = 5) -> List[Dict]:
        hits: List[int] = []
        for e in entities:
            i = self.by_form.get(_fold(e["value"]))
            if i is not None and i not in hits:
                hits.append(i)
        for text in texts if self.matcher else ():
            query = _fold(text).split()
            for form, _ in self.matcher.find(text, min_score=0.6, top_k=20):
                hit, cov = Grounder._coverage(form, query)
                if cov >= 0.75 and (hit >= 2 or (hit == 1 and len(_fold(form)) >= 4)):
                    i = self.by_form.get(_fold(form))
                    if i is not None and i not in hits:
                        hits.append(i)
        return [self.links[i] for i in hits[:top_k]]


def render_link(link: Dict) -> str:
    attrs = {k: v for k, v in link["attrs"].items() if k != "conversion"}
    parts = [f"- {link['name']!r}"]
    if attrs:
        parts.append("(" + ", ".join(f"{k}: {v}" for k, v in attrs.items()) + ")")
    if link["written_as"]:
        parts.append("written as " + "; ".join(f"{ref} = {v!r}" for ref, v in link["written_as"].items()))
    if link["aliases"]:
        parts.append("also: " + ", ".join(link["aliases"][:6]))
    if link["attrs"].get("conversion"):
        parts.append("units: " + "; ".join(link["attrs"]["conversion"]))
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------


# (thinking, max_tokens) per attempt. Run 5: with thinking, 23/30 replies hit 12000 tokens before any JSON.
ATTEMPTS = ((True, 16000), (False, 8000))


def metadata_fingerprint(db_path: Path, readme: str) -> str:
    inputs = {"version": VERSION, "source": load_meta(db_path)["fingerprint"], "readme": readme}
    return hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def build_metadata(biz: str, db_path: Path, readme: str, llm, out_path: Path,
                   attempts: Sequence[Tuple[bool, int]] = ATTEMPTS, log: Callable[[str], None] = print,
                   hint: str = "") -> Dict:
    """Metadata record for one business, cached at out_path; a failed build goes to <biz>.failed.json and is retried.
    A non-empty `hint` is appended to the prompt and bypasses the cache."""
    out_path = Path(out_path)
    failed_path = out_path.with_suffix(".failed.json")
    fingerprint = metadata_fingerprint(db_path, readme)
    if out_path.exists() and not hint:
        cached = json.loads(out_path.read_text(encoding="utf-8"))
        if not cached.get("error") and cached.get("fingerprint") == fingerprint:
            return cached
    overlaps = value_overlaps(db_path)
    profile = schema_profile(db_path)
    raw, err, replies = None, None, []
    budget_helper = getattr(llm, "context_budget", None)
    compact = False
    for thinking, requested_tokens in attempts:
        diagnostics = {"thinking": thinking, "requested_max_tokens": requested_tokens}
        try:
            prompt = metadata_prompt(biz, readme, profile, overlaps)
            if hint:
                prompt += f"\n\n# Note\n{hint}\n"
            messages = [{"role": "user", "content": prompt}]
            max_tokens = requested_tokens
            if callable(budget_helper):
                budget = budget_helper(messages, max_tokens=requested_tokens, thinking=thinking)
                if budget["max_tokens"] <= 0 and not compact:
                    profile, compact = compact_schema_profile(db_path), True
                    prompt = metadata_prompt(biz, readme, profile, overlaps)
                    if hint:
                        prompt += f"\n\n# Note\n{hint}\n"
                    messages = [{"role": "user", "content": prompt}]
                    budget = budget_helper(messages, max_tokens=requested_tokens, thinking=thinking)
                diagnostics.update(budget, compact_profile=compact)
                max_tokens = budget["max_tokens"]
                if max_tokens <= 0:
                    raise ValueError(f"metadata input {budget['input_tokens']} tokens leaves no output space in context {budget['max_model_len']}")
            reply = llm.chat(messages, temperature=0.0, max_tokens=max_tokens, thinking=thinking, seed=7)
            diagnostics.update({k: reply.get(k) for k in ("content", "finish_reason", "prompt_tokens", "completion_tokens", "latency_s")})
            raw, err = extract_json(reply["content"])
            if raw is None and reply.get("finish_reason") == "length":
                err = f"{err} (cut off at {max_tokens} tokens)"
            if err:
                diagnostics["error"] = err
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            diagnostics["error"] = err
        replies.append(diagnostics)
        if raw is not None:
            break
    meta, rejected = validate(raw or {}, table_columns(db_path))
    checks = verify(meta, db_path)
    links = entity_links(meta, db_path)
    record = {"version": VERSION, "fingerprint": fingerprint, "business_id": biz, "metadata": meta, "rejected_refs": rejected, "checks": checks,
              "entities": links, "overlaps": overlaps, "error": err if raw is None else None, "replies": replies,
              "card": render_card(meta, checks, links)}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, ensure_ascii=False, indent=1, default=str)
    if raw is None:
        out_path.unlink(missing_ok=True)
        failed_path.write_text(text, encoding="utf-8")
    else:
        failed_path.unlink(missing_ok=True)
        out_path.write_text(text, encoding="utf-8")
    n_ok = sum(c["passed"] for c in checks)
    log(f"[metadata] {biz}: {n_ok}/{len(checks)} checks passed, {len(rejected)} refs rejected, {len(links)} entity links"
        + (f", ERROR {err}" if raw is None else ""))
    return record


def build_split_metadata(split_dir: Path, db_paths: Dict[str, Path], business_ids: Sequence[str], llm, out_dir: Path,
                         workers: int = 8, attempts: Sequence[Tuple[bool, int]] = ATTEMPTS,
                         log: Callable[[str], None] = print) -> Dict[str, Dict]:
    """Metadata for several businesses of one split, built concurrently; a failed business is logged and left out."""
    lock = threading.Lock()
    out: Dict[str, Dict] = {}

    def one(biz):
        readme = Path(split_dir) / "data" / biz / "README.md"
        try:
            rec = build_metadata(biz, db_paths[biz], readme.read_text(encoding="utf-8") if readme.exists() else "",
                                 llm, Path(out_dir) / f"{biz}.json", attempts=attempts, log=log)
        except Exception as e:  # one business must not stop the others; rerunning retries it
            log(f"[metadata] {biz} failed: {type(e).__name__}: {e}")
            return
        with lock:
            out[biz] = rec

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for fut in [pool.submit(one, b) for b in business_ids]:
            fut.result()
    return out
