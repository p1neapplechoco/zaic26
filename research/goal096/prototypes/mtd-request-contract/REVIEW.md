# Isolated month-to-date comparison contract

The prototype is ready for parent review/promotion; this author has not changed
production files. `intent.patch` applies to `d0fc6ea:src/plan/intent.py` in a
temporary directory. `promotable_test.py` is the production test content for
root to copy to `tests/test_plan_mtd_comparison.py`; it deliberately has no
source-copy fixture or pipeline monkeypatch.

The generic TRAIN rulebook §2 defines month-to-date as day1 through as-of and
its preceding-month counterpart as day1 through the same ordinal, clamped to
the preceding month's last day. A fictional2052 CSV independently proves the
existing gap: the model's full-previous-month denominator passes production
intent checks and yields **-70%**, while the requested prefix yields **+200%**.
Root separately reproduced that gap on native DuckDB1.5.4/frozen SEM36 without
model or GPU work. The checkout has TRAIN businesses101–130; biz135 is absent.

The delta derives a closed, affirmative, unfiltered revenue/percent contract.
Its nested period field reuses `_period_matches` unchanged, so it checks actual
executor bounds rather than insisting on the literal `vs:"previous"`. Correct
bounded ranges pass; selecting a different period kind cannot silently change
what `previous` means. A dedicated strict predicate marker rejects introduced
filters, args, grouping, having, picking and unrelated comparison keys.
Imported model evidence is rederived, and `source_plan` returns `None` before
every automatic branch. No model prompt, engine, raw-source table or teacher
dataset is changed.

The first42-case run changed from **21 failed / 21 passed** on unchanged source
to **42 passed**. Subsequent genuine one-metric reversed-operand probes exposed
an unordered-span error; they and shared courtesy controls produced **5 failed /
42 passed** before correction. The final **48 cases pass**. The corrected
direction scaffold binds `so với` to its denominator, supports a fronted base
and ordered signed `hơn hay kém`, and withholds reversed operands. Courtesy
words reuse existing bounded language, with source-identity vetoes intact.

The final cases include leap/short months, year boundaries, explicit full-month
equivalence, NaT/invalid as-of, negative and single-polarity ambiguity, quotes,
source aliases, additional scope, list wrappers, model-forged fields and native
repair. In particular, February29 versus January29 is different from the full
January even at the current month end; March31 versus February29 is equivalent
to full February. No end-of-month shortcut replaces date-bound comparison.

Seven neighboring suites pass **405 cases** with `src.plan.intent` replaced only
in the test process. The one warning concerns an already imported pytest plugin.
An independent reviewer reran the48 authored tests and passed52 additional
fictional controls, including injected automatic-plan metadata, with no remaining
blocker in the reviewed scope. Evidence is under
`runs/mtd-request-contract/` and `runs/mtd-independent-review/`.

This validates request semantics, not raw projection completeness. Existing
money/date/grain/availability limitations remain; arbitrary unfamiliar phrasing
can stay unknown. No new automatic answer, model-quality gain, public-label
rule, validation-specific typo alias or new training is claimed. Root owns main
RED/GREEN integration, native patched probing and the fresh full suite.

Parent integration subsequently used the exact reviewed source `f4dbf74f…`
and promotable test `f3230c69…`: main RED **25 failed / 23 passed** became main
GREEN **48 passed**. The new full suite is pending, pinned by
`runs/v50/FULL_TEST_LAUNCH.json` (58 source files,128 tests,one fixture),
PID2441390. This author made no main source/test edit during that run.

The research harness preserves a historical production-gap control by loading
exactly `git show d0fc6ea:src/plan/intent.py` into a separate baseline fixture.
It remains reproducible after main promotion: the harness repair changed an
expected one-case failure into **48 passing research cases** on the current
checkout, without changing the patch or promoted test. The promoted production
test instead requires rejection while keeping the same -70%/+200% engine results.
