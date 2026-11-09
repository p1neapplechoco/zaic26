from src.evaluator import normalize_string
from src.plan.schema import PlanError
from src.plan.semantic import Semantic, _attribute_key, _cn, _ckey, _pm, _text, fold

TIERS = (normalize_string, fold)
RAW = {"item_group": "SELECT DISTINCT i_group FROM lines", "customer_group": "SELECT DISTINCT customer_group FROM orders",
       "channel": "SELECT DISTINCT channel FROM orders", "staff": "SELECT DISTINCT staff FROM orders",
       "ingredient": "SELECT DISTINCT ingredient FROM item_attributes", "brand": "SELECT DISTINCT brand FROM item_attributes",
       "size": "SELECT DISTINCT size FROM item_attributes", "model_line": "SELECT DISTINCT model_line FROM item_attributes",
       "model": "SELECT DISTINCT model FROM repair_tickets", "plate": "SELECT DISTINCT plate FROM repair_tickets",
       "table": "SELECT DISTINCT tbl FROM orders", "supplier": "SELECT DISTINCT supplier FROM imports"}


class NameIndex:
    def __init__(self, pairs: dict, ckeys: set, pmc: set):
        self.pairs = pairs
        self.ckeys = ckeys
        self.pmc = pmc

    @classmethod
    def from_semantic(cls, sem: Semantic) -> "NameIndex":
        con = sem.connect()
        try:
            q = lambda sql: con.execute(sql).fetchall()
            pairs = {f: [(v, v) for (v,) in q(sql) if v is not None] for f, sql in RAW.items()}
            item = [(n, k) for k, n in q("SELECT ik, label FROM item_labels") if n is not None]
            item += [(n, k) for k, n in q("SELECT DISTINCT ik, item_name FROM lines") if n is not None and k is not None]
            if sem.coded_items:
                item += [(k, k) for k, _ in q("SELECT ik, label FROM item_labels WHERE ik IS NOT NULL")]
                item += [(k, k) for k, _ in q("SELECT DISTINCT ik, 1 FROM lines WHERE ik IS NOT NULL")]
                item += [(k, k) for k, _ in q("SELECT DISTINCT ik, 1 FROM imports WHERE ik IS NOT NULL")]
            item += [(n, k) for k, n in q("SELECT DISTINCT ik, item_name FROM imports") if n is not None and k is not None]
            item += [(alias, key) for alias, keys in sem.profile.get("item_aliases", {}).items() for key in keys]
            from src.plan.semantic_relations import _JOB_ALIASES
            jobs = q("SELECT DISTINCT job_key,job FROM repair_jobs")
            job_keys = {k for k, _ in jobs if k is not None}
            pairs["job"] = ([(n, k) for k, n in jobs] + [(k, k) for k in sorted(job_keys)] +
                            [(alias, k) for alias, k in _JOB_ALIASES.items() if k in job_keys])
            pairs["item"] = item
            pairs["customer"] = [(n, k) for k, n in q("SELECT ckey, label FROM cust_labels") if n is not None]
            ckeys = {k for (k,) in q("SELECT DISTINCT ckey FROM orders WHERE ckey IS NOT NULL")}
            pairs["payment_method"] = [(n, c) for n, c in q("SELECT DISTINCT payment_method, pmc FROM orders")
                                       if n is not None and c is not None]
            pmc = {c for (c,) in q("SELECT DISTINCT pmc FROM orders WHERE pmc IS NOT NULL")}
        finally:
            con.close()
        index = cls(pairs, ckeys, pmc)
        index.staff_aliases = sem.profile.get("staff_aliases", {})
        index.staff_codes = sem.profile.get("staff_codes", {})
        index.size_basis = sem.profile.get("size_basis")
        index.rx_complement = sem.profile.get("rx_complement", False)
        return index

    def _lookup(self, field: str, value) -> set:
        if field in {"ingredient", "brand", "size", "model_line"}:
            return {k for n, k in self.pairs[field] if _attribute_key(n) == _attribute_key(value)}
        for norm in TIERS:
            want = norm(value)
            hits = {k for n, k in self.pairs[field] if norm(n) == want}
            if hits:
                return hits
        return set()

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
            codes = getattr(self, "staff_codes", {}).get(_text(value))
            if codes:
                return self._one(field, value, set(codes))
            for norm in TIERS:
                hits = {key for alias, keys in getattr(self, "staff_aliases", {}).items()
                        if norm(alias) == norm(value) for key in keys}
                if hits:
                    return self._one(field, value, hits)
        hits = self._lookup(field, value)
        if field in {"ingredient", "brand", "size", "model_line"}:
            return self._one(field, value, hits)
        if not hits:
            raise PlanError(f"{field} not found: {value!r}")
        return sorted(hits)
