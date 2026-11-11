"""Plan language validation (src/plan/dsl.md). `validate` raises PlanError with a one-line message the LLM can act on."""
import datetime as dt
import math
import re
from copy import deepcopy

TYPES = {"number", "percent", "date", "string", "list", "table", "boolean", "unanswerable", "unsupported"}
MEASURES = {
    "delivered_qty",
    "revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty", "gross_profit",
    "net_profit", "unit_price", "import_total", "avg_import_price", "import_qty", "debt_left", "debt_added",
    "debt_collected", "debt_age", "stock", "stock_big", "stock_value", "delivery_batches", "price_effect",
    "active_days", "import_count", "cash_in", "voucher_total", "points_total", "ship_total", "new_members",
    "customer_purchase_days", "avg_customer_pays", "avg_unit_revenue",
    "warranty_rate", "plate_count", "repeat_plates", "commission", "tradein_total", "customer_pays", "overdue_customers",
    "instalments_due", "instalments_left", "instalments_overdue", "instalments_matured", "warrantied_devices", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry", "delivery_orders", "price_change_date", "warranty_events",
}
ENABLED_MEASURES = {"revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty",
                    "gross_profit", "debt_left", "debt_added", "debt_collected", "debt_age", "import_total", "avg_import_price",
                    "import_qty", "import_count", "stock", "stock_big", "stock_value", "unit_price", "delivery_batches"}
FIELDS = {"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "shift",
          "size", "order_revenue", "table", "supplier", "status", "weekday", "rx", "ingredient", "brand",
          "warranty", "model", "plate", "job", "tradein", "model_line", "debt_age", "due_date", "days_overdue"}
OPS = {"eq", "in", "gt", "gte", "lt", "lte"}
BY = {"day", "week", "month", "item", "item_group", "customer", "customer_group", "staff", "payment_method", "channel",
      "shift", "table", "supplier", "order", "hour", "model", "plate", "brand", "model_line", "ingredient", "size", "debt_age_bucket", "job"}
PERIOD_KEYS = {  # kind -> required keys
    "day": {"date"}, "range": {"from", "to"}, "month": {"month"}, "quarter": {"q"}, "year": {"year"}, "today": set(),
    "yesterday": set(), "this_week": set(), "last_week": set(), "this_month": set(), "last_month": set(),
    "last_n_days": {"n"}, "ytd": set(), "tet": {"year"}, "until": {"date"}, "all": set(),
}
COMPARE = {"pct_change", "diff", "share", "pct_vs", "trend", "gt"}
MVP_COMPARE = COMPARE  # historical export used by oracle/example capability filters

# Shared catalogue for runtime validation and constrained decoding. Future approved
# selectors are reserved here; MEASURE_ARGS enables them only when implemented.
CORE_ARG_KEYS = frozenset({"status", "base_unit", "unit", "sold_before", "per_day", "min_orders", "agg"})
ARG_PROPERTIES = {
    "status": {"type": "string", "enum": ["completed", "cancelled", "returned", "shipping"]},
    "base_unit": {"type": "string", "minLength": 1},
    "unit": {"type": "string", "minLength": 1},
    "sold_before": {"type": "boolean"}, "per_day": {"type": "boolean"},
    "min_orders": {"type": "integer", "minimum": 1},
    "agg": {"type": "string", "enum": ["max", "min"]},
    "age_buckets": {"type": "array", "minItems": 1, "maxItems": 32, "uniqueItems": True,
                    "items": {"type": "integer", "minimum": 0}},
    "date": {"type": "string", "format": "date"},
    "n": {"type": "integer", "minimum": 1, "maximum": 100},
    "target_price": {"type": "number", "minimum": 0},
    "direction": {"type": "string", "enum": ["increase", "decrease", "any"]},
    "occurrence": {"type": "string", "enum": ["first", "last"]},
    "min_batches": {"type": "integer", "minimum": 1},
}
_GLOBAL_ARGS = frozenset({"sold_before", "per_day"})
MEASURE_ARGS = {m: _GLOBAL_ARGS for m in MEASURES}
MEASURE_ARGS.update({"status_count": _GLOBAL_ARGS | {"status"}, "qty": _GLOBAL_ARGS | {"base_unit"},
                     "import_qty": _GLOBAL_ARGS | {"unit"}, "stock_big": _GLOBAL_ARGS | {"unit"},
                     "avg_import_price": _GLOBAL_ARGS | {"unit"}, "stock": _GLOBAL_ARGS | {"base_unit"},
                     "avg_order_value": _GLOBAL_ARGS | {"min_orders"},
                     "debt_left": _GLOBAL_ARGS | {"age_buckets"},
                     "debt_age": _GLOBAL_ARGS | {"agg", "age_buckets"},
                     "unit_price": frozenset(), "delivery_batches": frozenset()})

