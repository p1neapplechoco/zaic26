# Weekday mean and compact month evidence prototype

Separate, isolated prototype from frozen V45. It does not modify the completed count/date prototype, production source, tests, or selected results. No model, GPU, network, or fresh public inference call is made.

## Weekday evidence

One bounded original-request proof handles a monthly mean on one explicitly named Vietnamese weekday. Numeric `thứ 2`–`thứ 7` map to ISO1–6; Hai–Bảy have the same mapping; Chủ nhật/CN maps to ISO7. A source calendar must have unique valid dates, cover all seven weekday values, and agree with every date's ISO weekday. Missing, corrupted, or inconsistent calendars leave the proof unknown.

The request must contain one mean phrase, one per-day phrase, one question asking an amount/count, one supported metric, and a known month cohort. A small closed residue allows ordinary grammatical words and punctuation; unexplained scope remains unknown. Source name/code collisions, quotes, negation, multiple weekdays, multiple metrics, dates selecting one occurrence, and week-relative occurrences are excluded. A ticket count requires the source ticket-ledger policy. Dated ticket rows with recorded job and ticket money do not require a source order-ID column; their existing ledger policy establishes one ticket per row. Revenue and order count remain distinct.

The proof reuses existing measure `required_args={per_day:true}` and exact `predicates` for the weekday. `check_intent` already runs before execution and candidate agreement. Its exact-predicate branch now honors the same independently derived required arguments. Direct source plans retain those required arguments. The validator rederives this proof from the original request, calendar, and source context, so model metadata cannot change the weekday or mean operation.

This is not a broad spelling normalizer. The original slang diagnostic remains unknown: unexplained words and accented `kó` folding to the existing negation token `ko` cannot establish a safe positive request. No public phrase, target answer, or typo replacement is in implementation or tests. A model may still answer such a request through the existing unconstrained path; this prototype does not claim a recovery of that wrong case.

## Compact numbered months

The existing guarded short-month helper accepts an optional numbered mode. `Th4`, `th4`, `TH4`, `Th04`, `Th 4`, `T4`, `t04`, and `tháng 4` can establish native `{kind:month, month:4}` in a clear source-backed temporal request. This reuses all existing identity, quote, discourse, fiscal, interval, and other-time exclusions.

The executor's existing as-of rule determines the year: a month not after today belongs to this year; a later month belongs to the prior year. No new year-inference algorithm is added. Existing explicit month/year syntax remains unchanged. Bare weekday, quoted product labels, multiple-month and interval requests, and ambiguous year qualifiers gain no numbered-month proof.

## Tests and receipts

`test_weekday_month.py` contains 63 new controls with fictional 2049 requests, source bindings, and calendars. They cover every weekday spelling family, source/calendar failures, model forgery, pre-agreement contradictions, required mean arguments, direct plans, compact-month variants, native default-year equivalence, and scope negatives. Two unchanged copied intent/contract files supply 131 regression checks; the copied synthetic `tiny_sem` fixture supports their existing engine test.

Run from this directory:

```sh
/home/pineapple/Desktop/projects/zaic26/.venv/bin/python -m pytest -c pytest.ini --basetemp=pytest-tmp -q --tb=short
```

`red-final-inventory.txt` and `green.txt` replay the final complete local inventory: **33 failed /161 passed** against unchanged frozen source and **194 passed** with this patch. `verification.json` records counts, source differences, hashes, and preserved earlier patch identity. `prototype.patch` changes only `src/plan/intent.py`; parent review decides promotion. No measured public gain is claimed, and no signed recovery is credited for the original slang question that remains unknown.
