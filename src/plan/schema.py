"""Plan language validation (src/plan/dsl.md). `validate` raises PlanError with a one-line message the LLM can act on."""

TYPES = {"number", "percent", "date", "string", "list", "table", "boolean", "unanswerable", "unsupported"}
MEASURES = {
    "revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty", "gross_profit",
    "net_profit", "unit_price", "import_total", "avg_import_price", "import_qty", "debt_left", "debt_added",
    "debt_collected", "debt_age", "stock", "stock_big", "stock_value", "delivery_batches", "price_effect",
    "active_days", "import_count", "cash_in", "voucher_total", "points_total", "ship_total", "new_members",
    "warranty_rate", "plate_count", "repeat_plates", "commission", "tradein_total", "customer_pays", "overdue_customers",
    "instalments_due", "instalments_left", "instalments_overdue", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry",
}
ENABLED_MEASURES = {"revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty",
                    "gross_profit", "debt_left", "debt_added", "debt_collected", "debt_age", "import_total", "avg_import_price",
                    "import_qty", "import_count", "stock", "stock_big", "stock_value", "unit_price", "delivery_batches"}
FIELDS = {"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "shift",
          "size", "order_revenue", "table", "area", "supplier", "status", "weekday", "rx", "ingredient", "brand",
          "warranty", "model", "plate", "job", "tradein", "model_line"}
OPS = {"eq", "in", "gt", "gte", "lt", "lte"}
BY = {"day", "week", "month", "item", "item_group", "customer", "customer_group", "staff", "payment_method", "channel",
      "shift", "table", "supplier", "order", "hour", "model", "plate", "brand", "model_line"}
PERIOD_KEYS = {  # kind -> required keys
    "day": {"date"}, "range": {"from", "to"}, "month": {"month"}, "quarter": {"q"}, "year": {"year"}, "today": set(),
    "yesterday": set(), "this_week": set(), "last_week": set(), "this_month": set(), "last_month": set(),
    "last_n_days": {"n"}, "ytd": set(), "tet": {"year"}, "until": {"date"}, "all": set(),
}
COMPARE = {"pct_change", "diff", "share", "pct_vs", "trend", "gt"}
MVP_COMPARE = COMPARE  # historical export used by oracle/example capability filters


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


def _where(where):
    _req(where is None or isinstance(where, list), "where must be a list")
    for w in where or []:
        _req(isinstance(w, dict) and _in(w.get("field"), FIELDS) and _in(w.get("op", "eq"), OPS) and "value" in w, f"bad where {w!r}")
        _req(w.get("op", "eq") != "in" or isinstance(w["value"], list), "op in needs a list")


def validate(plan: dict, enabled: set[str] | None = None, comparisons: set[str] | None = None) -> dict:
    _req(isinstance(plan, dict), "plan must be an object")
    _req(_in(plan.get("type"), TYPES), f"bad type {plan.get('type')!r}")
    if plan["type"] in {"unanswerable", "unsupported"}:
        return plan
    if "items" in plan:
        _req(plan["type"] == "list" and isinstance(plan["items"], list) and plan["items"], "bad list-of-plans")
        for s in plan["items"]:
            validate(s, enabled, comparisons)
        return plan
    _req(_in(plan.get("measure"), MEASURES), f"unknown measure {plan.get('measure')!r}")
    _req(enabled is None or plan["measure"] in enabled, f"measure {plan['measure']} is not available for this shop")
    _req(isinstance(plan.get("args", {}), dict), "args must be an object")
    _where(plan.get("where"))
    if plan.get("period") is not None:
        validate_period(plan["period"])
    _req(plan.get("by") is None or _in(plan["by"], BY), f"bad by {plan.get('by')!r}")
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
            validate(other, enabled, comparisons)
            _req(other["measure"] == plan["measure"] and (other.get("args") or {}) == (plan.get("args") or {}),
                 "compare gt needs the same measure and args for compatible units")
            if plan["measure"] in {"qty", "stock", "unit_price"}:
                _req((other.get("where") or []) == (plan.get("where") or []), "compare gt quantity/price needs the same item filters")
        elif k == "pct_vs":
            _req(plan["type"] == "percent", "compare pct_vs needs percent output")
            _req(isinstance(c.get("where"), list) and c["where"], "compare pct_vs needs base where")
            _where(c["where"])
        elif k == "share":
            _where(c.get("denom_where"))
        if k in {"pct_change", "diff"}:
            v = c.get("vs", "previous")
            _req(isinstance(v, dict) or _in(v, {"previous", "same_period_last_year"}), f"bad vs {v!r}")
            if isinstance(v, dict):
                validate_period(v)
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