MEASURE_ARGS["qty"] |= {"unit"}
for _m in ("expiring_value", "expiring_lots", "expiring_items"):
    MEASURE_ARGS[_m] = frozenset({"n"})
MEASURE_ARGS["price_effect"] = frozenset({"date", "target_price", "n"})
MEASURE_ARGS["price_change_date"] = frozenset({"date", "target_price", "direction", "occurrence"})
MEASURE_ARGS["delivery_orders"] = frozenset({"min_batches"})
MEASURE_ARGS["delivered_qty"] = frozenset({"unit"})
for _m in ("nearest_expiry", "net_profit", "repeat_plates", "warranty_events", "warranty_rate", "instalments_matured", "warrantied_devices"):
    MEASURE_ARGS[_m] = frozenset()
MEASURE_ARGS["customer_purchase_days"] = frozenset()
MEASURE_ARGS["new_members"] = frozenset()
for _m in ("avg_customer_pays", "avg_unit_revenue"):
    MEASURE_ARGS[_m] = frozenset()

# Endpoint balances/ages and pooled ratios are not sums of daily observations.
PER_DAY_INCOMPATIBLE = frozenset({"stock", "stock_big", "stock_value", "debt_left", "debt_age",
    "instalments_due", "instalments_left", "instalments_overdue", "overdue_customers",
    "avg_order_value", "avg_import_price", "cancel_rate"})
for _m in PER_DAY_INCOMPATIBLE:
    MEASURE_ARGS[_m] -= {"per_day"}


def argument_properties(measure: str) -> dict:
    """Per-measure argument contract shared by runtime and decoding schemas."""
    properties = {key: deepcopy(ARG_PROPERTIES[key]) for key in MEASURE_ARGS[measure]}
    if measure in {"expiring_value", "expiring_lots", "expiring_items"}:
        # Date arithmetic checks the requested endpoint; price-effect keeps its own cap.
        properties["n"].pop("maximum", None)
    return properties


class PlanError(ValueError):
    pass


def _req(cond, msg):
    if not cond:
        raise PlanError(msg)


def _in(x, allowed):
    return isinstance(x, str) and x in allowed


def validate_period(p):
    _req(isinstance(p, dict) and _in(p.get("kind"), PERIOD_KEYS), f"bad period {p!r}")
    miss = PERIOD_KEYS[p["kind"]] - p.keys()
    _req(not miss, f"period {p['kind']} misses {sorted(miss)}")
    kind = p["kind"]
    integer = lambda value: isinstance(value, int) and not isinstance(value, bool)
    year = p.get("year")
    if year is not None:
        _req(integer(year) and 1 <= year <= 9999, "period year needs an integer in 1..9999")
    if kind in {"day", "range", "until"}:
        keys = ("from", "to") if kind == "range" else ("date",)
        dates = []
        for key in keys:
            try:
                _req(isinstance(p[key], str), f"period {key} needs an ISO date")
                dates.append(dt.date.fromisoformat(p[key]))
            except (TypeError, ValueError):
                raise PlanError(f"period {key} needs a valid ISO date") from None
        _req(kind != "range" or dates[0] <= dates[-1], "period range starts after it ends")
    elif kind == "last_n_days":
        _req(integer(p["n"]) and p["n"] >= 1, "last_n_days needs a positive integer n")
    elif kind == "month":
        month = p["month"]
        match = re.fullmatch(r"(\d{4})-(\d{1,2})", month) if isinstance(month, str) else None
        if match:
            explicit_year, number = map(int, match.groups())
            _req(1 <= explicit_year <= 9999 and 1 <= number <= 12, "period month is invalid")
            _req(year is None or year == explicit_year, "period month and year conflict")
        else:
            _req(integer(month) or isinstance(month, str) and month.isdecimal(), "period month needs 1..12 or YYYY-MM")
            _req(1 <= int(month) <= 12, "period month needs 1..12")
    elif kind == "quarter":
        _req(integer(p["q"]) and 1 <= p["q"] <= 4, "period quarter needs 1..4")
    elif kind in {"year", "tet"}:
        _req(integer(year) and 1 <= year <= 9999, "period year needs an integer in 1..9999")


