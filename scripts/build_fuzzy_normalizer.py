"""Build the calibrated fuzzy normalizer and measure coverage at zero errors.

Six folds of train businesses are held out in turn. For each fold, the normalizer is built
without that fold's questions, the confidence calibrator is fitted on the *other* folds, and the
zero-error threshold is also chosen on the other folds, so the reported numbers are unbiased.

    python scripts/build_fuzzy_normalizer.py --train-dir data/train --output models/fuzzy_normalizer.json
"""

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.normalizer.encoder_normalizer import SHARED, collect_corpus, merge_sources
from src.normalizer.fuzzy_normalizer import FuzzyNormalizer, LogisticCalibrator, _tone_key
from src.normalizer.vn_text import (
    EXTREME_NOISE,
    LEXICON,
    has_diacritics,
    make_pairs,
    nfc,
    split_words,
)

NOISE = {"standard": {}, "extreme": EXTREME_NOISE}
VAL_COPIES = {"question": 2, "answer": 1, "table": 1}
NORM_KWARGS: dict = {}


def build(corpus, train_biz, context_biz=()):
    norm = FuzzyNormalizer.from_corpus(
        merge_sources(corpus, list(train_biz) + [SHARED]), **NORM_KWARGS
    )
    # At inference the business's own README/table text is available (never its questions).
    for biz in context_biz:
        norm.add_texts(corpus[biz].get("readme", []) + corpus[biz].get("table", []))
    return norm


def records_for_fold(corpus, fold, others, trusted, readings, seed):
    """(features, correct, noise name) for every trustworthy gold word of the fold's businesses."""
    norm = build(corpus, others, fold)
    val_src = merge_sources(corpus, fold)
    rows = []
    for name, noise in NOISE.items():
        for source in VAL_COPIES:
            # Other sources are still passed so question cleanup knows which words are catalog names.
            pairs = make_pairs(
                val_src, {source: VAL_COPIES[source]}, random.Random(seed), **noise
            )
            for noisy, targets in pairs:
                norm.analyze_words(noisy)
                for target, detail in zip(targets, norm.last_details):
                    words = target.split()
                    # Skip gold that is itself owner shorthand ("k", "dt") or never system-written.
                    if any(
                        w in LEXICON and w not in readings and not has_diacritics(w)
                        for w in words
                    ):
                        continue
                    if not all(w in trusted for w in words):
                        continue
                    out = nfc(detail["output"]).lower().split()
                    correct = len(out) == len(words) and all(
                        _tone_key(a) == _tone_key(b) for a, b in zip(out, words)
                    )
                    verifiable = detail["confidence"] > 0.0
                    rows.append(
                        (
                            norm.calibration_features(detail),
                            correct,
                            name,
                            verifiable,
                            (detail["input"], detail["output"], target, detail["kind"]),
                            source,
                        )
                    )
    return rows


def zero_error_threshold(scores, correct):
    wrong = [s for s, ok in zip(scores, correct) if not ok]
    return max(wrong) + 1e-12 if wrong else 0.0


def coverage(scores, correct, threshold):
    covered = [ok for s, ok in zip(scores, correct) if s >= threshold]
    return len(covered) / max(len(scores), 1), sum(not ok for ok in covered)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--train-dir", default="data/train")
    parser.add_argument(
        "--corpus-cache",
        default="",
        help="JSON produced by collect_corpus (skips ~10 min of Excel reading)",
    )
    parser.add_argument("--output", default="models/fuzzy_normalizer.json")
    parser.add_argument("--folds", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--realword-penalty",
        type=float,
        default=None,
        help="also consider one-edit neighbours of known words (catches 'heo' for 'theo')",
    )
    args = parser.parse_args()
    if args.realword_penalty is not None:
        NORM_KWARGS["realword_penalty"] = args.realword_penalty

    if args.corpus_cache and Path(args.corpus_cache).exists():
        corpus = json.loads(Path(args.corpus_cache).read_text(encoding="utf-8"))
    else:
        corpus = collect_corpus(Path(args.train_dir))
        if args.corpus_cache:
            Path(args.corpus_cache).write_text(
                json.dumps(corpus, ensure_ascii=False), encoding="utf-8"
            )

    businesses = sorted(b for b in corpus if b != SHARED)
    random.Random(args.seed).shuffle(businesses)
    folds = [sorted(businesses[i :: args.folds]) for i in range(args.folds)]
    trusted = {
        w.lower()
        for src in corpus.values()
        for s, texts in src.items()
        if s != "question"
        for t in texts
        for w in split_words(t)
    }
    readings = {w for rs in LEXICON.values() for r in rs for w in r.split()}

    records = []
    for k, fold in enumerate(folds):
        others = [b for b in businesses if b not in fold]
        records.append(
            records_for_fold(corpus, fold, others, trusted, readings, args.seed + k)
        )
        print(f"fold {k}: {fold} -> {len(records[-1])} scored words")

    def fit(fold_ids):
        rows = [r for i in fold_ids for r in records[i] if r[3]]
        return LogisticCalibrator.fit([r[0] for r in rows], [r[1] for r in rows])

    def scores(calibrator, rows):
        return [calibrator.predict(r[0]) if r[3] else 0.0 for r in rows]

    # Out-of-fold calibrated scores: each fold scored by a calibrator that never saw it.
    oof = [
        scores(fit([j for j in range(len(folds)) if j != k]), records[k])
        for k in range(len(folds))
    ]

    def pooled(fold_ids, noise, source):
        pairs = [
            (s, r[1])
            for i in fold_ids
            for s, r in zip(oof[i], records[i])
            if r[2] == noise and r[5] == source
        ]
        return [p[0] for p in pairs], [p[1] for p in pairs]

    # The threshold is set on question text: that is what the normalizer sees at inference.
    print(
        "\nheld-out folds, threshold = zero errors on question text (standard noise) of the other folds:"
    )
    totals = {}
    for k in range(len(folds)):
        threshold = zero_error_threshold(
            *pooled([j for j in range(len(folds)) if j != k], "standard", "question")
        )
        for source in VAL_COPIES:
            for name in NOISE:
                s, c = pooled([k], name, source)
                cov, errs = coverage(s, c, threshold)
                t = totals.setdefault((source, name), [0.0, 0, 0])
                t[0] += cov * len(s)
                t[1] += errs
                t[2] += len(s)
    for (source, name), (cov, errs, n) in totals.items():
        print(
            f"  {source:<8} {name:<8} coverage={cov / n:.4f} errors={errs} of {n} words"
        )

    final_threshold = zero_error_threshold(
        *pooled(range(len(folds)), "standard", "question")
    )
    final = build(corpus, businesses)
    final.calibrator = fit(range(len(folds)))
    final.min_confidence = final_threshold
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    final.save(args.output)
    print(f"\nsaved {args.output} (min_confidence={final_threshold:.4f})")


if __name__ == "__main__":
    main()
