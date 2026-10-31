"""Vietnamese noisy-text helpers shared by encoder training and inference.

The encoder normalizer tags every input word with one label:
- ``<KEEP>``: leave the word unchanged,
- ``<TELEX>``: decode raw Telex keystrokes (``ddieenj`` -> ``điện``),
- a standard lowercase form (``dthu`` -> ``doanh thu``, ``dau`` -> ``dâu``).
At inference the label is restricted to candidates that are plausible for the word.
"""

from __future__ import annotations

import random
import re
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

KEEP = "<KEEP>"
TELEX = "<TELEX>"

WORD_RE = re.compile(r"\w+")
_DIACRITIC_RE = re.compile(
    "[àáảãạăắằẳẵặâấầẩẫậèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵđ]"
)

Pair = Tuple[List[str], List[str]]


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    base = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return base.replace("đ", "d").replace("Đ", "D")


def has_diacritics(text: str) -> bool:
    return bool(_DIACRITIC_RE.search(nfc(text).lower()))


def split_words(text: str) -> List[str]:
    return WORD_RE.findall(nfc(text))


def looks_clean(text: str, min_ratio: float = 0.35) -> bool:
    """True when enough words carry diacritics to trust the text as a clean target."""
    words = [w for w in split_words(text) if any(ch.isalpha() for ch in w)]
    if not words:
        return False
    return sum(has_diacritics(w) for w in words) / len(words) >= min_ratio


def match_case(source: str, text: str) -> str:
    if len(source) > 1 and source.isupper():
        return text.upper()
    if source[:1].isupper():
        return text[:1].upper() + text[1:]
    return text


# Spelling variants that teencode swaps freely; both sides collapse to the same skeleton.
_SKELETON_RULES = [
    (re.compile(pattern), repl)
    for pattern, repl in [
        (r"ngh", "ng"),
        (r"gh", "g"),
        (r"ph", "f"),
        (r"qu", "w"),
        (r"gi", "j"),
        (r"dz", "d"),
        (r"z", "d"),
        (r"ck", "ch"),
        (r"k(?!h)", "c"),
        (r"(?<=[bcdfghjklmnpqrstvwx])y", "i"),
    ]
]


def skeleton(word: str) -> str:
    s = strip_accents(nfc(word)).lower()
    for pattern, repl in _SKELETON_RULES:
        s = pattern.sub(repl, s)
    return s


# ---------------------------------------------------------------------------
# Telex
# ---------------------------------------------------------------------------

_TONE_TO_KEY = {
    "\u0301": "s",
    "\u0300": "f",
    "\u0309": "r",
    "\u0303": "x",
    "\u0323": "j",
}
_KEY_TO_TONE = {key: tone for tone, key in _TONE_TO_KEY.items()}
_TELEX_PAIRS = [
    ("uow", "ươ"),
    ("dd", "đ"),
    ("aa", "â"),
    ("aw", "ă"),
    ("ee", "ê"),
    ("oo", "ô"),
    ("ow", "ơ"),
    ("uw", "ư"),
]
_SYLLABLE_RE = re.compile(
    r"^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?"
    r"([aăâeêioôơuưy]{1,3})"
    r"(ch|ng|nh|[cmnpt])?$"
)


def to_telex(word: str, tone_after_vowel: bool = False) -> str:
    """Render a word as the raw keystrokes of a Telex IME that failed to compose.

    ``tone_after_vowel`` types the tone key right after the vowels ("thasng") instead of at the end.
    """
    out: List[str] = []
    tone = ""
    for ch in unicodedata.normalize("NFD", word):
        if ch in _TONE_TO_KEY:
            tone = _TONE_TO_KEY[ch]
        elif ch == "\u0302" and out:
            out[-1] *= 2
        elif ch in ("\u0306", "\u031b") and out:
            out[-1] += "w"
        elif ch == "đ":
            out.append("dd")
        elif ch == "Đ":
            out.append("DD")
        else:
            out.append(ch)
    if tone and tone_after_vowel:
        vowels = [i for i, piece in enumerate(out) if piece[:1].lower() in "aeiouy"]
        if vowels and vowels[-1] < len(out) - 1:
            out.insert(vowels[-1] + 1, tone)
            return "".join(out)
    return "".join(out) + tone


