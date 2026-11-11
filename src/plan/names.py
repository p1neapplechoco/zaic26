import ast
from copy import deepcopy
from difflib import SequenceMatcher
from itertools import chain
import json

from duckdb import Error as DuckDBError

from src.evaluator import normalize_string
from src.plan.schema import PlanError
from src.plan.model_identity import model_key
from src.plan.semantic import Semantic, _attribute_key, _cn, _ckey, _pm, fold
from src.plan.lookup_advice import build_lookup_advice

TIERS = (normalize_string, fold)
RAW = {"item_group": "SELECT DISTINCT i_group FROM lines", "customer_group": "SELECT DISTINCT customer_group FROM orders",
       "channel": "SELECT DISTINCT channel FROM orders", "staff": "SELECT DISTINCT staff FROM orders",
       "ingredient": "SELECT DISTINCT ingredient FROM item_attributes", "brand": "SELECT DISTINCT brand FROM item_attributes",
       "size": "SELECT DISTINCT size FROM item_attributes", "model_line": "SELECT DISTINCT model_line FROM item_attributes",
       "model": "SELECT DISTINCT model FROM repair_tickets", "plate": "SELECT DISTINCT plate FROM repair_tickets",
       "table": "SELECT DISTINCT tbl FROM orders", "supplier": "SELECT DISTINCT supplier FROM imports"}


def _sold_device_scope(con, profile):
    """Prove a complete sale population from bound device and catalogue sources."""
    caps = (profile.get("capabilities") or {}).get("devices", {})
    sources = caps.get("sources") or []
    bindings = profile.get("source_bindings") or []
    if (caps.get("status") != "available" or len(sources) != 1 or profile.get("source_errors")
            or profile.get("unmatched_declared_sources") or "qty" not in profile.get("measures", [])):
        return None
    sales, catalogues = [], []
    for i, binding in enumerate(bindings):
        identities, roles = binding.get("source_identities", []), binding.get("roles", {})
        if not identities or not all(isinstance(identity, dict) and all(
            isinstance(identity.get(key), str) and identity[key]
            for key in ("identity", "declared", "extracted", "transform")
        ) for identity in identities):
            return None
        bound = set(roles.values())
        if not bound & {"item_id", "item_name"}:
            continue
        source = sources[0]
        if (source["table"] == binding["table"] and
                all(roles.get(source["columns"].get(role)) == role
                    for role in ("imei", "order_id", "ordered_at", "qty", "amount"))):
            sales.append(i)
        if "item_group" in bound and not bound & {"order_id", "qty", "import_id"}:
            catalogues.append(i)
    if len(sales) != 1 or len(catalogues) != 1:
        return None
    rows = con.execute("""
        WITH goods AS (
            SELECT order_id, ik, min(i_group) AS grp, sum(qty_base) AS units,
                   count(DISTINCT i_group) <> 1 OR bool_or(
                       d IS NULL OR i_group IS NULL OR qty_base IS NULL OR NOT isfinite(qty_base)
                       OR qty_base <= 0 OR service IS NULL
                   ) AS invalid
            FROM lines WHERE counted AND service IS NOT TRUE GROUP BY 1, 2
        ), sold AS (
            SELECT d.order_id, d.ik, count(*) AS n,
                   count(DISTINCT d.imei) <> count(*) OR
                   bool_or(NOT regexp_full_match(d.imei, '[0-9]{15}')) AS invalid
            FROM devices d LEFT JOIN orders o USING(order_id)
            WHERE o.counted IS NOT FALSE GROUP BY 1, 2
        )
        SELECT g.grp, bool_or(s.n IS NOT NULL), bool_or(s.n IS NULL),
               bool_or(g.order_id IS NULL OR g.ik IS NULL OR g.invalid OR s.invalid OR s.n <> g.units),
               bool_and((s.n IS NULL) = (a.model_line IS NULL)),
               bool_and(s.n IS NULL OR a.brand IS NOT NULL)
        FROM goods g FULL OUTER JOIN sold s USING(order_id, ik)
        LEFT JOIN item_attributes a ON a.ik = coalesce(g.ik, s.ik)
        GROUP BY 1
    """).fetchall()
    groups = []
    for group, sold, other, invalid, _, _ in rows:
        category = fold(group)
        if invalid or sold == other or category not in {"may moi", "may cu", "phu kien"} or sold != (category != "phu kien"):
            return None
        if sold:
            groups.append(group)
    if not groups or len(set(map(fold, groups))) != len(groups):
        return None
    return {"groups": sorted(groups), "model_partition": all(row[4] for row in rows),
            "brands_complete": all(row[5] for row in rows),
            "bindings": {i: deepcopy(bindings[i]) for i in sales + catalogues}}


