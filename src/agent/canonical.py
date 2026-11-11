"""Non-destructive canonicalization of messy business tables.

Raw values are kept; parsed values go into added columns and every decision is reported with its
evidence (coverage, formats, mappings), so the agent and the abstain gate can judge it.
Exceptions, both from rulebook §8 and flagged per row: order fields blank on continuation lines are
filled down (`_filled`), and surrounding whitespace is trimmed from text cells.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd

from src.normalizer.vn_text import strip_accents

MIN_COVERAGE = 0.8  # share of data rows that must parse before a canonical column is added
RELIABLE = 0.98  # below this the canonical column is reported as unreliable
_EXCEL_EPOCH = datetime(1899, 12, 30)


def fold(value) -> str:
    return re.sub(r"\s+", " ", strip_accents(str(value)).lower()).strip()


def _texty(s: pd.Series) -> bool:
    return pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)


def _umap(s: pd.Series, fn: Callable) -> pd.Series:
    """Apply fn once per distinct non-null value."""
    vals = s.dropna().unique()
    lookup = {v: fn(v) for v in vals}
    return s.map(lambda v: None if (v is None or (not isinstance(v, (list, dict)) and pd.isna(v))) else lookup.get(v))


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------

_CURRENCY_RE = re.compile(r"\s*(vnd|vnđ|đồng|dong|đ|d)\.?$", re.I)
_MILLION_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(?:tr|trieu|cu|m)\s*(\d{0,3})$")
_THOUSAND_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*k$")
_GROUPED_RE = re.compile(r"^\d{1,3}(?:([.,])\d{3})+(?:([.,])(\d+))?$")
_PLAIN_RE = re.compile(r"^\d+(?:([.,])(\d+))?$")
_QTY_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([^\W\d_]{1,10})$")


def _plain_number(core: str) -> Optional[float]:
    m = _GROUPED_RE.match(core)
    if m:
        group, dec = m.group(1), m.group(2)
        if dec and dec == group:
            return None
        whole = core if not dec else core[: core.rfind(dec)]
        value = float(whole.replace(group, ""))
        return value + float("0." + m.group(3)) if dec else value
    m = _PLAIN_RE.match(core)
    if not m:
        return None
    if not m.group(1):
        return float(core)
    head, tail = core.split(m.group(1))
    # One separator before exactly 3 digits is a thousands separator in VND data ("1,400", "40.000").
    if len(tail) == 3 and head != "0":
        return float(head + tail)
    return float(head + "." + tail)


def parse_number(value) -> Optional[Tuple[float, Optional[str]]]:
    """(value, unit) from numbers written as text: "10,000.0000", "40.000đ", "20tr239", "500k", "2 viên"."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return (float(value), None) if pd.notna(value) else None
    text = str(value).strip()
    if not text:
        return None
    neg = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    text = text.strip("()").lstrip("-").strip()
    folded = fold(text)
    sign = -1.0 if neg else 1.0
    m = _MILLION_RE.match(folded)
    if m:
        base = float(m.group(1).replace(",", "."))
        tail = m.group(2)
        return sign * (base * 1e6 + (int(tail.ljust(3, "0")) * 1000 if tail else 0)), None
    m = _THOUSAND_RE.match(folded)
    if m:
        return sign * float(m.group(1).replace(",", ".")) * 1000, None
    core = _CURRENCY_RE.sub("", text).strip().replace(" ", "")
    num = _plain_number(core)
    if num is not None:
        return sign * num, None
    m = _QTY_RE.match(text)
    if m:
        num = _plain_number(m.group(1))
        if num is not None:
            return sign * num, m.group(2).strip()
    return None


# ---------------------------------------------------------------------------
def parse_whole_vnd(value) -> Optional[int]:
    """Exact whole VND from the existing grammar, for bound debt-money roles.

    Fractions, units, and integers outside DOUBLE's exact integer range are
    left to the caller's unchanged numeric path; no amount is rounded.
    """
    parsed = parse_number(value)
    if parsed is None or parsed[1] is not None:
        return None
    text = str(value).strip()
    negative = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    text = text.strip("()").lstrip("-").strip()
    folded = fold(text)
    with localcontext() as context:
        # Keep the full literal precision before deciding whether it is whole.
        context.prec = max(32, len(text) + 10)
        match = _MILLION_RE.match(folded)
        if match:
            amount = Decimal(match[1].replace(",", ".")) * 1000000
            amount += int(match[2].ljust(3, "0")) * 1000 if match[2] else 0
        elif match := _THOUSAND_RE.match(folded):
            amount = Decimal(match[1].replace(",", ".")) * 1000
        else:
            core = _CURRENCY_RE.sub("", text).strip().replace(" ", "")
            if match := _GROUPED_RE.match(core):
                group, decimal = match[1], match[2]
                if decimal == group:
                    return None
                whole = core if not decimal else core[:core.rfind(decimal)]
                amount = Decimal(whole.replace(group, ""))
                if decimal:
                    amount += Decimal("0." + match[3])
            elif match := _PLAIN_RE.match(core):
                if not match[1]:
                    amount = Decimal(core)
                else:
                    head, tail = core.split(match[1])
                    amount = Decimal(head + tail if len(tail) == 3 and head != "0" else head + "." + tail)
            else:
                return None
        if negative:
            amount = -amount
        if amount != amount.to_integral_value() or abs(amount) > 2**53 - 1:
            return None
        return int(amount)


