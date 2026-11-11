"""Semantic layer: one business's sales as standard `orders` / `lines` tables, every rulebook convention applied once.

The compiler queries only these tables. Roles come from the README (src/plan/roles.py); a metadata card or the LLM
remaps them when health checks fail.
"""
import datetime as dt
import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from src.agent.canonical import map_status, parse_number, parse_whole_vnd
from src.agent.data_layer import connect_ro, load_meta
from src.evaluator import normalize_string
from src.normalizer.vn_text import strip_accents
from src.plan.readme import parse_readme
from src.plan.compound_items import expand_compound_lines
from src.plan.roles import ORDER_LEVEL, column_roles, complete_source_roles, norm, table_sheets, table_sources, uses_sales_ordinal_notes

SEM_VERSION = 37
WALK_IN = {"khach le", "le", "kl", "khach vang lai"}
MARKET = re.compile(r"\bsan\b|tmdt|thuong mai dien tu|shopee|lazada|tiktok|tiki|sendo")
CONV_ORDER = re.compile(r"các dòng cùng \*\*([^*]+)\*\* là một đơn")
NEG_QTY = "số lượng âm"
# total words only as the whole name: "Công tắc", "Tông đơ" are goods
JUNK_LINE = re.compile(r"(voucher|dung \d+ diem|phi ship|phi giao|giam gia|ghi chu)\b|(tong cong|tong tien|cong tien|tong|cong|total)$")
PHONE_TAIL = re.compile(r"\s*(?:[-–]\s*[\d\s.+]{6,}|\(?\+?\d[\d\s.\-]{7,}\d\)?)\s*$")
QTY_CELL = re.compile(r"\s*(-?\d+(?:[.,]\d+)*)\s*(\D.*?)?\s*")
SOURCE_DATE_ROLES = {"paid_at", "imported_at", "delivery_date", "due_date", "instalment_paid_at", "first_due_date",
                     "price_from", "expense_date", "warranty_received_at", "returned_at", "expiry", "registered_at",
                     "promo_from", "promo_to"}
DATE_ROLES = SOURCE_DATE_ROLES | {"ordered_at", "order_time", "created_at", "ledger_at"}
NUM_ROLES = {"qty", "qty_base", "unit_price", "amount", "line_discount", "order_gross", "order_total", "factor", "cost", "paid",
             "debt_left", "debt_days", "upfront", "initial_debt", "term_count", "monthly_amount", "due_day", "instalment_pay_amount", "pay_amount", "import_price", "import_amount", "import_total", "stock"}
DEBT_MONEY_ROLES = {"order_total", "paid", "debt_left", "upfront", "initial_debt", "monthly_amount", "instalment_pay_amount", "pay_amount"}
IMPORT_SLIP = ["imported_at", "supplier_id", "supplier_name", "import_status", "import_total"]
IMPORT_CANCELLED = re.compile(r"\bhuy\b|cancel")
ITEM = {"item_id", "item_name"}
LEDGER_AT = ["ledger_at", "ordered_at", "order_time", "created_at"]
NOT_SALES = {"import_id", "payment_id", "pay_amount", "paid_at", "instalment_paid_at", "instalment_pay_amount", "upfront", "initial_debt", "term_count"}
# a debt-terms table (order code, due date / days of credit) has none of these order-header roles
TERMS_HEAD = {"status_raw", "ordered_at", "order_total", "order_gross", "customer_id", "customer_name", "paid", "debt_left"}
ORDER_FIELDS = list(dict.fromkeys(ORDER_LEVEL + ["created_at"]))
SIDE_FIELDS = ["customer_id", "customer_name", "customer_group", "channel", "payment_method", "staff", "table", "order_gross",
               "order_total", "paid", "debt_left"]
CARD_ROLES = {
    ("orders", "order_key"): "order_id", ("orders", "header_key"): "order_id", ("time", "order_date"): "ordered_at",
    ("orders", "item"): "item_name",
    ("measures", "line_revenue"): "amount", ("measures", "quantity"): "qty", ("measures", "base_quantity"): "qty_base",
    ("measures", "unit"): "unit", ("measures", "order_payable"): "order_total", ("dimensions", "product_name"): "item_name",
    ("dimensions", "product_code"): "item_id", ("dimensions", "product_group"): "item_group",
    ("dimensions", "customer_code"): "customer_id", ("dimensions", "customer_name"): "customer_name",
    ("dimensions", "staff"): "staff", ("dimensions", "channel"): "channel", ("dimensions", "payment_method"): "payment_method",
    ("time", "order_time"): "order_time", ("measures", "order_discount"): "order_discount",
    ("measures", "shipping_fee"): "ship_fee", ("measures", "cost_on_line"): "cost", ("measures", "catalog_cost"): "cost",
    ("measures", "payment_amount"): "pay_amount", ("measures", "payment_date"): "paid_at",
    ("measures", "payment_order_key"): "order_id", ("measures", "import_amount"): "import_amount",
    ("dimensions", "brand"): "brand", ("dimensions", "size"): "size",
    ("dimensions", "active_ingredient"): "ingredient", ("dimensions", "prescription_flag"): "rx",
    ("status", "column"): "status_raw",
}
LINE_MATH_MIN, LINE_MATH_SHARE, ORDER_SUM_SHARE = 20, 0.97, 0.99
UNIT_MEASURES = {"qty", "import_qty", "stock", "stock_big", "stock_value", "unit_price", "price_effect",
                 "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"}
_ORDER = [("order_id", "VARCHAR"), ("d", "DATE"), ("hour", "INTEGER"), ("status", "VARCHAR"), ("counted", "BOOLEAN"),
          ("walk_in", "BOOLEAN"), ("ckey", "VARCHAR"), ("customer_group", "VARCHAR"), ("channel", "VARCHAR")]
from src.plan.semantic_relations import RELATION_SCHEMA, build_relations
from src.plan.delivery_quantity import SCHEMA as DELIVERY_SCHEMA
from src.plan.staff_identity import StaffIdentity

SCHEMA = {
    "orders": _ORDER + [("payment_method", "VARCHAR"), ("pmc", "VARCHAR"), ("staff", "VARCHAR"), ("tbl", "VARCHAR"),
                        ("order_gross", "DOUBLE"), ("order_total", "DOUBLE"), ("paid", "DOUBLE"), ("debt_left", "DOUBLE"),
                        ("debt", "BOOLEAN"), ("market", "BOOLEAN")],
    "lines": _ORDER + [("pmc", "VARCHAR"), ("staff", "VARCHAR"), ("tbl", "VARCHAR"), ("ik", "VARCHAR"), ("item_name", "VARCHAR"),
                       ("i_group", "VARCHAR"), ("i_base_unit", "VARCHAR"), ("qty", "DOUBLE"), ("qty_base", "DOUBLE"),
                       ("unit", "VARCHAR"), ("unit_price", "DOUBLE"), ("amount", "DOUBLE"), ("service", "BOOLEAN"),
                       ("cost", "DOUBLE"), ("base_cost", "DOUBLE"), ("source_line", "VARCHAR"),
                       ("component_index", "INTEGER"), ("source_item_name", "VARCHAR")],
    "item_labels": [("ik", "VARCHAR"), ("label", "VARCHAR")],
    "cust_labels": [("ckey", "VARCHAR"), ("label", "VARCHAR")],
    "deliveries": [("order_id", "VARCHAR"), ("batch_id", "VARCHAR"), ("d", "DATE")],
    "payments": [("order_id", "VARCHAR"), ("d", "DATE"), ("amount", "DOUBLE"), ("payment_key", "VARCHAR"),
                 ("kind", "VARCHAR"), ("source", "VARCHAR"), ("source_row", "VARCHAR")],
    "item_attributes": [("ik", "VARCHAR"), ("rx", "BOOLEAN"), ("ingredient", "VARCHAR"), ("brand", "VARCHAR"),
                        ("size", "VARCHAR"), ("model_line", "VARCHAR")],
    "order_terms": [("order_id", "VARCHAR"), ("due_date", "DATE"), ("debt_days", "INTEGER"), ("source", "VARCHAR")],
    "imports": [("import_id", "VARCHAR"), ("d", "DATE"), ("status", "VARCHAR"), ("cancelled", "BOOLEAN"), ("supplier", "VARCHAR"),
                ("ik", "VARCHAR"), ("item_name", "VARCHAR"), ("qty", "DOUBLE"), ("import_unit", "VARCHAR"), ("unit_key", "VARCHAR"),
                ("qty_base", "DOUBLE"), ("import_price", "DOUBLE"), ("import_amount", "DOUBLE"), ("import_total", "DOUBLE")],
    "unit_factors": [("ik", "VARCHAR"), ("unit", "VARCHAR"), ("factor", "DOUBLE")],
    "stock_now": [("ik", "VARCHAR"), ("stock", "DOUBLE")],
    "item_cost": [("ik", "VARCHAR"), ("cost", "DOUBLE")],
    "stock_ledger": [("ik", "VARCHAR"), ("at", "TIMESTAMP"), ("stock", "DOUBLE"), ("seq", "INTEGER")],
}

SCHEMA.update(RELATION_SCHEMA)
SCHEMA.update(DELIVERY_SCHEMA)

@dataclass
class Semantic:
    biz: str
    path: Path
    status: str  # "ok" | "norm_fail"
    roles: dict
    checks: list
    data_min: dt.date | None
    data_end: dt.date | None
    coded_items: bool
    coded_customers: bool
    has_customers: bool
    no_items: bool
    profile: dict

    def connect(self) -> duckdb.DuckDBPyConnection:
        return connect_ro(self.path)


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


def fold(v) -> str:
    return strip_accents(normalize_string(v))


def _rx_value(value):
    if value is None or pd.isna(value) or isinstance(value, str) and not value.strip():
        return None
    key = str(int(value)) if isinstance(value, (bool, int, float, np.number)) and value in (0, 1) else str(value).strip().lower()
    if key not in {"true", "false", "1", "0"}:
        raise ValueError("rx must be TRUE/FALSE, 1/0 or blank")
    return key in {"true", "1"}


def _attribute_key(value):
    """Recorded attribute equality preserves punctuation, including ingredient '+'."""
    return " ".join(unicodedata.normalize("NFC", str(value)).lower().split())


