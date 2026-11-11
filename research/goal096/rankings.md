# Input-policy customer ranking contracts

The candidate binds two customer criteria to complete, reviewed rows in the actual
input rulebook. It does not infer their meanings from a question phrase alone.
It adds no business/question routing, answer lookup, training target, model call
or numeric parameter from a reference.

The motivating frozen V38 evidence is `q_735ea0888aab` and
`q_b38db1ef2bcc`, physical lines 474 and 699 of
`research/v38-goal/evaluations/20261111T0355/full-public-v38/records.jsonl`.
Both have a valid minority criterion plan outvoted by a different metric:
`customer_purchase_days` loses to `order_count`; `status_count(cancelled)` loses
to `cancel_rate`. These are two observed wrong answers, not a recovery forecast.
Their inventory is in `PUBLIC_REPLICATION_ANALYSIS.json` in that evaluation
directory. No saved numeric reference or customer answer is loaded by inference.

## Policy and execution chain

1. `rules.approved_ranking_criteria` parses the supplied rulebook and requires a
   unique complete row with the reviewed NFC/whitespace-normalized SHA256.
   Missing, altered or conflicting cross-section definitions are withheld;
   duplicate rows in one section retain the parser's existing error.
2. The two added approved definitions are:
   - `Khách trung thành nhất`: `customer_purchase_days` by customer, descending
     single key. Policy-row SHA256
     `3a20f17729c6010ed2becac50212e9460014ed9778ac8a2cc03b11fb9169a6cd`.
   - `Khách hay đổi ý nhất`: `status_count`, required `status: cancelled`, by
     customer, descending single key. Policy-row SHA256
     `2c87b7d0db4d7dae5eadead4b016405a1bc0dfcfad9a3ffd41b12422c9ab4c70`.
3. Both pipeline question-contract call sites pass only policies whose measure
   is permitted by the input rules and selected native tool surface. The source
   must also record the measure/customer field, readable complete bindings, and
   a dated order source with customer identity. Source names are checked for
   collisions with the entire request before a criterion is established.
4. The deterministic question contract records exact original question spans,
   semantic source identities, and the reviewed rule row/hash. It binds measure,
   required arguments, grouping, output, operation, period and empty scope.
   `validate_evidence` independently reconstructs these facts when used; model
   annotations cannot import the closed-ranking marker.
5. `check_intent` rejects alternate measures, missing/wrong status arguments,
   extra filters/comparisons/thresholds, ascending selection and extra outputs.
   Its existing required-arguments check now applies consistently beyond the
   previously special-cased delivery operation.
6. `source_plan` constructs a native query only from a complete deterministic
   closed-ranking contract. Existing schema, surface, scope and engine checks
   still run. The engine computes distinct purchase dates or cancelled orders;
   no aggregation arithmetic changes here.

## Deliberate grammar limits

Only a single winner request using one of the two approved criterion attributes
is closed: `Khách [hàng] nào ATTRIBUTE`, `Ai [là] [khách [hàng]] ATTRIBUTE`, or
`Khách [hàng] ATTRIBUTE là ai`. A leading `trong [các] khách [hàng]` cohort and a
trailing `của cửa hàng/tiệm/shop` are allowed. One independently recognized
period is required; a directly adjacent time preposition/comma may be consumed.
Bare short ambiguous month/day forms are withheld.

The helper masks only the matched criterion attribute while reading its period,
which prevents the internal `hay` in `hay đổi ý nhất` from being treated as an
alternative. An external `hay` remains ambiguous. Explicit alternate metrics,
multiple criteria, quoted/metalinguistic text, extra filters, missing periods,
source names containing the criterion, and other unmatched wording keep the
request open for ordinary planning. Missing/changed policy does not gain a
criterion contract. The current TRAIN rulebook lacks these definition rows and
therefore does not gain these mappings from this change.

## Verification

The initial policy test failed because neither customer row was approved.
Fictional data deliberately give different winners for purchase days versus
order count, and cancelled-order count versus cancellation rate. The tests also
cover policy changes/conflicts, source-name collisions, exact Unicode spans,
external alternatives, explicit metric overrides, native-tool permission,
source completeness, model annotations, partial contracts, direct execution and
rejection of incorrect model plans before voting.

- Before the final phrase prefilter: 206 tests passed across the new suite,
  existing ranking-policy suite, generic intent, scalar quantity and shift
  contract suites; four native-grammar cases were deselected.
