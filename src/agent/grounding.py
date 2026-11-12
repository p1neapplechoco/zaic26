"""Entity grounding: accent-insensitive fuzzy match of question mentions against real column values."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from src.agent.data_layer import _q, connect_ro, load_meta
from src.evaluator import normalize_string
from src.normalizer.fuzzy_normalizer import EntityMatcher
from src.normalizer.vn_text import strip_accents


def _fold(text: str) -> str:
    return strip_accents(normalize_string(text))


class Grounder:
    def __init__(self, values: Dict[str, Set[str]]):
        self.where = values
        self.matcher = EntityMatcher(values)
        self._by_fold: Dict[str, Set[str]] = defaultdict(set)
        for name in self.matcher.names:
            self._by_fold[_fold(name)].add(name)

    @classmethod
    def from_db(cls, db_path: Path, max_distinct: int = 3000) -> "Grounder":
        """Index text columns that look like names (few distinct values, mostly letters)."""
        values: Dict[str, Set[str]] = defaultdict(set)
        con = connect_ro(db_path)
        try:
            for t in load_meta(db_path)["tables"]:
                if t["name"] == "calendar":
                    continue
                for col, dtype, *_ in con.execute(
                    f"DESCRIBE {_q(t['name'])}"
                ).fetchall():
                    if dtype != "VARCHAR":
                        continue
                    n = con.execute(
                        f"SELECT approx_count_distinct({_q(col)}) FROM {_q(t['name'])}"
                    ).fetchone()[0]
                    if not n or n > max_distinct:
                        continue
                    rows = con.execute(
                        f"SELECT DISTINCT {_q(col)} FROM {_q(t['name'])} WHERE {_q(col)} IS NOT NULL"
                    ).fetchall()
                    for (v,) in rows:
                        v = str(v).strip()
                        letters = sum(ch.isalpha() for ch in v)
                        # Skip quantities/dates such as "5 kg" or "12 thg 12 2025".
                        if 2 <= len(v) <= 80 and letters >= 3 and not v[0].isdigit():
                            values[v].add(f"{t['name']}.{col}")
        finally:
            con.close()
        return cls(values)

    @staticmethod
    def _coverage(name: str, query_tokens: List[str]) -> Tuple[int, float]:
        """Name tokens found (accent-insensitively) in the query, each query token used once.

        Coverage counts only tokens without digits, so an omitted size ("sting dau" for "Sting dâu 330ml") still matches.
        """
        pool = list(query_tokens)
        tokens = _fold(name).split()
        hit = alpha = alpha_hit = 0
        for tok in tokens:
            has_digit = any(ch.isdigit() for ch in tok)
            alpha += not has_digit
            if tok in pool:
                pool.remove(tok)
                hit += 1
                alpha_hit += not has_digit
        return hit, alpha_hit / alpha if alpha else hit / max(len(tokens), 1)

    def find(
        self, texts: Sequence[str], min_score: float = 0.6, top_k: int = 8
    ) -> List[Dict]:
        best: Dict[str, Tuple[float, int, float]] = {}
        for text in texts:
            query = _fold(text).split()
            for name, score in self.matcher.find(text, min_score=min_score, top_k=50):
                hit, cov = self._coverage(name, query)
                single_ok = hit == 1 and len(_fold(name)) >= 4
                if cov >= 0.75 and (hit >= 2 or single_ok):
                    best[name] = max(best.get(name, (0.0, 0, 0.0)), (cov, hit, score))
        ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], -kv[1][1], -kv[1][2], kv[0]))[
            :top_k
        ]
        return [
            {"value": n, "score": s, "where": sorted(self.where.get(n, ()))[:3]}
            for n, (_, _, s) in ranked
        ]

    def snap(self, value: str) -> Tuple[str, Optional[str]]:
        """Exact data spelling for a string that differs only in accents/case/punctuation; unique matches only."""
        if not isinstance(value, str):
            return value, None
        norm = normalize_string(value)
        if any(
            normalize_string(n) == norm for n in self._by_fold.get(_fold(value), ())
        ):
            return value, None
        candidates = self._by_fold.get(_fold(value), set())
        if len(candidates) == 1:
            exact = next(iter(candidates))
            return exact, f"snapped {value!r} -> {exact!r}"
        return value, None
