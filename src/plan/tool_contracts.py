"""Compact planner contracts derived from the executable, selected tool surface."""
import json
import re
from pathlib import Path

from src.plan import schema
from src.plan.json_schema import arg_properties, build_plan_json_schema, decoder_ordered_plan, measure_arg_properties, surface_fields, surface_measures

# Retrieval affects detailed examples only. Every enabled operation stays in the
# index with its arguments and limits; an unfamiliar request receives all cards.
_HINTS = {
    "revenue": ("doanh thu", "dthu"), "order_count": ("bao nhieu don", "so don", "luot", "phieu"),
    "avg_order_value": ("trung binh don", "trung binh phieu", "khach sop"),
    "cancel_rate": ("ty le huy",), "status_count": ("huy", "tra lai", "dang giao"),
    "customer_count": ("bao nhieu khach", "so khach"), "qty": ("so luong", "ban duoc", "sl ", "e nhat"),
    "gross_profit": ("lai gop", "loi nhuan gop"), "net_profit": ("lai rong", "loi nhuan rong"),
    "unit_price": ("gia ban",), "import_total": ("tien nhap", "tong nhap"),
    "avg_import_price": ("gia nhap",), "import_qty": ("luong nhap", "nhap bao nhieu"),
    "import_count": ("phieu nhap", "nha cung cap chinh"),
    "debt_left": ("con no", "cong no", "du no"), "debt_added": ("no phat sinh", "no tang"),
    "debt_collected": ("thu no", "no da thu"), "debt_age": ("tuoi no", "no lau"),
    "stock": ("ton kho", "con ton"), "stock_big": ("ton kho", "con ton"),
    "stock_value": ("gia tri ton",), "expiring_value": ("gia tri", "sap het han"),
    "expiring_lots": ("lo", "het han"), "expiring_items": ("mat hang", "het han"),
    "nearest_expiry": ("han gan nhat", "het han som"),
    "delivery_batches": ("dot giao", "chuyen giao"), "delivery_orders": ("giao tu", "nhieu dot", "dot giao"),
    "price_effect": ("hieu ung", "sau khi tang gia"), "price_change_date": ("ngay tang gia", "gia thay doi"),
    "active_days": ("cham chi", "nhan vien", "tho"),
    "customer_purchase_days": ("trung thanh", "ngay mua", "khach"),
    "voucher_total": ("voucher", "phieu giam"), "points_total": ("diem",), "ship_total": ("phi giao", "phi ship"),
    "warranty_rate": ("ty le bao hanh",), "warranty_events": ("luot bao hanh",),
    "plate_count": ("bao nhieu xe", "bien so"), "repeat_plates": ("quay lai", "xe",),
    "commission": ("hoa hong",), "tradein_total": ("thu cu", "doi cu"),
    "customer_pays": ("khach phai tra", "thanh toan"),
    "overdue_customers": ("khach qua han",), "instalments_due": ("den han",),
    "instalments_left": ("tra gop con",), "instalments_overdue": ("qua han",),
}