def _place_tone(syllable: str, match: re.Match, tone: str) -> str:
    start, end = match.span(2)
    nucleus = syllable[start:end]
    marked = [i for i, ch in enumerate(nucleus) if ch in "ăâêôơư"]
    if marked:
        idx = marked[-1]
    elif len(nucleus) == 1:
        idx = 0
    elif match.group(3):
        idx = len(nucleus) - 1
    elif len(nucleus) == 3:
        idx = 1
    else:
        idx = 0
    pos = start + idx
    return syllable[:pos] + nfc(syllable[pos] + tone) + syllable[pos + 1 :]


def telex_decode(word: str) -> Optional[str]:
    """Decode one raw-Telex syllable (lowercase result), or None if it is not Telex.

    The tone key may sit anywhere after the first vowel ("thangs", "thasng"), and a lone
    ``w`` is ư ("nhw" -> "như").
    """
    low = word.lower()
    if not re.fullmatch(r"[a-z]{2,10}", low):
        return None
    first_vowel = next((i for i, ch in enumerate(low) if ch in "aeiouyw"), None)
    if first_vowel is None:
        return None
    tone = ""
    body = []
    for i, ch in enumerate(low):
        # No Vietnamese final consonant uses s/f/r/x/j, so after a vowel they are tone keys.
        if i > first_vowel and ch in _KEY_TO_TONE and not tone:
            tone = _KEY_TO_TONE[ch]
        else:
            body.append(ch)
    syllable = "".join(body)
    for raw, composed in _TELEX_PAIRS:
        syllable = syllable.replace(raw, composed)
    syllable = syllable.replace("w", "ư")
    if syllable == low:
        return None
    match = _SYLLABLE_RE.match(syllable)
    if not match:
        return None
    if tone:
        syllable = _place_tone(syllable, match, tone)
    return nfc(syllable)


# ---------------------------------------------------------------------------
# VNI (digits as accent keys: 1-5 tones, 6 âêô, 7 ơư, 8 ă, 9 đ)
# ---------------------------------------------------------------------------

_VNI_TONES = {"1": "\u0301", "2": "\u0300", "3": "\u0309", "4": "\u0303", "5": "\u0323"}
_VNI_KEYS = {tone: key for key, tone in _VNI_TONES.items()}
_VNI_MARKS = {"6": ("aeo", "\u0302"), "7": ("ou", "\u031b"), "8": ("a", "\u0306")}


def to_vni(word: str) -> str:
    out: List[str] = []
    tone = ""
    for ch in unicodedata.normalize("NFD", word):
        if ch in _VNI_KEYS:
            tone = _VNI_KEYS[ch]
        elif ch == "\u0302":
            out.append("6")
        elif ch == "\u031b":
            out.append("7")
        elif ch == "\u0306":
            out.append("8")
        elif ch in "đĐ":
            out.append("d9" if ch == "đ" else "D9")
        else:
            out.append(ch)
    return "".join(out) + tone


def vni_decode(word: str) -> Optional[str]:
    """Decode one VNI-typed syllable ("tie6n2" -> "tiền"), or None."""
    low = word.lower()
    if not re.fullmatch(r"[a-zđ][a-zđ1-9]{1,11}", low) or not re.search(r"[1-9]", low):
        return None
    chars: List[str] = []
    tone = ""
    for ch in low:
        if ch in _VNI_TONES:
            if tone:
                return None
            tone = _VNI_TONES[ch]
        elif ch == "9":
            idx = next((i for i, c in enumerate(chars) if c == "d"), None)
            if idx is None:
                return None
            chars[idx] = "đ"
        elif ch in _VNI_MARKS:
            bases, mark = _VNI_MARKS[ch]
            idx = next(
                (i for i in range(len(chars) - 1, -1, -1) if chars[i] in bases), None
            )
            if idx is None:
                return None
            chars[idx] = nfc(chars[idx] + mark)
            if ch == "7" and chars[idx] == "ơ" and idx and chars[idx - 1] == "u":
                chars[idx - 1] = "ư"
        else:
            chars.append(ch)
    syllable = "".join(chars)
    match = _SYLLABLE_RE.match(syllable)
    if not match:
        return None
    return nfc(_place_tone(syllable, match, tone) if tone else syllable)