def _where(where, fields=None):
    _req(where is None or isinstance(where, list), "where must be a list")
    for w in where or []:
        _req(isinstance(w, dict) and _in(w.get("field"), FIELDS) and _in(w.get("op", "eq"), OPS) and "value" in w, f"bad where {w!r}")
        _req(w.get("op", "eq") != "in" or isinstance(w["value"], list), "op in needs a list")
        f, v, op = w["field"], w["value"], w.get("op", "eq")
        _req(fields is None or f in fields, f"field {f} is not available for this rulebook")
        if f in {"debt_age", "days_overdue", "order_revenue"}:
            _req(op != "in" and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v), f"{f} needs a finite number")
        if f == "due_date":
            try:
                _req(op != "in" and isinstance(v, str), "due_date needs one ISO date")
                _req(dt.date.fromisoformat(v).isoformat() == v, "due_date needs YYYY-MM-DD")
            except (TypeError, ValueError):
                raise PlanError("due_date needs one ISO date") from None
        if f == "rx":
            _req(op in {"eq", "in"} and all(isinstance(x, bool) for x in (v if op == "in" else [v])), "rx needs boolean values")


def _args(plan):
    args, m = plan.get("args", {}), plan["measure"]
    _req(not (args.keys() - MEASURE_ARGS[m]), f"{m} unknown args {sorted(args.keys() - MEASURE_ARGS[m])}")
    properties = argument_properties(m)
    for k, v in args.items():
        s = properties[k]
        t = s["type"]
        valid = ((t == "boolean" and isinstance(v, bool)) or
                 (t == "integer" and isinstance(v, int) and not isinstance(v, bool)) or
                 (t == "number" and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)) or
                 (t == "string" and isinstance(v, str) and bool(v.strip())) or
                 (t == "array" and isinstance(v, list)))
        _req(valid, f"bad args.{k}")
        _req("enum" not in s or v in s["enum"], f"bad args.{k}")
        _req("minimum" not in s or v >= s["minimum"], f"bad args.{k}")
        _req("maximum" not in s or v <= s["maximum"], f"bad args.{k}")
    edges = args.get("age_buckets")
    if edges is not None:
        _req(1 <= len(edges) <= 32 and all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in edges)
             and edges[0] == 0 and all(a < b for a, b in zip(edges, edges[1:])),
             "age_buckets needs 1..32 strictly increasing nonnegative integer edges starting at 0")
        _req(plan.get("by") == "debt_age_bucket", "age_buckets needs by debt_age_bucket")
    if plan.get("by") == "debt_age_bucket":
        _req(m in {"debt_left", "debt_age"} and edges is not None, "debt_age_bucket needs debt state and explicit age_buckets")
    debt_fields = {w["field"] for w in (plan.get("where") or [])} & {"debt_age", "due_date", "days_overdue"}
    order_terms = m == "order_count" and "debt_age" not in debt_fields
    _req(not debt_fields or m in {"debt_left", "debt_age"} or order_terms,
         "debt predicates require a debt state measure, except recorded order terms on order_count")


