"""Experimental lexical reranking over the original ExamplePool candidate gate."""
from collections import Counter
import math
import re

from src.plan.examples import ExamplePool, _entities, mask


def normalized_tokens(question, entities=()):
    return set(re.findall(r"@entity|#|\w+", mask(question, entities), flags=re.UNICODE))


class NormalizedPool(ExamplePool):
    def __init__(self, rows, *, weighting="uniform"):
        if weighting not in {"uniform", "idf"}:
            raise ValueError("unknown lexical weighting")
        super().__init__(rows)
        self.weighting = weighting
        self.normalized = [normalized_tokens(row["question"], _entities(row["plan"])) for row in rows]
        frequency = Counter(token for tokens in self.normalized for token in tokens)
        self.idf = {token: 1 + math.log((len(rows) + 1) / (count + 1))
                    for token, count in frequency.items()}

    def pick(self, question, business_id, k=2, enabled=None, candidates=(), comparisons=None,
             *, policy="lexical", intent=None, allowed_businesses=None, audit=None,
             fields=None, extended_tools=None, profile=None):
        candidates = tuple(candidates)
        eligible = []
        super().pick(question, business_id, k=len(self.rows), enabled=enabled, candidates=candidates,
                     comparisons=comparisons, policy=policy, intent=intent,
                     allowed_businesses=allowed_businesses, audit=eligible, fields=fields,
                     extended_tools=extended_tools, profile=profile)
        query = normalized_tokens(question, (candidate["value"] for candidate in candidates))
        # Query-only tokens have df=0 in the fixed, original question corpus.
        unseen = 1 + math.log(len(self.rows) + 1)
        weight = (lambda token: self.idf.get(token, unseen)) if self.weighting == "idf" else (lambda _: 1)
        scored = []
        for details in eligible:
            index = details["row_index"]
            tokens = self.normalized[index]
            union = query | tokens
            overlap_weight = sum(weight(token) for token in sorted(query & tokens))
            union_weight = sum(weight(token) for token in sorted(union))
            lexical = overlap_weight / union_weight if union else 0.0
            score = lexical + len(details["matched_dimensions"]) / 4
            details = {**details, "original_lexical": details["lexical"], "lexical": lexical,
                       "score": score, "lexical_method": "normalized_" + self.weighting}
            scored.append((-score, self.rows[index]["question"], index, details))
        chosen = sorted(scored, key=lambda entry: entry[:3])[:k]
        if audit is not None:
            audit.extend(entry[3] for entry in chosen)
        return [self.rows[entry[2]] for entry in chosen]