def squeeze_repeats(word: str, keep: int = 1) -> str:
    """Shrink runs of 3+ identical letters ("nhiềuuuu") to ``keep`` letters; digits are untouched."""
    return re.sub(r"([^\W\d_])\1{2,}", lambda m: m.group(1) * keep, word)


# ---------------------------------------------------------------------------
# Slang / regional lexicon
# ---------------------------------------------------------------------------

# noisy token -> possible standard readings; the encoder picks one from context.
LEXICON: Dict[str, List[str]] = {
    # chat shorthand and teencode
    "dthu": ["doanh thu"],
    "bn": ["bao nhiêu", "bạn"],
    "bnhiu": ["bao nhiêu"],
    "bnhieu": ["bao nhiêu"],
    "nhiu": ["nhiêu", "nhiều"],
    "nhìu": ["nhiều"],
    "dc": ["được"],
    "đc": ["được"],
    "sp": ["sản phẩm"],
    "nv": ["nhân viên"],
    "kh": ["khách hàng", "không"],
    "tm": ["tiền mặt"],
    "ck": ["chiết khấu", "chuyển khoản"],
    "sl": ["số lượng"],
    "th": ["tháng"],
    "đh": ["đơn hàng"],
    "ko": ["không"],
    "k": ["không"],
    "khum": ["không"],
    "hok": ["không"],
    "hem": ["không"],
    "mik": ["mình"],
    "mk": ["mình"],
    "ng": ["người"],
    "ngừi": ["người"],
    "cko": ["cho"],
    "hnay": ["hôm nay"],
    "hqua": ["hôm qua"],
    "bh": ["bây giờ"],
    "trc": ["trước"],
    "vs": ["với"],
    "r": ["rồi"],
    "thui": ["thôi"],
    "lun": ["luôn"],
    "bít": ["biết"],
    "z": ["vậy"],
    "zậy": ["vậy"],
    "dzậy": ["vậy"],
    "mí": ["mấy"],
    "ntn": ["như thế nào"],
    "dk": ["được"],
    "đk": ["được"],
    "hk": ["không"],
    "hong": ["không"],
    "hum": ["hôm"],
    "bjo": ["bây giờ"],
    "bgio": ["bây giờ"],
    "thg": ["tháng"],
    "thág": ["tháng"],
    "tg": ["thời gian"],
    "mn": ["mọi người"],
    "lm": ["làm"],
    "rùi": ["rồi"],
    "zùi": ["rồi"],
    "ròi": ["rồi"],
    "dt": ["doanh thu", "điện thoại"],
    "đt": ["điện thoại"],
    "bnh": ["bao nhiêu"],
    "kq": ["kết quả"],
    "tt": ["thanh toán"],
    "hđ": ["hoá đơn"],
    "hd": ["hoá đơn"],
    "nvien": ["nhân viên"],
    "spham": ["sản phẩm"],
    "lnhuan": ["lợi nhuận"],
    "ak": ["à"],
    "iu": ["yêu"],
    # regional words (Central / Southern)
    "mô": ["nào", "đâu"],
    "rứa": ["vậy", "thế"],
    "ri": ["vậy"],
    "chừ": ["giờ"],
    "hỉ": ["nhỉ"],
    "vầy": ["vậy"],
    "mắc": ["đắt"],
    "dzô": ["vào"],
    "ni": ["này"],
    "nì": ["này"],
    "mần": ["làm"],
    "chi": ["gì"],
    "răng": ["sao"],
    "tê": ["kia"],
    "nớ": ["đó"],
    "nhứt": ["nhất"],
    "vô": ["vào"],
    "zô": ["vào"],
    "hông": ["không"],
    "hổng": ["không"],
}