def validate(plan: dict, enabled: set[str] | None = None, comparisons: set[str] | None = None,
             fields: set[str] | None = None) -> dict:
    _req(isinstance(plan, dict), "plan must be an object")
    _req(_in(plan.get("type"), TYPES), f"bad type {plan.get('type')!r}")
    if plan["type"] in {"unanswerable", "unsupported"}:
        return plan
    if "items" in plan:
        _req(plan["type"] == "list" and isinstance(plan["items"], list) and plan["items"], "bad list-of-plans")
        for s in plan["items"]:
            validate(s, enabled, comparisons, fields)
        return plan
    _req(_in(plan.get("measure"), MEASURES), f"unknown measure {plan.get('measure')!r}")
    _req(enabled is None or plan["measure"] in enabled, f"measure {plan['measure']} is not available for this shop")
    _req(isinstance(plan.get("args", {}), dict), "args must be an object")
    _where(plan.get("where"), fields)
    _args(plan)
    _req(plan.get("by") is None or isinstance(plan["by"], str), "$.by must be a grouping string or null")
    if fields is not None:
        group_field = "debt_age" if plan.get("by") == "debt_age_bucket" else plan.get("by")
        used = {w["field"] for w in (plan.get("where") or [])} | ({group_field} if group_field in FIELDS else set())
        _req(used <= fields, f"fields {sorted(used - fields)} are not available for this rulebook")
    if plan.get("period") is not None:
        validate_period(plan["period"])
    _req(plan.get("by") is None or _in(plan["by"], BY), f"bad by {plan.get('by')!r}")
    having = plan.get("having")
    if having is not None:
        _req(isinstance(having, dict) and _in(having.get("op"), OPS - {"in"})
             and isinstance(having.get("value"), (int, float)) and not isinstance(having.get("value"), bool)
             and math.isfinite(having["value"]), "having needs a recognized comparison and finite numeric value")
        _req(plan.get("by") is not None, "having needs by")
    pk = plan.get("pick")
    if pk is not None:
        _req(isinstance(pk, dict) and _in(pk.get("order", "desc"), {"desc", "asc"}) and _in(pk.get("output", "key"), {"key", "value", "table", "count", "share"})
             and isinstance(pk.get("k", 1), int) and pk.get("k", 1) >= 1, f"bad pick {pk!r}")
        _req(plan.get("by"), "pick needs by")
        _req(pk.get("output") != "share" or plan.get("having"), "pick share needs having")
    t, by, pick = plan["type"], plan.get("by"), pk or {}
    out = pick.get("output")
    if t == "table":
        _req(by is not None and out in {None, "table"}, "table output needs by and table pick output")
    if out == "table":
        _req(t == "table", "pick table needs type table")
    if out == "count":
        _req(t == "number", "pick count needs type number")
    if out == "share":
        _req(t == "percent", "pick share needs type percent")
    if t == "list":
        _req(out in {None, "key", "value"}, "list output needs key/value pick output")
    if t in {"number", "percent", "string", "date"} and by and out not in {"count", "share"}:
        _req(pick.get("k", 1) == 1, "scalar output needs pick k=1; use list for multiple values")
    _req(t != "boolean" or by is None, "boolean output cannot have grouping")
    if by == "hour" and t not in {"list", "table"} and (out == "key" or out is None and t in {"string", "date"}):
        _req(t == "number", "hour key output needs type=number with pick.output=key; preserve the hour selector, measure and filters")
    c = plan.get("compare")
    if c is not None:
        _req(isinstance(c, dict) and _in(c.get("kind"), COMPARE), f"bad compare {c!r}")
        k = c["kind"]
        _req(comparisons is None or k in comparisons, f"compare kind {k} is not available for this rulebook")
        if k in {"trend", "gt", "pct_vs"}:
            _req(not any(plan.get(x) is not None for x in ("by", "pick", "having")), f"compare {k} needs scalar values")
            _req(plan["measure"] != "stock_big", f"compare {k} needs numeric scalar values")
            if plan["measure"] == "import_qty":
                _req(isinstance((plan.get("args") or {}).get("unit"), str) and bool(plan["args"]["unit"].strip()),
                     f"compare {k} of import_qty needs an explicit common args.unit")
        if k == "trend":
            _req(plan["type"] == "boolean" and plan.get("period") is None, "compare trend needs boolean output and no period")
            _req(_in(c.get("direction"), {"increasing", "decreasing"}), "compare trend needs increasing or decreasing direction")
            ps = c.get("periods")
            _req(isinstance(ps, list) and 2 <= len(ps) <= 12, "compare trend needs 2..12 periods")
            for p in ps:
                validate_period(p)
        elif k == "gt":
            _req(plan["type"] == "boolean", "compare gt needs boolean output")
            other = c.get("other")
            _req(isinstance(other, dict), "compare gt needs an other plan")
            _req(_in(other.get("type"), {"number", "percent"}) and "items" not in other
                 and not any(other.get(x) is not None for x in ("by", "pick", "having", "compare")), "compare gt other needs a numeric scalar leaf")
            validate(other, enabled, comparisons, fields)
            _req(other["measure"] == plan["measure"] and (other.get("args") or {}) == (plan.get("args") or {}),
                 "compare gt needs the same measure and args for compatible units")
            if plan["measure"] in {"qty", "stock", "unit_price"}:
                _req((other.get("where") or []) == (plan.get("where") or []), "compare gt quantity/price needs the same item filters")
        elif k == "pct_vs":
            _req(plan["type"] == "percent", "compare pct_vs needs percent output")
            _req(isinstance(c.get("where"), list) and c["where"], "compare pct_vs needs base where")
            _where(c["where"], fields)
        elif k == "share":
            _where(c.get("denom_where"), fields)
        if k == "diff" and "other" in c:
            other = c["other"]
            _req("vs" not in c and plan["type"] == "number" and not any(plan.get(x) for x in ("by", "pick", "having")), "diff.other needs numeric scalar and no vs")
            _req(isinstance(other, dict) and other.get("type") == "number" and not any(other.get(x) for x in ("by", "pick", "having", "compare", "items")), "diff.other needs numeric scalar leaf")
            validate(other, enabled, comparisons, fields)
            _req(plan["measure"] == "import_qty" and other["measure"] == "qty", "diff.other supports import_qty minus qty")
            unit = (plan.get("args") or {}).get("unit")
            _req(bool(unit) and (plan.get("args") or {}) == (other.get("args") or {}) and (plan.get("where") or []) == (other.get("where") or []), "diff.other needs common unit and item scope")
        elif k in {"pct_change", "diff"}:
            v = c.get("vs", "previous")
            _req(isinstance(v, dict) or _in(v, {"previous", "same_period_last_year"}), f"bad vs {v!r}")
            if isinstance(v, dict):
                validate_period(v)
    m, args = plan["measure"], plan.get("args") or {}
    if m == "new_members":
        _req(plan["type"] == "number" and plan.get("period") is not None and not plan.get("where")
             and not args and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             "new_members needs a registration period and scalar number; no filters/args/grouping/comparison")
    if m == "delivered_qty":
        ws = plan.get("where") or []
        _req(plan["type"] == "number" and plan.get("period") is not None and bool(args.get("unit"))
             and len(ws) <= 1 and all(w["field"] == "item" and w.get("op", "eq") == "eq"
                                      and isinstance(w['value'],str) and bool(w['value'].strip()) for w in ws)
             and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             "delivered_qty needs number, original-order period, explicit unit, optional exact item; no grouping/compare")
    if m in {"instalments_matured", "warrantied_devices"}:
        _req(plan["type"] == "number" and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             f"{m} needs number output and no grouping/pick/having/comparison")
        allowed = {"customer"} if m == "instalments_matured" else {"item", "brand", "model_line"}
        _req(all(w["field"] in allowed and w.get("op", "eq") in ({"eq"} if m == "instalments_matured" else {"eq", "in"})
                 for w in plan.get("where") or []), f"{m} unsupported filters")
        period = plan.get("period")
        if m == "instalments_matured":
            _req(period is None or period["kind"] == "until", "instalments_matured needs until or omitted period")
        else:
            _req(period is not None, "warrantied_devices needs a sale period")
    if m in {"price_effect", "price_change_date"}:
        ws = plan.get("where") or []
        _req(len(ws) == 1 and ws[0]["field"] == "item" and ws[0].get("op", "eq") == "eq"
             and plan.get("period") is None and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             f"{m} needs one exact item and no period/grouping/comparison")
        _req(not ({"date", "target_price"} <= args.keys()), "price selector needs date or target_price, not both")
        if m == "price_effect":
            _req("n" in args and bool({"date", "target_price"} & args.keys()) and plan["type"] == "percent", "price_effect needs n, event selector and percent output")
        else:
            _req(plan["type"] == "date", "price_change_date needs date output")
        if "date" in args:
            try: _req(dt.date.fromisoformat(args["date"]).isoformat() == args["date"], "bad args.date")
            except ValueError: raise PlanError("bad args.date") from None
    if m in {"expiring_value", "expiring_lots", "expiring_items"}:
        _req("n" in args, f"{m} needs args.n")
    if m == "nearest_expiry":
        _req(plan["type"] == "date", "nearest_expiry needs date output")
    if m == "delivery_orders":
        _req("min_batches" in args and plan["type"] in {"number", "list"} and not any(plan.get(x) for x in ("by", "pick", "having", "compare")), "delivery_orders needs min_batches and scalar count or list output")
    if plan["measure"] == "unit_price":
        ws = plan.get("where") or []
        _req(plan["type"] == "number" and (plan.get("period") or {}).get("kind") == "day"
             and len(ws) == 1 and ws[0]["field"] == "item" and ws[0].get("op", "eq") == "eq"
             and not plan.get("args") and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             "unit_price needs one item, one day, number output and no grouping/compare/args")
    if plan["measure"] == "delivery_batches":
        _req(plan["type"] == "number" and not plan.get("where") and not plan.get("args")
             and not any(plan.get(x) is not None for x in ("by", "pick", "having", "compare")),
             "delivery_batches supports only an unfiltered scalar batch count")
    return plan
