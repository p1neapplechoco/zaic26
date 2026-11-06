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
                    "import_qty", "import_count", "stock", "stock_big", "stock_value"}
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
MVP_COMPARE = {"pct_change", "diff", "share"}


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


def validate(plan: dict, enabled: set[str] | None = None) -> dict:
    _req(isinstance(plan, dict), "plan must be an object")
    _req(_in(plan.get("type"), TYPES), f"bad type {plan.get('type')!r}")
    if plan["type"] in {"unanswerable", "unsupported"}:
        return plan
    if "items" in plan:
        _req(plan["type"] == "list" and isinstance(plan["items"], list) and plan["items"], "bad list-of-plans")
        for s in plan["items"]:
            validate(s, enabled)
        return plan
    _req(_in(plan.get("measure"), MEASURES), f"unknown measure {plan.get('measure')!r}")
    _req(enabled is None or plan["measure"] in enabled, f"measure {plan['measure']} is not available for this shop")
    _req(isinstance(plan.get("args", {}), dict), "args must be an object")
    for w in plan.get("where") or []:
        _req(isinstance(w, dict) and _in(w.get("field"), FIELDS) and _in(w.get("op", "eq"), OPS) and "value" in w, f"bad where {w!r}")
        _req(w.get("op", "eq") != "in" or isinstance(w["value"], list), "op in needs a list")
    if plan.get("period") is not None:
        validate_period(plan["period"])
    _req(plan.get("by") is None or _in(plan["by"], BY), f"bad by {plan.get('by')!r}")
    pk = plan.get("pick")
    if pk is not None:
        _req(isinstance(pk, dict) and _in(pk.get("order", "desc"), {"desc", "asc"}) and _in(pk.get("output", "key"), {"key", "value", "table", "count", "share"})
             and isinstance(pk.get("k", 1), int) and pk.get("k", 1) >= 1, f"bad pick {pk!r}")
        _req(plan.get("by"), "pick needs by")
        _req(pk.get("output") != "share" or plan.get("having"), "pick share needs having")
    c = plan.get("compare")
    if c is not None:
        _req(isinstance(c, dict) and _in(c.get("kind"), COMPARE), f"bad compare {c!r}")
        k = c["kind"]
        _req(k in MVP_COMPARE, f"compare kind {k} is not supported")
        if k in {"pct_change", "diff"}:
            v = c.get("vs", "previous")
            _req(isinstance(v, dict) or _in(v, {"previous", "same_period_last_year"}), f"bad vs {v!r}")
            if isinstance(v, dict):
                validate_period(v)
    return plan