# Tokens rewritten even inside "clean" target text, because they never need context.
FORWARD_SAFE: Set[str] = {
    "dthu",
    "bnhiu",
    "bnhieu",
    "nhìu",
    "dc",
    "đc",
    "sp",
    "nv",
    "tm",
    "sl",
    "đh",
    "vs",
    "ko",
    "khum",
    "hok",
    "mik",
    "ngừi",
    "cko",
    "hnay",
    "hqua",
    "trc",
    "thui",
    "lun",
    "bít",
    "zậy",
    "dzậy",
    "rứa",
    "mần",
    "nhứt",
    "zô",
    "ntn",
    "đk",
    "bjo",
    "bgio",
    "thg",
    "thág",
    "rùi",
    "zùi",
    "nvien",
    "spham",
    "lnhuan",
    "dzô",
    "bnh",
    "hđ",
    "kq",
}

REVERSE_LEXICON: Dict[Tuple[str, ...], List[str]] = {}
for _noisy, _readings in LEXICON.items():
    for _reading in _readings:
        REVERSE_LEXICON.setdefault(tuple(_reading.split()), []).append(_noisy)
MAX_PHRASE_LEN = max(len(key) for key in REVERSE_LEXICON)

_LEXICON_BY_STRIPPED: Dict[str, Set[str]] = {}
for _noisy, _readings in LEXICON.items():
    _LEXICON_BY_STRIPPED.setdefault(strip_accents(_noisy), set()).update(_readings)


def _contextual_reading(words: Sequence[str], i: int) -> Optional[str]:
    """Standard reading for ambiguous shorthand when its neighbours settle it."""
    low = words[i].lower()
    prev = words[i - 1].lower() if i else ""
    nxt = words[i + 1].lower() if i + 1 < len(words) else ""
    if low == "nhiu" and prev == "bao":
        return "nhiêu"
    if low == "bn" and nxt != "ơi":
        return "bao nhiêu"
    if low == "z" and not nxt:
        return "vậy"
    return None


def canonicalize_words(
    words: Iterable[str], keep_words: Optional[Set[str]] = None
) -> List[str]:
    """Remove noise already present in 'clean' text so it is not learned as a target.

    Context rules and Telex decoding run only when ``keep_words`` is given (question text);
    words in it are left alone since catalog names such as "Gas" or "Max" look like Telex.
    """
    words = list(words)
    out: List[str] = []
    for i, word in enumerate(words):
        low = word.lower()
        reading = LEXICON[low][0] if low in FORWARD_SAFE else None
        if reading is None and keep_words is not None and low not in keep_words:
            reading = _contextual_reading(words, i) or telex_decode(word)
        out.extend(reading.split() if reading else [word])
    return out


# ---------------------------------------------------------------------------
# Synthetic noise
# ---------------------------------------------------------------------------


def teen_transform(word: str, rng: random.Random) -> str:
    low = word.lower()
    options = []
    if "qu" in low:
        options.append(lambda s: s.replace("qu", "w"))
    if low.startswith("gi") and len(low) > 2:
        options.append(lambda s: "j" + s[2:])
    if "ph" in low:
        options.append(lambda s: s.replace("ph", "f"))
    if low.startswith("c") and len(low) > 1 and strip_accents(low[1]) in "aou":
        options.append(lambda s: "k" + s[1:])
    if low.startswith("d") and len(low) > 1:
        options.append(lambda s: "z" + s[1:])
    return rng.choice(options)(low) if options else word


_TONE_MARKS = list(_TONE_TO_KEY)


def _wrong_tone(word: str, rng: random.Random) -> str:
    decomposed = unicodedata.normalize("NFD", word)
    tones = [i for i, ch in enumerate(decomposed) if ch in _TONE_TO_KEY]
    if not tones:
        return word
    i = tones[0]
    swap = rng.choice([t for t in _TONE_MARKS if t != decomposed[i]] + [""])
    return nfc(decomposed[:i] + swap + decomposed[i + 1 :])


def _typo(word: str, rng: random.Random) -> str:
    if len(word) < 4:
        return word
    i = rng.randrange(len(word) - 1)
    op = rng.randrange(4)
    letter = rng.choice("abcdeghiklmnopqrstuvxy")
    if op == 0:
        return word[:i] + word[i + 1 :]
    if op == 1:
        return word[:i] + letter + word[i:]
    if op == 2:
        return word[:i] + letter + word[i + 1 :]
    return word[:i] + word[i + 1] + word[i] + word[i + 2 :]


