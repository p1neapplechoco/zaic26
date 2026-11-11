"""Plan value -> parameterised DuckDB SQL over the semantic `orders` / `lines` tables (src/plan/semantic.py).

Identifiers come only from the fixed tables below; every plan value is a `?` parameter.
"""
import threading
from dataclasses import dataclass
from datetime import date, timedelta

import duckdb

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


ATTR_FIELDS = {"rx", "ingredient", "brand", "size", "model_line"}
DEBT_FIELDS = {"debt_age", "due_date", "days_overdue"}
LINE_FIELDS = {"item", "item_group"} | ATTR_FIELDS
CUSTOMER_FIELDS = {"customer", "customer_group", "walk_in"}
# fields that exist only when the shop records them (semantic profile["fields"])
RECORDED = {"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "table",
            "shift", "status"} | ATTR_FIELDS | DEBT_FIELDS
NAMED_COL = {"item": "ik", "item_group": "i_group", "customer": "ckey", "customer_group": "customer_group",
             "channel": "channel", "staff": "staff", "table": "tbl", "payment_method": "pmc", "supplier": "supplier"}
STATUSES = {"completed", "cancelled", "returned", "shipping"}
SHIFTS = {"morning": (6, 13), "afternoon": (14, 21)}
CMP = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
ITEM_BY = {"item", "item_group", "ingredient", "brand", "size", "model_line"}
BY_KEY = {"plate": "plate", "model": "model", "job": "job_key",
    "day": "strftime(d, '%Y-%m-%d')",
    "week": "strftime(date_trunc('week', d), '%Y-%m-%d')",
    "month": "strftime(d, '%Y-%m')",
    "item": "ik", "item_group": "i_group", "customer": "ckey", "customer_group": "customer_group", "staff": "staff",
    "channel": "channel", "payment_method": "pmc", "order": "order_id", "table": "tbl", "supplier": "supplier",
    "shift": "CASE WHEN hour BETWEEN 6 AND 13 THEN 'morning' WHEN hour BETWEEN 14 AND 21 THEN 'afternoon' END",
    "hour": "lpad(CAST(hour AS VARCHAR), 2, '0')",
    "ingredient": "ingredient", "brand": "brand", "size": "size", "model_line": "model_line",
    "debt_age_bucket": "debt_age_bucket",
}
BY_FIELD = {"hour": "shift", "day": None, "week": None, "month": None, "order": None, "debt_age_bucket": "debt_age"}
DEBT = {"debt_left", "debt_added", "debt_collected", "debt_age"}
DEBT_AGG = {"max", "min"}
SALE_AVERAGES = {"avg_customer_pays", "avg_unit_revenue"}
# orders that can owe (rulebook §4): not cancelled, not COD, not sold on a marketplace
OPEN_ORDER = "status <> 'cancelled' AND pmc IS DISTINCT FROM 'cod' AND NOT coalesce(market, false)"
DEBT_ORDER = "debt AND status <> 'cancelled'"
IMPORT = {"import_total", "import_qty", "avg_import_price", "import_count"}
IMPORT_FIELDS = {"item", "supplier"}
IMPORT_BY = {"day", "week", "month", "item", "supplier"}
STOCK = {"stock", "stock_big", "stock_value"}
STOCK_FIELDS = {"item", "item_group"}


def _need(sem: Semantic, f: str | None):
    if f is None:
        return
    if f in LINE_FIELDS and sem.no_items:
        raise Unanswerable("shop does not record order lines")
    if f in CUSTOMER_FIELDS and not sem.has_customers:
        raise Unanswerable("shop does not record customers")
    if f in ATTR_FIELDS | {"due_date", "days_overdue"} and f not in sem.profile.get("fields", []):
        raise Unanswerable(f"shop does not record {f}")
    if f in RECORDED and f not in sem.profile.get("fields", []):
        raise ExecError(f"shop does not record {f}")