# Dates
# ---------------------------------------------------------------------------

_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_DMY_RE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?:,?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$")
_DM_RE = re.compile(r"^(\d{1,2})[/.-](\d{1,2})$")
_THG_RE = re.compile(r"^(?:ngay\s*)?(\d{1,2})\s*(?:thg|thang)\s*(\d{1,2})(?:,?\s*(?:nam\s*)?(\d{4}))?$")
_SERIAL_RE = re.compile(r"^\d{5}(?:\.\d+)?$")
_YEAR_RE = re.compile(r"(20\d{2})")
_DATE_NAME = ("ngay", "date", "thoi gian", "time", "han ", "han tra", "han dung", "han thanh toan", "gio ban")


def _mk(y, mo, d, h=0, mi=0, s=0) -> Optional[datetime]:
    try:
        y = int(y)
        y = y + 2000 if y < 100 else y
        dt = datetime(y, int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0))
    except (TypeError, ValueError):
        return None
    return dt if 2000 <= dt.year <= 2100 else None


def date_format(value) -> Optional[str]:
    if isinstance(value, (datetime, pd.Timestamp)):
        return "datetime"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "serial" if 20000 < value < 60000 else None
    t = fold(value)
    for name, rx in (("iso", _ISO_RE), ("d/m/y", _DMY_RE), ("d/m", _DM_RE), ("d thg m", _THG_RE), ("serial", _SERIAL_RE)):
        if rx.match(t):
            return name
    return None


def parse_date(value, year_hint: Optional[int] = None, dayfirst: bool = True,
               allow_serial: bool = False) -> Optional[datetime]:
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime() if pd.notna(value) else None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if allow_serial and 20000 < value < 60000:
            return _EXCEL_EPOCH + timedelta(days=float(value))
        return None
    t = fold(value)
    m = _ISO_RE.match(t)
    if m:
        return _mk(*m.groups())
    m = _DMY_RE.match(t)
    if m:
        a, b, y, h, mi, s = m.groups()
        return _mk(y, b, a, h, mi, s) if dayfirst else _mk(y, a, b, h, mi, s)
    m = _DM_RE.match(t)
    if m and year_hint:
        a, b = m.groups()
        return _mk(year_hint, b, a) if dayfirst else _mk(year_hint, a, b)
    m = _THG_RE.match(t)
    if m:
        d, mo, y = m.groups()
        y = y or year_hint
        return _mk(y, mo, d) if y else None
    if allow_serial and _SERIAL_RE.match(t) and 20000 < float(t) < 60000:
        return _EXCEL_EPOCH + timedelta(days=float(t))
    return None


def _dayfirst(values: pd.Series) -> Tuple[bool, Dict[str, int]]:
    """Day-first unless the column shows month-first evidence (a second part above 12)."""
    ev = {"day_first": 0, "month_first": 0}
    for v in values:
        m = _DMY_RE.match(fold(v)) or _DM_RE.match(fold(v))
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            ev["day_first"] += a > 12
            ev["month_first"] += b > 12
    return ev["month_first"] <= ev["day_first"], ev


# ---------------------------------------------------------------------------
# Rows, orders, statuses
# ---------------------------------------------------------------------------

_TOTAL_RE = re.compile(r"^(tong|cong|total|subtotal|sum)\b")
_ID_NAME = ("ma don", "ma hoa don", "ma hd", "so ct", "bill", "order", "ma dh", "so hd", "hoa don", "ma phieu", "so phieu", "ma chung tu")
_ID_VAL = re.compile(r"^[A-Za-z]{1,8}[-_]?\d{3,}$")
_STATUS_NAME = ("trang thai", "tt don", "xu ly", "status", "ket qua", "tinh trang")
STATUS_RULES = [
    ("returned", ("tra hang", "tra lai", "hoan hang", "hoan tra", "hang tra ve", "doi tra", "returned", "return", "refund")),
    ("cancelled", ("huy", "cancelled", "canceled", "cancel", "khong giao duoc")),
    ("shipping", ("dang giao", "dang ship", "dang van chuyen", "dang gui", "shipping", "dang xu ly", "dang giao dich", "cho giao", "pending", "processing")),
    ("completed", ("hoan thanh", "xong", "thanh cong", "completed", "complete", "done", "ok", "da giao", "da lay", "success")),
]


