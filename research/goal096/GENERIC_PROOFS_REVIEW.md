# Independent review of the generic evidence changes

What this change does: It distinguishes derived cohorts from stored customer/item
groups and validates guarded compact-month and weekday-mean requests. The new
request contracts **cannot bypass model sampling**: `source_plan` returns `None`
for `predicates.weekday_mean` and every known numbered-month period whose
`month` is an integer, before any automatic-plan branch. Existing explicit
year/month and other established automatic paths remain available.

**Current decision: retain request validation; withhold new automatic answers.**
The 24-world metric/projection audit below found healthy-profile counterexamples.
Canonical date counts cannot certify that money and raw rows were projected
completely. Correct weekday, `per_day`, measure, scope and month validation is
useful evidence about the request; it is not a complete-data answer oracle.

The earlier date-only containment remains a prerequisite for weekday request
validation. Semantic version **37** derives `counted_date_coverage` directly from the
canonical `orders` table: integer `counted_rows` and `dated_counted_rows`, limited
to `WHERE counted`. The weekday proof requires positive complete counts and a
valid shop `date_range` covering every requested weekday through `as_of`.
Missing, malformed, zero, partial or legacy proof stays unknown. Cancelled
orders with bad dates do not invalidate an otherwise complete counted cohort.
The internal proof field is excluded from both core and extended model profiles.
Version 36 caches rebuild instead of supplying stale or forged proof metadata.

The shared engine's older partial-period averaging, missing/nonfinite money and
source-projection behavior remain unchanged. A model-selected plan can still
reach those limitations. This patch contains the new bypass; it does not claim
general abstention, complete raw projection, a repaired executor or a score gain.

**Original findings from the proposed automatic-answer path (now withheld)**

1. **Calendar completeness does not establish shop coverage**
   (`src/plan/intent.py:740`, `src/plan/engine.py:159`).
   - What this is: The proof checks every calendar date in the requested month,
     then installs `per_day:true`. The executor counts matching weekdays from the
     requested start, without intersecting the shop's recorded date range.
   - Problem: A fresh all-valid fictional source reports coverage
     `2049-04-13..2049-04-30`, with Tuesday sales 100 on April 13 and 300 on April
     20. Wednesday sales are irrelevant. The new native pipeline returns a
     `source_plan` answer of **100**, dividing by all four April Tuesdays and
     including April 6 before source coverage. Rulebook section 7 says partially
     covered periods use the available portion: three Tuesdays yield **133**
     after the existing monetary rounding. A full calendar cannot fill that
     missing shop interval.
   - Fix: Either make the shared `per_day` operator intersect the actual source
     interval, with explicit tests, or conservatively withhold this new direct
     proof when matching weekdays fall outside `profile.date_range`. The latter
     contains the promotion without changing the existing operator's contract.
   - If skipped: A readable, fully dated but partial-month ledger can produce a
     confidently wrong automatic mean.

2. **A readable dated column can still contain undated counted orders**
   (`src/plan/intent.py:727`, `src/plan/semantic.py:1296`).
   - What this is: The proof accepts an `ordered_at` binding and a healthy
     semantic profile. The existing health check only requires at least one
     dated order; it is not a completeness certificate.
   - Problem: Another fresh fictional CSV has Tuesday sales 100 and 300 plus a
     counted order worth 1,000 whose recorded date is the literal `#VALUE!`.
     Native construction reports `status=ok`, `source_errors=[]`, and the passing
     check **2 of 3 orders dated**. The new direct path returns **100**. The
     unknown order could belong to a Tuesday, so the full requested answer is
     not determined by these sources. This exposes a pre-existing source-date
     completeness gap through the newly automatic path; it is not a claim that
     the new parser created the missing date.
   - Fix: Require complete dates for contributing counted orders before the new
     direct answer, or withhold that automatic path when completeness is unknown.
     A query over the semantic orders can establish this without parsing an
     English health-check detail. Broader executor behavior can be addressed
     separately.
   - If skipped: A partial numerator can be presented as a source-established
     complete average.

Both findings were reproduced with the real CSV adapter, semantic builder,
engine and `PlanPipeline`, with a planner stub that raises if called. No source,
test, frozen candidate, live notebook, GPU or reference-answer file was changed.
The current full suite was left running.

**Checks that held**

