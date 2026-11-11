"""Semantic and serving JSON schemas from the live DSL catalog.

The frozen core surface supports the source-only control. New capabilities must
publish typed argument properties and opt in through extended_tools.
"""
from copy import deepcopy
import json

from src.plan import schema

CORE_MEASURES = frozenset({"revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty",
    "gross_profit", "debt_left", "debt_added", "debt_collected", "debt_age", "import_total", "avg_import_price",
    "import_qty", "import_count", "stock", "stock_big", "stock_value", "unit_price", "delivery_batches"})
# Executable selectors in v3 compiler 1e98bde, excluding schema placeholders.
CORE_FIELDS = frozenset({"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "shift",
    "size", "order_revenue", "table", "supplier", "status", "weekday"})
CORE_BY = frozenset({"day", "week", "month", "item", "item_group", "customer", "customer_group", "staff", "payment_method", "channel",
    "shift", "table", "supplier", "order", "hour"})
CORE_DEBT = frozenset({"debt_left", "debt_age", "debt_added", "debt_collected"})
CORE_MEASURE_ARGS = {m: frozenset({"sold_before", "per_day"}) for m in CORE_MEASURES}
CORE_MEASURE_ARGS.update({"status_count": frozenset({"sold_before", "per_day", "status"}),
    "qty": frozenset({"sold_before", "per_day", "base_unit"}),
    "import_qty": frozenset({"sold_before", "per_day", "unit"}),
    "stock_big": frozenset({"sold_before", "per_day", "unit"}),
    "avg_import_price": frozenset({"sold_before", "per_day", "unit"}),
    "stock": frozenset({"sold_before", "per_day", "base_unit"}),
    "avg_order_value": frozenset({"sold_before", "per_day", "min_orders"}),
    "debt_age": frozenset({"sold_before", "per_day", "agg"}),
    "unit_price": frozenset(), "delivery_batches": frozenset()})
# Both surfaces obey the runtime measure/argument compatibility contract.
CORE_MEASURE_ARGS = {m: args & schema.MEASURE_ARGS[m] for m, args in CORE_MEASURE_ARGS.items()}
CORE_ARGS = {"status": {"type": "string", "enum": ["completed", "cancelled", "returned", "shipping"]},
    "base_unit": {"type": "string"}, "unit": {"type": "string"}, "sold_before": {"type": "boolean"},
    "per_day": {"type": "boolean"}, "min_orders": {"type": "integer", "minimum": 1},
    "agg": {"type": "string", "enum": ["max", "min"]}}


def surface_fields(profile=None, extended_tools=False):
    fields = set(schema.FIELDS if extended_tools else CORE_FIELDS) - {"area"}
    if not extended_tools and (profile or {}).get("size_basis") != "cafe_suffix":
        fields.discard("size")
    return fields


def surface_measures(enabled, profile=None, extended_tools=False):
    measures = set(enabled) & schema.MEASURES - {"cash_in"}
    delivery_cap = (profile or {}).get('capabilities', {}).get('delivery_lines', {})
    if delivery_cap.get('status') not in {'available','empty'} or not delivery_cap.get('units'):
        measures.discard('delivered_qty')
    if not extended_tools:
        measures &= CORE_MEASURES
        if (profile or {}).get("extended_debt"):
            measures -= CORE_DEBT
    return measures


def arg_properties(extended_tools=False, enabled=None):
    if not extended_tools:
        return deepcopy(CORE_ARGS)
    properties = {}
    for measure in sorted(schema.MEASURES if enabled is None else enabled):
        for key, value in sorted(schema.argument_properties(measure).items()):
            if key not in properties:
                properties[key] = deepcopy(value)
            elif properties[key] != value:
                alternatives = properties[key].get("anyOf", [properties[key]])
                if value not in alternatives:
                    properties[key] = {"anyOf": [*alternatives, deepcopy(value)]}
    return properties