def available(sem: Semantic, measure: str, where: list, by: str | None, args=None):
    """Unanswerable when the shop does not record what the plan asks about; ExecError when the plan cannot run here."""
    fields = {w["field"] for w in where} | ({BY_FIELD.get(by, by)} if by else set())
    for error in sem.profile.get("source_errors", []):
        if measure == "price_effect" and (args or {}).get("date") and error.get("family") == "price_history":
            continue
        if error.get("critical") or measure in error.get("measures", []) or fields.intersection(error.get("fields", [])):
            raise ExecError(f"{measure} source {error['source']} unreadable: {error['error']}")
    if measure in SALE_AVERAGES:
        if measure == "avg_customer_pays":
            if "customer_pays" not in sem.profile.get("measures", []):
                raise Unanswerable("shop does not record order payable totals")
            available(sem, "customer_pays", where, by)
        else:
            if sem.no_items or "qty" not in sem.profile.get("measures", []):
                raise Unanswerable("shop does not record sale quantities")
            available(sem, "revenue", where, by)
            available(sem, "qty", where, by)
        return
    from src.plan.compiler_relations import available_relations
    if available_relations(sem, measure, where, by):
        return
    from src.plan.order_terms import available_order_terms, is_order_terms_count
    if is_order_terms_count(measure, where):
        return available_order_terms(sem, where, by)
    if measure == "delivery_batches":
        if where or by is not None:
            raise ExecError("delivery_batches supports no filters or grouping")
        if sem.profile.get("deliveries_unreadable"):
            raise ExecError("delivery_batches source is unreadable")
        if measure not in sem.profile.get("measures", []):
            raise Unanswerable("shop does not record delivery batches")
        return
    if measure == "unit_price":
        if sem.no_items:
            raise Unanswerable("shop does not record order lines")
        if by is not None or len(where) != 1 or where[0]["field"] != "item" or where[0].get("op", "eq") != "eq":
            raise ExecError("unit_price needs one item filter and no grouping")
        if measure not in sem.profile.get("measures", []):
            raise Unanswerable("shop does not record sale-line unit prices")
    if measure in IMPORT:
        return _available_import(sem, measure, where, by)
    if measure in STOCK:
        return _available_stock(sem, measure, where, by)
    if fields & DEBT_FIELDS and measure not in {"debt_left", "debt_age"}:
        raise ExecError("debt state predicates require debt_left or debt_age")
    if by == "supplier" or any(w["field"] == "supplier" for w in where):
        raise ExecError("supplier applies to import measures only")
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
    if measure in DEBT and measure not in sem.profile.get("measures", []):
        _no_debt(sem, measure)
    if measure not in sem.profile.get("measures", []):
        raise ExecError(f"shop data has no {measure}")


def _available_import(sem: Semantic, measure: str, where: list, by: str | None):
    if measure not in ENABLED_MEASURES:
        raise ExecError(f"measure {measure} is not supported")
    measures = sem.profile.get("measures", [])
    if sem.profile.get("imports_unreadable"):
        raise ExecError("import tables unreadable")
    if "import_count" not in measures:
        raise Unanswerable("shop does not record imports")
    for w in where:
        if w["field"] not in IMPORT_FIELDS:
            raise ExecError(f"import measures take no {w['field']} filter")
    if by is not None and by not in IMPORT_BY:
        raise ExecError(f"import measures cannot be grouped by {by}")
    if (by == "supplier" or any(w["field"] == "supplier" for w in where)) and "supplier" not in sem.profile.get("fields", []):
        raise Unanswerable("shop does not record suppliers")
    if measure not in measures:
        raise ExecError(f"shop data has no {measure}")


def _available_stock(sem: Semantic, measure: str, where: list, by: str | None):
    if measure not in ENABLED_MEASURES:
        raise ExecError(f"measure {measure} is not supported")
    measures = sem.profile.get("measures", [])
    if sem.profile.get("stock_unreadable"):
        raise ExecError("stock tables unreadable")
    if "stock" not in measures:
        raise Unanswerable("shop does not record stock")
    for w in where:
        if w["field"] not in STOCK_FIELDS:
            raise ExecError(f"{measure} takes no {w['field']} filter")
        if w["field"] == "item_group":
            _need(sem, "item_group")
    if by not in (None, "item"):
        raise ExecError(f"{measure} cannot be grouped by {by}")
    if measure == "stock_big" and (by or not any(w["field"] == "item" for w in where)):
        raise ExecError("stock_big needs an item filter and no grouping")
    if measure not in measures:
        raise Unanswerable("shop does not record cost")


def _debt_inputs(sem: Semantic, trace=None) -> dict:
    row = run(sem, Query("SELECT count(order_total), count(paid), count(debt_left), count(debt), (SELECT count(*) FROM payments) "
                         "FROM orders", []), trace=trace)[0]
    result = dict(zip(("total", "paid", "left", "debt", "pays"), row))
    result["pays"] = result["pays"] or sem.profile.get("payments_recorded", False)
    result["obligations"] = bool(run(sem, Query("SELECT count(*) FROM obligations", []), trace=trace)[0][0])
    return result