def _counter_channel(profile, pairs, other_labels):
    """Ground counter wording only in one recorded direct sales channel."""
    if ("channel" not in profile.get("fields", ()) or profile.get("source_errors")
            or profile.get("unmatched_declared_sources")):
        return None
    bindings = [b for b in profile.get("source_bindings") or ()
                if "channel" in b.get("roles", {}).values()]
    if not bindings or any(
            not {"order_id", "ordered_at"} <= set(b["roles"].values())
            or not b.get("source_identities")
            or any(not isinstance(identity, dict)
                   or not all(identity.get(k) for k in ("identity", "declared", "extracted", "transform"))
                   for identity in b["source_identities"])
            for b in bindings):
        return None
    direct = {"store", "tai tiem", "tai cua hang", "tai quay", "quay"}
    remote = {"phone", "zalo", "zalo oa", "san tmdt"}
    recorded = [(fold(label), key) for label, key in pairs["channel"]]
    identities = {key for label, key in recorded if label in direct}
    if len(identities) != 1 or any(label not in direct | remote for label, _ in recorded):
        return None
    labels = (label for role, values in pairs.items() if role != "channel" for label, _ in values)
    competing = (fold(label) for label in chain(labels, other_labels))
    if any(label == "quay" or " tai quay " in f" {label} " or " store " in f" {label} "
           for label in competing):
        return None
    return next(iter(identities))


