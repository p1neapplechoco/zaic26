"""Plan value -> parameterised DuckDB SQL over the semantic `orders` / `lines` tables (src/plan/semantic.py).

Identifiers come only from the fixed tables below; every plan value is a `?` parameter.
"""
import threading
from dataclasses import dataclass
from datetime import date

import duckdb

from src.evaluator import normalize_string
from src.plan.names import NameIndex
from src.plan.schema import ENABLED_MEASURES
from src.plan.semantic import Semantic, fold


class ExecError(Exception):
    pass


class Unanswerable(ExecError):
    pass


@dataclass(frozen=True)
class Query:
    sql: str
    params: list


LINE_FIELDS = {"item", "item_group", "size"}
CUSTOMER_FIELDS = {"customer", "customer_group", "walk_in"}
# fields that exist only when the shop records them (semantic profile["fields"])
RECORDED = {"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "table",
            "shift", "status"}
NAMED_COL = {"item": "ik", "item_group": "i_group", "customer": "ckey", "customer_group": "customer_group",
             "channel": "channel", "staff": "staff", "table": "tbl", "payment_method": "pmc"}
STATUSES = {"completed", "cancelled", "returned", "shipping"}
SHIFTS = {"morning": (6, 13), "afternoon": (14, 21)}
CMP = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
ITEM_BY = {"item", "item_group"}
BY_KEY = {
    "day": "strftime(d, '%Y-%m-%d')",
    "week": "strftime(date_trunc('week', d), '%Y-%m-%d')",
    "month": "strftime(d, '%Y-%m')",
    "item": "ik", "item_group": "i_group", "customer": "ckey", "customer_group": "customer_group", "staff": "staff",
    "channel": "channel", "payment_method": "pmc", "order": "order_id", "table": "tbl",
    "shift": "CASE WHEN hour BETWEEN 6 AND 13 THEN 'morning' WHEN hour BETWEEN 14 AND 21 THEN 'afternoon' END",
    "hour": "lpad(CAST(hour AS VARCHAR), 2, '0')",
}
BY_FIELD = {"hour": "shift", "day": None, "week": None, "month": None, "order": None}


def _need(sem: Semantic, f: str | None):
    if f is None:
        return
    if f in LINE_FIELDS and sem.no_items:
        raise Unanswerable("shop does not record order lines")
    if f in CUSTOMER_FIELDS and not sem.has_customers:
        raise Unanswerable("shop does not record customers")
    if f in RECORDED and f not in sem.profile.get("fields", []):
        raise ExecError(f"shop does not record {f}")


def available(sem: Semantic, measure: str, where: list, by: str | None):
    """Unanswerable when the shop does not record what the plan asks about; ExecError when the plan cannot run here."""
    if measure == "qty" and sem.no_items:
        raise Unanswerable("shop does not record order lines")
    if measure == "customer_count" and not sem.has_customers:
        raise Unanswerable("shop does not record customers")
    for w in where:
        _need(sem, w["field"])
    if by is not None:
        if by not in BY_KEY:
            raise ExecError(f"by {by} is not supported")
        _need(sem, BY_FIELD.get(by, by))
    if measure not in ENABLED_MEASURES:
        raise ExecError(f"measure {measure} is not supported")
    if measure == "gross_profit" and measure not in sem.profile.get("measures", []):
        raise Unanswerable("shop does not record cost")
    if measure not in sem.profile.get("measures", []):
        raise ExecError(f"shop data has no {measure}")


def _qs(vals) -> str:
    return ", ".join("?" * len(vals))


def _bool(v) -> bool:
    if isinstance(v, str) and v.strip().lower() in {"true", "false"}:
        return v.strip().lower() == "true"
    if isinstance(v, bool):
        return v
    raise ExecError(f"bad boolean filter value {v!r}")