def _no_debt(sem: Semantic, measure: str):
    n = _debt_inputs(sem)
    if not any(n.values()):
        raise Unanswerable("shop does not record debt")
    if measure in {"debt_left", "debt_age"} and not (n["total"] or n["left"]):
        raise Unanswerable("shop does not record order totals or debt")
    if measure in {"debt_added", "debt_collected"}:
        if not n["pays"]:
            raise ExecError("no payments table")
        if not n["debt"]:
            raise Unanswerable("shop does not record debt orders")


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
    if f in DEBT_FIELDS:
        if op not in CMP:
            raise ExecError(f"{f} takes a scalar comparison")
        column = {"debt_age": "age", "due_date": "due_date", "days_overdue": "days_overdue"}[f]
        value = date.fromisoformat(v) if f == "due_date" else _float(v)
        return f"{column} {CMP[op]} ?", [value]
    if f in ATTR_FIELDS:
        if op not in {"eq", "in"}:
            raise ExecError(f"filter {f} takes eq or in")
        if f == "size" and getattr(names, "size_basis", None) == "cafe_suffix":
            return " OR ".join("suffix(lower(trim(item_name)), ?)" for _ in vals), [f"({str(x).strip().lower()})" for x in vals]
        keys = sorted({_bool(x) for x in vals}) if f == "rx" else sorted({k for x in vals for k in names.resolve(f, x)})
        column = "coalesce(rx, false)" if f == "rx" and getattr(names, "rx_complement", False) else f
        inner = f"SELECT ik FROM item_attributes WHERE {column} IN ({_qs(keys)})"
        if f == "rx" and getattr(names, "rx_complement", False) and False in keys:
            inner += " UNION SELECT ik FROM item_labels WHERE ik NOT IN (SELECT ik FROM item_attributes)"
        return f"ik IN ({inner})", keys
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
    if f in {"plate", "model", "job"}:
        keys = [k for v in vals for k in names.resolve(f, v)]
        table, col = ("repair_jobs", "job_key") if f == "job" else ("repair_tickets", f)
        extra = " AND order_id IN (SELECT order_id FROM repair_tickets WHERE NOT warranty)" if f == "job" else ""
        return f"order_id IN (SELECT order_id FROM {table} WHERE {col} IN ({_qs(keys)}){extra})", keys
    if f == "warranty":
        return f"order_id IN (SELECT order_id FROM repair_tickets WHERE warranty IN ({_qs(vals)}))", [_bool(v) for v in vals]
    if f == "tradein":
        states = {_bool(v) for v in vals}
        if len(states) == 2:
            return "TRUE", []
        return ("order_id IN (SELECT order_id FROM tradeins WHERE amount > 0)" if True in states else "order_id NOT IN (SELECT order_id FROM tradeins WHERE amount > 0)"), []
    if f == "weekday":
        days = []
        for x in vals:
            if str(x).strip() not in {str(i) for i in range(1, 8)}:
                raise ExecError(f"weekday must be 1 (Monday) .. 7 (Sunday), got {x!r}")
            days.append(int(str(x).strip()))
        return f"isodow(d) IN ({_qs(days)})", days
    raise ExecError(f"filter {f} is not supported")


def _base_units(sem: Semantic, unit, trace) -> list:
    units = [u for (u,) in run(sem, Query("SELECT DISTINCT i_base_unit FROM lines WHERE i_base_unit IS NOT NULL", []), trace=trace)]
    # Catalogue units are folded; native-only items can retain their original spelling.
    hit = sorted(u for u in units if fold(u) == fold(unit))
    if hit:
        return hit
    raise ExecError(f"no item has base unit {unit!r}")


def _profit(sem: Semantic, cond_sql: str, params: list, trace) -> str:
    """Gross profit uses only the cost written on each sale line (rulebook §5 Giá vốn)."""
    n, on_line, quantities, amounts, invalid = run(sem, Query(f"""
        SELECT count(*), count(cost), count(qty), count(amount),
               count(*) FILTER (WHERE NOT isfinite(qty) OR NOT isfinite(cost)
                               OR NOT isfinite(amount) OR NOT isfinite(amount - qty * cost)) > 0
               OR NOT isfinite(sum(amount - qty * cost))
        FROM lines WHERE {cond_sql}
    """, params), trace=trace)[0]
    if on_line == 0 and n:
        raise Unanswerable("shop does not record cost")
    if on_line < n:
        raise ExecError("some sale lines have no cost")
    if quantities < n:
        raise ExecError("some sale lines have no sale quantity")
    if amounts < n:
        raise ExecError("some sale lines have no amount")
    if invalid:
        raise ExecError("some sale lines have non-finite profit operands")
    return "coalesce(sum(amount - qty * cost), 0)"