class NameIndex:
    def __init__(self, pairs: dict, ckeys: set, pmc: set):
        self.pairs = pairs
        self.ckeys = ckeys
        self.pmc = pmc
        self.counter_channel = None
        self.counter_channel_aliases = set()
        self._observed_lookup_values = {}

    @classmethod
    def from_semantic(cls, sem: Semantic) -> "NameIndex":
        con = sem.connect()
        try:
            q = lambda sql: con.execute(sql).fetchall()
            pairs = {f: [(v, v) for (v,) in q(sql) if v is not None] for f, sql in RAW.items()}
            models = {key for _, key in pairs['model']}
            pairs['model'] += [(alias, key) for alias, key in sem.profile.get('capabilities', {}).get(
                'repair_tickets', {}).get('model_aliases', {}).items() if key in models]
            labels = q("SELECT ik, label FROM item_labels")
            item = [(n, k) for k, n in labels if n is not None]
            observed = {"item": [(n, k, "item_labels.label") for k, n in labels if n is not None and k is not None]}
            labels = q("SELECT DISTINCT ik, item_name FROM lines")
            item += [(n, k) for k, n in labels if n is not None and k is not None]
            observed["item"] += [(n, k, "lines.item_name") for k, n in labels if n is not None and k is not None]
            if sem.coded_items:
                item += [(k, k) for k, _ in q("SELECT ik, label FROM item_labels WHERE ik IS NOT NULL")]
                item += [(k, k) for k, _ in q("SELECT DISTINCT ik, 1 FROM lines WHERE ik IS NOT NULL")]
                item += [(k, k) for k, _ in q("SELECT DISTINCT ik, 1 FROM imports WHERE ik IS NOT NULL")]
            labels = q("SELECT DISTINCT ik, item_name FROM imports")
            item += [(n, k) for k, n in labels if n is not None and k is not None]
            observed["item"] += [(n, k, "imports.item_name") for k, n in labels if n is not None and k is not None]
            item += [(alias, key) for alias, keys in sem.profile.get("item_aliases", {}).items() for key in keys]
            from src.plan.semantic_relations import _JOB_ALIASES
            jobs = q("SELECT DISTINCT job_key,job FROM repair_jobs")
            observed["job"] = [(n, k, "repair_jobs.job") for k, n in jobs if n is not None and k is not None]
            job_keys = {k for k, _ in jobs}
            pairs["job"] = ([(n, k) for k, n in jobs] + [(k, k) for k in sorted(job_keys)] +
                            [(alias, k) for alias, k in _JOB_ALIASES.items() if k in job_keys])
            pairs["item"] = item
            pairs["customer"] = [(n, k) for k, n in q("SELECT ckey, label FROM cust_labels") if n is not None]
            ckeys = {k for (k,) in q("SELECT DISTINCT ckey FROM orders WHERE ckey IS NOT NULL")}
            pairs["payment_method"] = [(n, c) for n, c in q("SELECT DISTINCT payment_method, pmc FROM orders")
                                       if n is not None and c is not None]
            pmc = {c for (c,) in q("SELECT DISTINCT pmc FROM orders WHERE pmc IS NOT NULL")}
            # Optional request proof only. Factor presence can expose an alternate
            # unit; its legacy numeric value is not new conversion evidence.
            unit_roles = {"complete": True, "base": {}, "native": {}, "declared": {}}
            try:
                by_item = {}
                for key, base, native, service in q("SELECT DISTINCT ik,i_base_unit,unit,service FROM lines WHERE service IS NOT TRUE"):
                    if service is not False or not all(isinstance(v, str) and v.strip() for v in (key, base, native)):
                        unit_roles["complete"] = False
                        continue
                    base, native = fold(base), fold(native)
                    by_item.setdefault(key, set()).add(base)
                    unit_roles["base"].setdefault(base, set()).add(key)
                    unit_roles["native"].setdefault(native, set()).add(key)
                for key, unit in q("SELECT DISTINCT ik,unit FROM unit_factors"):
                    if key not in by_item or not isinstance(unit, str) or not unit.strip():
                        unit_roles["complete"] = False
                        continue
                    unit_roles["declared"].setdefault(fold(unit), set()).add(key)
                unit_roles["complete"] &= bool(by_item) and all(len(v) == 1 for v in by_item.values())
            except Exception:
                unit_roles = None  # Optional unknown metadata cannot break names.
            try:
                sold_device_scope = _sold_device_scope(con, sem.profile) if sem.status == "ok" else None
            except (DuckDBError, AttributeError, KeyError, TypeError, ValueError):
                sold_device_scope = None  # An unavailable optional proof leaves names usable.
            order_hours_complete = False
            if sem.status == "ok" and "shift" in sem.profile.get("fields", ()):
                try:
                    # Hour zero cannot distinguish midnight from a date-only source value.
                    order_hours_complete = q("""
                        SELECT count(*) > 0 AND count(*) FILTER (WHERE d IS NOT NULL AND hour BETWEEN 1 AND 23) = count(*)
                        FROM orders WHERE counted
                    """)[0][0]
                except DuckDBError:
                    pass
            counter_channel = None
            if sem.status == "ok":
                other_labels = chain(ckeys, pmc, sem.profile.get("staff_aliases", {}))
                counter_channel = _counter_channel(sem.profile, pairs, other_labels)
                if counter_channel is not None and q(
                        "SELECT EXISTS (SELECT 1 FROM orders WHERE channel IS NULL OR trim(channel) = '')")[0][0]:
                    counter_channel = None
        finally:
            con.close()
        index = cls(pairs, ckeys, pmc)
        if sem.status == "ok":
            # A display-name fallback, or a name equal to its code, does not prove a natural name.
            index._observed_lookup_values = {field: [(label, key, source) for label, key, source in rows
                if not (field == "item" and sem.coded_items and fold(label) == fold(key))]
                for field, rows in observed.items()}
        index.staff_aliases = sem.profile.get("staff_aliases", {})
        index.size_basis = sem.profile.get("size_basis")
        index.rx_complement = sem.profile.get("rx_complement", False)
        index.quantity_unit_roles = unit_roles
        index.sold_device_scope = sold_device_scope
        index.order_hours_complete = order_hours_complete
        index.counter_channel = counter_channel
        if index.counter_channel is not None:
            channel = pairs["channel"]
            index.counter_channel_aliases = {"quay", "tai quay", "store"} - {fold(label) for label, _ in channel}
            for label in ("tại quầy", "tai quay"):
                if (label, index.counter_channel) not in channel:
                    channel.append((label, index.counter_channel))
        return index

    def _lookup(self, field: str, value) -> set:
        if field == 'model':
            want = model_key(value)
            hits = {key for name, key in self.pairs[field]
                    if (model_key(name) == want if want else name == value)}
            if hits or not want:
                return hits
        if field in {"ingredient", "brand", "size", "model_line"}:
            return {k for n, k in self.pairs[field] if _attribute_key(n) == _attribute_key(value)}
        for norm in TIERS:
            want = norm(value)
            hits = {k for n, k in self.pairs[field] if norm(n) == want}
            if hits:
                return hits
        return set()

    def lookup_advice(self, error: Exception, plan: dict, *, attempt_index=None):
        return build_lookup_advice(self._observed_lookup_values, error, plan, attempt_index, self._lookup)

    def repair_hint(self, error: str) -> str:
        field, separator, raw = error.partition(" not found: ")
        if not separator or field not in self.pairs:
            return ""
        try:
            value = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return ""
        if not isinstance(value, str) or len(value) > 512:
            return ""
        # Advisory source values never change exact lookup or cross entity roles.
        want = fold(value)
        ranked = sorted(((-SequenceMatcher(None, want, fold(label)).ratio(), label)
                         for label in {str(n) for n, _ in self.pairs[field]}
                         if len(label) <= 560))
        candidates = []
        prefix = "Source candidates: "
        for negative_score, label in ranked:
            if negative_score > -0.6 or len(candidates) == 8:
                break
            trial = candidates + [label]
            if len(prefix + json.dumps(trial, ensure_ascii=False)) <= 600:
                candidates = trial
        return prefix + json.dumps(candidates, ensure_ascii=False) if candidates else ""

    def _one(self, field: str, value, hits: set) -> list:
        if not hits:
            raise PlanError(f"{field} not found: {value!r}")
        if len(hits) > 1:
            raise PlanError(f"{field} ambiguous: {value!r} matches {sorted(hits)}")
        return sorted(hits)

    def resolve(self, field: str, value) -> list:
        if field not in self.pairs:
            raise PlanError(f"cannot resolve field {field!r}")
        if field == "customer":
            for key in (str(value).strip(), _ckey(value)):
                if key in self.ckeys:
                    return [key]
            return self._one(field, value, self._lookup(field, _cn(value)))
        if field == "item":
            return self._one(field, value, self._lookup(field, value))
        if field == "payment_method":
            cls = _pm(value)
            if cls in self.pmc:
                return [cls]
            hits = self._lookup(field, value)
            if not hits:
                raise PlanError(f"{field} not found: {value!r}")
            return sorted(hits)
        if field == "staff":
            for norm in TIERS:
                hits = {key for alias, keys in getattr(self, "staff_aliases", {}).items()
                        if norm(alias) == norm(value) for key in keys}
                if hits:
                    return self._one(field, value, hits)
        hits = self._lookup(field, value)
        if (not hits and field == "channel" and fold(value) in {"quay", "store"}
                and self.counter_channel is not None):
            return [self.counter_channel]
        if field in {"ingredient", "brand", "size", "model_line"}:
            return self._one(field, value, hits)
        if not hits:
            raise PlanError(f"{field} not found: {value!r}")
        return sorted(hits)