def _float(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ExecError(f"bad number {v!r}") from None


def _cond(w: dict, names: NameIndex) -> tuple:
    f, op, v = w["field"], w.get("op", "eq"), w["value"]
    vals = v if op == "in" else [v]
    if not vals:
        raise ExecError(f"filter {f} has an empty in list")
    if f == "order_revenue":
        if op not in CMP:
            raise ExecError("order_revenue takes eq, gt, gte, lt or lte")
        return f"order_id IN (SELECT order_id FROM lines GROUP BY order_id HAVING sum(amount) {CMP[op]} ?)", [_float(v)]
    if op not in {"eq", "in"}:
        raise ExecError(f"filter {f} takes eq or in, not {op}")
    if f in NAMED_COL:
        keys = sorted({k for x in vals for k in names.resolve(f, x)})
        return f"{NAMED_COL[f]} IN ({_qs(keys)})", keys
    if f == "walk_in":
        b = sorted({_bool(x) for x in vals})
        return f"walk_in IN ({_qs(b)})", b
    if f == "status":
        if not set(vals) <= STATUSES:
            raise ExecError(f"status must be one of {sorted(STATUSES)}")
        return f"status IN ({_qs(vals)})", list(vals)
    if f == "shift":
        if not set(vals) <= SHIFTS.keys():
            raise ExecError("shift must be morning or afternoon")
        return " OR ".join("hour BETWEEN ? AND ?" for _ in vals), [h for x in vals for h in SHIFTS[x]]
    if f == "weekday":
        days = []
        for x in vals:
            if str(x).strip() not in {str(i) for i in range(1, 8)}:
                raise ExecError(f"weekday must be 1 (Monday) .. 7 (Sunday), got {x!r}")
            days.append(int(str(x).strip()))
        return f"isodow(d) IN ({_qs(days)})", days
    if f == "size":
        return " OR ".join("suffix(lower(trim(item_name)), ?)" for _ in vals), [f"({str(x).strip().lower()})" for x in vals]
    raise ExecError(f"filter {f} is not supported")


def _base_units(sem: Semantic, unit, trace) -> list:
    units = [u for (u,) in run(sem, Query("SELECT DISTINCT i_base_unit FROM lines WHERE i_base_unit IS NOT NULL", []), trace=trace)]
    for norm in (normalize_string, fold):
        hit = sorted(u for u in units if norm(u) == norm(unit))
        if hit:
            return hit
    raise ExecError(f"no item has base unit {unit!r}")


def _profit(sem: Semantic, cond_sql: str, params: list, trace) -> str:
    """Gross profit SQL: the cost written on the sale lines, else the catalogue cost per base unit (rulebook §5 Giá vốn)."""
    n, on_line, in_catalog = run(sem, Query(f"SELECT count(*), count(cost), count(base_cost) FROM lines WHERE {cond_sql}", params),
                                 trace=trace)[0]
    if on_line == 0 and in_catalog == n and n:
        return "coalesce(sum(amount - qty_base * base_cost), 0)"
    if on_line == 0 and n:
        raise Unanswerable("shop does not record cost")
    if on_line < n:
        raise ExecError("some sale lines have no cost")
    return "coalesce(sum(amount - qty * cost), 0)"


def compile_value(measure: str, args: dict, where: list[dict], rng: tuple, by: str | None, sem: Semantic,
                  names: NameIndex, as_of: date, trace: list | None = None) -> Query:
    available(sem, measure, where, by)
    start, end = rng
    conds = [("d <= ?", [min(end, as_of)])]
    if start is not None:
        conds.append(("d >= ?", [start]))
    lines_src = measure in {"revenue", "qty", "gross_profit"} or by in ITEM_BY
    if by in ITEM_BY:
        conds.append(("NOT service", []))
    where = list(where)
    if measure == "revenue":
        val = "coalesce(sum(amount), 0)"
        conds.append(("counted", []))
    elif measure == "gross_profit":
        val = None  # the cost source depends on the lines in scope: chosen once every filter is known
        conds.append(("counted", []))
    elif measure == "order_count":
        val = "count(DISTINCT order_id)"
        st = [w for w in where if w["field"] == "status"]
        if st:  # counted orders are never cancelled/returned: a status filter means that status's count
            where = [w for w in where if w["field"] != "status"]
            conds += [_cond(w, names) for w in st]
        else:
            conds.append(("counted", []))
    elif measure == "status_count":
        if args.get("status") not in STATUSES:
            raise ExecError(f"status_count needs args.status, one of {sorted(STATUSES)}")
        val = "count(DISTINCT order_id)"
        conds.append(("status = ?", [args["status"]]))
    elif measure == "cancel_rate":
        val = "count(DISTINCT order_id) FILTER (WHERE status = 'cancelled') * 100.0 / NULLIF(count(DISTINCT order_id), 0)"
    elif measure == "customer_count":
        val = "count(DISTINCT ckey)"
        conds.append(("counted AND ckey IS NOT NULL", []))
    elif measure == "qty":
        # NULL marks a sold quantity with no conversion to the base unit
        val = "CASE WHEN bool_or(qty IS NOT NULL AND qty_base IS NULL) THEN NULL ELSE coalesce(sum(qty_base), 0) END"
        conds.append(("counted AND NOT service", []))
        if args.get("base_unit"):
            units = _base_units(sem, args["base_unit"], trace)
            conds.append((f"i_base_unit IN ({_qs(units)})", units))
    else:
        raise ExecError(f"measure {measure} has no SQL")
    line_conds = [_cond(w, names) for w in where if w["field"] in LINE_FIELDS]
    other = [_cond(w, names) for w in where if w["field"] not in LINE_FIELDS]
    if lines_src:
        conds += line_conds + other
    else:
        conds += other
        if line_conds:
            sub = " AND ".join(f"({s})" for s, _ in line_conds)
            conds.append((f"order_id IN (SELECT order_id FROM lines WHERE {sub})", [p for _, ps in line_conds for p in ps]))
    src = "lines" if lines_src else "orders"
    cond_sql = " AND ".join(f"({s})" for s, _ in conds)
    params = [p for _, ps in conds for p in ps]
    if val is None:
        val = _profit(sem, cond_sql, params, trace)
    if by is None:
        return Query(f"SELECT {val} FROM {src} WHERE {cond_sql}", params)
    key = BY_KEY[by]
    return Query(f"SELECT {key} AS k, {val} AS v FROM {src} WHERE {cond_sql} AND {key} IS NOT NULL GROUP BY 1", params)


def run(sem: Semantic, q: Query, timeout_s: int = 30, trace: list | None = None) -> list[tuple]:
    """Every plan query executes here; `trace` (if given) gets {sql, params, rows} per query."""
    con = sem.connect()
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        rows = con.execute(q.sql, q.params).fetchall()
        if trace is not None:
            trace.append({"sql": q.sql, "params": list(q.params), "rows": [list(r) for r in rows]})
        return rows
    except duckdb.InterruptException:
        raise ExecError(f"query timed out after {timeout_s}s") from None
    except duckdb.Error as e:
        raise ExecError(f"query failed: {str(e).splitlines()[0] if str(e) else type(e).__name__}") from None
    finally:
        timer.cancel()
        con.close()