def validate_surface(plan, extended_tools=False, *, profile=None):
    """Enforce the selected surface even when the model is unconstrained."""
    from src.plan.intent import walk_plans
    fields = surface_fields(profile, extended_tools)
    by = schema.BY if extended_tools else CORE_BY
    args = arg_properties(extended_tools)
    for _, leaf in walk_plans(plan):
        measure = leaf.get("measure")
        if measure and measure not in surface_measures(schema.MEASURES, profile, extended_tools):
            raise schema.PlanError("unknown or disabled measure")
        allowed_args = schema.MEASURE_ARGS.get(measure, args.keys()) if extended_tools else CORE_MEASURE_ARGS.get(measure, args.keys())
        if set(leaf.get("args") or {}) - set(allowed_args):
            raise schema.PlanError("unknown or disabled plan arguments")
        if leaf.get("by") is not None and leaf["by"] not in by:
            raise schema.PlanError("unknown or disabled grouping")
        if not extended_tools and (leaf.get("compare") or {}).get("kind") == "diff" and "other" in leaf["compare"]:
            raise schema.PlanError("cross-measure diff needs extended tools")
        scopes = [leaf.get("where") or []]
        scopes += [(leaf.get("compare") or {}).get(key) or [] for key in ("where", "denom_where")]
        if any(w["field"] not in fields for scope in scopes for w in scope):
            raise schema.PlanError("unknown or disabled filter field")