- Ten additional reviewer assertions cover compact-month collisions with numeric
  table/job/item identities, keeping an unrelated explicit table, repair-scope
  rejection, model-invented entities, and quoted literal group requirements in
  mixed derived/literal questions.
- Five native countercontrols pass: three as-of cutoffs produce the expected
  Tuesday revenue means (100, 200, 100), and the deterministic contract rejects
  forged month/comparison changes. Validated model hypotheses are still checked
  against the separate deterministic contract by the pipeline.
- The occurrence-local cohort change has no new issue in this review. Quoted
  `nhóm hàng “Được chọn”` and `nhóm khách “Đã mua”` remain source requirements;
  a derived clause cannot erase a separate literal group requirement.
- The lexical guard precedes calendar scanning, and the new evidence scans
  source labels/model aliases conservatively. Sparse/invalid calendars,
  ambiguous source identities and missing as-of inputs are already covered by
  the implementer's tests.

Exact reviewer reproductions and machine-readable observations are under
`runs/generic-proof-review/`: `probe.py`, `probe-results.json`, `countercontrols.py`,
`countercontrols.json`, `partial-month.py`, `partial-month-result.json`,
`date-hole.py`, and `date-hole-result.json`. These use fictional 2049 data only.

Historical date-containment verification: the then-current 108-case weekday module changed from
**28 failed / 80 passed** before containment to **108 passed**. Fifteen related
semantic, cache, prompt, intent, scope and pipeline modules passed **739 cases**,
with no failures/errors/skips and two existing fork warnings. Source/test pins,
JUnit/log hashes and the typed-proof/cache checks are recorded in
`runs/generic-proof-containment/VERIFICATION.json`, SHA256
`e762fced1e253903c06f8dd8c9662c2a6174603c2710723bf9d2ba8ca6890dd3`.
The generic engine and cohort implementation hashes stayed unchanged.

That focused result did not establish projection completeness. The subsequent
full suite finished with 3,964 passed, two failed and eight skipped; both failures
were the new helper treating `profile.fields=None` as iterable. The final
withholding patch below fixes those crashes. Root owns a fresh full-suite run
after the final pins; no public gain or new complete full-suite result is claimed.
Frozen V48 was not modified.

## Further adversarial metric and projection audit

This read-only audit used 14 money/date worlds and 10 identity/grain worlds,
all fresh fictional CSV sources through the real adapter, semantic builder and
pipeline. It ran on at most two CPU cores and made no production/test, GPU,
network, notebook or model changes. The five relevant production-file hashes
still match the date-containment pins. The full SEM37 suite was left untouched.

**A complete canonical date population is not a complete revenue projection.**
Tuesday goods lines worth 100 and 300, plus a third counted Tuesday line with
a blank amount, `#VALUE!`, or literal `NaN`, produce healthy SEM37 contexts:
`source_errors=[]`, all health checks pass, and typed counted-date coverage is
3/3. The new path automatically returns **100**, dividing the partial 400 by
four Tuesdays. The missing amount is unknown, not zero. Repeating the missing
line under an existing order ID gives the same problem with coverage 2/2.
All six such worlds returned a source-plan answer. `revenue_positive` only sees
the positive subtotal; `line_math` and `order_sum` are skipped in these fixtures.
The rows and missing amounts are still present in semantic `lines`.

**Nonfinite revenue is not excluded by semantic health.** Both a distinct-order
and same-order line with amount `+inf` remain `status=ok` with complete counted
dates. The direct answer reaches `round_half_up` and raises an uncaught
`decimal.InvalidOperation`. The exception was captured by the review harness,
not silently treated as an abstention. This is a pre-existing generic numerical
guard gap newly exposed by the automatic path. Finite zero amounts and an
unknown amount on a cancelled order are correct controls: all return the
expected mean **100**.

**Post-projection counts cannot detect a dropped source row.** A leading blank
order-ID row records Tuesday money 100, followed by identified order B on that
same Tuesday with money 300. Both are ordinary goods rows with explicit valid
dates/statuses, not headers or source duplicates. There is no earlier order ID
for the leading row to inherit. `_lines` drops that row after forward filling,
leaving a healthy one-order/one-line projection and typed date coverage 1/1.
The new path returns revenue **75** (300/4), even though the two known paid
Tuesday goods rows total **400/4 = 100** regardless of their unknown order
association. Its order-count mean 0.25 likewise counts only retained IDs. A
canonical finite-money flag alone would still miss this source loss.