def _select(val: str, src: str, conds: list, by: str | None, pre: list | None = None) -> Query:
    cond_sql = " AND ".join(f"({s})" for s, _ in conds)
    params = (pre or []) + [p for _, ps in conds for p in ps]
    if by is None:
        return Query(f"SELECT {val} FROM {src} WHERE {cond_sql}", params)
    key = BY_KEY[by]
    return Query(f"SELECT {key} AS k, {val} AS v FROM {src} WHERE {cond_sql} AND {key} IS NOT NULL GROUP BY 1", params)


def _debt(measure: str, args: dict, where: list[dict], rng: tuple, by: str | None, sem: Semantic, names: NameIndex,
          as_of: date, trace) -> Query:
    """Debt SQL (rulebook §4), following dm:src/datamate/exec/run.py `_debt_at`, `m_debt_*`."""
    if by in ITEM_BY or any(w["field"] in LINE_FIELDS for w in where):
        raise ExecError("debt measures take no item filter or item grouping")
    n = _debt_inputs(sem, trace)
    start, end = rng
    top = min(end, as_of)
    filters = [_cond(w, names) for w in where]
    if any(w["field"] in {"due_date", "days_overdue"} for w in where) and "due_date" not in sem.profile.get("fields", []):
        raise Unanswerable("shop does not record debt due dates")
    if measure in {"debt_left", "debt_age"}:
        if measure == "debt_age" and args.get("agg", "max") not in DEBT_AGG:
            raise ExecError(f"debt_age agg must be one of {sorted(DEBT_AGG)}")
        # Receipt coverage belongs to its order; an unrelated cash sale is not unpaid.
        history = "EXISTS (SELECT 1 FROM payments p WHERE p.order_id=o.order_id)"
        obligation = "EXISTS (SELECT 1 FROM obligations b WHERE b.order_id=o.order_id)"
        evidence = (f"coalesce(debt, false) OR {history} OR {obligation} OR coalesce(debt_left, 0) > 0 "
                    "OR (paid IS NOT NULL AND paid < order_total)")
        base = [(OPEN_ORDER, []), ("d <= ?", [top]), (evidence, [])]
        if n["pays"] or n["obligations"]:
            if not n["total"]:
                raise ExecError("orders without a total to take the paid money from")
            selected = base + [_cond(w, names) for w in where if w["field"] not in DEBT_FIELDS]
            if sem.data_end is None or top < sem.data_end:
                snapshot_only = (f"NOT {history} AND NOT {obligation} AND "
                                 "(debt_left IS NOT NULL OR paid IS NOT NULL)")
                if run(sem, _select("count(*)", "orders o", selected + [(snapshot_only, [])], None), trace=trace)[0][0]:
                    raise ExecError("no payments to replay an order's debt snapshot before the last day of data")
            replay = "coalesce((SELECT principal FROM obligations b WHERE b.order_id=o.order_id), order_total) - coalesce((SELECT sum(p.amount) FROM payments p WHERE p.order_id = o.order_id AND p.d <= ? AND (NOT EXISTS (SELECT 1 FROM obligations b WHERE b.order_id=o.order_id) OR p.d > o.d OR p.kind='instalment')), 0)"
            owed = (f"CASE WHEN {history} OR {obligation} OR (debt_left IS NULL AND paid IS NULL) THEN {replay} "
                    "ELSE coalesce(debt_left, order_total-paid, 0) END")
            missing = _select("count(*)", "orders o", selected +
                              [("order_total IS NULL AND NOT EXISTS (SELECT 1 FROM obligations b WHERE b.order_id=o.order_id)", [])], None)
            if run(sem, missing, trace=trace)[0][0]:
                raise ExecError("selected order has no payable total or original principal")
            pre = [top]
        elif sem.data_end is None or top < sem.data_end:
            raise ExecError("no payments table to replay debt before the last day of data")
        elif n["left"]:
            owed, pre = "coalesce(debt_left, 0)", []
        elif n["paid"] and n["total"]:
            probe = _select("count(*)", "orders o", base + [("paid IS NULL", [])], None)
            if run(sem, probe, trace=trace)[0][0]:
                raise ExecError("orders without a paid amount")
            owed, pre = "order_total - paid", []
        else:
            raise ExecError("no payments table, paid or debt column to find the debt")
        src = f"(SELECT o.*, {owed} AS owed, date_diff('day', d, ?) AS age, t.due_date, date_diff('day', t.due_date, ?) AS days_overdue FROM orders o LEFT JOIN order_terms t USING (order_id)) o"
        if by == "debt_age_bucket":
            edges = args.get("age_buckets")
            if (not isinstance(edges, list) or not 1 <= len(edges) <= 32 or
                    not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in edges) or
                    edges[0] != 0 or any(a >= b for a, b in zip(edges, edges[1:]))):
                raise ExecError("debt_age_bucket needs ordered age_buckets starting at 0")
            cases = " ".join(f"WHEN age < {upper} THEN '[{lower},{upper})'" for lower, upper in zip(edges, edges[1:]))
            bucket = f"CASE {cases} ELSE '[{edges[-1]},inf)' END" if cases else "'[0,inf)'"
            src = f"(SELECT *, {bucket} AS debt_age_bucket FROM {src}) o"
        val = "coalesce(sum(owed), 0)" if measure == "debt_left" else f"{args.get('agg', 'max')}(age)"
        return _select(val, src, base + [("owed > 0", [])] + filters, by, pre + [top, top])
    if not (n["pays"] or n["obligations"]):
        raise ExecError("no payments table")
    if not n["debt"]:
        raise Unanswerable("shop does not record debt orders")
    if measure == "debt_added":
        if not n["total"]:
            raise ExecError("orders without a total")
        # money paid on the order day is paid at purchase, not debt
        src = ("(SELECT *, coalesce((SELECT principal FROM obligations b WHERE b.order_id=o.order_id), order_total - coalesce((SELECT sum(p.amount) FROM payments p WHERE p.order_id = o.order_id "
               "AND p.d = o.d), 0)) AS added FROM orders o)")
        conds = [(DEBT_ORDER, []), ("d <= ?", [top])] + ([("d >= ?", [start])] if start is not None else [])
        return _select("coalesce(sum(added), 0)", src, conds + filters, by)
    # one row per payment; d is the payment day, od the order day
    src = "(SELECT o.* EXCLUDE (d), o.d AS od, p.d AS d, p.amount AS pay_amt, p.kind AS pay_kind FROM payments p JOIN orders o ON p.order_id = o.order_id)"
    conds = [(DEBT_ORDER, []), ("od <= ? AND (d > od OR pay_kind='instalment') AND d <= ?", [as_of, top])] + ([("d >= ?", [start])] if start is not None else [])
    return _select("coalesce(sum(pay_amt), 0)", src, conds + filters, by)