- After the final phrase prefilter: all 36 new ranking tests passed.
- `git diff --check` passes for the changed criterion code and tests.
- An earlier adjacent run exposed three old public template-inventory assertions;
  the expected inventory now includes the two newly reviewed definitions.
  Four other tests could not import `xgrammar` in the then-current local
  environment. Root owns native-grammar dependency resolution and the full suite.

The phrase prefilter avoids scanning all source identities for unrelated
questions. Production bytes were frozen after this adjustment. No fresh model
evaluation, saved-answer rescoring, training, network call or full test suite was
run in this slice. No PA gain or path to .96 is established by these tests.

## Remaining evidence-led experiments

1. **Clause-specific request contracts.** Replace one global measure/period applied
   to every leaf with ordered child contracts for explicitly requested components.
   Public traces: `q_0a9819711554` (line44, new debt becomes revenue),
   `q_bfbe25641230` (line748, debt collection becomes returned-order revenue),
   `q_62010007db00` (line404, enumerated months become weekdays), and
   `q_b4171cc74531` (line705, imports-minus-sales becomes sales alone).
   TRAIN `q_0183529f9d61` (line17 of the corresponding production records)
   proves the opposite verifier failure: correctly ordered April/May/June leaves
   are all forced to June. Measure acceptance by per-clause field/order compliance,
   false rejection of valid child periods, and C/W/A on a frozen paired arm.
   Counterexamples must distinguish month lists from a requested winning month,
   preserve reversed enumeration, honor source-specific debt event dates, and
   reject unproved cross-measure unit conversion. No weight training is required
   to test this contract mechanism.
2. **Closed numerator/denominator and filter provenance.** Extend original-question
   proofs to source-attested attributes and scalar pooling: public
   `q_7d236c308111` (line512) loses its diaper denominator during conversion repair;
   `q_95f39e8f5fd0` (line600) invents grouping by brand despite pooling all brands;
   `q_d778fbbd804e` (line846) invents a weekday. TRAIN has three prescription-scope
   errors in the residual report. Admit a closed scope only when every requested
   component is independently bound; reject extra selectors and preserve each
   operand separately through repair. Counterexamples need explicit grouped
   versus pooled requests, narrow versus whole-shop denominators, prescription
   versus walk-in customer scope, literal names containing attribute/calendar
   words, and missing conversion proof. Never freeze an initial model plan as
   evidence: `q_bfbe25641230` starts with the wrong returned-order interpretation.

These are distinct observed defects, not independently recoverable score gains.
Four other public wrong scores were reconciled to valid recorded customer aliases
by `PUBLIC_SOURCE_AUDIT_OTHER.md`; they do not justify global accent removal or
reference-specific display normalization. Source repair/model family evidence is
in `PUBLIC_SOURCE_AUDIT_DEV012.md`, including the qualified bare-job cases.
The fine-tuning readiness report still records zero certified new target pairs
and an incompatible legacy exporter. Planner-only LoRA needs a validated DEV-only
JSON-plan exporter and split first; no evidence here warrants bypassing that work.

## Customer identity policy dependency found during review

Read-only review reproduced one additional policy-permission bug. Two distinct
customer codes named Nova have two cancelled orders each; Orion has three.
Under the reviewed identity definition, Orion wins because the Nova codes are
different customers. Replacing `Xác định khách` with a definition that merges
equal names should withhold the native criterion: that different definition
would make Nova win with four cancellations. Before the fix, removing or
changing that row still authorized the direct native plan and returned Orion.

`approved_ranking_criteria` now requires the input `Xác định khách` row to match
an existing accepted policy hash for every criterion grouped by customer. This
uses the same accepted policy inventory as the existing rule guards; no source
identity or business label is hardcoded. Generic `status_count` permission and
execution remain available. Positive synthetic policy fixtures now include the
identity definition on which their customer criteria depend.

The new `tests/test_plan_ranking_identity_policy.py` was observed with **four
expected failures** before the production change. Missing/changed identity
definitions now withhold customer criteria and direct source plans while the
generic cancelled-order count still returns the hand-derived seven orders.
The current approved input policy still executes the native Orion winner.

Verification: **90 passed in 42.64s** across the new identity-policy suite,
`test_plan_goal096_rankings.py` and `test_plan_ranking_criteria.py`. After adding
the explicit generic-count execution control, the identity-policy suite was
rerun and **4 passed in 3.68s**. `git diff --check` passed. The parent task owns
the new source freeze, full suite and fresh planner evaluation; these tests do
not establish a PA improvement.
