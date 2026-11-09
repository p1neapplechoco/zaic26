"""One cached DuckDB file per business (CSV, every XLSX sheet, SQLite tables, lunar calendar) plus a schema profile."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import duckdb
import pandas as pd

from src.agent.canonical import canonicalize, notes, preserve_original_rows
from src.agent.source_names import declared_files, resolve_sources
from src.normalizer.vn_text import strip_accents

CACHE_VERSION = 8
# Every read-only connection to a file must use the same config, or DuckDB refuses to open it twice.
READ_CONFIG = {"enable_external_access": False, "threads": 2}

_INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
_FLOAT_RE = re.compile(r"^-?(0|[1-9]\d*)\.\d+$")
_ISO_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?$")
_DMY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/\d{4}( \d{1,2}:\d{2}(:\d{2})?)?$")
_MONTH_SHEET = re.compile(r"^(?:(?:t|thang|month)[ _-]*)?(?:0?[1-9]|1[0-2])(?:[ _/.-]+(?:19|20)\d{2})?$|^(?:19|20)\d{2}[ _/.-]+(?:0?[1-9]|1[0-2])$")


def _is_texty(s: pd.Series) -> bool:
    return pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)


def _is_dmy(v: str) -> bool:
    m = _DMY_RE.match(v)
    return bool(m) and 1 <= int(m.group(1)) <= 31 and 1 <= int(m.group(2)) <= 12


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", strip_accents(str(text)).lower()).strip("_")
    return s if s and not s[0].isdigit() else f"t_{s}"


def connect_ro(db_path: Path | str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(db_path), read_only=True, config=READ_CONFIG)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _fix_header(df: pd.DataFrame) -> pd.DataFrame:
    """Sheets with title rows above the real header: promote the first mostly-text row."""
    unnamed = sum(str(c).startswith("Unnamed") for c in df.columns)
    if df.empty or unnamed < len(df.columns) / 2:
        return df
    for i in range(min(10, len(df))):
        row = list(df.iloc[i])
        texts = [v for v in row if isinstance(v, str) and v.strip()]
        if len(texts) >= max(2, 0.6 * len(row)):
            out = df.iloc[i + 1 :].reset_index(drop=True)
            out.columns = [
                v.strip() if isinstance(v, str) and v.strip() else f"col_{j}"
                for j, v in enumerate(row)
            ]
            return out
    return df


def _infer_text_column(s: pd.Series) -> pd.Series:
    """Types for text columns: ints without leading zeros, floats, ISO and dd/mm/yyyy datetimes."""
    if not all(isinstance(v, str) for v in s.dropna()):
        return s
    vals = s.dropna().astype(str).str.strip()
    vals = vals[vals != ""]
    if vals.empty:
        return s
    blank = s.where(s.astype(str).str.strip() != "")
    if vals.map(lambda v: bool(_INT_RE.match(v))).all():
        return pd.to_numeric(blank, errors="coerce").astype("Int64")
    if vals.map(lambda v: bool(_INT_RE.match(v) or _FLOAT_RE.match(v))).all():
        return pd.to_numeric(blank, errors="coerce")
    if vals.map(lambda v: bool(_ISO_DT_RE.match(v))).all():
        return pd.to_datetime(blank, errors="coerce")
    # READMEs state dates are written day first.
    if vals.map(_is_dmy).all():
        return pd.to_datetime(blank, errors="coerce", dayfirst=True, format="mixed")
    return s


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.dropna(how="all")
    df = df.loc[
        :,
        [not (str(c).startswith("Unnamed") and df[c].isna().all()) for c in df.columns],
    ]
    names, seen = [], {}
    for c in df.columns:
        name = re.sub(r"\s+", " ", str(c)).strip() or "col"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
        names.append(name)
    df = df.copy()
    df.columns = names
    preserve_original_rows(df)
    for c in df.columns:
        if c in ("_sheet", "_source") or not _is_texty(df[c]):
            continue
        df[c] = _infer_text_column(df[c])
        if not _is_texty(df[c]):
            continue
        kinds = {type(v) for v in df[c].dropna()}
        if len(kinds) > 1:
            df[c] = df[c].map(lambda v: None if pd.isna(v) else str(v)).astype(object)
    return df.reset_index(drop=True)


def _read_sources(biz_dir: Path) -> List[Dict]:
    """[{name, source, sheet, df}] for every table-like object in the business folder."""
    items: List[Dict] = []
    for path in sorted(biz_dir.iterdir()):
        suffix = path.suffix.lower()
        if suffix == ".csv":
            df = pd.read_csv(
                path,
                dtype=str,
                keep_default_na=False,
                na_values=[""],
                encoding="utf-8-sig",
                encoding_errors="replace",
            )
            items.append(
                {
                    "name": slug(path.stem),
                    "source": path.name,
                    "sheet": None,
                    "df": _clean(df),
                }
            )
        elif suffix in (".xlsx", ".xls"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sheets = pd.read_excel(path, sheet_name=None)
            frames = {s: _clean(_fix_header(d)) for s, d in sheets.items()}
            frames = {s: d for s, d in frames.items() if len(d.columns)}
            groups = {}
            for s, d in frames.items():
                # Schema agreement alone cannot distinguish sales from returns or other ledgers.
                key = ("monthly", tuple(sorted(d.columns))) if _MONTH_SHEET.fullmatch(strip_accents(s).lower().strip()) else ("sheet", s)
                groups.setdefault(key, []).append((s, d))
            for members in groups.values():
                s, d = members[0]
                if len(members) > 1:
                    d = _clean(pd.concat([frame.assign(_sheet=sheet) for sheet, frame in members], ignore_index=True))
                    s = f"{len(members)} sheets unioned, column _sheet"
                name = slug(path.stem) if len(groups) == 1 else f"{slug(path.stem)}__{slug(members[0][0])}"
                items.append({"name": name, "source": path.name, "sheet": s, "df": d})
        elif suffix in (".sqlite", ".db", ".sqlite3"):
            src = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                tables = [
                    r[0]
                    for r in src.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    )
                ]
                for t in tables:
                    df = pd.read_sql_query(f'SELECT * FROM "{t}"', src)
                    items.append(
                        {
                            "name": slug(t),
                            "source": path.name,
                            "sheet": f"table {t}",
                            "df": _clean(df),
                        }
                    )
            finally:
                src.close()
    readme_path = biz_dir / "README.md"
    declared = declared_files(readme_path.read_text(encoding="utf-8")) if readme_path.exists() else []
    identities = resolve_sources(declared, (item["source"] for item in items))
    for item in items:
        item["source_identities"] = [identities[item["source"]]]
    used: Dict[str, int] = {"calendar": 1}
    for item in items:
        base = item["name"]
        if base in used:
            used[base] += 1
            item["name"] = f"{base}_{used[base]}"
        else:
            used[base] = 1
    items = _union_families(items)
    for item in items:
        item["df"], item["quality"] = canonicalize(
            item["df"], source=f"{item['source']} {item.get('sheet') or ''}"
        )
        item["notes"] = notes(item["quality"])
    return items


_FAMILY_RE = re.compile(r"(_+(t|thang|q|quy))?[_\d]*\d$")


def _union_families(items: List[Dict]) -> List[Dict]:
    """Files split by month/year/part with one layout (BanHang_Thang01_2025.xlsx ...) become one table."""
    groups: Dict[tuple, List[Dict]] = {}
    for item in items:
        stem = slug(Path(item["source"]).stem)
        family = _FAMILY_RE.sub("", stem) or stem
        if family == stem:
            family = item["name"]
        sheet = re.sub(r"^\d+ sheets unioned, column _sheet$", "monthly sheets", item.get("sheet") or "")
        key = (family, sheet, tuple(sorted(map(str, item["df"].columns))))
        groups.setdefault(key, []).append(item)
    names = {i["name"] for i in items}
    out: List[Dict] = []
    for (family, sheet, _), members in groups.items():
        if len(members) < 2:
            out.extend(members)
            continue
        if any("__" in m["name"] for m in members) and sheet:
            family = f"{family}__{slug(sheet)}"
        parts = [
            m["df"].assign(_source=m["source"] + (f" / {m['sheet']}" if m.get("sheet") else ""))
            for m in members
        ]
        others = names - {m["name"] for m in members}
        name = family
        while name in others:
            name += "_all"
        names.add(name)
        out.append(
            {
                "name": name,
                "source": f"{len(members)} files unioned (column _source): "
                + ", ".join(m["source"] for m in members),
                "sheet": None,
                "df": pd.concat(parts, ignore_index=True),
                "source_identities": [identity for m in members for identity in m["source_identities"]],
            }
        )
    return out


def _fingerprint(biz_dir: Path, calendar_csv: Path) -> List:
    # Include SQLite WAL sidecars: committed rows may not be in the main database yet.
    files = [p for p in sorted(biz_dir.iterdir()) if p.is_file()] + [calendar_csv]
    fingerprint = [CACHE_VERSION]
    for path in files:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        fingerprint.append([path.name, path.stat().st_size, digest.hexdigest()])
    return fingerprint


def build_business_db(biz_dir: Path, cache_dir: Path, calendar_csv: Path) -> Path:
    """Build (or reuse) cache_dir/<biz>.duckdb; returns its path."""
    biz_dir, cache_dir = Path(biz_dir), Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = cache_dir / f"{biz_dir.name}.duckdb"
    meta_path = cache_dir / f"{biz_dir.name}.meta.json"
    fp = _fingerprint(biz_dir, calendar_csv)
    if db_path.exists() and meta_path.exists():
        if json.loads(meta_path.read_text(encoding="utf-8")).get("fingerprint") == fp:
            return db_path

    items = _read_sources(biz_dir)
    tmp = cache_dir / f"{biz_dir.name}.duckdb.tmp{os.getpid()}"
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    tables = []
    try:
        for item in items:
            df = item.pop("df")
            con.register("_src", df)
            con.execute(f'CREATE TABLE "{item["name"]}" AS SELECT * FROM _src')
            con.unregister("_src")
            tables.append({**item, "rows": len(df)})
        cal = pd.read_csv(calendar_csv, dtype={"holiday": str}, keep_default_na=False)
        cal["date"] = pd.to_datetime(cal["date"]).dt.date
        con.register("_src", cal)
        con.execute('CREATE TABLE "calendar" AS SELECT * FROM _src')
        tables.append(
            {
                "name": "calendar",
                "source": "calendar.csv (shared lunar calendar)",
                "sheet": None,
                "rows": len(cal),
            }
        )
    finally:
        con.close()
    os.replace(tmp, db_path)
    identities = {i["extracted"]: i for t in tables for i in t.get("source_identities", [])}
    readme_path = biz_dir / "README.md"
    declared = declared_files(readme_path.read_text(encoding="utf-8")) if readme_path.exists() else []
    meta = {"business_id": biz_dir.name, "fingerprint": fp, "tables": tables,
            "source_identities": list(identities.values()),
            "unmatched_declared_sources": sorted(set(declared) - {i["declared"] for i in identities.values()})}
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (cache_dir / f"{biz_dir.name}.profile.md").unlink(missing_ok=True)
    return db_path


def _build_one(args) -> str:
    return str(build_business_db(*args))


def prepare_split(
    split_dir: Path,
    cache_dir: Path,
    business_ids: Optional[Sequence[str]] = None,
    workers: int = 4,
) -> Dict[str, Path]:
    split_dir = Path(split_dir)
    ids = sorted(
        business_ids or [p.name for p in (split_dir / "data").iterdir() if p.is_dir()]
    )
    jobs = [
        (split_dir / "data" / b, Path(cache_dir), split_dir / "calendar.csv")
        for b in ids
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        paths = list(pool.map(_build_one, jobs))
    return {b: Path(p) for b, p in zip(ids, paths)}


def load_meta(db_path: Path) -> Dict:
    return json.loads(
        Path(str(db_path).replace(".duckdb", ".meta.json")).read_text(encoding="utf-8")
    )


# ---------------------------------------------------------------------------
# Profiling
# ---------------------------------------------------------------------------


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _short(value, limit: int = 40) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _column_line(con, table: str, col: str, dtype: str, n_rows: int, top: int) -> str:
    qc, qt = _q(col), _q(table)
    nulls = con.execute(f"SELECT count(*) - count({qc}) FROM {qt}").fetchone()[0]
    if nulls == n_rows:
        return f"- {qc} always empty"
    null_note = f", {nulls} null" if nulls else ""
    if any(k in dtype for k in ("INT", "DOUBLE", "DECIMAL", "FLOAT", "DATE", "TIME")):
        lo, hi = con.execute(f"SELECT min({qc}), max({qc}) FROM {qt}").fetchone()
        return f"- {qc} {dtype}{null_note}; range {lo} .. {hi}"
    n_distinct = con.execute(
        f"SELECT approx_count_distinct({qc}) FROM {qt}"
    ).fetchone()[0]
    rows = con.execute(
        f"SELECT {qc}, count(*) c FROM {qt} WHERE {qc} IS NOT NULL GROUP BY 1 ORDER BY c DESC, 1 LIMIT {top}"
    ).fetchall()
    values = " | ".join(_short(v) for v, _ in rows)
    label = "all values" if n_distinct <= top else f"~{n_distinct} distinct, e.g."
    return f"- {qc} {dtype}{null_note}; {label}: {values}"


def profile_table(
    con,
    table: str,
    top: int = 8,
    sample_rows: int = 2,
    source: str = "",
    cleaning: Sequence[str] = (),
) -> str:
    n_rows = con.execute(f"SELECT count(*) FROM {_q(table)}").fetchone()[0]
    cols = con.execute(f"DESCRIBE {_q(table)}").fetchall()
    lines = [f"### {table}  ({source}; {n_rows} rows)"]
    if cleaning:
        lines.append("cleaning notes (raw columns are kept unchanged):")
        lines += [f"  * {n}" for n in cleaning]
    lines += [_column_line(con, table, c[0], c[1], n_rows, top) for c in cols]
    if sample_rows:
        df = con.execute(f"SELECT * FROM {_q(table)} LIMIT {sample_rows}").fetch_df()
        lines.append("sample rows:")
        lines += [
            "  "
            + json.dumps(
                {k: _short(v, 60) if isinstance(v, str) else v for k, v in r.items()},
                ensure_ascii=False,
                default=str,
            )
            for r in df.astype(object).where(df.notna(), None).to_dict("records")
        ]
    return "\n".join(lines)


def schema_profile(db_path: Path) -> str:
    """Compact profile of every table (cached next to the DB)."""
    cache = Path(str(db_path).replace(".duckdb", ".profile.md"))
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    meta = load_meta(db_path)
    con = connect_ro(db_path)
    try:
        parts = []
        for t in meta["tables"]:
            source = t["source"] + (f", sheet {t['sheet']}" if t.get("sheet") else "")
            if t["name"] == "calendar":
                parts.append(
                    profile_table(con, "calendar", top=3, sample_rows=1, source=source)
                )
            else:
                parts.append(
                    profile_table(con, t["name"], source=source, cleaning=t.get("notes", ()))
                )
    finally:
        con.close()
    text = "\n\n".join(parts)
    cache.write_text(text, encoding="utf-8")
    return text


def detailed_profile(db_path: Path, table: str) -> str:
    """profile_schema tool: more distinct values and sample rows for one table (or the table list)."""
    meta = load_meta(db_path)
    names = {t["name"]: t for t in meta["tables"]}
    table = table.strip().strip('"').strip()
    if table not in names:
        return "Tables: " + ", ".join(
            f"{n} ({t['rows']} rows)" for n, t in names.items()
        )
    con = connect_ro(db_path)
    try:
        t = names[table]
        return profile_table(
            con, table, top=25, sample_rows=6, source=t["source"], cleaning=t.get("notes", ())
        )
    finally:
        con.close()