def _import(measure: str, args: dict, where: list[dict], rng: tuple, by: str | None, sem: Semantic, names: NameIndex,
            as_of: date, trace) -> Query:
    """Import SQL (rulebook §5), following dm:src/datamate/exec/run.py `m_import_total`, `m_import_count`, `m_avg_import_price`, `m_import_qty`."""
    start, end = rng
    if (by == "item" or any(w["field"] == "item" for w in where)) \
            and not run(sem, Query("SELECT count(ik) FROM imports", []), trace=trace)[0][0]:
        raise ExecError("import rows record no items")  # sales item names still resolve: a filter would read 0
    conds = [("NOT cancelled", []), ("d <= ?", [min(end, as_of)])] + ([("d >= ?", [start])] if start is not None else [])
    conds += [_cond(w, names) for w in where]
    if measure == "import_count":
        return _select("count(DISTINCT import_id)", "imports", conds, by)
    if measure == "import_total":
        total, amount = run(sem, Query("SELECT count(import_total), count(import_amount) FROM imports", []), trace=trace)[0]
        if total and by != "item" and not any(w["field"] == "item" for w in where):
            # import_total repeats on every line of a slip: sum one row per slip
            slips = ("(SELECT import_id, any_value(d) AS d, any_value(supplier) AS supplier, bool_or(cancelled) AS cancelled, "
                     "coalesce(any_value(import_total), sum(import_amount)) AS total FROM imports GROUP BY import_id)")
            return _select("coalesce(sum(total), 0)", slips, conds, by)
        if not amount:
            raise ExecError("no import line amounts")
        return _select("coalesce(sum(import_amount), 0)", "imports", conds, by)
    if measure == "avg_import_price":
        if _mixed_units(sem, conds, trace):
            raise ExecError("avg_import_price: an item was imported in several units")
        conds.append(("qty IS NOT NULL AND import_amount IS NOT NULL", []))
        if "unit" in args:
            selected = conds + ([(f"{BY_KEY[by]} IS NOT NULL", [])] if by else [])
            missing = _select("count(*)", "imports", selected + [
                ("unit_key IS NULL OR trim(unit_key) = '' OR unit_key <> ?", [fold(str(args["unit"]))])], None)
            if run(sem, missing, trace=trace)[0][0]:
                raise ExecError("avg_import_price unit must match every contributing row's recorded native unit")
        return _select("sum(import_amount) / NULLIF(sum(qty), 0)", "imports", conds, by)
    if args.get("unit"):
        # NULL marks a quantity in a unit with no conversion to the asked unit
        src = "(SELECT i.*, f.factor FROM imports i LEFT JOIN unit_factors f ON f.ik = i.ik AND f.unit = ?)"
        val = "CASE WHEN bool_or(qty IS NOT NULL AND (qty_base IS NULL OR factor IS NULL)) THEN NULL ELSE coalesce(sum(qty_base / factor), 0) END"
        return _select(val, src, conds, by, [fold(str(args["unit"]))])
    if _mixed_units(sem, conds, trace):
        raise ExecError("import_qty needs args.unit: an item was imported in several units")
    return _select("coalesce(sum(qty), 0)", "imports", conds, by)