**Order-date agreement is also lost during projection.** Reusing one order ID
with explicit Tuesday/Wednesday dates remains healthy; `_first` chooses its
first date and canonical lines inherit it. Missing or invalid dates on later
same-order lines similarly become the first order date. The blank-continuation
case is legitimate under the rulebook, but an invalid or conflicting explicit
date is not proof of an empty continuation. The review did not construct a
counted canonical line with a null date while its joined canonical order date
was valid: the builder merges the order date onto every line. That consistency
is a projection property, not evidence that raw date inputs agreed.

Legitimate blank continuation rows and repeated IDs with the same date retain
both goods values and one order as expected. All-blank-ID sources fail semantic
health, and a source explicitly written without order IDs does not gain this
new proof. Those exclusions do not cover the leading-unbound-row case above.

The minimum missing evidence is therefore broader than an extra SQL count:

- Raw sale rows must map to canonical orders/lines, or have a source-backed
  exclusion/deduplication reason, before any ID-based dropping or coalescing.
- Repeated order identities must have compatible authoritative dates/grain;
  explicit contradictions cannot be erased by taking the first value.
- Every contributing revenue line must have a finite known amount. Counted
  dates and matching-weekday shop coverage remain necessary as well.

Until those source-projection properties are certified, the conservative action
is to **withhold the new automatic weekday answer**, rather than add a field
computed only from an already incomplete canonical table. The read-only audit
did not change the engine. The findings do not invalidate the independent cohort
correction or compact-month request parsing.

Reproducers, raw/canonical observations and the identity subreport are under
`runs/metric-coverage-review/`. `money-results-portable.json` represents nonfinite
values explicitly as strings/objects for strict JSON consumers.
`SUMMARY.json` SHA256 is
`9b24b2e383d94566a2883299fc46e892bd674296fea0ff7390e2406b24caf1d1`;
it pins the detailed money and identity evidence. No public score or successful
training update is claimed by this audit.

## Final withholding patch

Only `intent.py`, the new weekday test module and this report changed in this
step. The helper now accepts a null `profile.fields` as unavailable evidence.
The source-plan guard precedes payment, ranking, quantity and other branches so
new integer-month contracts cannot accidentally expand an older bypass. Neither
the typed metadata nor a new canonical-table flag is presented as proof of raw
projection closure. `source_facts.py`, SEM37, prompt projection and the engine
were left unchanged.

The request contracts still reject the wrong weekday, missing `per_day`, wrong
measure, extra filters and the wrong month. Native positive controls send valid
authored plans through actual pipeline model sampling, normal validation,
execution and agreement; paid zero-sale weekdays still count in the denominator.
Native blank-money, leading-blank-ID and `+inf` controls assert only that the new
automatic route stays disabled and external planning is reached without an
automatic calculation or crash. Their scripted unsupported planner does not
prove that arbitrary model output is safe on those raw sources.

An existing real semantic quantity fixture demonstrates the compact-month
boundary: `Th4`, `Th04` and `tháng 4` retain a correct integer-month contract but
produce no direct plan; the equivalent explicit `Th4/2038` request retains the
older native base-unit source plan. All requests and source facts are fictional.

RED: the revised weekday/null-field/native-route controls produced **12 failed /
103 passed**, including the two unchanged failures from the full suite. A
separate compact-month boundary run produced **three failed** for the unintended
quantity bypass. GREEN: **118 passed** (116 weekday/compact controls and those
two unchanged existing regressions). Fifteen neighboring intent, source-fact,
quantity, scope and pipeline suites then passed **703 cases** in 196.02 seconds,
with no failures, errors, skips or warnings. These include the 25 unchanged
derived-cohort controls. A separate read-only reviewer found no actionable
problem in the small withholding diff. Final pins, commands, JUnit counts and
log hashes are recorded in `runs/weekday-bypass-withholding/VERIFICATION.json`.
The source and test files are stable for the root agent's fresh full-suite run;
this reviewer did not launch a full suite or commit. The previous
automatic proposal and test module are preserved in its `before/` directory;
the original native reproducers remain under their audit directories above.
