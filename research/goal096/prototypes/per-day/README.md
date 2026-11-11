# Isolated per-day argument compatibility experiment

Status: **prototype only; not promoted**. All edits are under this directory.
The copied source base and main-source isolation check are recorded in
`baseline-production-hashes.json` and `verification.json`. No model inference,
network call, full suite, grader change or selected-answer rescoring was run.

## Exact cause

`src/plan/schema.py` initially grants `sold_before` and `per_day` to every
measure, with later exceptions. `src/plan/json_schema.py` independently repeats
the same broad permissions for the core surface. The former admits `per_day`
on 32 measures; the latter on 19. `engine._value` executes the selected measure
once, then divides any accepted scalar by the number of calendar days in the
period (or matching weekdays). It rejects grouping, but has no measure-specific
scaling check.

An endpoint stock value of 50 therefore becomes 13 after four-day scaling and
money rounding. A remaining debt of 50 becomes 13; a three-day debt age becomes
0.75; an average order value of 200 becomes 50. These are executable operations
under the original catalogue, without a source policy defining those new units.

## Bounded policy and mathematical basis

| Measures | Native value and local source policy | Why the existing `per_day` operation is unsupported |
| --- | --- | --- |
| `stock`, `stock_big`, `stock_value` | Endpoint inventory or its unit conversion/value. PUBLIC §5 `Giá trị hàng tồn kho`; compiler `_stock` selects inventory at the cutoff. | Dividing one endpoint by D does not compute the mean of D daily inventories. `stock_big` returns a whole/remainder pair, which scalar division cannot represent. |
| `debt_left` | Positive unpaid balances at cutoff. PUBLIC §4 `Nợ một đơn tại ngày X`. | An outstanding balance is a state, not the total of daily debt observations. |
| `debt_age` | Max/min age measured from placement to cutoff. PUBLIC §4 `Tuổi nợ`. | Dividing an age in days by the reporting-day count changes its meaning; it does not compute mean daily age. |
| `instalments_due`, `instalments_left`, `instalments_overdue`, `overdue_customers` | Unpaid schedule/principal balances and customers overdue at cutoff. PUBLIC `Cửa hàng điện thoại / Trả góp`; compiler `_compile` INSTALMENTS branch caps payments and due dates at `top`. | Current totals are endpoint obligations and populations. They are not sums over the reporting dates. |
| `avg_order_value` | Period revenue divided by qualifying order count. PUBLIC §3 `Giá trị trung bình một đơn`, and `Sửa xe / Lượt xe, phiếu`; engine `_raw` computes the ratio. | Dividing a pooled per-order average by D is neither the pooled average nor the mean of daily per-order averages. |
| `avg_import_price` | Import amount divided by import quantity in one native unit. TRAIN §5 `Giá nhập bình quân một mặt hàng trong tháng`; compiler `_import` computes a quantity-weighted ratio. | Dividing a pooled unit price by D does not compute a daily price average. |
| `cancel_rate` | Cancelled orders divided by all orders in the period, times 100. PUBLIC §1 `Tỉ lệ đơn huỷ trong kỳ`. | Dividing the already-normalized period rate by D is neither that rate nor the mean daily cancellation rate. |

For an endpoint value S, the implemented operation is `S(end) / D`; a daily
state mean would require `sum(S(day)) / D`, including replay at every day. For a
pooled ratio `sum(A) / sum(B)`, the current operation adds an unrelated division
by D; a mean daily ratio would require daily operands. This prototype rejects
the unsupported modifier. It does not remove it silently or invent a new
daily-state or daily-ratio implementation.

## Compatibility decision

The prototype removes only `per_day` from the twelve measures above in the live
`MEASURE_ARGS` catalogue. The core argument map is intersected with that shared
runtime compatibility contract. Semantic JSON schemas, native decoder schemas,
native tool cards and surface validation already consume those catalogues.
`engine.evaluate` already calls recursive `schema.validate`, so runtime rejection
uses the existing repairable `PlanError` path before reading data or scaling a
value. No engine arithmetic change is needed.

The full before/after map is `compatibility-map.json`. Runtime permissions change
from 32 to 20, core from 19 to 11; every removed argument is exactly `per_day`,
with no added argument. Existing `sold_before`, status, unit and other selectors
are retained. Other compatibility questions are outside this bounded change.

Revenue, order count and compatible-unit sale quantity retain their existing
daily means. They are date-partitioned totals, and PUBLIC §2 `Trung bình mỗi
ngày thứ X của kỳ` includes matching no-order weekdays in the denominator.
Synthetic controls retain 400 / 4 = 100 revenue, 2 / 4 = 0.5 orders, and 8 / 4 = 2
pieces, including the days with no qualifying sales.

This is not a claim that every untouched measure supports every conceivable
daily average. `customer_count`, `plate_count` and `active_days`, for example,
need their own exact population/grain policy before any further restriction or
new approval. Existing positive permissions for debt added/collected and other
dated flows are unchanged. Source-availability and input-rulebook guards still
apply independently.

## Test-first evidence and isolation

The final test inventory was replayed against the unmodified source copy:
**60 failed, 8 passed, 8 skipped**. Restoring the two-file prototype patch gave
**68 passed, 8 skipped**. The eight skips are the four extended-only instalment
measures on the two core JSON-schema variants; these capabilities do not exist
on the core surface. Both extended variants exercise them.

Tests cover runtime schema validation, direct native engine calls, semantic and
native JSON validation on both surfaces, and actual `xgrammar` acceptance.
They also preserve unscaled stock/debt/average values and valid daily totals.
`red.txt`, `green.txt` and `verification.json` retain exact receipts.

Reproduce only this isolated test file:

```sh
cd research/goal096/prototypes/per-day
/home/pineapple/Desktop/projects/zaic26/.venv/bin/python -m pytest \
  -c pytest.ini -q test_per_day_compatibility.py --tb=short
```

The tests assert that `schema.py` was imported from this copied source tree,
and `pytest.ini` prevents the repository's main Python path from substituting
production modules. The verification receipt checks all 58 main source files
against their pre-experiment hashes: **no main production file changed**.
`prototype.patch` is the proposed portable two-file diff for parent review.

## Limits

No PA gain is measured. The observed stock-value error motivates the experiment;
question IDs and answer values are never inputs to its compatibility rules.
Invented `per_day` on a valid flow remains a separate original-question fidelity
problem. Explicit requests for true average daily inventory or mean daily ratios
need a dedicated, source-approved operator; this patch does not implement one.
The parent task decides promotion after the isolated RAG-corpus arm and owns any
full-suite or fresh-inference comparison.