def _mixed_units(sem: Semantic, conds: list, trace) -> bool:
    cond_sql = " AND ".join(f"({s})" for s, _ in conds)
    return bool(run(sem, Query(f"SELECT count(*) FROM (SELECT ik FROM imports WHERE {cond_sql} AND qty IS NOT NULL AND ik IS NOT NULL "
                               "GROUP BY ik HAVING count(DISTINCT unit_key) > 1)", [p for _, ps in conds for p in ps]), trace=trace)[0][0])


def big_factor(args: dict, where: list[dict], sem: Semantic, names: NameIndex, trace=None) -> float:
    """Base units in the big unit stock_big splits by: args.unit, else the item's largest conversion factor."""
    if not run(sem, Query("SELECT count(*) FROM unit_factors WHERE factor > 1", []), trace=trace)[0][0]:
        raise Unanswerable("shop has no unit conversions")
    items = {k for w in where if w["field"] == "item" for x in (w["value"] if w.get("op") == "in" else [w["value"]])
             for k in names.resolve("item", x)}
    if len(items) != 1:
        raise ExecError("stock_big takes exactly one item")
    rows = run(sem, Query("SELECT unit, factor FROM unit_factors WHERE ik = ? AND factor > 1", [items.pop()]), trace=trace)
    if args.get("unit"):
        rows = [(u, f) for u, f in rows if fold(u) == fold(str(args["unit"]))]
    if not rows:
        raise ExecError("no big unit for this item")
    return max(f for _, f in rows)