def map_status(value) -> str:
    t = fold(value)
    # Inspection and change-money phrases are not goods returns, including mixed-accent notes.
    t = re.sub(r"\bkiem tra\b", "kiem xem", t)
    t = re.sub(r"\btra lai tien thua\b", "tien thua", t)
    t = re.sub(r"\b(?:khong|chua|chang)\s+(?:(?:co|mang|dem)\s+)*"
               r"(?:tra(?:\s+lai)?|hoan(?:\s+tra)?|doi\s+tra)(?:\s+(?:hang|may))?\b", "", t)
    if t == "khach tra" or re.search(r"\bkhach (?:mang|dem) tra\b(?!\s+(?:tien|no|gop)\b)", t):
        return "returned"
    for state, keys in STATUS_RULES:
        if any(re.search(rf"\b{re.escape(k)}\b", t) for k in keys):
            return state
    return "unknown"


def row_kinds(df: pd.DataFrame, cols: List[str]) -> pd.Series:
    kinds = pd.Series("data", index=df.index, dtype=object)
    texty = [c for c in cols if _texty(df[c])]
    if not texty:
        return kinds
    nonnull = df[cols].notna().sum(axis=1)
    header_hits = sum(_umap(df[c], lambda v, c=c: fold(v) == fold(c)).fillna(False).astype(int) for c in texty)
    kinds[(header_hits >= 2) & (header_hits >= 0.5 * nonnull)] = "header"
    total_hit = pd.concat(
        [_umap(df[c], lambda v: isinstance(v, str) and bool(_TOTAL_RE.match(fold(v)))).fillna(False).astype(bool) for c in texty],
        axis=1,
    ).any(axis=1)
    median = nonnull[kinds == "data"].median()
    # Footer remarks ("Ghi chú: tiền tính bằng đồng") fill one cell of an otherwise empty row.
    kinds[(kinds == "data") & (nonnull <= 1) & (nonnull.max() >= 3)] = "note"
    # A total row also leaves most per-record cells empty, which keeps item names like "Tổng hợp..." as data.
    kinds[(kinds == "data") & total_hit & (nonnull <= 0.75 * median)] = "subtotal"
    return kinds


def _id_column(df: pd.DataFrame, cols: List[str], data: pd.Series) -> Optional[str]:
    best, best_share = None, 0.0
    for c in cols:
        if not _texty(df[c]) or not any(k in fold(c) for k in _ID_NAME):
            continue
        vals = df.loc[data, c].dropna().astype(str).str.strip()
        if vals.empty:
            continue
        share = vals.map(lambda v: bool(_ID_VAL.match(v))).mean()
        if share >= 0.9 and share > best_share:
            best, best_share = c, share
    return best


def _status_column(df: pd.DataFrame, cols: List[str], data: pd.Series) -> Optional[Tuple[str, Dict[str, str], float]]:
    best = None
    for c in cols:
        if not _texty(df[c]):
            continue
        vals = df.loc[data, c].dropna()
        if vals.empty or vals.nunique() > 30:
            continue
        mapping = {str(v): map_status(v) for v in vals.unique()}
        known = vals.astype(str).map(mapping).ne("unknown").mean()
        named = any(k in fold(c) for k in _STATUS_NAME)
        cancel_seen = "cancelled" in mapping.values()
        if (named and known >= MIN_COVERAGE) or (known >= 0.95 and cancel_seen and len(set(mapping.values())) >= 2):
            if best is None or known > best[2]:
                best = (c, mapping, float(known))
    return best


# ---------------------------------------------------------------------------
# Table canonicalization
# ---------------------------------------------------------------------------


def _year_hints(df: pd.DataFrame, source: str) -> pd.Series:
    labels = pd.Series(source, index=df.index, dtype=object)
    for c in ("_sheet", "_source"):
        if c in df.columns:
            labels = df[c].astype(str) + " " + labels
    return _umap(labels, lambda s: int(_YEAR_RE.findall(s)[0]) if _YEAR_RE.findall(s) else None)


