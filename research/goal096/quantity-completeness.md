# Quantity execution review and closure

This review found two reachable execution errors behind the new deterministic
scalar quantity path. Both reproduce through fictional raw CSV files and the
real data/semantic builders, with semantic status `ok` and no source errors.
Neither fix reads question IDs, benchmark answers, or shop-specific aliases.

## Missing quantities were silently excluded

An item A has native/base unit `ly`, a sale amount, and a blank quantity; item B
has five `ly`; item C has eleven of another unit. The native-unit domain is
complete because units are recorded independently of quantities. The closed
request “Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly?” thus
correctly binds the A/B cohort, but the previous compiler returned `5` after
silently dropping A's NULL base quantity.

The previous guard checked only `qty IS NOT NULL AND qty_base IS NULL`.
`compiler.py` now makes a selected sale-quantity aggregate NULL whenever a
selected physical row lacks a finite `qty_base`. The existing engine NULL check
then raises `ExecError`; it does not infer the missing quantity, shrink item
scope, or assert source absence. A valid, independently recorded base quantity
remains usable when its native quantity is blank. Zero and negative finite
quantities remain valid.

The same compiler serves scalar totals, grouped tables, rankings and share
denominators; all are covered. No separate `qty_share` or `popular` production
symbols exist. Converted totals additionally require every selected target
factor to be finite and positive. Nonfinite row quotients and aggregate totals
also produce NULL before formatting. Incomplete rows outside the selected
cohort do not invalidate it, and empty selected periods still return zero.

## Canonical and native unit spellings narrowed a proven cohort

When item A has no catalogue row and sells two `cái`, semantic fallback retains
its base label `cái`. Item B has a catalogue row and sells five `cái`; its
canonical base label becomes `cai`. The source proof consistently folds both
labels into the same seven-unit cohort. The old `_base_units` preferred an exact
`cai` match and selected only B, again returning `5`.

`_base_units` now returns the complete set of source spellings in the same folded
unit domain used by the proof. It retains item filters and conversion rules.
The raw-ingestion regression expects the hand-derived total `2 + 5 = 7`.

The proof and semantic unit system already normalize unit labels by accent
folding. Distinct source labels with conflicting explicit accents can therefore
share a folded key; this inherited normalization limit is unchanged. The fix
adds no unit aliases or conversion factors.

## Finite line profits could overflow their total

Setting three counted June sale lines to finite `qty=1`, `cost=0` and
`amount=1e308` passed the original per-row profit guard, then raised
`decimal.InvalidOperation` while formatting their infinite total. The added
regression was observed failing with that exception. The same pre-aggregation
profit check now rejects a nonfinite `sum(amount - qty * cost)` through the
existing `ExecError` path; the complete profit-completeness suite passes
**12 tests** after this change.

## Test-first evidence

`tests/test_plan_quantity_completeness.py` contains synthetic scalar, grouped,
ranking, share, conversion, scope and raw-ingestion cases.

- Before the quantity guard: **17 failed, 13 passed**. The failures cover missing
  quantities, unusable target factors and all affected output paths. Controls
  already preserved recorded base quantities, finite zero/negative quantities,
  filtered complete cohorts and empty periods.
- Separate overflow probes: **3 failed**, each with `decimal.InvalidOperation`
  before the guard.
- Before the source-spelling correction: the raw mixed-spelling case failed
  with actual `5` versus expected `7`.
- After the initial quantity guard, the new cases plus existing quantity-unit,
  goal096 contract and profit-completeness suites passed **116 tests**.
- After the unit-spelling correction, the same selection passed **117 tests**.
- Adjacent engine, capability, unit annotation/diagnostic, raw-unit/import,
  colloquial-quantity and sale-average suites passed **317 tests**, with one
  existing multiprocessing `fork()` deprecation warning. This run started
  before the final unit-spelling correction; the final focused rerun below
  verifies the final compiler version.

Final command after every compiler edit:

```sh
.venv/bin/python -m pytest -q \
  tests/test_plan_quantity_completeness.py \
  tests/test_plan_quantity_unit_roles.py \
  tests/test_plan_goal096_contracts.py \
  tests/test_plan_profit_completeness.py \
  tests/test_plan_unit_annotations.py \
  tests/test_plan_unit_diagnostic.py --tb=short
```

Result: **169 passed in 71.62s**, with no warnings. `git diff --check` passes for
the compiler, added/updated tests and this report.

The parent task owns the full repository suite and fresh planner evaluation.
These are correctness proofs and offline tests, not a PA measurement.
