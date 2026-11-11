"""Evaluate a plan over one business's semantic tables: periods, compare, by/pick/having, rounding, answer type.

Follows dm:src/datamate/exec/run.py (`_value`, `_leaf`, `_group_out`, `_compare`, `_compare_by`, `_fmt_value`, `_top`)
for the MVP measures and the pct_change / diff / share comparisons.
"""
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from src.agent.answers import coerce_answer
from src.plan import periods as P
from src.plan.compiler import ATTR_FIELDS, IMPORT, LINE_FIELDS, ExecError, Query, Unanswerable, _cond, available, big_factor, compile_value, run
from src.plan.names import NameIndex
from src.plan.schema import validate
from src.plan.semantic import Semantic

from src.plan.compiler_relations import EXPIRY, PRICES, INSTALMENTS, EXTRAS

MONEY = {"revenue", "avg_order_value", "gross_profit", "debt_left", "debt_added", "debt_collected", "import_total", "avg_import_price", "stock_value", "unit_price"}
MONEY |= set(EXTRAS) | INSTALMENTS - {"overdue_customers"} | {"net_profit", "commission", "tradein_total", "customer_pays", "expiring_value"}
MONEY |= {"avg_customer_pays", "avg_unit_revenue"}
COUNTS = {"order_count", "status_count", "customer_count", "import_count", "delivery_batches"}
COUNTS |= {"plate_count", "repeat_plates", "warranty_events", "warrantied_devices", "instalments_matured", "expiring_lots", "expiring_items", "overdue_customers", "delivery_orders", "active_days", "customer_purchase_days"}
# state at the end of a day: no period means until today
STATE = {"debt_left", "debt_age", "stock", "stock_big", "stock_value"}
STATE |= INSTALMENTS | EXPIRY | PRICES | {"instalments_matured"}
NON_NEGATIVE = {"revenue", "avg_order_value", "avg_customer_pays", "avg_unit_revenue"}
ZERO_CHECKED = {"revenue", "qty", "order_count", "gross_profit"}
NAMED_FIELDS = {"item", "item_group", "customer", "customer_group", "staff", "channel"}
HAVING = {"eq": lambda a, b: a == b, "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b,
          "lte": lambda a, b: a <= b}


