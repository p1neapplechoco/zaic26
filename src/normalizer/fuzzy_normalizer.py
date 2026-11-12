"""Model-free Vietnamese normalization: candidate lookup + edit distance + bigram context.

- ``FuzzyNormalizer`` restores accents / expands slang word by word, picking the reading
  that best fits the neighbouring words (Viterbi over bigram counts from clean text).
- ``EntityMatcher`` finds catalog names (products, customers...) in a noisy question,
  ignoring accents, and returns the exact accented catalog spelling.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from src.normalizer.vn_text import (
    LEXICON,
    WORD_RE,
    canonicalize_words,
    has_diacritics,
    match_case,
    nfc,
    skeleton,
    split_words,
    squeeze_repeats,
    strip_accents,
    telex_decode,
    vni_decode,
)

BOS = "<s>"
NUM = "<num>"
_TONES = {"\u0301", "\u0300", "\u0309", "\u0303", "\u0323"}
_LOOKALIKES = str.maketrans({"ð": "đ", "Ð": "Đ", "Ɖ": "Đ", "ɖ": "đ"})

_LEXICON_BY_STRIPPED: Dict[str, Set[str]] = defaultdict(set)
for _noisy, _readings in LEXICON.items():
    _LEXICON_BY_STRIPPED[strip_accents(_noisy)].update(_readings)


def edit_distance(a: str, b: str, max_dist: Optional[int] = None) -> int:
    """Damerau-Levenshtein (optimal string alignment). Stops early at ``max_dist + 1``."""
    if a == b:
        return 0
    if max_dist is not None and abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    prev2: Optional[List[int]] = None
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 is not None and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if max_dist is not None and min(cur) > max_dist:
            return max_dist + 1
        prev2, prev = prev, cur
    return prev[-1]


def similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    return 1.0 - edit_distance(a, b) / max(len(a), len(b))


def _logsumexp(values: Sequence[float]) -> float:
    peak = max(values)
    return peak + math.log(sum(math.exp(v - peak) for v in values))


def _deletion_variants(key: str) -> Set[str]:
    return {key} | {key[:i] + key[i + 1 :] for i in range(len(key))}


def _lm_token(word: str) -> str:
    return NUM if any(ch.isdigit() for ch in word) else word.lower()


def _marks(word: str) -> Tuple[str, ...]:
    return tuple(
        ch
        for ch in unicodedata.normalize("NFD", word)
        if unicodedata.combining(ch) or ch == "đ"
    )


def _tone_key(word: str) -> Tuple[str, str]:
    decomposed = unicodedata.normalize("NFD", word)
    return nfc("".join(ch for ch in decomposed if ch not in _TONES)), "".join(
        ch for ch in decomposed if ch in _TONES
    )


# A candidate reading of one input word: (output text, LM tokens, penalty in log space, how it was derived).
Candidate = Tuple[str, Tuple[str, ...], float, str]
KINDS = (
    "keep",
    "accent",
    "lexicon",
    "telex",
    "retone",
    "teen",
    "squeeze",
    "split",
    "fuzzy",
    "vni",
    "glued",
    "money",
)


class LogisticCalibrator:
    """Maps per-word features to P(output is correct); fitted on held-out synthetic noise."""

    def __init__(self, weights: Sequence[float]):
        self.weights = list(weights)

    def predict(self, features: Sequence[float]) -> float:
        z = sum(w * x for w, x in zip(self.weights, features))
        return 1.0 / (1.0 + math.exp(-max(min(z, 50.0), -50.0)))

    @classmethod
    def fit(
        cls,
        rows: Sequence[Sequence[float]],
        labels: Sequence[bool],
        error_weight: float = 5.0,
        l2: float = 1e-4,
        steps: int = 3000,
        lr: float = 0.5,
    ) -> "LogisticCalibrator":
        import numpy as np

        x = np.asarray(rows, dtype=float)
        y = np.asarray(labels, dtype=float)
        mu, sd = x[:, 1:].mean(0), x[:, 1:].std(0) + 1e-9
        z = np.hstack([np.ones((len(x), 1)), (x[:, 1:] - mu) / sd])
        sample_weight = np.where(y == 1, 1.0, error_weight)
        sample_weight /= sample_weight.mean()
        w = np.zeros(z.shape[1])
        for _ in range(steps):
            p = 1.0 / (1.0 + np.exp(-np.clip(z @ w, -50, 50)))
            grad = z.T @ (sample_weight * (p - y)) / len(y)
            grad[1:] += l2 * w[1:]
            w -= lr * grad
        raw = np.empty_like(w)
        raw[1:] = w[1:] / sd
        raw[0] = w[0] - float((w[1:] * mu / sd).sum())
        return cls(raw.tolist())


class FuzzyNormalizer:
    def __init__(
        self,
        unigrams: Optional[Dict[str, int]] = None,
        bigrams: Optional[Dict[Tuple[str, str], int]] = None,
        smoothing: float = 5.0,
        fuzzy_penalty: float = 4.0,
        max_edit: int = 1,
        retone_penalty: float = 3.0,
        squeeze_penalty: float = 0.5,
        split_penalty: float = 1.5,
        vni_penalty: float = 0.5,
        temperature: float = 1.0,
        calibrator: Optional[Sequence[float]] = None,
        min_confidence: float = 0.0,
        realword_penalty: Optional[float] = None,
    ):
        self.unigrams: Counter = Counter(unigrams or {})
        self.bigrams: Counter = Counter(bigrams or {})
        self._total = sum(self.unigrams.values())
        self.smoothing = smoothing
        self.fuzzy_penalty = fuzzy_penalty
        self.max_edit = max_edit
        self.retone_penalty = retone_penalty
        self.squeeze_penalty = squeeze_penalty
        self.split_penalty = split_penalty
        self.vni_penalty = vni_penalty
        self.temperature = temperature
        self.calibrator = LogisticCalibrator(calibrator) if calibrator else None
        # Words scored below this are "not covered": callers should treat them as unknown.
        self.min_confidence = min_confidence
        # Known words also get one-edit neighbours ("heo" -> "theo") at this penalty; None disables.
        self.realword_penalty = realword_penalty
        self.last_details: List[Dict] = []
        self._index: Dict[str, Set[str]] = defaultdict(set)
        self._keys_by_len: Dict[int, Set[str]] = defaultdict(set)
        self._deletes: Dict[str, Set[str]] = defaultdict(set)
        self._tone_index: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
        self._cache: Dict[str, List[Candidate]] = {}
        for word in self.unigrams:
            self._index_word(word)

    # -- building ----------------------------------------------------------

    def _index_word(self, word: str) -> None:
        if word in (BOS, NUM) or not any(ch.isalpha() for ch in word):
            return
        key = skeleton(word)
        self._index[key].add(word)
        self._keys_by_len[len(key)].add(key)
        self._tone_index[_tone_key(word)].add(word)
        for variant in _deletion_variants(key):
            self._deletes[variant].add(key)

    def add_texts(
        self,
        texts: Iterable[str],
        weight: int = 1,
        keep_words: Optional[Set[str]] = None,
    ) -> "FuzzyNormalizer":
        """Count clean text. Pass ``keep_words`` for question text so leftover slang/Telex is cleaned first."""
        self._cache.clear()
        for text in texts:
            tokens = [BOS] + [
                _lm_token(w) for w in canonicalize_words(split_words(text), keep_words)
            ]
            for prev, word in zip(tokens, tokens[1:]):
                if word not in self.unigrams:
                    self._index_word(word)
                self.unigrams[word] += weight
                self.bigrams[(prev, word)] += weight
            self.unigrams[BOS] += weight
            self._total += weight * len(tokens)
        return self

    @classmethod
    def from_corpus(cls, sources: Dict[str, List[str]], **kwargs) -> "FuzzyNormalizer":
        """Build from ``{source: [texts]}`` as produced by ``collect_corpus`` / ``merge_sources``."""
        norm = cls(**kwargs)
        keep_words = {
            w.lower()
            for s, texts in sources.items()
            if s != "question"
            for t in texts
            for w in split_words(t)
        }
        for source, texts in sources.items():
            norm.add_texts(
                texts, keep_words=keep_words if source == "question" else None
            )
        return norm

    def save(self, path: str) -> None:
        data = {
            "unigrams": self.unigrams,
            "bigrams": {f"{a}\t{b}": c for (a, b), c in self.bigrams.items()},
            "smoothing": self.smoothing,
            "fuzzy_penalty": self.fuzzy_penalty,
            "max_edit": self.max_edit,
            "retone_penalty": self.retone_penalty,
            "squeeze_penalty": self.squeeze_penalty,
            "split_penalty": self.split_penalty,
            "vni_penalty": self.vni_penalty,
            "temperature": self.temperature,
            "calibrator": self.calibrator.weights if self.calibrator else None,
            "min_confidence": self.min_confidence,
            "realword_penalty": self.realword_penalty,
        }
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: str) -> "FuzzyNormalizer":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        bigrams = {tuple(k.split("\t")): c for k, c in data.pop("bigrams").items()}
        return cls(bigrams=bigrams, **data)

    # -- scoring -----------------------------------------------------------

    def _logp(self, prev: str, word: str) -> float:
        vocab = len(self.unigrams) + 1
        p_uni = (self.unigrams.get(word, 0) + 0.1) / (self._total + 0.1 * vocab)
        return math.log(
            (self.bigrams.get((prev, word), 0) + self.smoothing * p_uni)
            / (self.unigrams.get(prev, 0) + self.smoothing)
        )

    def _known(self, word: str) -> bool:
        return self.unigrams.get(word, 0) > 0

    def _corpus_spelling(self, word: str) -> str:
        """Map tone-placement variants (hủy/huỷ, hòa/hoà) to the spelling seen in clean text."""
        if self._known(word):
            return word
        variants = self._tone_index.get(_tone_key(word))
        return max(variants, key=self.unigrams.__getitem__) if variants else word

    def _readings(self, low: str, retone: bool = True) -> Dict[str, Tuple[float, str]]:
        """Standard readings of one lowercase alphabetic token -> (penalty, kind)."""
        found: Dict[str, Tuple[float, str]] = {}

        def add(reading: str, penalty: float, kind: str) -> None:
            reading = " ".join(self._corpus_spelling(w) for w in reading.split())
            if reading not in found or penalty < found[reading][0]:
                found[reading] = (penalty, kind)

        for reading in set(LEXICON.get(low, ())) | _LEXICON_BY_STRIPPED.get(
            strip_accents(low), set()
        ):
            add(reading, 0.0, "lexicon")
        same_skeleton = self._index.get(skeleton(low), set())
        if not has_diacritics(low):
            for reading in same_skeleton:
                add(reading, 0.0, "accent")
            decoded = telex_decode(low)
            if decoded:
                add(decoded, 0.0, "telex")
        elif self._known(low):
            add(low, 0.0, "keep")
            if retone:
                for reading in same_skeleton:
                    add(reading, self.retone_penalty, "retone")
        else:
            marks = _marks(low)
            for reading in same_skeleton:
                # Accented teencode ("wán", "kó") keeps its marks; otherwise the tone itself is wrong.
                if _marks(reading) == marks:
                    add(reading, 0.0, "teen")
                else:
                    add(reading, self.retone_penalty / 2, "retone")
        return found

    def _split_candidates(self, word: str, low: str) -> List[Candidate]:
        """Readings for two words typed without a space ("doanhthu", "KiềuPhong")."""
        camel = [
            i
            for i in range(1, len(word))
            if word[i].isupper() and word[i - 1].isalpha() and not word[i - 1].isupper()
        ]
        points = camel or range(2, len(low) - 1)
        penalty = 0.2 if camel else self.split_penalty
        out: List[Candidate] = []
        for i in points:
            left = self._top_readings(low[:i])
            right = self._top_readings(low[i:])
            for l in left:
                for r in right:
                    text = f"{l} {r}"
                    out.append((text, tuple(text.split()), penalty, "split"))
        return out

    def _top_readings(self, low: str, k: int = 3) -> List[str]:
        readings = self._readings(low, retone=False)
        free = [r for r, (p, _) in readings.items() if p == 0.0]
        return sorted(
            free, key=lambda r: -sum(self.unigrams.get(w, 0) for w in r.split())
        )[:k]

    def _near_keys(self, key: str) -> Set[str]:
        """Indexed skeletons at edit distance exactly 1 (via shared single-character deletions)."""
        found: Set[str] = set()
        for variant in _deletion_variants(key):
            found |= self._deletes.get(variant, set())
        return {k for k in found if k != key and edit_distance(key, k, 1) == 1}

    def _fuzzy_candidates(
        self, low: str, penalty: Optional[float] = None
    ) -> List[Candidate]:
        key = skeleton(low)
        penalty = self.fuzzy_penalty if penalty is None else penalty
        if len(key) < 7 or self.max_edit < 1:
            return [
                (r, (r,), penalty, "fuzzy")
                for other in self._near_keys(key)
                for r in self._index[other]
            ]
        max_edit = self.max_edit + 1
        out: List[Candidate] = []
        for length in range(len(key) - max_edit, len(key) + max_edit + 1):
            for other in self._keys_by_len.get(length, ()):
                dist = edit_distance(key, other, max_edit)
                if 0 < dist <= max_edit:
                    out.extend(
                        (r, (r,), penalty * dist, "fuzzy") for r in self._index[other]
                    )
        return out

    def candidates(self, word: str) -> List[Candidate]:
        cached = self._cache.get(word)
        if cached is None:
            cached = self._cache[word] = self._build_candidates(word)
        return cached

    def _build_candidates(self, word: str) -> List[Candidate]:
        fixed = nfc(word).translate(_LOOKALIKES)
        if fixed != word:
            return self._build_candidates(fixed)
        low = word.lower()
        keep: Candidate = (word, (_lm_token(word),), 0.0, "keep")
        if not any(ch.isalpha() for ch in low):
            return [keep]
        if any(ch.isdigit() for ch in low):
            squeezed = squeeze_repeats(low, 1)
            if squeezed != low:
                return self._build_candidates(squeezed)
            money = re.fullmatch(r"(\d+)(?:dd?|đ|d9)", low)
            if money:
                return [(money.group(1) + "đ", (NUM,), 0.0, "money")]
            vni = vni_decode(low)
            if not vni:
                keep_out = [keep]
            else:
                vni = self._corpus_spelling(vni)
                # A VNI-typed word is not a number, and is rarely meant literally (\"a4\" paper is).
                keep_out = [
                    (word, (low,), self.vni_penalty, "keep"),
                    (vni, (vni,), 0.0, "vni"),
                ]
            glued = re.fullmatch(r"([^\W\d_]{2,})(\d+)", low)
            if glued:
                for reading in self._top_readings(glued.group(1)):
                    keep_out.append(
                        (
                            f"{reading} {glued.group(2)}",
                            tuple(reading.split()) + (NUM,),
                            self.vni_penalty,
                            "glued",
                        )
                    )
            return keep_out

        found = self._readings(low)
        if re.search(r"(.)\1\1", low):
            for keep_n in (1, 2):
                squeezed = squeeze_repeats(low, keep_n)
                extra = dict(self._readings(squeezed))
                if self._known(squeezed):
                    extra[squeezed] = (0.0, "keep")
                for reading, (penalty, _) in extra.items():
                    if (
                        reading not in found
                        or penalty + self.squeeze_penalty < found[reading][0]
                    ):
                        found[reading] = (penalty + self.squeeze_penalty, "squeeze")
        found.pop(low, None)
        out = [keep] + [
            (r, tuple(r.split()), p, kind) for r, (p, kind) in found.items()
        ]

        if not self._known(low) and len(low) >= 4:
            exact = any(p == 0.0 for p, _ in found.values())
            if not exact or any(ch.isupper() for ch in word[1:]):
                out.extend(self._split_candidates(word, low))
            if self.max_edit > 0 and not exact:
                out.extend(self._fuzzy_candidates(low))
        if (
            self.realword_penalty is not None
            and len(low) >= 3
            and (self._known(low) or found)
        ):
            seen = {c[0] for c in out}
            out.extend(
                c
                for c in self._fuzzy_candidates(low, self.realword_penalty)
                if c[0] not in seen
            )
        return out

    def analyze_words(self, words: Sequence[str]) -> List[Tuple[str, float]]:
        """Per input word: (most probable reading, confidence that it is right).

        Confidence is the calibrated probability when a calibrator is attached, else the raw
        posterior. Per-word details are kept in ``self.last_details``.
        """
        self.last_details = []
        if not words:
            return []
        lattice = [self.candidates(w) for w in words]
        # Scores are divided by the temperature: >1 flattens the posterior, making confidence more cautious.
        scale = 1.0 / self.temperature
        first = [scale * (sum(self._seq_logp(BOS, c[1])) - c[2]) for c in lattice[0]]
        # trans[i-1][j][k]: log-score of candidate k at word i after candidate j at word i-1
        trans = [
            [
                [
                    scale * (sum(self._seq_logp(prev[1][-1], cand[1])) - cand[2])
                    for cand in lattice[i]
                ]
                for prev in lattice[i - 1]
            ]
            for i in range(1, len(words))
        ]
        alpha = [first]
        for t in trans:
            alpha.append(
                [
                    _logsumexp([alpha[-1][j] + t[j][k] for j in range(len(t))])
                    for k in range(len(t[0]))
                ]
            )
        beta = [[0.0] * len(lattice[-1])]
        for t in reversed(trans):
            beta.insert(
                0,
                [
                    _logsumexp([t[j][k] + beta[0][k] for k in range(len(t[j]))])
                    for j in range(len(t))
                ],
            )
        z = _logsumexp(alpha[-1])

        out = []
        for i, word in enumerate(words):
            posterior: Dict[str, float] = defaultdict(float)
            origin: Dict[str, Tuple[float, str]] = {}
            for k, (a, b) in enumerate(zip(alpha[i], beta[i])):
                cand = lattice[i][k]
                text = cand[0] if k == 0 else match_case(word, cand[0])
                posterior[text] += math.exp(a + b - z)
                if text not in origin or cand[2] < origin[text][0]:
                    origin[text] = (cand[2], cand[3])
            ranked = sorted(posterior.items(), key=lambda kv: -kv[1])
            best = ranked[0][0]
            share, entropy, group_size = self._ambiguity(word, best)
            detail = {
                "input": word,
                "output": best,
                "posterior": min(ranked[0][1], 1.0),
                "runner_up": ranked[1][1] if len(ranked) > 1 else 0.0,
                "n_outputs": len(ranked),
                "penalty": origin[best][0],
                "kind": origin[best][1],
                "prior_share": share,
                "prior_entropy": entropy,
                "group_size": group_size,
            }
            if not self._verifiable(best):
                detail["confidence"] = 0.0
            elif self.calibrator:
                detail["confidence"] = self.calibrator.predict(
                    self.calibration_features(detail)
                )
            else:
                detail["confidence"] = detail["posterior"]
            self.last_details.append(detail)
            out.append((best, detail["confidence"]))
        return out

    def _ambiguity(self, word: str, output: str) -> Tuple[float, float, int]:
        """How often clean text uses ``output`` among all spellings sharing the input's letters.

        Returns (share of the chosen reading, entropy over the spellings, number of spellings).
        """
        group = self._index.get(skeleton(nfc(word).lower()), set())
        counts = {w: self.unigrams.get(w, 0) for w in group}
        total = sum(counts.values())
        if not total:
            return 1.0, 0.0, 0
        first = nfc(output).lower().split()[0]
        entropy = -sum(c / total * math.log(c / total) for c in counts.values() if c)
        return counts.get(first, 0) / total, entropy, len(group)

    def calibration_features(self, detail: Dict) -> List[float]:
        def logit(p: float) -> float:
            p = min(max(p, 1e-6), 1 - 1e-6)
            return math.log(p / (1 - p))

        low_in = nfc(detail["input"]).lower()
        out_words = nfc(detail["output"]).lower().split()
        return [
            1.0,
            logit(detail["posterior"]),
            logit(detail["runner_up"]),
            float(" ".join(out_words) != low_in),
            float(has_diacritics(low_in)),
            detail["penalty"],
            math.log1p(detail["n_outputs"]),
            math.log1p(min(self.unigrams.get(_lm_token(w), 0) for w in out_words)),
            math.log1p(self.unigrams.get(_lm_token(low_in), 0)),
            min(len(low_in), 12) / 12,
            float(len(out_words) > 1),
            math.log(detail["prior_share"] + 1e-3),
            detail["prior_entropy"],
            math.log1p(detail["group_size"]),
        ] + [float(detail["kind"] == kind) for kind in KINDS]

    def analyze(self, text: str) -> List[Dict]:
        """Per word of ``text``: input, output, confidence and whether it is covered (trustworthy)."""
        self.analyze_words(split_words(text))
        return [
            dict(d, covered=d["confidence"] >= self.min_confidence)
            for d in self.last_details
        ]

    def _verifiable(self, text: str) -> bool:
        """Every output word is attested in clean text (or is a number/code we pass through)."""
        return all(
            any(ch.isdigit() for ch in t) or self._known(t.lower())
            for t in text.split()
        )

    def normalize_words(self, words: Sequence[str]) -> List[str]:
        """Best reading per input word (a reading may be several words, e.g. ``dthu`` -> ``doanh thu``)."""
        return [text for text, _ in self.analyze_words(words)]

    def _seq_logp(self, prev: str, tokens: Tuple[str, ...]) -> List[float]:
        out = []
        for token in tokens:
            out.append(self._logp(prev, token))
            prev = token
        return out

    def predict_words(self, batch: Sequence[Sequence[str]]) -> List[List[str]]:
        return [self.normalize_words(words) for words in batch]

    def normalize(self, text: str) -> str:
        """Rewrite words in place, keeping punctuation and spacing."""
        text = nfc(text)
        matches = list(WORD_RE.finditer(text))
        outputs = self.normalize_words([m.group() for m in matches])
        parts, last = [], 0
        for m, out in zip(matches, outputs):
            parts.append(text[last : m.start()])
            parts.append(out)
            last = m.end()
        parts.append(text[last:])
        return "".join(parts)


class EntityMatcher:
    """Accent- and typo-tolerant lookup of known names inside free text."""

    def __init__(self, names: Iterable[str]):
        self.names = list(
            dict.fromkeys(
                nfc(str(n)).strip() for n in names if n is not None and str(n).strip()
            )
        )
        self._tokens = [[w.lower() for w in split_words(n)] for n in self.names]
        self._keys = [[skeleton(w) for w in tokens] for tokens in self._tokens]
        self._by_key: Dict[str, Set[int]] = defaultdict(set)
        for i, keys in enumerate(self._keys):
            for key in keys:
                self._by_key[key].add(i)

    @staticmethod
    def _token_score(
        name_tok: str, name_key: str, query: Sequence[Tuple[str, str]]
    ) -> float:
        best = 0.0
        for q_tok, q_key in query:
            if q_tok == name_tok:
                return 1.0
            # Same letters but different/missing accents ranks just below an exact match.
            score = 0.98 if q_key == name_key else 0.98 * similarity(q_key, name_key)
            best = max(best, score)
        return best

    def find(
        self, text: str, min_score: float = 0.8, top_k: int = 5
    ) -> List[Tuple[str, float]]:
        """Names mentioned in ``text`` as ``(exact catalog name, score in [0, 1])``, best first.

        Score = share of the name's characters found in the question, so a name whose
        size/variant is omitted ("sting dau" vs "Sting dâu 330ml") scores lower than an exact one.
        """
        query = [(w.lower(), skeleton(w)) for w in split_words(text)]
        ids: Set[int] = set()
        for _, key in query:
            ids |= self._by_key.get(key, set())
        results = []
        for i in ids:
            weights = [len(t) for t in self._tokens[i]]
            total = sum(weights) or 1
            score = (
                sum(
                    w * self._token_score(t, k, query)
                    for w, t, k in zip(weights, self._tokens[i], self._keys[i])
                )
                / total
            )
            if score >= min_score:
                results.append((self.names[i], round(score, 4)))
        results.sort(key=lambda r: (-r[1], -len(r[0]), r[0]))
        return results[:top_k]