def _text(v):
    if not isinstance(v, str) and pd.isna(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip() or None


def _umap(s: pd.Series, fn) -> pd.Series:
    u = s.dropna().unique()
    out = s.map(dict(zip(u, map(fn, u))))
    return out.astype(object).where(out.notna(), None)


def _cn(v) -> str:
    return PHONE_TAIL.sub("", str(v)).strip()


def _ckey(v) -> str:
    # names differing only in spelling are one customer; a trailing phone (digits only) tells namesakes apart
    tail = PHONE_TAIL.search(str(v))
    return f"{fold(_cn(v))} {re.sub(r'[^0-9]', '', tail[0])}" if tail else fold(_cn(v))


def _pm(v) -> str:
    t = fold(v)
    for k, pat in (("cod", r"\bcod\b|thu ho|giao hang thu"), ("debt", r"\bno\b|debt|ghi no|cong no"), ("cash", r"tien mat|cash"),
                   ("transfer", r"chuyen khoan|transfer|ck\b|ngan hang|banking"), ("ewallet", r"\bvi\b|ewallet|momo|zalopay|vnpay")):
        if re.search(pat, t):
            return k
    return t


def _mode(keys: pd.Series, vals: pd.Series) -> dict:
    """key -> most frequent value (ties: smallest value)."""
    df = pd.DataFrame({"k": keys, "v": vals}).dropna()
    if df.empty:
        return {}
    n = df.groupby(["k", "v"]).size().reset_index(name="n").sort_values(["k", "n", "v"], ascending=[True, False, True])
    return dict(n.drop_duplicates("k")[["k", "v"]].itertuples(index=False))


def _qty_cell(v) -> tuple:
    # "2 m3" is 2 of unit m3, never 2.3 million (the generic number parser reads a trailing m as million)
    if not isinstance(v, str):
        try:
            return float(v), None
        except (TypeError, ValueError):
            return np.nan, None
    m = QTY_CELL.fullmatch(v)
    p = parse_number(m[1]) if m else None
    return (p[0], m[2]) if p else (np.nan, None)


def _series(df: pd.DataFrame, col: str, role: str) -> pd.Series:
    if role in DATE_ROLES:
        # Auxiliary dates belong to their source, never an order date joined into __order columns.
        cands = (f"{col}__date", col) if role in SOURCE_DATE_ROLES else (f"{col}__date__order", f"{col}__order", f"{col}__date", col)
        s = df[next(c for c in cands if c in df)]
        if pd.api.types.is_datetime64_any_dtype(s):
            return s
        if pd.api.types.is_numeric_dtype(s):
            return pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
        text = s.map(_text)
        iso = text.str.match(r"^\d{4}-\d{2}-\d{2}(?:$|[ T])", na=False)
        parsed = pd.to_datetime(text.where(~iso), errors="coerce", dayfirst=True, format="mixed")
        parsed.loc[iso] = pd.to_datetime(text.loc[iso], errors="coerce", format="ISO8601")
        return parsed
    if role == "rx":
        return df[col].map(lambda v: None if pd.isna(v) else v)
    if role in NUM_ROLES:
        numeric = pd.to_numeric(df[f"{col}__num" if f"{col}__num" in df else col], errors="coerce")
        if role in DEBT_MONEY_ROLES:
            # Canonical __num may contain float multiplication noise. The raw
            # source column also retains explicitly filled continuation facts.
            whole = pd.to_numeric(_umap(df[col], parse_whole_vnd), errors="coerce")
            numeric = numeric.where(whole.isna(), whole)
        return numeric
    return _umap(df[col], _text)


def _resolve(df: pd.DataFrame, troles: dict, used: dict | None = None, *, readme=None, order_ids=None) -> pd.DataFrame:
    """Role-named frame: first column per role; a second order date is the creation time. `used` gets role -> column."""
    out, used = pd.DataFrame(index=df.index), {} if used is None else used
    for c, r in troles.items():
        if r == "ordered_at" and r in used and "created_at" not in used:
            r = "created_at"
        if r not in used and c in df:
            used[r] = c
            if r in {"qty", "qty_base"} and not pd.api.types.is_numeric_dtype(df[c]):
                cell = _umap(df[c], _qty_cell)
                out[r] = pd.to_numeric(cell.map(lambda x: x[0] if x else None), errors="coerce")
                if r == "qty":
                    out["_qty_unit"] = cell.map(lambda x: x[1] if x else None)
            else:
                out[r] = _series(df, c, r)
    if "_qty_unit" in out:
        u = out.pop("_qty_unit")
        out["unit"] = out["unit"].where(out["unit"].notna(), u) if "unit" in out else u
    if readme is not None and order_ids is not None and "order_id" in out and uses_sales_ordinal_notes(readme, troles):
        known = pd.Index([_text(value) for value in order_ids])
        if not known.is_unique:
            raise ValueError("canonical order identity is not unique")
        known = set(known)

        def reference(value):
            if value in known:
                return value
            match = re.fullmatch(r"STT\s+([0-9]+)", value, re.I)
            if match and match[1] in known:
                return match[1]
            raise ValueError(f"order reference {value!r} has no unique canonical match")

        out["order_id"] = _umap(out["order_id"], reference)
    return out


# ---------------------------------------------------------------------------
# Source tables
# ---------------------------------------------------------------------------


class _Source:
    def __init__(self, db_path: Path, meta: dict):
        self.meta = meta
        self.con = connect_ro(db_path)
        self.rows = {t["name"]: t.get("rows", 0) for t in meta["tables"]}
        self.columns = {t: [c for c, *_ in self.con.execute(f'DESCRIBE "{t}"').fetchall()] for t in self.rows if t != "calendar"}
        self.raw = {t: [c for c in cols if not c.startswith("_") and "__" not in c] for t, cols in self.columns.items()}
        self._dfs: dict = {}

    def df(self, t: str) -> pd.DataFrame:
        if t not in self._dfs:
            self._dfs[t] = self.con.execute(f'SELECT * FROM "{t}"').df()
        return self._dfs[t]

    def data(self, t: str) -> pd.DataFrame:
        df = self.df(t)
        return df[df["_row_kind"].eq("data")] if "_row_kind" in df else df

    def calendar(self) -> tuple:
        return self.con.execute("SELECT min(date), max(date) FROM calendar").fetchone()


def _kinds(roles: dict, rows: dict) -> dict:
    out = {"lines": [], "header": [], "side": [], "catalog": [], "customers": [], "payments": [], "terms": []}
    for t, tr in roles.items():
        r = set(tr.values())
        if "import_id" not in r and ("payment_id" in r or "pay_amount" in r and r & {"paid_at", "ordered_at"}):
            out["payments"].append(t)
        if r & {"delivery_date", "delivery_batch"} and not r & {"ordered_at", "amount", "order_gross", "order_total", "unit_price"}:
            continue  # auxiliary delivery item rows are not sale lines or order headers
        if r & NOT_SALES or r & {"warranty_received_at", "price_from", "expense_amount", "expense_month", "extra_kind"} or "lot_id" in r:
            continue
        item = bool(r & ITEM)
        stock_book = "stock" in r and not r & {"amount", "unit_price"}
        if item and r & {"qty", "amount"} and ("order_id" in r or r & {"status_raw", "ordered_at", "amount"}) and not stock_book:
            out["lines"].append(t)
        elif "order_id" in r:
            out["header" if "ordered_at" in r and not item else "side"].append(t)
            if r & {"due_date", "debt_days"} and not r & TERMS_HEAD:
                out["terms"].append(t)
        elif {"ordered_at", "vehicle", "job", "order_total"} <= r:
            out["header"].append(t)
        elif item:
            out["catalog"].append(t)
        elif "customer_id" in r:
            out["customers"].append(t)
    return out


def _source_error(source, family, error, measures=(), fields=()):
    return {"source": source, "family": family, "roles": [], "measures": sorted(measures),
            "fields": sorted(fields), "critical": False, "error": str(error)}


def _note_debt(note, total):
    """Read an explicit remaining/advance/full-payment fact, never infer a receipt."""
    text = " ".join(strip_accents(str(note)).lower().split())
    if not np.isfinite(total) or total < 0:
        raise ValueError("debt note requires a valid order total")
    clauses = [c.strip(" .!:") for c in re.split(r"[;,]", text) if c.strip()]
    if clauses and re.fullmatch(r"(?:khach )?(?:da )?(?:tra (?:du|het)(?: roi)?|(?:ck|chuyen khoan) du roi)", clauses[-1]):
        return 0.0
    token = r"(-?\d[\d.,]*(?:\s*(?:tr\d{0,3}|nghin|ngan|k|dong|d))?)(?!\w)"

    def affirmative(match):
        if re.search(r"\b(?:khong|chua)(?:\s+\w+){0,2}\s*$", text[:match.start()]):
            raise ValueError("negated amount in debt note")

    def amounts(prefix):
        values = []
        for match in re.finditer(prefix + r"\s+" + token, text):
            affirmative(match)
            raw = re.sub(r"\b(?:nghin|ngan)\b", "k", match[1].rstrip(".,"))
            parsed = parse_number(raw)
            if parsed is None or parsed[1] is not None or not np.isfinite(parsed[0]):
                raise ValueError("invalid amount in debt note")
            whole = parse_whole_vnd(raw)
            values.append(parsed[0] if whole is None else whole)
        return values

    remaining = amounts(r"\b(?:con thieu|thieu lai|ghi so|ghi no|no)")
    for match in re.finditer(r"\bno ca don\b", text):
        affirmative(match)
        remaining.append(total)
    remaining += [total - paid for paid in amounts(r"\b(?:dua|tra) truoc")]
    if not remaining:
        raise ValueError("debt note has no explicit remaining or advance amount")
    if any(not np.isclose(value, remaining[0], rtol=0, atol=1e-6) for value in remaining):
        raise ValueError("conflicting amounts in debt note")
    value = remaining[0]
    if not 0 <= value <= total:
        raise ValueError("debt note amount is outside the order total")
    return value


def _note_debt_snapshots(frames, roles, readme, orders):
    """Only a named README note contract can supply end-of-data debt state."""
    errors, values, sources = [], {}, []
    eligible = orders.loc[orders["debt"].eq(True) & orders["status"].ne("cancelled") & ~orders["market"]].set_index("order_id")
    for table, frame in frames.items():
        note_column = next((c for c, role in roles[table].items() if role == "note"), None)
        if note_column is None:
            continue
        contracts = [c for c in readme.get("conventions", [])
                     if fold(note_column) in {fold(a or b) for a, b in re.findall(r"\*\*([^*]+)\*\*|`([^`]+)`", c["text"])}
                     and re.search(r"\b(?:no|con thieu)\b", fold((c.get("title") or "") + " " + c["text"]))
                     and "tinh den het ngay cuoi du lieu" in fold(c["text"])]
        if not contracts:
            continue
        sources.append(table)
        try:
            if not readme.get("data_end"):
                raise ValueError("debt note snapshot has no declared data-end date")
            if not {"order_id", "note"} <= set(frame):
                raise ValueError("debt note snapshot requires an order and note")
            for oid, group in frame.loc[frame["order_id"].isin(eligible.index)].groupby("order_id"):
                total = pd.to_numeric(eligible.at[oid, "order_total"], errors="coerce")
                notes = group["note"].dropna().unique()
                if not len(notes):
                    raise ValueError(f"missing debt note for order {oid}")
                for note in notes:
                    value = _note_debt(note, total)
                    recorded = eligible.at[oid, "debt_left"]
                    if pd.notna(recorded) and not np.isclose(recorded, value, rtol=0, atol=1e-6):
                        raise ValueError(f"conflicting recorded debt and note for order {oid}")
                    if oid in values and not np.isclose(values[oid], value, rtol=0, atol=1e-6):
                        raise ValueError(f"conflicting debt notes for order {oid}")
                    values[oid] = value
        except (TypeError, ValueError) as exc:
            errors.append(_source_error(table, "debt_notes", exc, {"debt_left", "debt_age"}))
    missing = set(eligible.index[eligible["debt_left"].isna()]) - set(values)
    if sources and missing and not errors:
        errors.append(_source_error(",".join(sources), "debt_notes", f"{len(missing)} orders missing debt-note snapshot",
                                    {"debt_left", "debt_age"}))
    derived = orders["order_id"].map(values)
    orders["debt_left"] = orders["debt_left"].where(orders["debt_left"].notna(), derived)
    return errors


def _payments(src: _Source, tables: list, roles: dict, *, readme=None, order_ids=None) -> tuple:
    """All ordinary receipt ledgers; receipt identity deduplicates, equal amounts never do."""
    frames, checks, errors = [], [], []
    measures = {"debt_left", "debt_age", "debt_added", "debt_collected"}
    for t in tables:
        tr, have = dict(roles[t]), set(roles[t].values())
        # Contract summaries/instalments belong to the explicit obligation builders.
        if have & {"upfront", "term_count", "instalment_paid_at", "instalment_pay_amount"}:
            continue
        for a, b in (("ordered_at", "paid_at"), ("paid", "pay_amount")):
            if b not in have and a in have:
                tr = {c: (b if r == a else r) for c, r in tr.items()}
        try:
            raw = src.data(t)
            P = _resolve(raw, tr, readme=readme, order_ids=order_ids)
            if not {"order_id", "paid_at", "pay_amount"} <= set(P):
                raise ValueError("receipt ledger requires order, payment date and amount")
            if "initial_debt" in have:
                P = P.loc[~(P["paid_at"].isna() & P["pay_amount"].isna())].copy()
                raw = raw.loc[P.index]
            if P[["order_id", "paid_at", "pay_amount"]].isna().any().any():
                raise ValueError("receipt ledger has missing/invalid order, date or amount")
            if (P["pay_amount"] < 0).any() or not np.isfinite(P["pay_amount"]).all():
                raise ValueError("invalid receipt amount")
            source = raw.get("_source", pd.Series(t, index=raw.index)).astype(str)
            if "_sheet" in raw:
                source = source + "|" + raw["_sheet"].fillna("").astype(str)
            row_id = raw.get("_row", pd.Series(raw.index, index=raw.index)).astype(str)
            if "payment_id" in P and (P.assign(_source=source).groupby(["_source", "payment_id"])[["order_id", "paid_at", "pay_amount"]].nunique(dropna=False) > 1).any().any():
                raise ValueError("conflicting duplicate receipt key")
            # Keys are source scoped: independent books can both issue receipt '1'.
            receipt = P.get("payment_id", pd.Series(None, index=P.index, dtype=object))
            keys = source + "|" + receipt.where(receipt.notna(), "row:" + row_id).astype(str)
            frame = pd.DataFrame({"order_id": P["order_id"], "d": P["paid_at"].dt.normalize(), "amount": P["pay_amount"],
                                  "payment_key": keys, "kind": "debt", "source": source, "source_row": row_id})
            if (frame.groupby("payment_key")[["order_id", "d", "amount"]].nunique(dropna=False) > 1).any().any():
                raise ValueError("conflicting duplicate receipt key")
            frames.append(frame.drop_duplicates("payment_key"))
            checks.append(_check("payments", True, f"{t}: {len(frames[-1])} distinct receipts"))
        except Exception as exc:
            errors.append(_source_error(t, "payments", exc, measures))
            checks.append(_check("payments", True, f"{t}: dependent debt unavailable: {exc}"))
    P = pd.concat(frames, ignore_index=True) if frames else _empty("payments")
    if len(P):
        if (P.groupby("payment_key")[["order_id", "d", "amount"]].nunique(dropna=False) > 1).any().any():
            errors.append(_source_error(",".join(tables), "payments", "conflicting duplicate receipt key", measures))
        P = P.drop_duplicates("payment_key")
    return P, checks, errors


def _deliveries(src: _Source, roles: dict) -> tuple:
    """Normalize item-level delivery records to one event per (order, batch), never through counted sales."""
    tables = [t for t, tr in roles.items() if set(tr.values()) & {"delivery_date", "delivery_batch"}]
    if not tables:
        return _empty("deliveries"), [], False, False
    frames = []
    for t in tables:
        D = _resolve(src.data(t), roles[t])
        if not {"order_id", "delivery_batch", "delivery_date"} <= set(D):
            return _empty("deliveries"), [_check("deliveries", True, f"unreadable delivery source {t}: missing roles")], True, True
        frames.append(pd.DataFrame({"order_id": D["order_id"], "batch_id": D["delivery_batch"],
                                    "d": D["delivery_date"].dt.normalize()}))
    D = pd.concat(frames, ignore_index=True)
    if D.isna().any(axis=None) or (D.groupby(["order_id", "batch_id"])["d"].nunique() > 1).any():
        return _empty("deliveries"), [_check("deliveries", True, f"unreadable delivery sources {tables}: missing keys/dates or conflicting batch dates")], True, True
    D = D.drop_duplicates(["order_id", "batch_id"]).sort_values(["order_id", "batch_id"])
    return D, [_check("deliveries", True, f"{len(D)} batches from sources {tables}")], True, False


def _empty(name: str) -> pd.DataFrame:
    return pd.DataFrame(columns=[c for c, _ in SCHEMA[name]])


def _import_rows(src: _Source, t: str, troles: dict) -> pd.DataFrame:
    df = src.data(t)
    R = _resolve(df, troles)
    grp = df["_source"].astype(str) if "_source" in df else pd.Series("", index=df.index)
    if "_sheet" in df:
        grp = grp + "|" + df["_sheet"].astype(str)
    R["import_id"] = R["import_id"].where(R["import_id"].notna(), R["import_id"].groupby(grp).ffill())
    return R[R["import_id"].notna()]


def _import_head(R: pd.DataFrame) -> pd.DataFrame:
    return R.groupby("import_id", sort=False)[[c for c in IMPORT_SLIP if c in R]].first()


def _canonical_item_names(names: pd.Series, kid: pd.Series, cat: dict) -> pd.Series:
    """Declared catalogue aliases share one name in every ledger; an explicit item code has precedence."""
    ambiguous = _umap(names, lambda n: fold(n) in cat.get("ambiguous_aliases", set())).eq(True)
    if (ambiguous & kid.isna()).any():
        raise ValueError("ambiguous catalogue alias without an item code")
    mapped = _umap(names, lambda n: cat["aliases"].get(fold(n), n))
    by_id = kid.map(lambda k: cat["name"].get(("id", k)) if k is not None else None)
    alias = _umap(names, lambda n: fold(n) in cat["aliases"]).eq(True) | ambiguous
    return _key(mapped.where(~alias | by_id.isna(), by_id).where(lambda x: x.notna(), by_id))


def _item_keys(kid: pd.Series, knm: pd.Series, lines: pd.DataFrame, item_labels: dict, coded: bool, cat: dict) -> pd.Series:
    """The sales lines' item key (code in coded shops, else folded name) for rows of another table."""
    knm = _key(_canonical_item_names(knm, kid, cat), fold)
    name_ik = {}
    for k, v in item_labels.items():
        name_ik.setdefault(fold(v), k)
    for k, v in lines[["ik", "item_name"]].dropna().drop_duplicates().itertuples(index=False):
        name_ik.setdefault(fold(v), k)
    if coded:
        ik = kid.where(kid.notna(), _umap(knm, lambda n: name_ik.get(n, n)))
    else:
        by_id = kid.map(lambda k: fold(cat["name"][("id", k)]) if k is not None and ("id", k) in cat["name"] else None)
        ik = knm.where(knm.notna(), _key(by_id))
    return _key(ik)


def _imports(src: _Source, roles: dict, lines: pd.DataFrame, item_labels: dict, coded: bool, cat: dict) -> tuple:
    """(imports, unit_factors, checks): one row per import line, slip-level values filled down per import_id."""
    has_id = {t: set(tr.values()) for t, tr in roles.items() if "import_id" in tr.values()}
    line_t = [t for t, r in has_id.items() if r & ITEM and r & {"qty", "import_amount", "import_total"}]
    slip_t = [t for t, r in has_id.items() if not r & ITEM]
    if not has_id:
        return _empty("imports"), _empty("unit_factors"), []
    if not line_t and not slip_t:
        raise ValueError("import references exist but no import quantities, amounts or headers are mapped")
    names = {}
    for t, tr in roles.items():
        if t not in has_id and {"supplier_id", "supplier_name"} <= set(tr.values()):
            S = _resolve(src.data(t), tr)
            names.update({k: v for k, v in zip(_key(S["supplier_id"], _text), S["supplier_name"]) if k and pd.notna(v)})
    IL = pd.concat([_import_rows(src, t, roles[t]) for t in line_t], ignore_index=True) if line_t else None
    SL = pd.concat([_import_rows(src, t, roles[t]) for t in slip_t], ignore_index=True) if slip_t else None
    heads = [_import_head(x) for x in (SL, IL) if x is not None]
    H = heads[0] if len(heads) == 1 else heads[0].combine_first(heads[1])
    rows = IL if IL is not None else pd.DataFrame({"import_id": []}, dtype=object)
    rows = pd.concat([rows, pd.DataFrame({"import_id": H.index.difference(rows["import_id"])})], ignore_index=True)
    for c in IMPORT_SLIP:
        if c in H:
            rows[c] = (rows[c] if c in rows else pd.Series(None, index=rows.index, dtype=object)).where(
                lambda s: s.notna(), rows["import_id"].map(H[c]))
    col = lambda c: rows[c] if c in rows else pd.Series(None, index=rows.index, dtype=object)  # noqa: E731
    num = lambda c: pd.to_numeric(col(c), errors="coerce")  # noqa: E731
    d = pd.to_datetime(col("imported_at"), errors="coerce").dt.normalize()
    sid, snm = _key(col("supplier_id"), _text), col("supplier_name")
    supplier = _key(snm.where(snm.notna(), sid.map(names).where(sid.isin(names), sid)))
    status = col("import_status")
    cancelled = _umap(status, lambda v: bool(IMPORT_CANCELLED.search(fold(v)))).eq(True)
    kid = _key(col("item_id"), _text)
    recorded_names = _canonical_item_names(col("item_name"), kid, cat)
    knm = _key(recorded_names, fold)
    ik = _item_keys(kid, knm, lines, item_labels, coded, cat)
    item_name = recorded_names.where(recorded_names.notna(), ik.map(item_labels))
    unit = col("import_unit")
    if "unit" in rows:
        unit = unit.where(unit.notna(), rows["unit"])
    unit_key = _key(unit, fold)
    qty, price = num("qty"), num("import_price")
    amount = num("import_amount")
    amount = amount.where(amount.notna(), qty * price)
    # factor = base units in one import unit; a unit that is neither the base unit nor converted stays unknown (NaN)
    base_sales = {k: fold(b) for k, b in lines[["ik", "i_base_unit"]].dropna().drop_duplicates("ik").itertuples(index=False)}
    base = _lookup(cat["base"], kid, knm)
    base = _key(base.where(base.notna(), ik.map(base_sales)))
    fac_of = {}
    for a, b, i, u, bu in set(zip(kid, knm, ik, unit_key, base)):
        keys = [k for k in (("id", a), ("nm", b)) if k[1] is not None]
        f = 1.0 if u is None else next((cat["fac"][(k, u)] for k in keys if (k, u) in cat["fac"]), 1.0 if bu == u else np.nan)
        fac_of[(a, b, u, bu)] = f
    fac = pd.Series([fac_of[x] for x in zip(kid, knm, unit_key, base)], index=rows.index, dtype=float)
    imports = pd.DataFrame({"import_id": rows["import_id"], "d": d, "status": status, "cancelled": cancelled, "supplier": supplier,
                            "ik": ik, "item_name": item_name, "qty": qty, "import_unit": unit, "unit_key": unit_key,
                            "qty_base": qty * fac, "import_price": price, "import_amount": amount, "import_total": num("import_total")})
    uf = _unit_factors(set(zip(kid, knm, ik, base)), cat["fac"])
    factors = pd.DataFrame([(i, u, f) for (i, u), f in sorted(uf.items())], columns=[c for c, _ in SCHEMA["unit_factors"]])
    return imports, factors, [_check("imports", True, f"{len(imports)} import rows from {len(has_id)} tables")]


def _unit_factors(combos, fac: dict) -> dict:
    """{(ik, unit): factor}; per ik the union of its (id, name) keys, first key wins, base unit = smallest non-null."""
    keys_of, bases = {}, {}
    for a, b, i, bu in combos:
        if i is None:
            continue
        keys_of.setdefault(i, set()).update(k for k in (("id", a), ("nm", b)) if k[1] is not None)
        if bu:
            bases.setdefault(i, set()).add(bu)
    by_key = {}
    for (k, u), f in fac.items():
        by_key.setdefault(k, []).append((u, f))
    uf = {}
    for i in sorted(keys_of):
        for k in sorted(keys_of[i]):
            for u, f in by_key.get(k, []):
                uf.setdefault((i, u), f)
        if bases.get(i):
            uf.setdefault((i, min(bases[i])), 1.0)
    return uf


def _try_imports(*args) -> tuple:
    """(imports, unit_factors, checks, unreadable)."""
    try:
        return (*_imports(*args), False)
    except (KeyError, ValueError, TypeError, AttributeError) as e:  # a broken import table must not fail the shop
        return _empty("imports"), _empty("unit_factors"), [_check("imports", True, f"import tables unreadable ({type(e).__name__}: {e})")], True


def _stock_frame(src: _Source, t: str, troles: dict, lines: pd.DataFrame, item_labels: dict, coded: bool, cat: dict) -> pd.DataFrame:
    R = _resolve(src.data(t), troles)
    none = pd.Series(None, index=R.index, dtype=object)
    kid = _key(R["item_id"], _text) if "item_id" in R else none
    knm = _key(_canonical_item_names(R["item_name"], kid, cat), fold) if "item_name" in R else none
    at = next((R[c] for c in LEDGER_AT if c in R), pd.Series(pd.NaT, index=R.index))
    return pd.DataFrame({"ik": _item_keys(kid, knm, lines, item_labels, coded, cat), "stock": R["stock"], "at": at,
                         "cost": pd.to_numeric(_lookup(cat["cost"], kid, knm), errors="coerce")})


def _is_ledger(r: set, F: pd.DataFrame) -> bool:
    """A transaction ledger: dated rows with a quantity, or any dated table that repeats an item on different times."""
    if r & {"ledger_at", "ordered_at"} and r & {"qty", "qty_base"} and not r & {"price", "cost"}:
        return True
    D = F.dropna(subset=["ik", "at"])
    return bool(r & set(LEDGER_AT)) and bool((D.groupby("ik")["at"].nunique() > 1).any())


def _stock(src: _Source, roles: dict, lines: pd.DataFrame, item_labels: dict, coded: bool, cat: dict) -> tuple:
    """(stock_now, stock_ledger, item_cost, checks): end-of-data stock per item from snapshot tables; the stock after each ledger
    row; the catalogue cost per base unit."""
    snap, led = [], []
    for t, tr in roles.items():
        r = set(tr.values())
        if not (r & ITEM and "stock" in r) or r & {"order_id", "import_id", "amount", "unit_price"}:
            continue
        F = _stock_frame(src, t, tr, lines, item_labels, coded, cat)
        (led if _is_ledger(r, F) else snap).append(F)
    cat_cost = lines[["ik", "base_cost"]].rename(columns={"base_cost": "cost"})
    cost = pd.concat([F[["ik", "cost"]] for F in snap + led] + [cat_cost], ignore_index=True).dropna()
    cost = cost.drop_duplicates("ik").sort_values("ik")
    S = (pd.concat(snap, ignore_index=True) if snap else pd.DataFrame(columns=["ik", "stock"])).dropna(subset=["ik", "stock"])
    now = S.groupby("ik").agg(stock=("stock", "sum")).reset_index().sort_values("ik")
    Lg = pd.concat(led, ignore_index=True) if led else pd.DataFrame(columns=["ik", "stock", "at"])
    Lg["seq"] = range(len(Lg))
    ledger = Lg.dropna(subset=["ik", "at", "stock"])[["ik", "at", "stock", "seq"]].sort_values(["at", "seq"], kind="stable")
    return now, ledger, cost, [_check("stock", True, f"{len(now)} items in stock tables, {len(ledger)} ledger rows")]


def _try_stock(*args) -> tuple:
    """(stock_now, stock_ledger, item_cost, checks, unreadable)."""
    try:
        return (*_stock(*args), False)
    except (KeyError, ValueError, TypeError, AttributeError) as e:  # a broken stock table must not fail the shop
        return (_empty("stock_now"), _empty("stock_ledger"), _empty("item_cost"),
                [_check("stock", True, f"stock tables unreadable ({type(e).__name__}: {e})")], True)


def _catalog_factors(lines: pd.DataFrame, item_labels: dict, coded: bool, cat: dict) -> dict:
    """{(ik, unit): factor} for every item the catalogue or README converts, whether or not it was ever imported."""
    keys = sorted({k for k, _ in cat["fac"]} | set(cat["base"]), key=lambda k: (k[0], str(k[1])))
    # Ambiguous names cannot add a catalogue identity; explicit code rows retain their factors.
    keys = [k for k in keys if not (coded and k[0] == "nm" and k[1] in cat.get("ambiguous_aliases", set()))]
    kid = pd.Series([k[1] if k[0] == "id" else None for k in keys], dtype=object)
    knm = pd.Series([k[1] if k[0] == "nm" else None for k in keys], dtype=object)
    ik, base = _item_keys(kid, knm, lines, item_labels, coded, cat), _lookup(cat["base"], kid, knm)
    factors = _unit_factors(set(zip(kid, knm, ik, base)), cat["fac"])
    for item, unit in lines[["ik", "i_base_unit"]].dropna().drop_duplicates().itertuples(index=False):
        factors.setdefault((item, fold(unit)), 1.0)
    return factors


def _lines(src: _Source, t: str, troles: dict, readme: dict) -> pd.DataFrame:
    df = src.data(t)
    troles = dict(troles)
    heads = {norm(m[1]) for c in readme["conventions"] for m in CONV_ORDER.finditer(c["text"].lower())}
    conv = next((c for c in src.raw[t] if norm(c) in heads), None)
    if "order_id" not in troles.values():
        if conv:
            troles = {conv: "order_id", **{c: r for c, r in troles.items() if c != conv}}
    real = "order_id" in troles.values()
    if real and "_dup" in df:
        df = df[~df["_dup"].fillna(False).astype(bool)]
    used = {}
    L = _resolve(df, troles, used)
    has_item = L.reindex(columns=list(ITEM)).notna().any(axis=1)
    has_qty = L.reindex(columns=["qty", "qty_base"]).notna().any(axis=1)
    junk = pd.Series(False, index=L.index)
    if "item_name" in L:  # voucher / shipping / total rows: no quantity, not goods (§1)
        junk = ~has_qty & _umap(L["item_name"], lambda v: bool(JUNK_LINE.match(fold(v)))).fillna(False).astype(bool)
    keep = has_item & ~junk
    L, df = L[keep].copy(), df[keep]
    grp = df["_source"].astype(str) if "_source" in df else pd.Series("", index=df.index)
    if "_sheet" in df:
        grp = grp + "|" + df["_sheet"].astype(str)
    if not real:  # not written per order: every row is one sale, identical rows included (rulebook §8)
        L["order_id"] = [f"{t}|{i}" for i in L.index]
        return expand_compound_lines(L, readme, used, t)
    L["order_id"] = L["order_id"].where(L["order_id"].notna(), L["order_id"].groupby(grp).ffill())
    L = L[L["order_id"].notna()]
    grp = grp.loc[L.index]
    if conv and (grp.groupby(L["order_id"]).nunique() > 1).any():  # sequence numbers restart per sheet
        L["order_id"] = grp + "|" + L["order_id"]
    lvl = [c for c in ORDER_FIELDS if c in L]
    if lvl:
        first = L.groupby("order_id")[lvl].transform("first")
        for c in lvl:
            L[c] = L[c].where(L[c].notna(), first[c])
    # same order, every cell equal (blank order cells = the order's first line): an export error, counted once
    raw = df.loc[L.index, [c for c in src.raw[t] if c in df]].copy()
    for r in lvl + ["order_id"]:
        if r in used and used[r] in raw:
            raw[used[r]] = L[r].astype(str)
    return expand_compound_lines(L[~raw.astype(str).duplicated()], readme, used, t)


def _first(df: pd.DataFrame, cols: list) -> pd.DataFrame:
    cols = [c for c in cols if c in df]
    return df[df["order_id"].notna()].groupby("order_id", sort=False)[cols].first()


def _line_flags(L: pd.DataFrame, col: str = "status_raw") -> pd.Series:
    """order_id -> 'cancelled' / 'returned' for orders with such a line ('returned' wins)."""
    flags = pd.DataFrame({"order_id": L["order_id"], "s": _umap(L[col], map_status)})
    flags = flags[flags["s"].isin(["cancelled", "returned"])]
    return flags.sort_values("s").groupby("order_id", sort=False)["s"].last()


def _hour(O: pd.DataFrame):
    ts = O["ordered_at"]
    if (ts.dt.hour > 0).any():
        return ts.dt.hour
    if "order_time" in O and (O["order_time"].dt.hour > 0).any():
        return O["order_time"].dt.hour
    if "created_at" in O:
        c = O["created_at"]
        if (c.dt.hour > 0).mean() > 0.5 and (c.dt.normalize() == O["d"]).mean() > 0.95:
            return c.dt.hour
    return None


# ---------------------------------------------------------------------------
# Items: labels, groups, base units, conversion factors
# ---------------------------------------------------------------------------


def _key(s: pd.Series, fn=None) -> pd.Series:
    return _umap(s, fn) if fn else s.astype(object).where(s.notna(), None)


def _lookup(kind: dict, kid: pd.Series, knm: pd.Series) -> pd.Series:
    """Attribute by item code, else by folded item name."""
    by_id = kid.map(lambda k: kind.get(("id", k)) if k is not None else None)
    by_nm = knm.map(lambda k: kind.get(("nm", k)) if k is not None else None)
    return _key(by_id.where(by_id.notna(), by_nm))


def _catalog(src: _Source, tables: list, roles: dict, readme: dict) -> dict:
    """id/name-keyed item attributes and unit factors from catalogs, conversion tables and README."""
    cat = {"name": {}, "group": {}, "base": {}, "base_label": {}, "fac": {}, "cost": {}, "aliases": {}, "alias_targets": {}, "ambiguous_aliases": set(), "attributes": {}, "attribute_fields": set(), "attribute_errors": [], "attribute_basis": {}}
    canonical_names = set()
    edges, declared_bases = {}, {}
    name_codes = {}
    for table in tables:
        frame = _resolve(src.data(table), roles[table])
        if {"item_id", "item_name"} <= set(frame):
            for code, name in frame[["item_id", "item_name"]].dropna().itertuples(index=False):
                name_codes.setdefault(fold(name), set()).add(code)

    def put(kind, keys, value):
        for k in keys:
            if k[1] is not None:
                cat[kind].setdefault(k, value)

    for u in readme["unit_conversions"]:
        k = ("nm", fold(u["item"]))
        put("base", [k], fold(u["base_unit"]))
        put("base_label", [k], u["base_unit"])
        edges.setdefault(k, []).append((fold(u["big_unit"]), fold(u["base_unit"]), u["factor"]))
    for t in tables:
        tr = roles[t]
        has_factor = "factor" in tr.values()
        if has_factor and "big_unit" not in tr.values():
            tr = {c: ("big_unit" if r == "unit" else r) for c, r in tr.items()}
        elif not has_factor and "base_unit" not in tr.values():
            tr = {c: ("base_unit" if r == "unit" else r) for c, r in tr.items()}
        C = _resolve(src.data(t), {c: ("factor_raw" if r == "factor" else r) for c, r in tr.items()})
        attr_fields = set(tr.values()) & {"rx", "ingredient", "brand", "size", "model_line"}
        cat["attribute_fields"].update(attr_fields)
        cat["attribute_basis"].update({f: "catalogue" for f in attr_fields})
        for row in C.to_dict("records"):
            iid, nm = row.get("item_id"), row.get("item_name")
            keys = [("id", iid), ("nm", fold(nm) if nm else None)]
            if attr_fields and all(k[1] is None for k in keys):
                cat["attribute_errors"].append(_source_error(t, "catalogue", "attribute row has no item identity", fields=attr_fields))
            for field in attr_fields:
                try:
                    v = row.get(field)
                    if field == "rx" and v is not None and not pd.isna(v):
                        v = _rx_value(v)
                    elif v is not None:
                        v = _text(v)
                    for key in keys:
                        if key[1] is None:
                            continue
                        if key[0] == "nm" and len(name_codes.get(key[1], ())) > 1:
                            continue
                        values = cat["attributes"].setdefault(key, {})
                        if field in values and values[field] is not None and v is not None and _attribute_key(values[field]) != _attribute_key(v):
                            raise ValueError(f"conflicting {field} for item {key[1]}")
                        if field not in values or values[field] is None:
                            values[field] = v
                except (TypeError, ValueError) as exc:
                    cat["attribute_errors"].append(_source_error(t, "catalogue", exc, fields={field}))
            if nm:
                if not has_factor and ("alias_names" in tr.values() or "stock" not in tr.values()):
                    canonical_names.add(nm)
                put("name", keys, nm)
                if row.get("alias_names"):
                    for alias in re.split(r"[,;]", row["alias_names"]):
                        if alias.strip():
                            cat["alias_targets"].setdefault(fold(alias), set()).add(nm)
            for src_col, kind in (("item_group", "group"), ("base_unit", "base_label")):
                if row.get(src_col):
                    put(kind, keys, row[src_col])
            if row.get("base_unit"):
                put("base", keys, fold(row["base_unit"]))
                if not has_factor:
                    for key in keys:
                        if key[1] is not None: declared_bases.setdefault(key, set()).add(fold(row["base_unit"]))
            if pd.notna(row.get("cost")):
                put("cost", keys, float(row["cost"]))
            f, big = row.get("factor_raw"), row.get("big_unit")
            if isinstance(f, str) and "=" in f:
                from src.plan.unit_graph import parse_conversion_cell
                try:
                    conversions = parse_conversion_cell(f)
                except ValueError as exc:
                    cat["attribute_errors"].append(_source_error(t, "units", exc, UNIT_MEASURES))
                    continue
                for key in keys:
                    if key[1] is None or key[0] == "nm" and len(name_codes.get(key[1], ())) > 1:
                        continue
                    if row.get("base_unit"):
                        declared_bases.setdefault(key, set()).add(fold(row["base_unit"]))
                    edges.setdefault(key, []).extend((fold(a), fold(b), factor) for a, b, factor in conversions)
                continue
            target = row.get("base_unit")
            if big and pd.notna(f):
                from src.plan.unit_graph import parse_factor_cell
                try:
                    f, explicit_target = parse_factor_cell(f)
                    target = explicit_target or target
                    if explicit_target and row.get("base_unit"):
                        for key in keys:
                            if key[1] is not None: declared_bases.setdefault(key, set()).add(fold(row["base_unit"]))
                except ValueError as exc:
                    cat["attribute_errors"].append(_source_error(t, "units", exc, UNIT_MEASURES))
                    continue
                for k in keys:
                    if k[1] is not None:
                        if k[0] == "nm" and len(name_codes.get(k[1], ())) > 1:
                            continue
                        if target:
                            edges.setdefault(k, []).append((fold(big), fold(target), float(f)))
                        elif not target:
                            factor_key = (k, fold(big))
                            existing = cat["fac"].get(factor_key)
                            if existing is not None and not np.isclose(existing, f, rtol=1e-9, atol=0):
                                cat["attribute_errors"].append(_source_error(t, "units", f"conflicting conversion for {factor_key}", UNIT_MEASURES))
                            else:
                                cat["fac"][factor_key] = float(f)
    for alias, targets in cat["alias_targets"].items():
        targets.update(n for n in canonical_names if fold(n) == alias)
    cat["ambiguous_aliases"] = {alias for alias, names in cat["alias_targets"].items() if len({fold(n) for n in names}) > 1}
    cat["aliases"] = {alias: sorted(names)[0] for alias, names in cat["alias_targets"].items() if alias not in cat["ambiguous_aliases"]}
    # Conversion books may use aliases too. Rekey all name attributes/factors once, with canonical entries winning.
    def canonical_key(k):
        return ("nm", fold(cat["aliases"][k[1]])) if k[0] == "nm" and k[1] in cat["aliases"] else k

    merged_attributes = {}
    for key, values in cat["attributes"].items():
        target = merged_attributes.setdefault(canonical_key(key), {})
        for field, value in values.items():
            if field in target and target[field] is not None and value is not None and _attribute_key(target[field]) != _attribute_key(value):
                cat["attribute_errors"].append(_source_error("catalogue aliases", "catalogue", f"conflicting {field} for {canonical_key(key)}", fields={field}))
            if field not in target or target[field] is None:
                target[field] = value
    cat["attributes"] = merged_attributes
    for kind in ("name", "group", "base", "base_label", "cost"):
        values = cat[kind]
        merged = {k: v for k, v in values.items() if canonical_key(k) == k}
        for k, v in values.items():
            key = canonical_key(k)
            merged.setdefault(key, cat["aliases"].get(k[1], v) if kind == "name" and key != k else v)
        cat[kind] = merged
    factors = cat["fac"]
    merged = {(k, u): f for (k, u), f in factors.items() if canonical_key(k) == k}
    for (k, u), f in factors.items():
        target = (canonical_key(k), u)
        if target in merged and not np.isclose(merged[target], f, rtol=1e-9, atol=0):
            cat["attribute_errors"].append(_source_error("catalogue aliases", "units", f"conflicting conversion for {target}", UNIT_MEASURES))
        else:
            merged[target] = f
    cat["fac"] = merged
    from src.plan.unit_graph import conversion_factors
    canonical_edges = {}
    for key, values in edges.items(): canonical_edges.setdefault(canonical_key(key), []).extend(values)
    canonical_bases = {}
    for key, bases in declared_bases.items():
        key = canonical_key(key)
        if key[0] == "nm" and len(name_codes.get(key[1], ())) > 1:
            continue
        canonical_bases.setdefault(key, set()).update(bases)
    for key, bases in canonical_bases.items():
        if len(bases) != 1:
            cat["attribute_errors"].append(_source_error("catalogue units", "units", f"conflicting declared base units for {key}", UNIT_MEASURES))
            cat["base"].pop(key, None)
            cat["base_label"].pop(key, None)
        else:
            cat["base"][key] = cat["base_label"][key] = next(iter(bases))
    for key, values in canonical_edges.items():
        try:
            terminals = {b for _, b, _ in values} - {a for a, _, _ in values}
            bases = canonical_bases.get(key) or terminals
            if len(bases) != 1:
                raise ValueError("conversion graph has no unique base unit")
            base = next(iter(bases))
            factors = conversion_factors(values, base)
            units = {unit for a, b, _ in values for unit in (a, b)}
            if units - factors.keys():
                raise ValueError(f"conversion graph has units disconnected from base {base}")
            if any((key, unit) in cat["fac"] and not np.isclose(cat["fac"][(key, unit)], factor, rtol=1e-9, atol=0)
                   for unit, factor in factors.items()):
                raise ValueError(f"conflicting direct and chained conversion for {key}")
            cat["base"][key] = base
            cat["base_label"][key] = base
            for unit, factor in factors.items(): cat["fac"][(key,unit)] = factor
        except ValueError as exc:
            cat["attribute_errors"].append(_source_error("unit conversions", "units", exc, UNIT_MEASURES))
    # Handwritten books have names; a unique recorded catalogue code/name pair
    # carries its code-keyed attributes and conversion factors into those books.
    names_by_code, codes_by_name = {}, {}
    for name, codes in name_codes.items():
        target = canonical_key(("nm", name))
        codes_by_name.setdefault(target, set()).update(codes)
        if len(codes) == 1:
            names_by_code.setdefault(next(iter(codes)), set()).add(target)
    for key, values in list(cat["attributes"].items()):
        if key[0] != "id":
            continue
        for target in names_by_code.get(key[1], ()):
            if len(codes_by_name[target]) != 1:
                continue
            named = cat["attributes"].setdefault(target, {})
            for field, value in values.items():
                if named.get(field) is not None and value is not None and _attribute_key(named[field]) != _attribute_key(value):
                    cat["attribute_errors"].append(_source_error(",".join(tables), "catalogue", f"conflicting {field} for {target}", fields={field}))
                elif named.get(field) is None:
                    named[field] = value
    for (key, unit), factor in list(cat["fac"].items()):
        if key[0] != "id":
            continue
        for target in names_by_code.get(key[1], ()):
            existing = cat["fac"].get((target, unit))
            if existing is not None and not np.isclose(existing, factor, rtol=1e-9, atol=0):
                cat["attribute_errors"].append(_source_error(",".join(tables), "units", f"conflicting catalogue conversion for {target}, {unit}",
                                                            UNIT_MEASURES))
            else:
                cat["fac"][(target, unit)] = factor
    return cat


def _item_attributes(cat, labels, lines, coded):
    rows = []
    for ik, label in labels.items():
        values = {}
        for key in (("nm", fold(label)), ("id", ik)):
            for field, value in cat["attributes"].get(key, {}).items():
                if value is not None or field not in values:
                    values[field] = value
        rows.append({"ik": ik, **values})
    # Recorded columns on sale lines are still fixed attributes, never split money.
    for field in {"rx", "ingredient", "brand", "size", "model_line"} & set(lines):
        cat["attribute_fields"].add(field)
        cat["attribute_basis"].setdefault(field, "recorded")
        for ik, values in lines.groupby("ik")[field]:
            known = [v for v in values.dropna().unique()]
            if field == "rx":
                try:
                    known = [_rx_value(v) for v in known]
                except ValueError as exc:
                    cat["attribute_errors"].append(_source_error("sale lines", "catalogue", exc, fields={field}))
                    continue
            if len({_attribute_key(v) for v in known}) > 1:
                cat["attribute_errors"].append(_source_error("sale lines", "catalogue", f"conflicting {field} for item {ik}", fields={field}))
            elif known:
                row = next((r for r in rows if r["ik"] == ik), None)
                if row is not None:
                    if row.get(field) is not None and _attribute_key(row[field]) != _attribute_key(known[0]):
                        cat["attribute_errors"].append(_source_error("sale lines/catalogue", "catalogue", f"conflicting {field} for item {ik}", fields={field}))
                    elif field not in row or row[field] is None:
                        row[field] = known[0]
    # IMEI-bearing sold lines establish device identity; accessories stay unclassified.
    devices = set(lines.loc[lines["imei"].notna(), "ik"]) if "imei" in lines else set()
    for row in rows:
        if row["ik"] in devices:
            name = labels[row["ik"]]
            model = re.split(r"\b\d+\s*GB\b", name, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            brand = "Apple" if name.split()[0].lower() == "iphone" else name.split()[0]
            for field, value in (("brand", brand), ("model_line", model)):
                if row.get(field) is None:
                    row[field] = value
                cat["attribute_fields"].add(field)
                cat["attribute_basis"][field] = "device_name"
    frame = pd.DataFrame(rows).reindex(columns=[c for c, _ in SCHEMA["item_attributes"]])
    for field in ("ingredient", "brand", "size", "model_line"):
        values = frame[field].dropna()
        labels = _mode(values.map(_attribute_key), values)
        frame[field] = frame[field].map(lambda v: labels.get(_attribute_key(v)) if pd.notna(v) else None)
    return frame


def _order_terms(src, roles, orders):
    rows, errors = [], []
    dates = dict(zip(orders["order_id"], orders["d"]))
    for t, tr in roles.items():
        if not (set(tr.values()) & {"due_date", "debt_days"}):
            continue
        try:
            raw = src.data(t)
            R = _resolve(raw, tr)
            for column, role in tr.items():
                if role in {"due_date", "debt_days"} and column in raw and (raw[column].map(_text).notna() & R[role].isna()).any():
                    raise ValueError(f"invalid {role}")
            if "order_id" not in R:
                raise ValueError("debt terms require an order key")
            for row in R.to_dict("records"):
                oid = row.get("order_id")
                if oid not in dates:
                    raise ValueError(f"unmatched debt terms order {oid}")
                due, days = row.get("due_date"), row.get("debt_days")
                due = None if pd.isna(due) else due
                days = None if pd.isna(days) else days
                if days is not None and (not np.isfinite(days) or days < 0 or int(days) != days):
                    raise ValueError("invalid debt_days")
                derived = dates[oid] + pd.Timedelta(days=int(days)) if days is not None else None
                if due is not None and derived is not None and due.normalize() != derived.normalize():
                    raise ValueError(f"conflicting explicit and derived due date for {oid}")
                rows.append(dict(order_id=oid, due_date=due if due is not None else derived, debt_days=days, source=t))
        except Exception as exc:
            errors.append(_source_error(t, "terms", exc, fields={"due_date", "days_overdue"}))
    frame = pd.DataFrame(rows).reindex(columns=[c for c, _ in SCHEMA["order_terms"]])
    if len(frame):
        if (frame.groupby("order_id")[["due_date", "debt_days"]].nunique() > 1).any().any():
            errors.append(_source_error("terms", "terms", "conflicting terms for one order", fields={"due_date", "days_overdue"}))
        frame = frame.groupby("order_id", as_index=False).first()
    return frame, errors


def _items(L: pd.DataFrame, cat: dict, coded: bool) -> pd.DataFrame:
    kid = _key(L["item_id"], _text) if "item_id" in L else pd.Series(None, index=L.index, dtype=object)
    if "item_name" not in L:
        L["item_name"] = None
    L["item_name"] = L["item_name"].where(L["item_name"].notna(), kid.map(lambda k: cat["name"].get(("id", k))))
    L["item_name"] = _canonical_item_names(L["item_name"], kid, cat)
    knm = _key(L["item_name"], fold)
    L["ik"] = kid.where(kid.notna(), knm)

    def attr(kind):
        return _lookup(cat[kind], kid, knm)

    L["i_group"] = L["item_group"].where(L["item_group"].notna(), attr("group")) if "item_group" in L else attr("group")
    unit_f = _key(L["unit"], fold) if "unit" in L else pd.Series(None, index=L.index, dtype=object)
    if "qty_base" not in L:
        L["qty_base"] = np.nan
    if "qty" in L:
        need = L["qty_base"].isna() & L["qty"].notna()
        base = attr("base")
        fac = {}
        for a, b, u, bu in set(zip(kid[need], knm[need], unit_f[need], base[need])):
            keys = [k for k in (("id", a), ("nm", b)) if k[1] is not None]
            f = next((cat["fac"][(k, u)] for k in keys if (k, u) in cat["fac"]), None)
            # a unit with no conversion row is a base unit (rulebook §10), unless the catalogue names another base unit
            fac[(a, b, u, bu)] = f if f is not None else np.nan if u and bu and bu != u else 1.0
        f = pd.Series([fac.get(x, np.nan) for x in zip(kid, knm, unit_f, base)], index=L.index)
        L.loc[need, "qty_base"] = L.loc[need, "qty"] * f[need]
    L["i_base_unit"] = attr("base_label")
    L["base_cost"] = pd.to_numeric(attr("cost"), errors="coerce")
    if "unit" in L and "qty" in L:
        free = L["unit"].notna() & (L["qty"] == L["qty_base"])
        L["i_base_unit"] = L["i_base_unit"].where(L["i_base_unit"].notna(), L["ik"].map(_mode(L.loc[free, "ik"], L.loc[free, "unit"])))
    L["service"] = _key(L["item_name"], fold).map(lambda v: v is not None and "phi phuc vu" in v).astype(bool)
    # coded shop: the catalogue name; else the most frequent spelling, catalogue names for items never sold
    labels = {k: v for (kind, k), v in cat["name"].items() if kind == "id"} if coded else {}
    for k, v in _mode(L["ik"], L["item_name"]).items():
        labels.setdefault(k, v)
    if not coded:
        for (kind, k), v in cat["name"].items():
            if kind == "nm":
                labels.setdefault(k, v)
    return L, labels


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def _check(name, passed, detail):
    return {"name": name, "passed": bool(passed), "detail": detail}


def _try_build(src: _Source, readme: dict, roles: dict) -> dict:
    try:
        return _build(src, readme, roles)
    except (KeyError, ValueError, TypeError) as e:  # a wrong mapping can break the build: a failed mapping
        return {"checks": [_check("build", False, f"{type(e).__name__}: {e}")]}


def _ok(res) -> bool:
    return all(c["passed"] for c in res["checks"])


def _build(src: _Source, readme: dict, roles: dict) -> dict:
    kinds = _kinds(roles, src.rows)
    ambiguous = {k: kinds[k] for k in ("lines", "header") if len(kinds[k]) > 1}
    if ambiguous:
        return {"checks": [_check("source_coverage", False, f"unmerged sales sources: {ambiguous}")]}
    L = _lines(src, kinds["lines"][0], roles[kinds["lines"][0]], readme) if kinds["lines"] else None
    H = _resolve(src.data(kinds["header"][0]), roles[kinds["header"][0]]) if kinds["header"] else None
    if H is not None and {"vehicle", "job", "order_total"} <= set(H):
        if "order_id" not in H:
            H["order_id"] = [f"{kinds['header'][0]}|{i}" for i in H.index]
        if "order_gross" not in H:
            H["order_gross"] = H["order_total"]
    O = _first(H, ORDER_FIELDS) if H is not None else pd.DataFrame(index=pd.Index([], name="order_id"))
    if L is not None:
        O = O.combine_first(_first(L, ORDER_FIELDS))
    for t in kinds["side"]:
        S = _first(_resolve(src.data(t), roles[t]), SIDE_FIELDS)
        O = O.combine_first(S.reindex(O.index)) if len(S.columns) else O
    O = O.reset_index()
    n = len(O)
    col = lambda c: O[c] if c in O else pd.Series(None, index=O.index, dtype=object)  # noqa: E731
    O["ordered_at"] = pd.to_datetime(col("ordered_at"), errors="coerce")
    for c in ("order_time", "created_at"):
        if c in O:
            O[c] = pd.to_datetime(O[c], errors="coerce")
    O["d"] = O["ordered_at"].dt.normalize()
    O["hour"] = _hour(O) if n else None
    # status: the order's own (else its first line's); no status recorded -> completed
    # no status column: the status is written in the note, a note without one is completed (rulebook §8)
    from_note = "status_raw" not in O and "note" in O
    scol = "note" if from_note else "status_raw"
    status = _umap(col(scol), map_status)
    if L is not None and scol in L:  # one returned (cancelled) line drops the whole order, rulebook §1
        flag = O["order_id"].map(_line_flags(L, scol))
        status = flag.where(flag.notna() & ~status.isin(["cancelled", "returned"]), status)
    if from_note:
        status = status.where(status.notna() & status.ne("unknown"), "completed")
        has_status = bool(status.ne("completed").any())
    else:
        has_status = bool(status.notna().any())
        status = status.where(status.notna(), "unknown" if has_status else "completed")
    if L is not None and "qty" in L and any(NEG_QTY in norm(c["text"]) for c in readme["conventions"]):
        status[O["order_id"].isin(L.loc[L["qty"] < 0, "order_id"])] = "returned"
    O["status"] = status
    O["counted"] = ~O["status"].isin(["cancelled", "returned"])
    # customers (rulebook §3 Xác định khách)
    coded_c = bool(col("customer_id").notna().any())
    named = bool(col("customer_name").notna().any())
    cust_names = {}
    for t in kinds["customers"]:
        C = _resolve(src.data(t), roles[t])
        if "customer_id" in C:
            ids = _key(C["customer_id"], _text)
            for c in ("customer_name", "customer_group"):
                for k, v in zip(ids, C[c]) if c in C else []:
                    if k and v:
                        cust_names.setdefault(c, {}).setdefault(k, v)
    if coded_c:
        O["walk_in"] = col("customer_id").isna()
        O["ckey"] = _key(col("customer_id"), _text)
    elif named:
        O["walk_in"] = col("customer_name").isna() | _key(col("customer_name"), fold).isin(WALK_IN)
        O["ckey"] = _key(col("customer_name"), _ckey)
    else:
        O["walk_in"], O["ckey"] = False, None
    O["ckey"] = O["ckey"].where(~O["walk_in"], None)
    grp = col("customer_group")
    if coded_c and "customer_group" in cust_names:
        grp = grp.where(grp.notna(), O["ckey"].map(cust_names["customer_group"]))
    O["customer_group"] = grp.where(~O["walk_in"], None)
    O["pmc"] = _key(col("payment_method"), _pm)
    O["tbl"] = col("table")
    for c in ("channel", "payment_method", "staff", "order_gross", "order_total", "paid", "debt_left"):
        O[c] = col(c)
    staff_identity = StaffIdentity(src, roles, readme)
    O["staff"] = O["staff"].map(staff_identity.canonical)
    # orders recorded as debt (rulebook §4): by payment method, else by a debt-terms table; neither -> unknown
    if O["payment_method"].notna().any():
        O["debt"] = O["pmc"].eq("debt")
    elif kinds["terms"]:
        terms = set().union(*(set(_resolve(src.data(t), roles[t])["order_id"].dropna()) for t in kinds["terms"]))
        O["debt"] = O["order_id"].isin(terms)
    else:
        O["debt"] = None
    O["market"] = _umap(O["channel"], lambda v: bool(MARKET.search(fold(v)))).eq(True)
    note_frames = {t: L for t in kinds["lines"]}
    note_frames.update({t: H for t in kinds["header"]})
    note_errors = _note_debt_snapshots(note_frames, roles, readme, O)
    cust_labels = dict(cust_names.get("customer_name", {})) if coded_c else {}
    if coded_c or named:
        for k, v in _mode(O["ckey"], _key(col("customer_name"), _cn)).items():
            cust_labels.setdefault(k, v)
        for k in O["ckey"].dropna().unique():
            cust_labels.setdefault(k, k)
    cust_labels = {k: (_cn(v) if coded_c else v) for k, v in cust_labels.items()}
    # lines
    no_items = L is None
    cat = _catalog(src, kinds["catalog"], roles, readme)
    if L is None:  # invoice-only shop: the order's goods total is its revenue (§1)
        L = O[["order_id"]].assign(amount=pd.to_numeric(O["order_gross"], errors="coerce").values)
        L = L.assign(ik=None, item_name=None, i_group=None, i_base_unit=None, qty=np.nan, qty_base=np.nan, unit=None,
                     unit_price=np.nan, service=False)
        item_labels, coded_i = {}, False
    else:
        coded_i = "item_id" in L and bool(L["item_id"].notna().any())
        if "amount" not in L:
            disc = L["line_discount"].fillna(0) if "line_discount" in L else 0
            L["amount"] = L["qty"] * L["unit_price"] - disc if {"qty", "unit_price"} <= set(L) else np.nan
        L, item_labels = _items(L, cat, coded_i)
    line_cols = ["order_id", "ik", "item_name", "i_group", "i_base_unit", "qty", "qty_base", "unit", "unit_price", "amount",
                 "service", "line_discount", "cost", "base_cost", "source_line", "component_index", "source_item_name"]
    order_cols = ["order_id", "d", "hour", "status", "counted", "walk_in", "ckey", "customer_group", "channel", "pmc", "staff", "tbl"]
    lines = L.reindex(columns=line_cols).merge(O[order_cols], on="order_id", how="left")
    for c in ("counted", "walk_in"):
        lines[c] = lines[c].astype(object).where(lines[c].notna(), None)
    pay, pay_checks, pay_errors = _payments(src, kinds["payments"], roles, readme=readme, order_ids=O["order_id"])
    if len(pay) and not pay["order_id"].isin(O["order_id"]).all():
        pay_errors.append(_source_error("payments", "payments", "receipt references unknown order", {"debt_left", "debt_age", "debt_added", "debt_collected"}))
    attributes = _item_attributes(cat, item_labels, L, coded_i)
    terms, term_errors = _order_terms(src, roles, O)
    imp, factors, imp_checks, imp_bad = _try_imports(src, roles, lines, item_labels, coded_i, cat)
    extra = _catalog_factors(lines, item_labels, coded_i, cat)
    have = {(i, u) for i, u in zip(factors["ik"], factors["unit"])}
    factors = pd.concat([factors, pd.DataFrame([(i, u, f) for (i, u), f in sorted(extra.items()) if (i, u) not in have],
                                               columns=list(factors.columns))], ignore_index=True).sort_values(["ik", "unit"])
    stock_now, stock_ledger, item_cost, stock_checks, stock_bad = _try_stock(src, roles, lines, item_labels, coded_i, cat)
    deliveries, delivery_checks, delivery_recorded, delivery_bad = _deliveries(src, roles)
    relation_catalog = {**cat, **{field: {("id", row["ik"]): row[field] for row in attributes.to_dict("records") if pd.notna(row[field])} for field in ("brand", "model_line")}}
    relations = build_relations(src, roles, readme, O, lines, item_labels, coded_i, relation_catalog, staff_identity=staff_identity)
    from src.plan.delivery_quantity import build_delivery_quantity
    delivery_frames, delivery_capability = build_delivery_quantity(src, roles, readme, O, lines, item_labels, cat)
    relations.frames.update(delivery_frames)
    if delivery_capability['status'] != 'absent':
        relations.capabilities['delivery_lines'] = delivery_capability
    repayment = relations.frames["instalment_payments"]
    if len(repayment):
        # Separate books without shared receipt identity cannot prove equal events are duplicates.
        ordinary = pay.assign(d=pd.to_datetime(pay["d"]).dt.date)
        overlap = ordinary.merge(repayment, on=["order_id", "d", "amount"])
        if len(overlap):
            pay_errors.append(_source_error("payments", "payments", "ambiguous overlapping ordinary and instalment receipts",
                                           {"debt_left", "debt_age", "debt_added", "debt_collected", "instalments_left", "instalments_due", "instalments_overdue", "overdue_customers"}))
        pay = pd.concat([pay, repayment], ignore_index=True)
    obligations = relations.frames["obligations"]
    if len(obligations):
        O.loc[O["order_id"].isin(obligations["order_id"]), "debt"] = True
    payments_recorded = any(not set(roles[t].values()) & {"upfront", "term_count", "instalment_paid_at", "instalment_pay_amount"} for t in kinds["payments"])
    checks = _checks(O, lines, src.calendar(), no_items) + pay_checks + imp_checks + stock_checks + delivery_checks
    return {"orders": O, "lines": lines, "item_labels": item_labels, "cust_labels": cust_labels, "payments": pay, "checks": checks,
            "item_attributes": attributes, "order_terms": terms, "attribute_fields": sorted(cat["attribute_fields"]),
            "attribute_basis": cat["attribute_basis"],
            "relations": relations.frames, "capabilities": relations.capabilities, "relation_checks": relations.checks,
            "payments_recorded": payments_recorded,
            "staff_aliases": staff_identity.profile(),
            "source_errors": pay_errors + term_errors + note_errors + cat["attribute_errors"],
            "rx_complement": bool(readme.get("files") and any("rx" in roles[t].values() for t in kinds["catalog"]) and not any("rx" in e["fields"] for e in cat["attribute_errors"])),
            "size_basis": "catalogue" if "size" in cat["attribute_fields"] else "cafe_suffix" if any(re.search(r"\bca phe\b|\btra sua\b", fold(v)) for v in item_labels.values()) else None,
            "imports": imp, "unit_factors": factors, "imports_unreadable": imp_bad,
            "deliveries": deliveries, "delivery_recorded": delivery_recorded, "deliveries_unreadable": delivery_bad,
            "stock_now": stock_now, "stock_ledger": stock_ledger, "item_cost": item_cost, "stock_unreadable": stock_bad,
            "item_aliases": {alias: sorted(k for k, label in item_labels.items() if fold(label) in {fold(n) for n in names})
                             for alias, names in cat["alias_targets"].items()},
            "no_items": no_items, "coded_items": coded_i, "coded_customers": coded_c, "has_customers": coded_c or named,
            "has_status": has_status}


def _checks(O, lines, cal, no_items) -> list:
    d = O["d"].dropna()
    out = [_check("dated_orders", len(d) > 0, f"{len(d)} of {len(O)} orders dated")]
    lo, hi = (pd.Timestamp(x) if x is not None else None for x in cal)
    bad = int(((d < lo) | (d > hi)).sum()) if lo is not None else len(d)
    out.append(_check("dates_in_calendar", len(d) > 0 and bad == 0, f"{bad} orders outside calendar {cal[0]}..{cal[1]}"))
    rev = float(lines.loc[lines["counted"].fillna(False).astype(bool), "amount"].sum())
    out.append(_check("revenue_positive", rev > 0, f"counted revenue {rev:.0f}"))
    m = lines[["qty", "unit_price", "amount"]].notna().all(axis=1)
    if m.sum() < LINE_MATH_MIN:
        out.append(_check("line_math", True, f"skipped: {int(m.sum())} lines with qty, unit_price and amount"))
    else:
        x = lines[m]
        share = float(((x["qty"] * x["unit_price"] - x["line_discount"].fillna(0) - x["amount"]).abs() <= 1).mean())
        out.append(_check("line_math", share >= LINE_MATH_SHARE, f"{share:.4f} of {int(m.sum())} lines: qty*unit_price-discount=amount"))
    g = O.set_index("order_id")["order_gross"].dropna() if "order_gross" in O else pd.Series(dtype=float)
    if no_items or g.empty:
        out.append(_check("order_sum", True, "skipped: no order goods total or no item lines"))
    else:
        s = lines.groupby("order_id")["amount"].sum()
        both = g.index.intersection(s.index)
        share = float(((g[both] - s[both]).abs() <= 1).mean()) if len(both) else 0.0
        out.append(_check("order_sum", share >= ORDER_SUM_SHARE, f"{share:.4f} of {len(both)} orders: line sum = order goods total"))
    return out


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def write_tables(path: Path, orders: pd.DataFrame, lines: pd.DataFrame, item_labels, cust_labels, payments=None, imports=None,
                 unit_factors=None, stock_now=None, stock_ledger=None, item_cost=None, deliveries=None, item_attributes=None, order_terms=None, relations=None) -> None:
    path = Path(path)
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    tmp.unlink(missing_ok=True)
    frames = {"orders": orders, "lines": lines, "item_labels": item_labels, "cust_labels": cust_labels,
              "payments": pd.DataFrame() if payments is None else payments,
              "deliveries": pd.DataFrame() if deliveries is None else deliveries,
              "imports": pd.DataFrame() if imports is None else imports,
              "unit_factors": pd.DataFrame() if unit_factors is None else unit_factors,
              "stock_now": pd.DataFrame() if stock_now is None else stock_now,
              "stock_ledger": pd.DataFrame() if stock_ledger is None else stock_ledger,
              "item_cost": pd.DataFrame() if item_cost is None else item_cost,
              "item_attributes": pd.DataFrame() if item_attributes is None else item_attributes,
              "order_terms": pd.DataFrame() if order_terms is None else order_terms}
    frames.update({name: (relations or {}).get(name, pd.DataFrame()) for name in (*RELATION_SCHEMA, *DELIVERY_SCHEMA)})
    con = duckdb.connect(str(tmp))
    try:
        for name, df in frames.items():
            schema = SCHEMA[name]
            df = df.reindex(columns=[c for c, _ in schema]).astype(object)
            df = df.where(df.notna(), None)
            con.register("_src", df)
            cols = ", ".join(f'CAST("{c}" AS {t}) AS "{c}"' for c, t in schema)
            con.execute(f"CREATE TABLE {name} AS SELECT {cols} FROM _src")
            con.unregister("_src")
    finally:
        con.close()
    os.replace(tmp, path)


def make_profile(con, has_status: bool, has_customers: bool, no_items: bool, data_min, data_end, imports_unreadable: bool = False,
                 stock_unreadable: bool = False, ticket_ledger: bool = False, delivery_recorded: bool = False,
                 deliveries_unreadable: bool = False, attribute_fields=None, size_basis=None, capabilities=None, payments_recorded=False) -> dict:
    def one(sql):
        return con.execute(sql).fetchone()[0]

    def top(sql):
        return [r[0] for r in con.execute(sql + " LIMIT 8").fetchall()]

    counted_rows, dated_counted_rows = con.execute(
        "SELECT count(*), count(d) FROM orders WHERE counted").fetchone()
    counted_date_coverage = {"counted_rows": int(counted_rows), "dated_counted_rows": int(dated_counted_rows)}
    measures = {"revenue", "order_count", "avg_order_value"}
    if has_status:
        measures |= {"cancel_rate", "status_count"}
    if has_customers:
        measures.add("customer_count")
    if one("SELECT count(qty_base) FROM lines"):
        measures.add("qty")
        if not no_items:
            measures.add("avg_unit_revenue")
    if one("SELECT count(unit_price) FROM lines") and not no_items:
        measures.add("unit_price")
    if (delivery_recorded or one("SELECT count(*) FROM deliveries")) and not deliveries_unreadable:
        measures.add("delivery_batches")
    if one("SELECT count(cost) FROM lines"):
        measures.add("gross_profit")
    total, paid, left, debt, pays = con.execute("SELECT count(order_total), count(paid), count(debt_left), count(debt), "
                                                "(SELECT count(*) FROM payments) FROM orders").fetchone()
    if total:
        measures.add("avg_customer_pays")
    if left or total and (pays or paid or payments_recorded):
        measures |= {"debt_left", "debt_age"}
    if debt and (pays or payments_recorded):
        measures.add("debt_collected")
        if total:
            measures.add("debt_added")
    slips, tot, qty, amt = con.execute("SELECT count(import_id), count(import_total), count(qty), count(import_amount) FROM imports").fetchone()
    if tot or amt:
        measures.add("import_total")
    if slips:
        measures.add("import_count")
    if qty:
        measures.add("import_qty")
    if qty and amt:
        measures.add("avg_import_price")
    if one("SELECT (SELECT count(*) FROM stock_now) + (SELECT count(*) FROM stock_ledger)"):
        measures |= {"stock", "stock_big"}
        if one("SELECT count(cost) FROM item_cost"):
            measures.add("stock_value")
    fields, tv = ["weekday", "order_revenue"], {}
    if not no_items:
        fields.append("item")
        tv["item"] = top("SELECT label FROM (SELECT ik, count(*) n FROM lines WHERE ik IS NOT NULL AND NOT service GROUP BY ik) "
                         "JOIN item_labels USING (ik) ORDER BY n DESC, ik")
    if one("SELECT count(i_group) FROM lines"):
        fields.append("item_group")
        tv["item_group"] = top("SELECT i_group FROM lines WHERE i_group IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1")
    if has_customers:
        fields += ["customer", "walk_in"]
        tv["customer"] = top("SELECT label FROM (SELECT ckey, count(*) n FROM orders WHERE ckey IS NOT NULL GROUP BY ckey) "
                             "JOIN cust_labels USING (ckey) ORDER BY n DESC, ckey")
    for f, c in (("customer_group", "customer_group"), ("channel", "channel"), ("payment_method", "payment_method"),
                 ("staff", "staff"), ("table", "tbl")):
        if one(f"SELECT count({c}) FROM orders"):
            fields.append(f)
            tv[f] = top(f"SELECT {c} FROM orders WHERE {c} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1")
    if one("SELECT count(hour) FROM orders"):
        fields.append("shift")
    if one("SELECT count(supplier) FROM imports"):
        fields.append("supplier")
        tv["supplier"] = top("SELECT supplier FROM imports WHERE supplier IS NOT NULL GROUP BY 1 ORDER BY count(DISTINCT import_id) DESC, 1")
    for field in ("rx", "ingredient", "brand", "size", "model_line"):
        if one(f"SELECT count({field}) FROM item_attributes") or field in (attribute_fields or []):
            fields.append(field)
            tv[field] = top(f"SELECT DISTINCT {field} FROM item_attributes WHERE {field} IS NOT NULL ORDER BY 1")
    legal_values = {f: [r[0] for r in con.execute(f"SELECT DISTINCT {f} FROM item_attributes WHERE {f} IS NOT NULL ORDER BY 1").fetchall()]
                    for f in ("rx", "ingredient", "brand", "size", "model_line") if f in fields}
    if "debt_left" in measures:
        fields.append("debt_age")
    if one("SELECT count(due_date) FROM order_terms"):
        fields += ["due_date", "days_overdue"]
    if size_basis is None and "size" not in fields:
        if one("SELECT count(*) FROM item_labels WHERE regexp_matches(lower(label), 'cà phê|ca phe|trà sữa|tra sua')"):
            size_basis = "cafe_suffix"
    if size_basis == "cafe_suffix" and "size" not in fields:
        fields.append("size")
    if has_status:
        fields.append("status")
    from src.plan.compiler_relations import profile_relations
    auxiliary = profile_relations(con, capabilities or {})
    measures.update(auxiliary.pop("measures"))
    new_fields = auxiliary.pop("fields")
    fields.extend(new_fields)
    for field in new_fields:
        if field in {"plate", "model", "warranty"}:
            tv[field] = top(f"SELECT DISTINCT {field} FROM repair_tickets WHERE {field} IS NOT NULL ORDER BY 1")
        elif field == "job":
            tv[field] = top("SELECT DISTINCT job_key FROM repair_jobs ORDER BY 1")
    iso = lambda x: x.isoformat() if x else None  # noqa: E731
    return {**auxiliary, "payments_recorded": payments_recorded, "capabilities": capabilities or {}, "measures": sorted(measures), "fields": fields, "date_range": [iso(data_min), iso(data_end)], "top_values": tv, "attribute_values": legal_values,
            "counted_date_coverage": counted_date_coverage,
            "imports_unreadable": imports_unreadable, "stock_unreadable": stock_unreadable, "ticket_ledger": ticket_ledger,
            "deliveries_unreadable": deliveries_unreadable, "delivery_recorded": delivery_recorded,
            "size_basis": size_basis or ("catalogue" if "size" in fields else None)}


def save_semantic(sem: Semantic, fingerprint) -> None:
    rec = asdict(sem)
    rec.update(path=Path(sem.path).name, version=SEM_VERSION, fingerprint=fingerprint,
               data_min=sem.data_min.isoformat() if sem.data_min else None, data_end=sem.data_end.isoformat() if sem.data_end else None)
    Path(sem.path).with_name(f"{sem.biz}.semantic.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def load_semantic(out_dir: Path, biz: str) -> Semantic:
    rec = json.loads((Path(out_dir) / f"{biz}.semantic.json").read_text(encoding="utf-8"))
    date = lambda x: dt.date.fromisoformat(x) if x else None  # noqa: E731
    return Semantic(biz=biz, path=Path(out_dir) / f"{biz}.sem.duckdb", status=rec["status"], roles=rec["roles"], checks=rec["checks"],
                    data_min=date(rec["data_min"]), data_end=date(rec["data_end"]), coded_items=rec["coded_items"],
                    coded_customers=rec["coded_customers"], has_customers=rec["has_customers"], no_items=rec["no_items"],
                    profile=rec["profile"])


def card_roles(roles: dict, card: dict, columns: dict, conflicts: list | None = None, *, weak_roles: dict | None = None, repair_columns: dict | None = None) -> dict:
    """Complete native roles with non-conflicting card references and typed identity joins."""
    new = {t: dict(r) for t, r in roles.items()}
    proposals = {}
    weak_roles = weak_roles or {}
    name_roles = {"item_name", "customer_name", "supplier_name"}

    def reference(ref):
        if not isinstance(ref, str) or "." not in ref:
            return None
        t, c = ref.split(".", 1)
        raw = c.split("__")[0]
        if raw in columns.get(t, []):
            c = raw
        return (t, c) if t in new and c in columns.get(t, []) else None

    def propose(ref, role):
        if key := reference(ref):
            proposals.setdefault(key, set()).add(role)

    for (sec, key), role in CARD_ROLES.items():
        propose((card.get(sec) or {}).get(key), role)
    conversion = (card.get("lookups") or {}).get("unit_conversion") or {}
    for key, role in {"unit": "big_unit", "factor": "factor", "base_unit": "base_unit", "text": "factor"}.items():
        propose(conversion.get(key), role)
    # Propagate only typed identity roles; gather every path before accepting a join.
    joins = []
    for join in (card.get("lookups") or {}).get("joins") or []:
        left, right = reference(join.get("from")), reference(join.get("to"))
        allowed = {"item_id", "customer_id", "order_id", "supplier_id"} if join.get("by") == "code" else (
            {"item_name", "customer_name", "supplier_name"} if join.get("by") == "name" else set())
        if left and right and allowed:
            joins.append((left, right, allowed))
    for _ in range(len(joins)):
        changed = False
        for left, right, allowed in joins:
            inferred = set()
            for table, column in (left, right):
                inferred.update(proposals.get((table, column), set()) & allowed)
                if new[table].get(column) in allowed and column not in weak_roles.get(table, ()):
                    inferred.add(new[table][column])
            for endpoint in (left, right):
                before = set(proposals.get(endpoint, set()))
                proposals.setdefault(endpoint, set()).update(inferred)
                changed |= before != proposals[endpoint]
        if not changed:
            break
    for (table, column), candidates in proposals.items():
        native = roles[table].get(column)
        weak_names = set(weak_roles.get(table, ())) if candidates <= name_roles else set()
        replaceable = weak_names | {c for c in (repair_columns or {}).get(table, ())
                                    if roles[table].get(c) in candidates}
        same_role_columns = {c for c, role in roles[table].items() if role in candidates and c not in replaceable}
        card_role_columns = {c for (t, c), values in proposals.items() if t == table and values & candidates}
        if len(candidates) != 1 or native is not None and column not in replaceable and candidates != {native} or (
            same_role_columns - {column}) or len(card_role_columns) > 1:
            if conflicts is not None:
                conflicts.append({"table": table, "column": column, "native": native, "card_roles": sorted(candidates)})
            continue
        role = next(iter(candidates))
        for other in replaceable:
            if new[table].get(other) == role:
                del new[table][other]
        new[table][column] = role
    for table in new:
        raw = {c: new[table].get(c) for c in columns[table] if not c.startswith("_") and "__" not in c}
        new[table].update({c: r for c, r in complete_source_roles(raw, [], protected=roles[table]).items() if r})
    return new


def _missing_source_errors(readme: dict, unmatched: list[str]) -> list[dict]:
    """Use declared column roles to isolate missing auxiliary ledgers from shared sales."""
    columns = {name: [c["column"] for c in readme["columns"] if c["file"] == name] for name in unmatched}
    declared_roles = column_roles(readme, columns, {name: name for name in unmatched})
    errors = []
    for name, roles in declared_roles.items():
        r = set(roles.values())
        if not r:
            from src.plan.roles import _plain
            title = _plain(Path(name).stem)
            declared = {_plain(c.get("title") or "") for c in readme.get("conventions", [])}
            if title in declared and title in {"so no", "so gop", "so bao hanh", "thu may cu"}:
                for section, implied in (("so no", {"initial_debt", "paid_at", "pay_amount"}),
                                         ("so gop", {"upfront", "instalment_paid_at"}),
                                         ("so bao hanh", {"warranty_received_at"}),
                                         ("thu may cu", {"tradein"})):
                    if section in declared: r |= implied
        measures, fields = set(), set()
        families = []
        for candidate, evidence, dependencies in (
            ("member_registrations", {"registered_at"}, {"new_members"}),
            ("deliveries", {"delivery_date", "delivery_batch"}, {"delivery_batches", "delivery_orders"}),
            ("expenses", {"expense_amount", "expense_month", "expense_date"}, {"net_profit"}),
            ("invoice_extras", {"extra_kind", "ship_fee", "voucher_amount", "points_amount"}, {"ship_total", "voucher_total", "points_total"}),
            ("warranty_events", {"warranty_received_at"}, {"warranty_events", "warranty_rate", "warrantied_devices"}),
            ("tradeins", {"tradein", "incoming_imei"}, {"tradein_total", "customer_pays"}),
            ("price_history", {"price_from", "new_price", "old_price"}, {"price_change_date", "price_effect"}),
            ("lots", {"lot_id", "expiry", "returned_at"}, {"expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"}),
            ("staff_rates", {"commission_pct", "staff_aliases"}, {"commission"}),
            ("imports", {"import_id", "imported_at", "import_amount", "import_total", "import_price", "supplier_id", "supplier_name"},
             {"import_total", "import_count", "import_qty", "avg_import_price"}),
            ("payments", {"payment_id", "paid_at", "pay_amount"}, {"debt_left", "debt_age", "debt_added", "debt_collected"}),
            ("terms", {"due_date", "debt_days"}, set()),
            ("obligations", {"upfront", "initial_debt", "term_count", "instalment_paid_at", "instalment_pay_amount"},
             {"debt_left", "debt_age", "debt_added", "debt_collected", "instalments_due", "instalments_left", "instalments_overdue", "overdue_customers"}),
            ("instalment_schedules", {"upfront", "term_count", "monthly_amount", "due_day"}, {"instalments_matured"}),
            ("stock", {"stock", "ledger_at"}, {"stock", "stock_big", "stock_value"}),
        ):
            if r & evidence:
                families.append(candidate)
                measures |= dependencies
        # Mixed ledgers still carry shared sales; auxiliary facts cannot hide missing revenue.
        if "obligations" in families and not r & {"amount", "qty", "unit_price"}:
            family = "obligations"
        elif r & {"amount", "order_total", "order_gross", "refund_amount", "returned_qty"} and r & {"order_id", "ordered_at", "item_id", "item_name"}:
            family = "sales"
        elif families:
            family = families[0]
        elif r & {"ordered_at", "amount", "order_total", "order_gross", "status_raw", "refund_amount", "returned_qty"}:
            family = "sales"
        elif r & {"item_id", "item_name", "item_group", "cost", "factor", "base_unit", "big_unit", "alias_names", "size", "brand", "rx", "ingredient", "model_line"}:
            family = "catalogue"
        elif r & {"customer_id", "customer_name", "customer_group"}:
            family, measures = "customers", {"customer_count"}
        else:
            family = "unknown"
        if "cost" in r:
            measures |= {"gross_profit", "stock_value"}
        if r & {"factor", "base_unit", "big_unit"}:
            measures |= {"qty", "import_qty", "stock_big", "unit_price"}
        if "terms" in families:
            fields |= {"due_date", "days_overdue"}
        # Auxiliary transaction rows identify items/customers without supplying their dimensions.
        for role, field in {"item_id": "item", "item_name": "item", "alias_names": "item",
                            "item_group": "item_group", "size": "size", "brand": "brand", "model_line": "model_line",
                            "rx": "rx", "ingredient": "ingredient", "customer_id": "customer",
                            "customer_name": "customer", "customer_group": "customer_group"}.items():
            if role in r and (family in {"catalogue", "customers"} or role in {"item_group", "size", "brand", "rx", "ingredient", "customer_group", "alias_names"}):
                fields.add(field)
        errors.append({"source": name, "family": family, "roles": sorted(r), "measures": sorted(measures),
                       "fields": sorted(fields), "critical": family in {"sales", "unknown"},
                       "error": "declared source is missing or unbound"})
    return errors


def build_semantic(biz: str, db_path: Path, readme_text: str, out_dir: Path, llm=None, metadata_dir: Path | None = None) -> Semantic:
    from src.agent.metadata import build_metadata, metadata_fingerprint

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fp = load_meta(db_path)["fingerprint"]
    js, path = out_dir / f"{biz}.semantic.json", out_dir / f"{biz}.sem.duckdb"
    card_path = Path(metadata_dir or out_dir / "metadata") / f"{biz}.json"
    card = json.loads(card_path.read_text(encoding="utf-8")) if card_path.exists() else None
    valid_card = bool(card and not card.get("error") and card.get("fingerprint") == metadata_fingerprint(db_path, readme_text))
    if js.exists() and path.exists():
        rec = json.loads(js.read_text(encoding="utf-8"))
        retry = rec["status"] == "norm_fail" and (llm is not None or valid_card)
        if rec.get("version") == SEM_VERSION and rec.get("fingerprint") == fp and not retry:
            return load_semantic(out_dir, biz)
    readme = parse_readme(readme_text)
    meta = load_meta(db_path)
    src = _Source(db_path, meta)
    metadata_conflicts = []
    try:
        weak_roles = {}
        roles = column_roles(readme, src.raw, table_sources(meta), sheets=table_sheets(meta), weak_roles=weak_roles)
        res = _try_build(src, readme, roles)
        if not _ok(res) and (valid_card or llm is not None):
            # All-zero revenue cannot pass the native mapping health check.
            repair_columns = {}
            for table, tr in roles.items():
                amounts = [c for c, role in tr.items() if role == "amount"]
                if len(amounts) == 1:
                    values = _series(src.data(table), amounts[0], "amount")
                    if len(values) and values.fillna(0).eq(0).all():
                        repair_columns[table] = {amounts[0]}
            rec = card if valid_card and llm is None else build_metadata(biz, db_path, readme_text, llm, card_path)
            for attempt in range(3):
                cand = card_roles(roles, rec.get("metadata") or {}, src.columns, metadata_conflicts, weak_roles=weak_roles, repair_columns=repair_columns)
                trial = _try_build(src, readme, cand)
                if _ok(trial):
                    res, roles = trial, cand
                    break
                if llm is None or attempt == 2:
                    break
                failed = "; ".join(f"{c['name']} ({c['detail']})" for c in trial["checks"] if not c["passed"])
                rec = build_metadata(biz, db_path, readme_text, llm, card_path, hint=f"Previous column mapping failed these checks: {failed}")
    finally:
        src.con.close()
    source_errors = _missing_source_errors(readme, meta.get("unmatched_declared_sources", [])) + res.get("source_errors", [])
    critical = [error["source"] for error in source_errors if error["critical"]]
    if critical:
        res["checks"].append({"name": "declared_source_binding", "passed": False,
                              "detail": "README sales/unknown sources not bound: " + ", ".join(critical)})
    if "orders" not in res:  # no mapping built: empty tables, norm_fail
        empty = {k: pd.DataFrame(columns=[c for c, _ in SCHEMA[k]]) for k in ("orders", "lines")}
        res = {**empty, "item_labels": {}, "cust_labels": {}, "payments": None, "imports": None, "unit_factors": None, "stock_now": None, "stock_ledger": None, "item_cost": None, "no_items": False,
               "coded_items": False,
               "coded_customers": False, "has_customers": False, "has_status": False, "checks": res["checks"]}
    O, L = res["orders"], res["lines"]
    dmin = O["d"].min() if O["d"].notna().any() else None
    dmax = O["d"].max() if O["d"].notna().any() else None
    ends = [x for x in (dmax.date() if dmax is not None else None, dt.date.fromisoformat(readme["data_end"]) if readme["data_end"] else None) if x]
    data_min, data_end = (dmin.date() if dmin is not None else None), (max(ends) if ends else None)
    labels = lambda d, k: pd.DataFrame(sorted(d.items()), columns=[k, "label"])  # noqa: E731
    write_tables(path, O, L, labels(res["item_labels"], "ik"), labels(res["cust_labels"], "ckey"), res["payments"], res["imports"],
                 res["unit_factors"], res.get("stock_now"), res.get("stock_ledger"), res.get("item_cost"), res.get("deliveries"), res.get("item_attributes"), res.get("order_terms"), res.get("relations"))
    con = connect_ro(path)
    try:
        ticket_ledger = res["no_items"] and any({"vehicle", "job", "order_total"} <= set(r.values()) for r in roles.values()) and bool(
            re.search(r"moi dong (?:la )?mot (?:luot xe vao sua|phieu sua xe)\b", fold(readme["intro"])))
        profile = make_profile(con, res["has_status"], res["has_customers"], res["no_items"], data_min, data_end,
                               res.get("imports_unreadable", False), res.get("stock_unreadable", False), ticket_ledger=ticket_ledger,
                               delivery_recorded=res.get("delivery_recorded", False), deliveries_unreadable=res.get("deliveries_unreadable", False),
                               attribute_fields=res.get("attribute_fields"), size_basis=res.get("size_basis"),
                               capabilities=res.get("capabilities"), payments_recorded=res.get("payments_recorded", False))
    finally:
        con.close()
    profile["relation_checks"] = res.get("relation_checks", [])
    profile["source_errors"] = source_errors
    profile["metadata_conflicts"] = metadata_conflicts
    for error in source_errors:
        cap = profile.get("capabilities", {}).get(error["family"])
        if cap is not None:
            cap.update(status="error", reason="unbound_or_unreadable_source", detail=error["error"])
    profile["extended_debt"] = any(profile.get("capabilities", {}).get(name, {}).get("status", "absent") != "absent"
                                   for name in ("obligations", "instalment_payments"))
    profile["attribute_basis"] = res.get("attribute_basis", {})
    profile["rx_complement"] = res.get("rx_complement", False) and not any("rx" in error["fields"] or error["critical"] for error in source_errors)
    for dependency, flag in (("import_count", "imports_unreadable"), ("stock", "stock_unreadable"), ("delivery_batches", "deliveries_unreadable")):
        if any(dependency in error["measures"] for error in source_errors):
            profile[flag] = True
    blocked_measures = {m for error in source_errors for m in error["measures"]}
    blocked_fields = {f for error in source_errors for f in error["fields"]}
    profile["measures"] = [m for m in profile["measures"] if m not in blocked_measures]
    profile["fields"] = [f for f in profile["fields"] if f not in blocked_fields]
    profile["item_aliases"] = res.get("item_aliases", {})
    profile["staff_aliases"] = res.get("staff_aliases", {})
    profile["staff_label_basis"] = "recorded roster full name; original spelling when unmatched or ambiguous"
    profile["source_identities"] = meta.get("source_identities", [])
    profile["source_bindings"] = [{"table": t["name"], "source_identities": t.get("source_identities", []),
                                  "roles": roles.get(t["name"], {})} for t in meta["tables"] if t["name"] != "calendar"]
    profile["unmatched_declared_sources"] = meta.get("unmatched_declared_sources", [])
    sem = Semantic(biz=biz, path=path, status="ok" if all(c["passed"] for c in res["checks"]) else "norm_fail", roles=roles,
                   checks=res["checks"], data_min=data_min, data_end=data_end, coded_items=res["coded_items"],
                   coded_customers=res["coded_customers"], has_customers=res["has_customers"], no_items=res["no_items"],
                   profile=profile)
    save_semantic(sem, fp)
    return sem