def canonicalize(df: pd.DataFrame, source: str = "") -> Tuple[pd.DataFrame, Dict]:
    """Return the table with annotation columns added, and a report of every decision."""
    df = df.copy()
    cols = [c for c in df.columns if not str(c).startswith("_")]
    report: Dict = {"rows": int(len(df)), "columns": {}}

    trimmed = 0
    for c in cols:
        if _texty(df[c]):
            stripped = _umap(df[c], lambda v: v.strip() if isinstance(v, str) else v)
            changed = (stripped != df[c]) & df[c].notna()
            trimmed += int(changed.sum())
            df[c] = stripped.where(df[c].notna(), None).astype(object)
    report["trimmed_cells"] = trimmed

    kinds = row_kinds(df, cols)
    data = kinds == "data"
    counts = kinds.value_counts().to_dict()
    report["row_kinds"] = {k: int(v) for k, v in counts.items() if k != "data"}
    if report["row_kinds"]:
        df["_row_kind"] = kinds

    hints = _year_hints(df, source)
    for c in cols:
        s = df[c]
        if pd.api.types.is_datetime64_any_dtype(s) or pd.api.types.is_bool_dtype(s):
            continue
        vals = s[data].dropna()
        if vals.empty:
            continue
        named_date = any(k in f" {fold(c)} " for k in _DATE_NAME)
        numeric = pd.api.types.is_numeric_dtype(s)
        if numeric and not named_date:
            continue
        uniq = pd.Series(vals.unique())
        fmts = uniq.map(date_format)
        per_row = vals.map(dict(zip(uniq, fmts)))
        fmt_share = per_row.fillna("other").value_counts(normalize=True)
        any_date = float(per_row.notna().mean())
        datey = float(per_row.isin(["datetime", "iso", "d/m/y", "d/m", "d thg m"]).mean())
        if (named_date and any_date >= MIN_COVERAGE) or datey >= MIN_COVERAGE:
            dayfirst, evidence = _dayfirst(uniq[fmts.isin(["d/m/y", "d/m"])])
            parsed = pd.Series(
                [parse_date(v, h, dayfirst, allow_serial=named_date) if pd.notna(v) else None
                 for v, h in zip(s, hints)],
                index=df.index, dtype=object,
            )
            cov = float(parsed[data & s.notna()].notna().mean())
            if cov >= MIN_COVERAGE:
                name = f"{c}__date"
                df[name] = pd.to_datetime(parsed, errors="coerce")
                bad = s[data & s.notna() & df[name].isna()].astype(str).unique()[:5].tolist()
                report["columns"][c] = {"kind": "date", "canonical": name, "coverage": round(cov, 4),
                                        "formats": {k: round(float(v), 3) for k, v in fmt_share.items()},
                                        "day_first": dayfirst, "evidence": evidence, "unparsed": bad}
                continue
        if numeric or not _texty(s):
            continue
        if vals.astype(str).str.match(r"^(0\d{6,}|\d{11,})\b").mean() > 0.5:
            continue  # phone numbers, IMEIs, zero-padded codes
        parsed = _umap(s, parse_number)
        ok = parsed[data & s.notna()]
        cov = float(ok.notna().mean()) if len(ok) else 0.0
        if cov < MIN_COVERAGE:
            continue
        df[f"{c}__num"] = pd.to_numeric(parsed.map(lambda p: p[0] if p else None), errors="coerce")
        units = parsed.map(lambda p: p[1] if p else None)
        info = {"kind": "number", "canonical": f"{c}__num", "coverage": round(cov, 4),
                "unparsed": s[data & s.notna() & parsed.isna()].astype(str).unique()[:5].tolist()}
        if units[data].notna().mean() > 0.05:
            df[f"{c}__unit"] = units.astype(object)
            info["unit_column"] = f"{c}__unit"
        report["columns"][c] = info

    idc = _id_column(df, cols, data)
    if idc:
        report["order_id"] = idc
        missing = data & df[idc].isna()
        n_missing = int(missing.sum())
        if n_missing:
            present = data & df[idc].notna()
            order_cols = [
                c for c in cols
                if c != idc and df.loc[missing, c].isna().mean() >= 0.95 and df.loc[present, c].notna().mean() >= 0.5
            ]
            group = df["_source"] if "_source" in df.columns else (df["_sheet"] if "_sheet" in df.columns else pd.Series(0, index=df.index))
            fill_cols = [idc] + order_cols
            line_cols = [c for c in cols if c not in fill_cols]
            # Only continuation lines carry their own item data; anything else is not an order line.
            missing = missing & (df[line_cols].notna().sum(axis=1) >= min(2, len(line_cols)))
            filled = df.loc[data, fill_cols].groupby(group[data]).ffill()
            can_fill = missing & filled[idc].reindex(df.index).notna()
            for c in fill_cols:
                df.loc[can_fill, c] = filled.loc[can_fill[can_fill].index, c]
            df["_filled"] = can_fill
            report["filled_rows"] = int(can_fill.sum())
            report["filled_columns"] = fill_cols
            for c, info in report["columns"].items():
                if c in fill_cols:
                    raw = df[c]
                    if info["kind"] == "date":
                        h = hints
                        df[info["canonical"]] = pd.to_datetime(pd.Series(
                            [parse_date(v, hh, info["day_first"], allow_serial=True) if pd.notna(v) else None
                             for v, hh in zip(raw, h)], index=df.index, dtype=object), errors="coerce")
                    else:
                        df[info["canonical"]] = pd.to_numeric(_umap(raw, parse_number).map(lambda p: p[0] if p else None), errors="coerce")
        keyed = data & df[idc].notna()
        dup = keyed & df.duplicated(subset=cols, keep="first")
        if dup.any():
            df["_dup"] = dup
            report["dup_rows"] = int(dup.sum())

        # Lines of one order sometimes carry different dates; an order belongs to one period (its first line's).
        date_cols = [info["canonical"] for info in report["columns"].values() if info["kind"] == "date"]
        date_cols += [c for c in cols if pd.api.types.is_datetime64_any_dtype(df[c])]
        report["order_dates"] = {}
        for c in date_cols:
            day = df.loc[keyed, c].dt.normalize()
            conflicts = int((day.groupby(df.loc[keyed, idc]).nunique() > 1).sum())
            if conflicts:
                first = df.loc[keyed].groupby(idc)[c].first()
                df[f"{c}__order"] = df[idc].map(first).where(keyed)
                report["order_dates"][c] = {"canonical": f"{c}__order", "orders_with_conflicting_dates": conflicts}

    st = _status_column(df, cols, data)
    if st:
        c, mapping, known = st
        df["_status"] = df[c].map(lambda v: mapping.get(str(v), "unknown") if pd.notna(v) else None)
        report["status"] = {"column": c, "mapping": mapping, "known_share": round(known, 4)}
    return df, report