def _stock(measure: str, args: dict, where: list[dict], rng: tuple, by: str | None, sem: Semantic, names: NameIndex, as_of: date, trace) -> Query:
    """Stock SQL (rulebook §5), following dm:src/datamate/exec/run.py `_stock_at`, `m_stock`, `m_stock_value`."""
    top = min(rng[1], as_of)
    if run(sem, Query("SELECT count(*) FROM stock_ledger", []), trace=trace)[0][0]:
        inner = ('SELECT ik, stock FROM (SELECT ik, stock, row_number() OVER (PARTITION BY ik ORDER BY "at" DESC, seq DESC) AS rn '
                 'FROM stock_ledger WHERE "at" < ?) WHERE rn = 1')
        pre = [top + timedelta(days=1)]
    elif sem.data_end is None or top >= sem.data_end:
        inner, pre = "SELECT ik, stock FROM stock_now", []
    else:
        if sem.profile.get("imports_unreadable"):
            raise ExecError("import tables unreadable: cannot replay stock back from the data end")
        # NULL marks a quantity with no conversion to the base unit
        qty = ("SELECT ik, sum(qty_base) AS q, coalesce(bool_or(qty IS NOT NULL AND qty_base IS NULL), false) AS bad FROM {} "
               "WHERE {} GROUP BY ik")
        inner = ("SELECT n.ik, CASE WHEN s.bad OR g.bad THEN NULL ELSE n.stock + coalesce(s.q, 0) - coalesce(g.q, 0) END AS stock "
                 f"FROM stock_now n LEFT JOIN ({qty.format('lines', 'counted AND d > ? AND d <= ?')}) s ON s.ik = n.ik "
                 f"LEFT JOIN ({qty.format('imports', 'NOT cancelled AND d > ?')}) g ON g.ik = n.ik")
        pre = [top, sem.data_end, top]
    src = f"(SELECT p.ik, p.stock, c.cost FROM ({inner}) p LEFT JOIN item_cost c ON c.ik = p.ik) AS selected_stock"
    conds = [("TRUE", [])]
    for w in where:
        sql, ps = _cond(w, names)
        conds.append((f"ik IN (SELECT ik FROM lines WHERE {sql})", ps) if w["field"] == "item_group" else (sql, ps))
    if measure == "stock" and "base_unit" in args:
        unit = fold(str(args["base_unit"]))
        invalid = ("NOT EXISTS (SELECT 1 FROM unit_factors f WHERE f.ik = selected_stock.ik AND f.unit = ? AND f.factor = 1) "
                   "OR EXISTS (SELECT 1 FROM unit_factors f WHERE f.ik = selected_stock.ik AND f.unit = ? "
                   "AND (f.factor IS NULL OR f.factor <> 1))")
        selected = conds + ([(f"{BY_KEY[by]} IS NOT NULL", [])] if by else [])
        if run(sem, _select("count(*)", src, selected + [(invalid, [unit, unit])], None, pre), trace=trace)[0][0]:
            raise ExecError("stock base unit needs a recorded, consistent factor of 1 for every selected item")
    if measure == "stock_value":
        missing = _select("count(*)", src, conds + [("stock > 0 AND cost IS NULL", [])], None, pre)
        if run(sem, missing, trace=trace)[0][0]:
            raise ExecError("some selected positive-stock items have no cost")
    total = "sum(CASE WHEN stock > 0 THEN stock * cost END)" if measure == "stock_value" else "sum(stock)"
    return _select(f"CASE WHEN bool_or(stock IS NULL) THEN NULL ELSE coalesce({total}, 0) END", src, conds, by, pre)


def _unit_price(where, rng, sem, names, as_of, trace):
    start, end = rng
    if start is None or start != end:
        raise ExecError("unit_price needs one day")
    conds = [("d = ? AND d <= ? AND NOT service", [start, as_of]), *[_cond(w, names) for w in where]]
    # The recorded price is before discounts and in the line's selling unit. Cancel/return statuses are included.
    price = "CASE WHEN qty IS NOT NULL AND qty <> 0 AND qty_base IS NOT NULL AND qty_base / qty > 0 THEN round(unit_price * qty / qty_base, 9) END"
    probe = _select(f"count(*), count(unit_price), count({price}), count(DISTINCT {price}), min({price})", "lines", conds, None)
    n, prices, converted, distinct, value = run(sem, probe, trace=trace)[0]
    if not n:
        raise Unanswerable("no recorded sale price for this item on this day")
    if prices != n:
        raise ExecError("some selected sale lines have no unit_price")
    if converted != n:
        raise ExecError("unit_price has no valid conversion to the base unit")
    if distinct != 1 or value is None or value < 0:
        raise ExecError("unit_price has conflicting or invalid recorded prices")
    return _select(f"min({price})", "lines", conds, None)


def _sale_average(measure, where, rng, by, sem, names, as_of, trace):
    start, end = rng
    conds = [("counted", []), ("d <= ?", [min(end, as_of)])]
    if start is not None:
        conds.append(("d >= ?", [start]))
    conds += [_cond(w, names) for w in where]
    if measure == "avg_customer_pays":
        # Reuse the payable measure's complete-total check and order-only scope.
        compile_value("customer_pays", {}, where, rng, by, sem, names, as_of, trace)
        return _select("sum(order_total) / nullif(count(*), 0)", "orders", conds, by)
    conds.append(("NOT service", []))
    statistics = ("count(*), count(*) FILTER (WHERE amount IS NULL OR NOT isfinite(amount)), "
                  "count(*) FILTER (WHERE qty_base IS NULL OR NOT isfinite(qty_base) OR qty_base <= 0), "
                  "count(DISTINCT lower(trim(i_base_unit))), count(DISTINCT ik), "
                  "count(*) FILTER (WHERE i_base_unit IS NULL)")
    rows = run(sem, _select(statistics, "lines", conds, by), trace=trace)
    if not rows:
        raise ExecError("division by zero: no sale quantities in the period")
    for row in rows:
        key, values = (row[0], row[1:]) if by else (None, row)
        count, bad_revenue, bad_quantity, units, items, unknown_units = values
        if not count:
            raise ExecError("division by zero: no sale quantities in the period")
        if bad_revenue:
            raise ExecError("unit average requires recorded sale-line revenue amounts")
        if bad_quantity:
            raise ExecError("unit average requires positive recorded base quantities")
        if units > 1 or units and unknown_units:
            raise ExecError("unit average requires compatible base units")
        if unknown_units and items > 1:
            from src.plan.compiler_relations import require
            if require(sem, "devices", optional=True) not in {"available", "empty"}:
                raise ExecError("unknown base units need complete sold-device quantity evidence")
            selected = conds + ([(f"{BY_KEY[by]} = ?", [key])] if by else [])
            groups = _select("order_id, ik, sum(qty_base) AS q", "lines", selected, None)
            groups = Query(groups.sql + " GROUP BY order_id, ik", groups.params)
            mismatch = Query("SELECT count(*) FROM (" + groups.sql + ") s WHERE q <> "
                             "(SELECT count(*) FROM devices d WHERE d.order_id=s.order_id AND d.ik=s.ik)", groups.params)
            if run(sem, mismatch, trace=trace)[0][0]:
                raise ExecError("sold-device counts do not reconcile to selected sale quantities")
    return _select("sum(amount) / nullif(sum(qty_base), 0)", "lines", conds, by)