def _obj(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def _ref(name):
    return {"$ref": "#/$defs/" + name}


def _nullable(value):
    return {"anyOf": [value, {"type": "null"}]}


def measure_arg_properties(measure, extended_tools=False):
    """Per-measure bounds come from the runtime catalogue; core stays frozen."""
    if extended_tools:
        return dict(sorted(deepcopy(schema.argument_properties(measure)).items()))
    return {key: deepcopy(value) for key, value in CORE_ARGS.items() if key in CORE_MEASURE_ARGS[measure]}


def _phone_count_contract(measure, fields, profile=None):
    if measure == "new_members":
        return {"properties": {"type": {"const": "number"}, "args": _obj({}),
                               "where": _nullable({"type": "array", "maxItems": 0}), "period": _ref("period"),
                               **{key: {"type": "null"} for key in ("by", "pick", "having", "compare")}},
                "required": ["period"]}
    if measure == 'delivered_qty':
        filt = _obj({'field': {'const':'item'}, 'op': {'const':'eq'},
                     'value': {'type':'string','minLength':1}}, ['field','value'])
        filters = {'type':'array','maxItems':1,'items':filt} if 'item' in fields else {'type':'array','maxItems':0}
        return {'properties': {'type':{'const':'number'}, 'period':_ref('period'),
                              'args':_obj({'unit':{'type':'string','enum':(profile or {}).get('capabilities', {}).get('delivery_lines', {}).get('units', [])}}, ['unit']),
                              'where':_nullable(filters),
                              **{k:{'type':'null'} for k in ('by','pick','having','compare')}},
                'required':['period','args']}
    if measure not in {"instalments_matured", "warrantied_devices"}:
        return None
    matured = measure == "instalments_matured"
    scalar = {"type": ["string", "number", "boolean", "null"]}
    allowed = sorted(set(fields) & ({"customer"} if matured else {"item", "brand", "model_line"}))
    filt = _obj({"field": {"enum": allowed} if allowed else {"not": {}},
                 "op": {"const": "eq"}, "value": scalar}, ["field", "value"])
    if not matured:
        member = deepcopy(filt)
        member["properties"].update(op={"const": "in"}, value={"type": "array", "items": scalar})
        member["required"].append("op")
        filt = {"anyOf": [filt, member]}
    # Native decoding ignores not:{}, so an empty field set needs an empty-only array.
    filters = {"type": "array", "items": filt} if allowed else {"type": "array", "maxItems": 0}
    props = {"type": {"const": "number"}, "where": _nullable(filters),
             **{key: {"type": "null"} for key in ("by", "pick", "having", "compare")}}
    props["period"] = _nullable(_obj({"kind": {"const": "until"}, "date": {"type": "string"}}, ["kind", "date"])) if matured else _ref("period")
    return {"properties": props, "required": [] if matured else ["period"]}


def build_plan_json_schema(enabled, comparisons=None, *, extended_tools=False, fields=None, profile=None, source_fact_checks=False):
    catalog_fields = surface_fields(profile, extended_tools)
    by = schema.BY if extended_tools else CORE_BY
    fields = set(catalog_fields) if fields is None else set(fields) & catalog_fields
    source_field = {"day": None, "week": None, "month": None, "order": None,
                    "hour": "shift", "debt_age_bucket": "debt_age"}
    by = {key for key in by if source_field.get(key, key) is None or source_field.get(key, key) in fields}
    enabled = surface_measures(enabled, profile, extended_tools)
    comparisons = schema.COMPARE if comparisons is None else set(comparisons) & schema.COMPARE
    scalar = {"type": ["string", "number", "boolean", "null"]}
    filter_props = {"field": {"type": "string", "enum": sorted(fields)} if fields else {"not": {}},
                    "op": {"type": "string", "enum": sorted(schema.OPS)},
                    "value": {"anyOf": [scalar, {"type": "array", "items": scalar}]}}
    filt = _obj(filter_props, ("field", "value"))
    filt["allOf"] = [{"if": {"properties": {"op": {"const": "in"}}, "required": ["op"]},
                       "then": {"properties": {"value": {"type": "array", "items": scalar}}}}]
    periods = []
    for kind, required in sorted(schema.PERIOD_KEYS.items()):
        props = {"kind": {"const": kind}}
        for key in sorted(required):
            props[key] = {"type": "integer"} if key in {"year", "q", "n"} else {"type": ["string", "integer"]} if key == "month" else {"type": "string"}
        if kind in {"month", "quarter"}:
            props["year"] = {"type": "integer"}
        periods.append(_obj(props, ["kind", *sorted(required)]))
    defs = {"filter": filt, "filters": {"type": "array", "items": _ref("filter")},
            "period": {"anyOf": periods}, "args": _obj(arg_properties(extended_tools, enabled)),
            "pick": _obj({"order": {"enum": ["asc", "desc"]}, "k": {"type": "integer", "minimum": 1},
                          "output": {"enum": ["key", "value", "table", "count", "share"]}}),
            "having": _obj({"op": {"enum": sorted(schema.OPS - {"in"})}, "value": {"type": "number"}}, ["value"])}
    variants = []
    for kind in sorted(comparisons):
        props, required = {"kind": {"const": kind}}, ["kind"]
        if kind in {"diff", "pct_change"}:
            props["vs"] = {"anyOf": [{"enum": ["previous", "same_period_last_year"]}, _ref("period")]}
        elif kind == "share":
            props["denom_where"] = _nullable(_ref("filters"))
        elif kind == "pct_vs":
            props["where"] = {"type": "array", "items": _ref("filter"), "minItems": 1}
            required += ["where"]
        elif kind == "trend":
            props.update({"direction": {"enum": ["increasing", "decreasing"]},
                          "periods": {"type": "array", "items": _ref("period"), "minItems": 2, "maxItems": 12}})
            required += ["direction", "periods"]
        elif kind == "gt":
            props["other"] = _ref("numeric")
            required += ["other"]
        variants.append(_obj(props, required))
        if kind == "diff" and extended_tools:
            variants.append(_obj({"kind": {"const": "diff"}, "other": _ref("numeric")}, ["kind", "other"]))
    defs["compare"] = {"anyOf": variants} if variants else {"not": {}}
    leaf_props = {"type": {"enum": sorted(schema.TYPES - {"unsupported", "unanswerable"})},
                  "measure": {"enum": sorted(enabled)} if enabled else {"not": {}},
                  "args": _ref("args"), "where": _nullable(_ref("filters")), "period": _nullable(_ref("period")),
                  "by": _nullable({"enum": sorted(by)}), "pick": _nullable(_ref("pick")),
                  "having": _nullable(_ref("having")), "compare": _nullable(_ref("compare"))}
    defs["numeric"] = _obj({key: deepcopy(value) for key, value in leaf_props.items()
                            if key not in {"by", "pick", "having", "compare"}}, ["type", "measure"])
    defs["numeric"]["properties"].update({key: {"type": "null"} for key in ("by", "pick", "having", "compare")})
    defs["numeric"]["properties"]["type"] = {"enum": ["number", "percent"]}
    defs["aggregate"] = _obj(leaf_props, ["type", "measure"])
    defs["ordered"] = _obj({"type": {"const": "list"}, "items": {"type": "array", "items": _ref("plan"), "minItems": 1}}, ["type", "items"])
    defs["unsupported"] = _obj({"type": {"const": "unsupported"}, "reason": {"type": "string"}}, ["type"])
    # Keep defaults optional while narrowing args for the actual selected measure.
    argument_rules = []
    for measure in sorted(enabled):
        props = measure_arg_properties(measure, extended_tools)
        argument_rules.append({"if": {"properties": {"measure": {"const": measure}}, "required": ["measure"]},
                               "then": {"properties": {"args": _obj(props)}}})
        contract = _phone_count_contract(measure, fields, profile) if extended_tools else None
        if contract:
            argument_rules.append({"if": {"properties": {"measure": {"const": measure}}, "required": ["measure"]},
                                   "then": contract})
    defs["numeric"]["allOf"] = deepcopy(argument_rules)
    shapes = []
    for t in sorted(schema.TYPES - {"unsupported", "unanswerable"}):
        props = {"type": {"const": t}}
        required = []
        if t == "table":
            props.update({"by": {"enum": sorted(by)}, "pick": _nullable(_obj({
                "order": {"enum": ["asc", "desc"]}, "k": {"type": "integer", "minimum": 1},
                "output": {"const": "table"}}))})
            required = ["by"]
        elif t == "boolean":
            props.update({"by": {"type": "null"}, "pick": {"type": "null"}})
        elif t == "list":
            props["pick"] = _nullable(_obj({"order": {"enum": ["asc", "desc"]},
                "k": {"type": "integer", "minimum": 1}, "output": {"enum": ["key", "value"]}}))
        else:
            outputs = ["key", "value"] + (["count"] if t == "number" else ["share"] if t == "percent" else [])
            props["pick"] = _nullable(_obj({"order": {"enum": ["asc", "desc"]},
                "k": {"type": "integer", "minimum": 1}, "output": {"enum": outputs}}))
        shapes.append({"properties": props, "required": ["type", *required]})
    defs["aggregate"]["allOf"] = argument_rules + [{"anyOf": shapes},
        {"if": {"properties": {"pick": {"type": "object"}}, "required": ["pick"]},
         "then": {"properties": {"by": {"enum": sorted(by)}}, "required": ["by"]}},
        {"if": {"properties": {"type": {"enum": ["number", "percent", "string", "date"]},
                              "by": {"type": "string"},
                              "pick": {"not": {"type": "object", "properties": {"output": {"enum": ["count", "share"]}}, "required": ["output"]}}},
                "required": ["type", "by"]},
         "then": {"properties": {"pick": _nullable({"type": "object", "properties": {"k": {"const": 1}}})}}}]
    defs["plan"] = {"anyOf": [_ref("aggregate"), _ref("ordered"), _ref("unsupported")]}
    result = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$ref": "#/$defs/plan", "$defs": defs}
    if source_fact_checks:
        from src.plan.source_facts import FACTS
        defs["fact_request"] = _obj({"type": {"const": "unanswerable"},
                                     "fact": {"enum": sorted(FACTS)}}, ["type", "fact"])
        # Recursive items refer to plan, so source-fact requests stay root-only.
        defs["root"] = {"anyOf": [_ref("plan"), _ref("fact_request")]}
        result["$ref"] = "#/$defs/root"
    return result


def build_decoder_json_schema(enabled, comparisons=None, *, extended_tools=False, fields=None, profile=None,
                              source_fact_checks=False):
    """Closed structural grammar for the pinned serving backend.

    Encode required fields and measure-specific arguments directly in alternatives.
    Conditional output/group/compare relationships and increasing age edges remain
    mandatory checks in validate/validate_surface; this grammar is not their replacement.
    """
    result = build_plan_json_schema(enabled, comparisons, extended_tools=extended_tools, fields=fields,
                                    profile=profile, source_fact_checks=source_fact_checks)
    defs = result["$defs"]
    native = deepcopy(defs["aggregate"])
    # Plain object alternatives retain filter `in` list requirements without if/then.
    filt = defs["filter"]
    props = deepcopy(filt["properties"])
    scalar = props["value"]["anyOf"][0]
    ordinary = deepcopy(props)
    ordinary["op"] = {"enum": sorted(schema.OPS - {"in"})}
    ordinary["value"] = scalar
    member = deepcopy(props)
    member["op"] = {"const": "in"}
    member["value"] = {"type": "array", "items": scalar}
    defs["filter"] = {"anyOf": [_obj(ordinary, ["field", "value"]), _obj(member, ["field", "op", "value"])]}
    # Reuse shapes from the authoritative schema, but compile them into complete
    # objects rather than relying on allOf semantics the backend can discard.
    shapes = native["allOf"][-3]["anyOf"]
    grouped = {}
    filter_fields = defs["filter"]["anyOf"][0]["properties"]["field"].get("enum", [])
    for measure in sorted(surface_measures(enabled, profile, extended_tools)):
        arguments = measure_arg_properties(measure, extended_tools)
        contract = _phone_count_contract(measure, filter_fields, profile) if extended_tools else None
        signature = json.dumps([arguments, contract], sort_keys=True) if contract else json.dumps(arguments, sort_keys=True)
        grouped.setdefault(signature, (arguments, []))[1].append(measure)
    aggregates, numerics = [], []
    for arguments, measures in grouped.values():
        contract = _phone_count_contract(measures[0], filter_fields, profile) if extended_tools else None
        for shape in shapes:
            if contract and shape["properties"]["type"]["const"] != "number":
                continue
            properties = deepcopy(native["properties"])
            properties.update(deepcopy(shape["properties"]))
            # These scalar types have no count/share output exception. Compile
            # their optional k bound while retaining omitted/null pick defaults.
            if shape["properties"]["type"]["const"] in {"string", "date"}:
                for pick in properties["pick"]["anyOf"]:
                    if pick.get("type") == "object":
                        pick["properties"]["k"] = {"const": 1}
            properties.update(measure={"enum": measures}, args=_obj(arguments))
            if contract: properties.update(deepcopy(contract["properties"]))
            aggregates.append(_obj(properties, dict.fromkeys(["type", "measure", *shape.get("required", []), *(contract or {}).get("required", [])])))
        numeric = deepcopy(defs["numeric"])
        numeric.pop("allOf", None)
        numeric["properties"].update(measure={"enum": measures}, args=_obj(arguments))
        if contract:
            numeric["properties"].update(deepcopy(contract["properties"]))
            numeric["required"] += contract["required"]
        numerics.append(numeric)
    defs["aggregate"] = {"anyOf": aggregates} if aggregates else {"not": {}}
    defs["numeric"] = {"anyOf": numerics} if numerics else {"not": {}}
    def structural(node):
        if isinstance(node, dict):
            unexpected = set(node) & {"if", "then", "else", "allOf"}
            if unexpected:
                raise ValueError(f"uncompiled decoder constraints: {sorted(unexpected)}")
            return {key: structural(value) for key, value in node.items() if key != "uniqueItems"}
        if isinstance(node, list):
            return [structural(value) for value in node]
        return node
    return structural(result)


def decoder_ordered_plan(plan, *, extended_tools=False):
    """Copy a plan in the declared object order required by native xgrammar.

    Reordering examples must not relax required keys or change their semantics.
    Argument and period orders follow the same live catalogues as the decoder.
    """
    orders = {
        "plan": ("type", "measure", "args", "where", "period", "by", "pick", "having", "compare", "items", "reason", "fact"),
        "filter": ("field", "op", "value"), "pick": ("order", "k", "output"),
        "having": ("op", "value"), "compare": ("kind", "vs", "denom_where", "where", "direction", "periods", "other"),
    }
    children = {
        "plan": {"args": "args", "where": "filter", "period": "period", "pick": "pick", "having": "having",
                 "compare": "compare", "items": "plan"},
        "compare": {"where": "filter", "denom_where": "filter", "periods": "period", "vs": "period", "other": "plan"},
    }

    def ordered(value, context, measure=None):
        if isinstance(value, list):
            return [ordered(item, context, measure) for item in value]
        if not isinstance(value, dict):
            return value
        if context == "plan":
            measure = value.get("measure")
        if context == "args":
            catalog = schema.MEASURES if extended_tools else CORE_MEASURES
            keys = tuple(measure_arg_properties(measure, extended_tools)) if measure in catalog else ()
        elif context == "period":
            kind = value.get("kind")
            keys = ("kind", *sorted(schema.PERIOD_KEYS.get(kind, ())))
            if kind in {"month", "quarter"}:
                keys += ("year",)
        else:
            keys = orders[context]
        # Retain unknown keys too: presentation must never silently edit a plan.
        keys = list(dict.fromkeys([*keys, *value]))
        return {key: ordered(value[key], children[context][key], measure)
                if key in children.get(context, {}) else deepcopy(value[key]) for key in keys if key in value}

    return ordered(plan, "plan")