def _summaries():
    summaries = {}
    for line in Path(__file__).with_name("dsl.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith("| "):
            continue
        cells = line.split("|")
        for measure in cells[1].strip().split(" / "):
            if measure in schema.MEASURES:
                summaries[measure] = cells[2].strip()
    summaries["customer_purchase_days"] = "distinct counted purchase dates per canonical customer; walk-ins excluded"
    return summaries


def tool_cards(enabled, *, extended_tools=False, profile=None):
    """Names/arguments come from the same catalogues used to validate execution."""
    from src.plan.compiler import IMPORT_FIELDS, IMPORT_BY
    from src.plan.compiler_relations import DEPENDENCIES
    summaries = _summaries()
    cards = {}
    for measure in sorted(surface_measures(enabled, profile, extended_tools)):
        arguments = measure_arg_properties(measure, extended_tools)
        example = {"type": "number", "measure": measure, "period": {"kind": "this_month"}}
        output = "numeric; grouped key/value list or table"
        facts = list(DEPENDENCIES.get(measure, [])) or ["dated source rows for " + measure]
        limits = ["readable source facts required"]
        if measure in {"cancel_rate", "warranty_rate"}:
            example["type"] = "percent"
            output = "percent, 2 decimal places; grouped output only where supported"
        if measure == "status_count":
            example["args"] = {"status": "cancelled"}
        if measure == "stock_big":
            example.update(type="list", where=[{"field": "item", "value": "<exact item candidate>"}])
            output = "list [big units, base-unit remainder]"
        if measure in {"stock", "stock_big", "stock_value"}:
            example["period"] = {"kind": "until", "date": "2026-06-01"}
            limits += ["stock sources required; item/item_group filters only; grouping item only; stock_big needs one item and no grouping"]
        if measure.startswith("import_") or measure == "avg_import_price":
            limits += ["import dates; cancelled imports excluded; filters " + "/".join(sorted(IMPORT_FIELDS)) + "; groups " + "/".join(sorted(IMPORT_BY))]
        if measure == "unit_price":
            example.update(where=[{"field": "item", "value": "<exact item candidate>"}], period={"kind": "day", "date": "2026-06-01"})
            limits += ["one exact item and day; number only, no arguments/grouping/comparison"]
            output = "number, sale-line price before discount in base unit"
        if measure == "delivery_batches":
            limits += ["number only; no filters/args/grouping/comparison; period selects delivery dates"]
        if measure == "delivery_orders":
            example["args"] = {"min_batches": 2}
            output = "number or sorted list of order keys"
            limits += ["period selects order cohort; batches through as-of; no grouping/pick/having/comparison"]
        if measure in {"price_effect", "price_change_date"}:
            example.pop("period")
            example.update(type="percent" if measure == "price_effect" else "date",
                           where=[{"field": "item", "value": "<exact item candidate>"}],
                           args={"date": "2026-06-01", **({"n": 7} if measure == "price_effect" else {})})
            output = "percent" if measure == "price_effect" else "date YYYY-MM-DD"
            limits += ["one exact item; no period/grouping/comparison; date OR target_price, never both"]
            if measure == "price_effect":
                facts = ["sale quantities; price history only when resolving target_price"]
                limits += ["n 1..100 and an event selector required; complete before/after windows and nonzero baseline",
                           "explicit date does not need price history; target_price event does"]
            else:
                limits += ["recorded price history required even with explicit date; direction increase/decrease/any, occurrence first/last"]
        if measure in {"expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"}:
            example["period"] = {"kind": "until", "date": "2026-06-01"}
            if measure != "nearest_expiry":
                example["args"] = {"n": 365 if extended_tools else 7}
            else:
                example.update(type="date", where=[{"field": "item", "value": "<exact item candidate>"}])
            output = "date YYYY-MM-DD" if measure == "nearest_expiry" else "number or list of items by nearest expiry" if measure == "expiring_items" else "number"
            if measure == "nearest_expiry":
                limits += ["earliest expiry >= D among positive remaining lots; no upper horizon; item filter only, no grouping; absent lots never mean zero"]
            else:
                limits += ["positive remaining lots with expiry D..D+n inclusive; n positive and date-safe; item filter only, no grouping; absent lots never mean zero"]
            if measure == "expiring_value":
                facts += ["lots.cost"]
        if measure == "net_profit":
            example["period"] = {"kind": "month", "month": "2026-05"}
            limits += ["one calendar month; scalar, no filters/grouping; complete sale costs and readable expenses"]
            facts += ["sale-line costs"]
        if measure == "active_days":
            example.update(by="staff", type="table", pick={"output": "table"})
            limits += ["staff activity includes warranty visits; filters staff/weekday; groups staff/day/week/month only"]
        if measure == "customer_purchase_days":
            example.update(by="customer", type="table", pick={"output": "table"})
            limits += ["requires customer filter or customer grouping; distinct counted purchase dates; excludes walk-ins, cancelled and returned orders"]
        if measure == "repeat_plates":
            limits += ["at least two paying tickets; grouping plate only"]
        if measure in {"warranty_events", "warranty_rate"}:
            limits += ["phone: exact item/brand/model_line only; no grouping; events divided by counted sold-device occurrences for rate; repair: warranty tickets / paying tickets"]
        if measure == "commission":
            facts += ["unique roster-backed staff identity and recorded rate"]
        if measure in {"debt_age", "debt_left"} and extended_tools:
            limits += ["age_buckets needs grouping debt_age_bucket; 1..32 strictly increasing integer edges starting at 0"]
        cards[measure] = {"summary": summaries.get(measure, measure.replace("_", " ")), "arguments": arguments,
                          "output": output, "required_facts": facts, "limits": limits, "example": example}
    return cards


def compact_text(question, enabled, comparisons=None, *, extended_tools=False, fields=None, profile=None, structured_output=False):
    from src.plan.semantic import fold
    cards = tool_cards(enabled, extended_tools=extended_tools, profile=profile)
    normalized = fold(question)
    selected = {m for m in cards if any(hint in normalized for hint in _HINTS.get(m, ())) or m in question}
    if not selected:
        selected = set(cards)
    # Keep special output/source limits in the index too: retrieval must never
    # hide an enabled operation or its restrictions from the planner.
    index = {m: {**{k: v for k, v in c.items() if k not in {"arguments", "example"}}, "args": sorted(c["arguments"])} for m, c in cards.items()}
    allowed_fields = surface_fields(profile, extended_tools)
    if fields is not None:
        allowed_fields &= set(fields)
    comparison_kinds = schema.COMPARE if comparisons is None else schema.COMPARE & set(comparisons)
    syntax_schema = build_plan_json_schema(set(cards), comparisons, extended_tools=extended_tools, fields=fields, profile=profile)
    arguments = arg_properties(extended_tools, set(cards))
    grammar = {
        "by": syntax_schema["$defs"]["aggregate"]["properties"]["by"]["anyOf"][0]["enum"],
        "where": {"fields": sorted(allowed_fields), "ops": sorted(schema.OPS), "default_op": "eq", "in": "value must be a list", "combine": "AND"},
        "period": {kind: sorted(keys) for kind, keys in sorted(schema.PERIOD_KEYS.items())},
        "period_notes": "ISO dates; month YYYY-MM or integer month plus optional year; quarter q plus optional year; range inclusive; relative periods resolved by executor",
        "pick": "by required; order asc/desc, k positive, output key/value/table/count/share; scalar k=1; table needs by and output table; list uses key/value; count needs number; share needs percent and having",
        "having": "by required; {op:eq|gt|gte|lt|lte,value:number}",
        "compare": {k: {"pct_change": "{vs: previous|same_period_last_year|period}: (cur-base)/base*100",
                         "diff": "{vs: previous|same_period_last_year|period}: cur-base" + ("; or {other:numeric leaf}: import_qty minus qty, same args.unit and item scope" if extended_tools else ""),
                         "share": "{denom_where?:filters}: filtered value / denominator *100",
                         "pct_vs": "{where:filters}: same-field filters replace baseline; (cur-base)/base*100; scalar percent",
                         "trend": "{periods:[2..12 chronological nonoverlapping periods],direction:increasing|decreasing}; boolean, no period/group/pick/having; strict monotonic",
                         "gt": "{other:complete numeric leaf}: strict >, boolean; same measure/args; qty/stock/unit_price need same filters; no group/compare in other"}[k] for k in sorted(comparison_kinds)},
        "arguments": arguments,
        "argument_meanings": {k: v for k, v in {
            "per_day": "with weekday filter, divide by all matching calendar weekdays through today, including no-order days; no grouping",
            "sold_before": "qty by item: zero-fill items sold before period",
            "base_unit": "qty filters items by base unit; stock asserts recorded factor-one base unit",
            "unit": "qty/import_qty/stock_big use declared conversion; avg_import_price asserts the recorded native unit",
            "min_orders": "avg_order_value by customer excludes groups below this counted-order minimum",
            "status": "status_count selects this order status", "agg": "debt_age max or min",
            "age_buckets": "strictly increasing edges starting at zero; by debt_age_bucket required",
            "n": "expiry horizon or price-effect before/after window in days; obey per-tool bounds",
            "date": "explicit recorded price event date", "target_price": "recorded price event target",
            "direction": "price-change increase/decrease/any", "occurrence": "price-change first/last",
            "min_batches": "minimum distinct delivered batches per order through as-of"}.items()
            if k in arguments},
        "filter_notes": "weekday 1=Monday..7=Sunday; shift morning 06:00..13:59, afternoon 14:00..21:59; only numeric order_revenue/debt predicates support inequalities; names exact after declared normalization",
        "ordered_answers": '{"type":"list","items":[plan,...]} in question order; recursive; distinct from grouped list',
        "format": "money integer đồng half-up; percent 2dp; dates YYYY-MM-DD; names exactly from source",
    }
    dump = lambda value: json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    examples = {m: {k: cards[m][k] for k in ("arguments", "example")} for m in sorted(selected)}
    if structured_output:
        examples = {m: {**card, "example": decoder_ordered_plan(card["example"], extended_tools=extended_tools)}
                    for m, card in examples.items()}
    encoded_examples = json.dumps(examples, ensure_ascii=False, sort_keys=not structured_output, separators=(",", ":"))
    return "\n\n".join(["# Query plan DSL\nEach measure leaf requires type and measure. Optional args, where, period, by, pick, having, compare. Types number/percent/date/string/list/table/boolean. Use only enabled tools below.",
                           "## Tool index\n" + dump(index), "## Syntax\n" + dump(grammar),
                           "## Tool cards\n" + encoded_examples])