def notes(report: Dict) -> List[str]:
    """One line per cleaning decision, for the schema profile."""
    out = []
    rk = report.get("row_kinds") or {}
    if rk:
        out.append(f"_row_kind marks {', '.join(f'{v} {k} rows' for k, v in rk.items())}; use WHERE _row_kind = 'data'")
    if report.get("filled_rows"):
        out.append(f"{report['filled_rows']} order lines had blank order fields, filled down from the order's first line "
                   f"({', '.join(report['filled_columns'])}); flagged _filled")
    if report.get("dup_rows"):
        out.append(f"{report['dup_rows']} lines repeat an earlier line of the same order exactly (export error, rulebook §8); "
                   "flagged _dup, exclude with NOT _dup")
    for c, info in (report.get("order_dates") or {}).items():
        out.append(f"{info['orders_with_conflicting_dates']} orders have lines with different \"{c}\"; "
                   f"\"{info['canonical']}\" gives every line its order's date (first line) - use it to assign orders to periods")
    for c, info in report["columns"].items():
        flag = "" if info["coverage"] >= RELIABLE else " UNRELIABLE"
        if info["kind"] == "date":
            fm = ", ".join(f"{k} {v:.0%}" for k, v in info["formats"].items() if k)
            out.append(f"\"{c}\" is text in mixed date formats ({fm}); use \"{info['canonical']}\" "
                       f"({info['coverage']:.1%} parsed, {'day' if info['day_first'] else 'month'} first){flag}")
        else:
            unit = f", unit in \"{info['unit_column']}\"" if info.get("unit_column") else ""
            out.append(f"\"{c}\" holds numbers written as text; use \"{info['canonical']}\" ({info['coverage']:.1%} parsed{unit}){flag}")
        if info.get("unparsed") and info["coverage"] < 1:
            out.append(f"   unparsed examples in \"{c}\": {info['unparsed'][:3]}")
    if report.get("status"):
        s = report["status"]
        mp = "; ".join(f"{k} -> {v}" for k, v in s["mapping"].items())
        out.append(f"_status maps \"{s['column']}\" to completed/cancelled/returned/shipping/unknown: {mp}")
    return out


def unreliable_columns(report: Dict) -> List[str]:
    return [info["canonical"] for info in report["columns"].values() if info["coverage"] < RELIABLE]


def messy_raw_columns(report: Dict) -> List[str]:
    return list(report["columns"].keys())