# Probabilities for heavy-noise evaluation/training: pass as ``make_pairs(..., **EXTREME_NOISE)``.
EXTREME_NOISE = {
    "unaccent_sentence_p": 0.5,
    "unaccent_word_p": 0.25,
    "lexicon_p": 0.7,
    "teen_p": 0.15,
    "telex_p": 0.08,
    "vni_p": 0.04,
    "typo_p": 0.04,
    "stretch_p": 0.03,
    "wrong_tone_p": 0.04,
    "join_p": 0.04,
}


def make_noisy_pair(
    words: Sequence[str],
    rng: random.Random,
    unaccent_sentence_p: float = 0.35,
    unaccent_word_p: float = 0.15,
    lexicon_p: float = 0.4,
    teen_p: float = 0.05,
    telex_p: float = 0.04,
    lowercase_p: float = 0.5,
    vni_p: float = 0.0,
    typo_p: float = 0.0,
    stretch_p: float = 0.0,
    wrong_tone_p: float = 0.0,
    join_p: float = 0.0,
    keep_words: Optional[Set[str]] = None,
) -> Pair:
    """Corrupt clean words; returns (noisy words, lowercase standard targets) of equal length.

    A target may hold several words when the noisy token covers a phrase ("dthu", "doanhthu").
    """
    clean = canonicalize_words((nfc(w) for w in words), keep_words)
    strip_all = rng.random() < unaccent_sentence_p

    def corrupt(word: str) -> str:
        if any(ch.isdigit() for ch in word):
            return word  # numbers/codes are passed through, never normalized
        roll = rng.random()
        if roll < telex_p and has_diacritics(word):
            out = to_telex(word, tone_after_vowel=rng.random() < 0.4)
        elif roll < telex_p + vni_p and has_diacritics(word):
            out = to_vni(word)
        else:
            out = word
            if rng.random() < wrong_tone_p:
                out = _wrong_tone(out, rng)
            elif strip_all or rng.random() < unaccent_word_p:
                out = strip_accents(out)
            if rng.random() < teen_p:
                out = teen_transform(out, rng)
            if rng.random() < typo_p:
                out = _typo(out, rng)
        if rng.random() < stretch_p and out[-1:].isalpha():
            out += out[-1] * rng.randint(2, 4)
        return out

    noisy: List[str] = []
    targets: List[str] = []
    i = 0
    while i < len(clean):
        for n in range(min(MAX_PHRASE_LEN, len(clean) - i), 0, -1):
            key = tuple(w.lower() for w in clean[i : i + n])
            if key in REVERSE_LEXICON and rng.random() < lexicon_p:
                token = rng.choice(REVERSE_LEXICON[key])
                noisy.append(strip_accents(token) if strip_all else token)
                targets.append(" ".join(key))
                i += n
                break
        else:
            word = clean[i]
            if (
                rng.random() < join_p
                and i + 1 < len(clean)
                and word.isalpha()
                and clean[i + 1].isalpha()
                and min(len(word), len(clean[i + 1])) >= 2
            ):
                partner = clean[i + 1]
                strip = strip_all or rng.random() < 0.5
                noisy.append(
                    "".join(strip_accents(w) if strip else w for w in (word, partner))
                )
                targets.append(f"{word.lower()} {partner.lower()}")
                i += 2
                continue
            noisy.append(corrupt(word))
            targets.append(word.lower())
            i += 1
    if rng.random() < lowercase_p:
        noisy = [w.lower() for w in noisy]
    return noisy, targets


def chunk_words(words: Sequence[str], size: int = 40) -> List[List[str]]:
    return [list(words[i : i + size]) for i in range(0, len(words), size)]