def compile_value(measure: str, args: dict, where: list[dict], rng: tuple, by: str | None, sem: Semantic,
                  names: NameIndex, as_of: date, trace: list | None = None) -> Query:
    available(sem, measure, where, by, args)
    if measure in SALE_AVERAGES:
        return _sale_average(measure, where, rng, by, sem, names, as_of, trace)
    from src.plan.order_terms import compile_order_terms_count, is_order_terms_count
    if is_order_terms_count(measure, where):
        return compile_order_terms_count(args, where, rng, by, sem, names, as_of, trace)
    from src.plan.compiler_relations import EXTENDED, compile_relation
    if measure in EXTENDED:
        return compile_relation(measure, args, where, rng, by, sem, names, as_of, trace)
    if measure == "unit_price":
        if args:
            raise ExecError("unit_price takes no args")
        return _unit_price(where, rng, sem, names, as_of, trace)
    if measure == "delivery_batches":
        if args:
            raise ExecError("delivery_batches takes no args")
        start, end = rng
        conds = [("d <= ?", [min(end, as_of)])] + ([("d >= ?", [start])] if start is not None else [])
        return _select("count(DISTINCT (order_id, batch_id))", "deliveries", conds, None)
    if measure in DEBT:
        return _debt(measure, args, where, rng, by, sem, names, as_of, trace)
    if measure in STOCK:
        return _stock(measure, args, where, rng, by, sem, names, as_of, trace)
    if measure in IMPORT:
        return _import(measure, args, where, rng, by, sem, names, as_of, trace)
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
        # Every selected physical row needs a usable base quantity, including rows with no native quantity.
        val = ("CASE WHEN bool_or(qty_base IS NULL OR NOT isfinite(qty_base)) "
               "OR NOT isfinite(sum(qty_base)) THEN NULL ELSE coalesce(sum(qty_base), 0) END")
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
    if measure == "qty" and args.get("unit"):
        src = "(SELECT l.*, f.factor FROM lines l LEFT JOIN unit_factors f ON l.ik=f.ik AND f.unit=?)"
        val = ("CASE WHEN bool_or(qty_base IS NULL OR NOT isfinite(qty_base) "
               "OR factor IS NULL OR NOT isfinite(factor) OR factor <= 0 OR NOT isfinite(qty_base/factor)) "
               "OR NOT isfinite(sum(qty_base/factor)) THEN NULL ELSE coalesce(sum(qty_base/factor),0) END")
    if by in {"model", "plate"}:
        src = f"(SELECT b.*, r.model, r.plate FROM {src} b JOIN repair_tickets r USING(order_id))"
    elif by == "job":
        src = "(SELECT o.*, j.job_key FROM orders o JOIN repair_jobs j USING(order_id) JOIN repair_tickets r USING(order_id) WHERE NOT r.warranty)"
    if by in ATTR_FIELDS:
        src = f"(SELECT l.*, a.* EXCLUDE (ik) FROM {src} l LEFT JOIN item_attributes a USING (ik))"
    cond_sql = " AND ".join(f"({s})" for s, _ in conds)
    params = [p for _, ps in conds for p in ps]
    if val is None:
        val = _profit(sem, cond_sql, params, trace)
    return _select(val, src, conds, by, [fold(args["unit"])] if measure == "qty" and args.get("unit") else None)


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