def round_half_up(x: float, nd: int = 0) -> int | float:
    r = Decimal(repr(round(float(x), 9))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return int(r) if nd == 0 else float(r)


class _Ctx:
    def __init__(self, sem: Semantic, names: NameIndex, as_of: dt.date, cal, trace=None):
        self.sem, self.names, self.as_of, self.cal, self.trace = sem, names, as_of, cal, trace

    def rows(self, sql: str, params: list) -> list:
        return run(self.sem, Query(sql, params), trace=self.trace)


# ---- values -------------------------------------------------------------------------------------------------------


def _span(c: _Ctx, rng, m: str):
    if m == "new_members":
        # A complete catalog's registration population has no purchase span.
        # Source availability is checked separately; SQL caps dates at as-of.
        return
    s, e = rng
    lo, hi = c.sem.data_min, c.sem.data_end
    event_relation = {"warranty_events":"warranty_events", "price_effect":"price_history", "price_change_date":"price_history"}.get(m)
    if m == "warranty_rate" and not c.sem.profile.get("ticket_ledger"): event_relation="warranty_events"
    if m in EXPIRY: event_relation = "lots"
    if event_relation:
        date_col = "received_date" if event_relation == "lots" else "effective_at" if event_relation == "price_history" else "d"
        first,last = c.rows(f"SELECT min({date_col}), max({date_col}) FROM {event_relation}", [])[0]
        lo = min(x for x in (lo,first) if x is not None) if lo or first else None
        hi = max(x for x in (hi,last) if x is not None) if hi or last else None
    if m == "delivery_batches":
        first, last = c.rows("SELECT min(d), max(d) FROM deliveries", [])[0]
        lo = min(x for x in (lo, first) if x is not None) if lo or first else None
        hi = max(x for x in (hi, last) if x is not None) if hi or last else None
    if m in IMPORT:  # imports are dated by their own slips; the data end still counts as covered
        lo, last = c.rows("SELECT min(d), max(d) FROM imports", [])[0]
        if lo is None:
            raise ExecError("shop has no dated imports")
        hi = max(hi, last) if hi else last
    if lo is None or hi is None:
        raise ExecError("shop has no dated orders")
    hi = min(hi, c.as_of)  # records after today have not happened yet
    if e < lo or (s is not None and s > hi):
        raise Unanswerable(f"period {s}..{e} outside data range {lo}..{hi}")


def _rng(c: _Ctx, spec: dict, period=None):
    p = period or spec.get("period")
    if p is None and spec["measure"] in STATE:
        p = {"kind": "until", "date": c.as_of.isoformat()}
    if p is None:
        raise ExecError("period required")
    return P.resolve(p, c.as_of, c.cal)


def _not_null(m: str, v, args=None):
    if m == 'delivered_qty' and v is not None and not Decimal(str(v)).is_finite():
        raise ExecError('physical delivery quantity overflow: result is not finite')
    if v is None:
        if m == "qty":
            if (args or {}).get("unit"):
                raise ExecError("qty args.unit target conversion is unproven: selected lines need recorded base quantities and per-item target factors. "
                                "args.unit converts the selected scope; args.base_unit selects a base-unit cohort only when the original question requests it. Do not change item scope or invent factors.")
            raise ExecError("selected sale lines lack proven base quantities or source-to-base conversion; do not invent a factor or change item scope")
        if m == "import_qty":
            raise ExecError("import lines in a unit with no conversion to the asked unit")
        if m == "avg_import_price":
            raise ExecError("no import quantity to average over")
        if m == "debt_age":
            raise ExecError("no open debt")
        if m in {"stock", "stock_value"}:
            raise ExecError("stock replay meets a quantity with no unit conversion to the base unit")
        raise ExecError(f"division by zero: no orders for {m}")
    return v if isinstance(v, (dt.date, str)) else float(v)


def _raw(c: _Ctx, m: str, args: dict, where: list, rng, by):
    if m in {"delivery_orders", "expiring_items"} and args.get("_list"):
        q = compile_value(m,args,where,rng,by,c.sem,c.names,c.as_of,trace=c.trace)
        rows = c.rows(q.sql,q.params)
        return _labels(c,"item",[r[0] for r in rows]) if m == "expiring_items" else [r[0] for r in rows]
    if m == "stock_big":
        f = big_factor(args, where, c.sem, c.names, c.trace)
        v = _raw(c, "stock", args, where, rng, by)
        whole = v // f
        return [whole, v - whole * f]
    if m == "avg_order_value":
        rev = _raw(c, "revenue", args, where, rng, by)
        count_where = where
        if c.sem.profile.get("ticket_ledger", False):
            count_where = [*where, {"field": "order_revenue", "op": "gt", "value": 0}]
        n = _raw(c, "order_count", args, count_where, rng, by)
        if by is None:
            if args.get("min_orders") is not None:
                raise ExecError("min_orders needs by")
            if not n:
                raise ExecError("division by zero: no orders in the period")
            return rev / n
        v = {k: x / n[k] for k, x in rev.items() if n.get(k)}
        if args.get("min_orders") is not None:
            v = {k: x for k, x in v.items() if n[k] >= args["min_orders"]}
        return v
    q = compile_value(m, args, where, rng, by, c.sem, c.names, c.as_of, trace=c.trace)
    rows = c.rows(q.sql, q.params)
    if by is None:
        return _not_null(m, rows[0][0], args)
    return {k: _not_null(m, v, args) for k, v in rows}


def _value(c: _Ctx, spec: dict, rng, where=None):
    m, args, by = spec["measure"], dict(spec.get("args") or {}), spec.get("by")
    if spec["type"] == "list" and m in {"expiring_items", "delivery_orders"}: args["_list"] = True
    where = (spec.get("where") or []) if where is None else where
    _span(c, rng, m)
    v = _raw(c, m, args, where, rng, by)
    for x in v.values() if isinstance(v, dict) else [v]:
        if m in NON_NEGATIVE and x < 0:
            raise ExecError(f"{m} is negative ({x:.0f})")
        if m == "cancel_rate" and not 0 <= x <= 100:
            raise ExecError(f"cancel_rate {x} outside 0..100")
    if v == 0 and not by and m in ZERO_CHECKED and any(w["field"] in NAMED_FIELDS for w in where) \
            and _raw(c, m, args, where, (None, c.as_of), None) == 0:
        raise ExecError("filter matches no sales in any period")  # a named filter that never sells is a misread, not a 0
    if args.get("per_day"):  # divide by the matching days of the period, orders or not
        if by:
            raise ExecError("per_day with by is not supported")
        s, e = rng[0] or c.sem.data_min, min(rng[1], c.as_of)
        wd = {int(x) for w in where if w["field"] == "weekday" for x in (w["value"] if w.get("op") == "in" else [w["value"]])}
        days = sum(1 for i in range((e - s).days + 1) if not wd or (s + dt.timedelta(i)).isoweekday() in wd)
        if not days:
            raise ExecError("division by zero: no days in the period")
        v = v / days
    return v


def _fmt_value(spec: dict, v):
    t, m = spec["type"], spec["measure"]
    if t == "date": return v.isoformat() if isinstance(v, dt.date) else str(v)
    if t == "string": return str(v)
    if t == "list" and isinstance(v, list): return v
    if m == "stock_big":
        rem = round_half_up(v[1], 2)
        return [int(v[0]), int(rem) if float(rem).is_integer() else rem]
    if spec.get("_pct") or t == "percent" or m == "cancel_rate":
        return round_half_up(v, 2)
    if t == "boolean":
        return bool(v)
    if m in MONEY:
        return round_half_up(v, 0)
    if m in COUNTS and not (spec.get("args") or {}).get("per_day"):
        return round_half_up(v, 0)
    return int(v) if float(v).is_integer() else round_half_up(v, 2)


# ---- grouping -----------------------------------------------------------------------------------------------------


def _sort(items: dict, order="desc") -> list:
    """Rank by value, ties by key ascending (rulebook §9)."""
    sgn = -1 if order == "desc" else 1
    # parallel double sums and quotients differ in the last bits: true ties must compare equal
    return sorted(items.items(), key=lambda kv: (sgn * round(kv[1], 6), str(kv[0])))


def _having(vals: dict, h) -> dict:
    if not isinstance(h, dict) or h.get("op", "eq") not in HAVING or isinstance(h.get("value"), bool) \
            or not isinstance(h.get("value"), (int, float)):
        raise ExecError(f"bad having {h!r}")
    op = HAVING[h.get("op", "eq")]
    return {k: v for k, v in vals.items() if op(v, h["value"])}


def _universe(c: _Ctx, spec: dict, v: dict, rng) -> dict:
    """Zero-fill by=item values over the items sold before the period (args.sold_before) or the whole catalogue."""
    if spec["by"] != "item":
        return v
    if (spec.get("args") or {}).get("sold_before"):
        if rng[0] is None:
            raise ExecError("sold_before needs a period with a start")
        sql = "SELECT DISTINCT ik FROM lines WHERE counted AND NOT service AND ik IS NOT NULL AND d < ? AND d <= ?"
        params = [rng[0], c.as_of]
    else:
        sql = "SELECT ik FROM item_labels WHERE ik NOT IN (SELECT ik FROM lines WHERE service AND ik IS NOT NULL)"
        params = []
    for w in spec.get("where") or []:
        if w["field"] not in LINE_FIELDS:
            continue
        cond, ps = _cond(w, c.names)
        if w["field"] == "item":
            sql += f" AND ({cond})"
        elif w["field"] == "size" and c.names.size_basis == "cafe_suffix":
            sql += (f" AND ik IN (SELECT ik FROM lines WHERE {cond} UNION SELECT ik FROM item_labels "
                    f"WHERE {cond.replace('item_name', 'label')})")
            params.extend(ps)
        elif w["field"] in ATTR_FIELDS:
            sql += f" AND ({cond})"
        else:
            sql += f" AND ik IN (SELECT ik FROM lines WHERE {cond})"
        params.extend(ps)
    keys = c.rows(sql, params)
    return {k: v.get(k, 0.0) for (k,) in keys}


def _labels(c: _Ctx, by: str, keys: list) -> list:
    if not keys:
        return []
    qs = ", ".join("?" * len(keys))
    if by in {"item", "customer"}:
        tbl, col = ("item_labels", "ik") if by == "item" else ("cust_labels", "ckey")
        lab = dict(c.rows(f"SELECT {col}, label FROM {tbl} WHERE {col} IN ({qs})", list(keys)))
        if by == "item":  # items only ever imported have no catalogue label
            for k, n in c.rows(f"SELECT ik, any_value(item_name) FROM imports WHERE ik IN ({qs}) GROUP BY ik", list(keys)):
                lab.setdefault(k, n)
        return [lab.get(k) or k for k in keys]
    if by == "hour":
        return [int(k) for k in keys]
    if by == "payment_method":  # the most frequent raw spelling of the class
        best = {}
        for k, raw, n in sorted(c.rows(f"SELECT pmc, payment_method, count(*) FROM orders WHERE pmc IN ({qs}) "
                                       "AND payment_method IS NOT NULL GROUP BY 1, 2", list(keys)), key=lambda r: (r[0], -r[2], r[1])):
            best.setdefault(k, raw)
        return [best.get(k, k) for k in keys]
    return list(keys)


def _group_out(c: _Ctx, spec: dict, v: dict):
    by, pick, t = spec["by"], spec.get("pick") or {}, spec["type"]
    if pick.get("output") == "count":
        return len(v)
    ranked = _sort(v, pick.get("order", "desc"))
    k = pick.get("k", 1 if t in {"string", "date", "number", "percent"} else len(ranked))
    ranked = ranked[:k]
    if not ranked:
        raise ExecError("empty group result")
    out = pick.get("output") or {"table": "table", "list": "key", "number": "value", "percent": "value"}.get(t, "key")
    if out == "key":
        keys = _labels(c, by, [x for x, _ in ranked])
        return keys if t == "list" or k > 1 else keys[0]
    if out == "value":
        vals = [_fmt_value({**spec, "type": "number" if t != "percent" else t}, x) for _, x in ranked]
        return vals if t == "list" or k > 1 else vals[0]
    ft = {**spec, "type": "number"}
    labels = _labels(c, by, [x for x, _ in ranked])
    return {"columns": [by, spec["measure"]], "rows": [[lb, _fmt_value(ft, y)] for lb, (_, y) in zip(labels, ranked)]}


# ---- compare ------------------------------------------------------------------------------------------------------


def _base_rng(c: _Ctx, spec: dict, cmp: dict):
    vs = cmp.get("vs", "previous")
    if vs == "previous":
        return P.previous(spec["period"], c.as_of, c.cal)
    if vs == "same_period_last_year":
        return P.last_year(spec["period"], c.as_of, c.cal)
    return P.resolve(vs, c.as_of, c.cal)


def _compare(c: _Ctx, spec: dict, cmp: dict, rng):
    if spec.get("by"):
        return _compare_by(c, spec, cmp, rng)
    kind = cmp["kind"]
    cur = _value(c, spec, rng)
    if kind in {"pct_change", "diff"}:
        if kind == "diff" and "other" in cmp:
            other = cmp["other"]
            available(c.sem, other["measure"], other.get("where") or [], None)
            base = _value(c, other, _rng(c, other))
        else:
            base = _value(c, spec, _base_rng(c, spec, cmp))
        if kind == "diff":
            return _fmt_value(spec, cur - base)
        if not base:
            raise ExecError("division by zero: base period value is 0")
        return round_half_up((cur - base) * 100 / base, 2)
    if kind == "pct_vs":
        replacements = cmp["where"]
        fields = {w["field"] for w in replacements}
        base_where = [w for w in spec.get("where") or [] if w["field"] not in fields] + replacements
        available(c.sem, spec["measure"], base_where, None)
        base = _value(c, spec, rng, base_where)
        if not base:
            raise ExecError("division by zero: base filter value is 0")
        return round_half_up((cur - base) * 100 / base, 2)
    if kind == "gt":
        other = cmp["other"]
        available(c.sem, other["measure"], other.get("where") or [], None)
        return cur > _value(c, other, _rng(c, other))
    if kind == "share":
        den = _value(c, spec, rng, cmp.get("denom_where") or [])
        if not den:
            raise ExecError("division by zero: share of a 0 total")
        return round_half_up(cur * 100 / den, 2)
    raise ExecError(f"compare {kind} is not supported")


def _compare_by(c: _Ctx, spec: dict, cmp: dict, rng):
    """Compared value per group; a group missing in the base counts 0 there, a zero base gives no value."""
    kind = cmp["kind"]
    if kind not in {"pct_change", "diff", "share"}:
        raise ExecError(f"compare {kind} with by is not supported")
    if kind == "share" and not cmp.get("denom_where"):
        raise ExecError("share per group needs denom_where; compare.share is a within-group measure ratio requiring nonempty denominator filters"
                        + ("; for the percentage of groups meeting having, omit compare and use type=percent with pick.output=share"
                           if spec.get("having") else ""))  # without it every group's share of itself is 100
    if (spec.get("pick") or {}).get("output") in {"count", "share"}:
        raise ExecError("pick count/share of a compared value is ambiguous")
    cur = _value(c, spec, rng)
    if kind in {"pct_change", "diff"}:
        base = _value(c, spec, _base_rng(c, spec, cmp))
    else:
        base = _value(c, spec, rng, cmp.get("denom_where") or [])
    if kind == "diff":
        v = {k: cur.get(k, 0.0) - base.get(k, 0.0) for k in cur.keys() | base.keys()}
    elif kind == "share":
        v = {k: x * 100 / base[k] for k, x in cur.items() if base.get(k)}
    else:
        v = {k: (cur.get(k, 0.0) - b) * 100 / b for k, b in base.items() if b}
    if not v:
        raise ExecError("compare by: no group has a base value")
    if h := spec.get("having"):
        v = _having(v, h)
    return _group_out(c, {**spec, "_pct": kind != "diff"}, v)


# ---- plan ---------------------------------------------------------------------------------------------------------


def _leaf(c: _Ctx, spec: dict):
    available(c.sem, spec["measure"], spec.get("where") or [], spec.get("by"), spec.get("args"))
    cmp = spec.get("compare")
    if cmp and cmp["kind"] == "trend":
        spans = [_rng(c, spec, p) for p in cmp["periods"]]
        if any(start is not None and start > end for start, end in spans):
            raise ExecError("trend period has a reversed range: start is after end")
        if any(a[0] is None or b[0] is None or a[1] >= b[0] for a, b in zip(spans, spans[1:])):
            raise ExecError("trend periods must be chronological and non-overlapping")
        values = [_value(c, spec, span) for span in spans]
        return all(b > a if cmp["direction"] == "increasing" else b < a for a, b in zip(values, values[1:]))
    rng = _rng(c, spec)
    if cmp:
        if spec["measure"] == "stock_big":
            raise ExecError("stock_big cannot be compared")
        return _compare(c, spec, cmp, rng)
    v = _value(c, spec, rng)
    if not spec.get("by"):
        return _fmt_value(spec, v)
    h = spec.get("having")
    share = (spec.get("pick") or {}).get("output") == "share"
    if (h and not share) or (spec.get("args") or {}).get("sold_before"):  # share: only groups with a row, no zero-fill
        v = _universe(c, spec, v, rng)
    if share:  # percent of the groups with a row in the period that meet `having`
        if not v:
            raise ExecError("share of no groups")
        return round_half_up(len(_having(v, h)) * 100 / len(v), 2)
    if h:
        v = _having(v, h)
    return _group_out(c, spec, v)


def _top(c: _Ctx, spec: dict) -> dict:
    if spec["type"] == "unanswerable":
        raise Unanswerable(spec.get("reason") or "")
    if spec["type"] == "unsupported":
        raise ExecError("part of the plan is unsupported")
    if "items" in spec:
        return {"type": "list", "answer": [_top(c, s)["answer"] for s in spec["items"]]}
    ans = _leaf(c, spec)
    t = spec["type"]
    if t == "table" and not isinstance(ans, dict):
        raise ExecError("a table answer needs by and no pick")
    if t == "string" and spec.get("by") in {"day", "week", "month"} and (spec.get("pick") or {}).get("output", "key") == "key" \
            and not spec.get("compare"):
        t = "date"  # a picked day/week/month is a date answer
    return {"type": t, "answer": ans}


def evaluate(plan: dict, sem: Semantic, names: NameIndex, as_of: str, cal, trace: list | None = None) -> dict:
    validate(plan)
    if plan["type"] == "unsupported":
        return {"type": "unsupported", "reason": plan.get("reason") or ""}
    c = _Ctx(sem, names, P._date(as_of), cal, trace)
    try:
        res = _top(c, plan)
    except Unanswerable as e:
        res = {"type": "unanswerable", "answer": str(e)}
    out, err = coerce_answer(res["type"], res["answer"])
    if err:
        raise ExecError(f"answer does not fit type {res['type']}: {err}")
    return out