def make_pairs(
    texts_by_source: Dict[str, List[str]],
    copies: Dict[str, int],
    rng: random.Random,
    chunk_size: int = 40,
    **noise_kwargs,
) -> List[Pair]:
    pairs: List[Pair] = []
    keep_words = {
        w.lower()
        for source, texts in texts_by_source.items()
        if source != "question"
        for text in texts
        for w in split_words(text)
    }
    for source, texts in texts_by_source.items():
        source_keep = keep_words if source == "question" else None
        for text in texts:
            for chunk in chunk_words(split_words(text), chunk_size):
                for _ in range(copies.get(source, 0)):
                    pairs.append(
                        make_noisy_pair(
                            chunk, rng, keep_words=source_keep, **noise_kwargs
                        )
                    )
    return pairs


# ---------------------------------------------------------------------------
# Label space
# ---------------------------------------------------------------------------


class LabelSpace:
    def __init__(self, labels: Sequence[str]):
        self.labels = list(labels)
        self.label2id = {label: i for i, label in enumerate(self.labels)}
        self._by_skeleton: Dict[str, List[str]] = {}
        for label in self.labels:
            if label not in (KEEP, TELEX) and " " not in label:
                self._by_skeleton.setdefault(skeleton(label), []).append(label)
        self._cache: Dict[str, Set[str]] = {}

    @classmethod
    def build(
        cls, target_sequences: Iterable[Sequence[str]], min_count: int = 2
    ) -> "LabelSpace":
        counts = Counter(t for seq in target_sequences for t in seq)
        labels = {
            t
            for t, c in counts.items()
            if c >= min_count and any(ch.isalpha() for ch in t)
        }
        labels.update(r for readings in LEXICON.values() for r in readings)
        return cls([KEEP, TELEX] + sorted(labels))

    def candidates(self, word: str) -> Set[str]:
        low = nfc(word).lower()
        cached = self._cache.get(low)
        if cached is not None:
            return cached
        cands = {KEEP}
        if any(ch.isalpha() for ch in low):
            cands.update(self._by_skeleton.get(skeleton(low), ()))
            cands.update(
                r
                for r in _LEXICON_BY_STRIPPED.get(strip_accents(low), ())
                if r in self.label2id
            )
            if telex_decode(low):
                cands.add(TELEX)
        self._cache[low] = cands
        return cands

    def label_for(self, noisy: str, target: str) -> Optional[str]:
        """Training label for a (noisy, target) word, or None if inference could never produce it."""
        low = nfc(noisy).lower()
        if low == target:
            return KEEP
        label = TELEX if telex_decode(low) == target else target
        return label if label in self.candidates(low) else None

    def resolve(self, word: str, label: str) -> str:
        if label == KEEP:
            return word
        out = telex_decode(word) if label == TELEX else label
        return match_case(word, out) if out else word


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------


class LookupBaseline:
    """Context-free baseline: most frequent target seen for each noisy word."""

    def __init__(self, pairs: Iterable[Pair]):
        table: Dict[str, Counter] = {}
        for noisy, targets in pairs:
            for word, target in zip(noisy, targets):
                table.setdefault(word.lower(), Counter())[target] += 1
        self.best = {word: c.most_common(1)[0][0] for word, c in table.items()}

    def predict_words(self, batch: Sequence[Sequence[str]]) -> List[List[str]]:
        return [
            [
                match_case(w, self.best[w.lower()]) if w.lower() in self.best else w
                for w in words
            ]
            for words in batch
        ]


def score_normalization(
    predictions: Sequence[Sequence[str]], pairs: Sequence[Pair]
) -> Dict[str, float]:
    """Word accuracy split by whether the input word was corrupted, plus sentence exact match."""
    noisy_n = noisy_ok = clean_n = clean_ok = sent_ok = 0
    for pred, (noisy, targets) in zip(predictions, pairs):
        all_ok = True
        for out, word, target in zip(pred, noisy, targets):
            ok = nfc(out).lower() == target
            all_ok = all_ok and ok
            if word.lower() == target:
                clean_n += 1
                clean_ok += ok
            else:
                noisy_n += 1
                noisy_ok += ok
        sent_ok += all_ok
    return {
        "noisy_word_acc": round(noisy_ok / max(noisy_n, 1), 4),
        "clean_word_acc": round(clean_ok / max(clean_n, 1), 4),
        "sentence_acc": round(sent_ok / max(len(pairs), 1), 4),
        "noisy_words": noisy_n,
        "clean_words": clean_n,
    }
