"""Order cohorts selected by recorded terms, independently of debt balances."""
from src.plan.compiler import ExecError, LINE_FIELDS, _cond, _need, _select, run
from src.plan.semantic import _pm


TERM_FIELDS = frozenset({"due_date", "days_overdue"})
ORDER_GROUPS = frozenset({None, "day", "week", "month", "order", "customer", "customer_group",
                          "staff", "payment_method", "channel", "shift", "hour", "table"})
ORDER_FIELDS = frozenset({"customer", "customer_group", "walk_in", "staff", "payment_method", "channel",
                          "shift", "table", "weekday", "status", "order_revenue"}) | LINE_FIELDS | TERM_FIELDS


def is_order_terms_count(measure, where):
    fields = {w["field"] for w in where}
    return measure == "order_count" and bool(fields & TERM_FIELDS) and "debt_age" not in fields


def _logical_credit(sem, predicate):
    if predicate["field"] != "payment_method" or "payment_method" in sem.profile.get("fields", []):
        return False
    op = predicate.get("op", "eq")
    values = predicate["value"] if op == "in" else [predicate["value"]]
    return op in {"eq", "in"} and bool(values) and all(_pm(value) == "debt" for value in values)


def available_order_terms(sem, where, by):
    fields = {w["field"] for w in where}
    if not fields & TERM_FIELDS or fields - ORDER_FIELDS or by not in ORDER_GROUPS:
        raise ExecError("order terms count supports due predicates with order grouping and recorded order/item filters")
    for error in sem.profile.get("source_errors", []):
        if error.get("critical") or "order_count" in error.get("measures", []) or fields & set(error.get("fields", [])):
            raise ExecError(f"order terms source {error.get('source')} unreadable: {error.get('error')}")
    _need(sem, "due_date")
    for predicate in where:
        if not _logical_credit(sem, predicate):
            _need(sem, predicate["field"])
    if by is not None:
        _need(sem, "shift" if by == "hour" else None if by in {"day", "week", "month", "order"} else by)


def compile_order_terms_count(args, where, rng, by, sem, names, as_of, trace=None):
    available_order_terms(sem, where, by)
    start, end = rng
    conditions = [("d <= ?", [min(end, as_of)])]
    if start is not None:
        conditions.append(("d >= ?", [start]))
    statuses = [w for w in where if w["field"] == "status"]
    conditions += [_cond(w, names) for w in statuses] if statuses else [("counted", [])]
    line_conditions = []
    logical_credit = False
    for predicate in where:
        if predicate["field"] == "status":
            continue
        if _logical_credit(sem, predicate):
            logical_credit = True
        elif predicate["field"] in LINE_FIELDS:
            line_conditions.append(_cond(predicate, names))
        else:
            conditions.append(_cond(predicate, names))
    if line_conditions:
        sql = " AND ".join(f"({text})" for text, _ in line_conditions)
        conditions.append((f"order_id IN (SELECT order_id FROM lines WHERE {sql})",
                           [param for _, params in line_conditions for param in params]))
    source = "(SELECT o.*, t.due_date, date_diff('day', t.due_date, CAST(? AS DATE)) AS days_overdue FROM orders o LEFT JOIN order_terms t USING(order_id))"
    if logical_credit:
        # Credit status is an explicit semantic fact from payment class or the
        # declared terms ledger. Receipt existence never establishes it.
        unknown = _select("count(*)", source, conditions + [("debt IS NULL", [])], None, [as_of])
        if run(sem, unknown, trace=trace)[0][0]:
            raise ExecError("credit/debt status is unknown for orders in the requested term cohort")
        conditions.append(("debt IS TRUE", []))
    return _select("count(DISTINCT order_id)", source, conditions, by, [as_of])
