# V65: preserve explicitly requested staff grouping

The proposed first change is narrow: establish `grouping = staff` for the existing explicit per-staff workdays request when its original grammatical span and source ownership are proved. Keep output format UNKNOWN. Do not add measures, aliases, business formulas, prompt examples, source-plan routes or new decoder fields. Production V64 remains untouched pending design review.

## What V64 already expresses

The executable measures already have different grains:

| Measure | Existing executable meaning |
|---|---|
| `active_days` | Distinct recorded order dates; staff/weekday filters and staff/day/week/month grouping. Staff activity includes warranty visits. It is not ticket volume or a sum of worker-date pairs. |
| `order_count` | Distinct counted order/ticket IDs by default, including counted warranty visits. An explicit status filter has its existing status-count behavior. It is not inherently a paid-visit count. |
| `plate_count` | Distinct repair plates, including warranty-only visits. |
| `repeat_plates` | Plates with at least two distinct tickets satisfying the existing `NOT warranty AND order_total > 0` cohort. With `by: plate`, values are qualifying paying-ticket counts per plate. The threshold is fixed; no new threshold argument is proposed. |

These meanings come from `compiler.py:620` and `compiler_relations.py:261–275`. The global prompt rules already distinguish working dates from workload and paid repeat vehicles from warranty-inclusive ticket groups (`prompt.py:24–26`). Compact cards retain all enabled operations and their limits; `dsl.md:78,83` and `tool_contracts.py:156–163` already describe these distinctions. A generic “choose the right grain” prompt or new synonyms would repeat existing information.

The schema represents the different plans; it does not bind a natural-language request to one grouping. Existing fictional intent tests already bind workdays to `active_days` and repeat vehicles to `repeat_plates`, reject wrong-measure alternatives, and leave negated, mixed or differently qualified requests UNKNOWN. All 31 selected existing controls pass.

## Confirmed gap and executable witnesses

The existing fictional question is **“Số ngày làm việc của từng thợ tháng trước?”** (`test_plan_question_contracts.py`). V64 establishes `measure = active_days` and the period, but leaves grouping, output and operation UNKNOWN. Its grouping recognizer handles literal “theo từng nhân viên”; it does not capture this existing “của từng thợ” construction.

`OBSERVATIONS_R2.json` confirms that a staff-grouped plan and an ungrouped scalar plan both satisfy the current intent check and semantic JSON schema. Both execute on the unchanged fictional `test_plan_auxiliary.py:repair` fixture. The table preserves a staff association and a value of 3 workdays; the ungrouped plan returns the business's distinct-date scalar, also 3 in this one-staff fixture. That numerical coincidence does not establish equivalent grouping for a request about each worker. No benchmark or reference answer is involved.

The same fixture exposes further, separate obligations:

| Existing request / representation | Current local observation |
|---|---|
| Workdays per staff, `active_days` by staff with `pick.count` | Executes and returns 1 staff group, rather than a day value of 3; no current contradiction. |
| Repeat vehicles, scalar `repeat_plates` | Executes and returns 1 qualifying plate. |
| Same repeat request, `repeat_plates` by plate with `pick.count`, no extra threshold | Also returns 1. Preserve this equivalent representation. |
| Same repeat measure with an added `having >= 3` | Executes and returns 0; the added threshold changes the population. No current contradiction. |
| Ticket count replaced by `order_count` by plate with `pick.count` | Executes as 2 plates instead of 3 tickets, and the existing measure check already rejects it. |

All nine observed plans execute locally on existing fictional data. `FICTIONAL_EXECUTION_R2.json` records outputs and local DuckDB version. It is an executability check, not a quality score. The repeat equivalence also follows from the existing compiler: scalar and grouped forms start with the same qualifying plate groups; counting those groups without an extra reducer preserves their number. A blanket `by = None` requirement would reject that valid form.

## First implementation scope for review

Extend the existing grouping evidence, conditioned on the already recognized workdays request. The proof must connect the explicit **per-staff cue** to the **workday-count head in the same active request**, retain original offsets, and use existing complete NameIndex/source-proof constraints. Reuse the current staff role; do not add a business synonym list or decode arbitrary text into grouping grammar.

Only certify `grouping = staff`. This rejects the ungrouped scalar counterplan through the existing `check_intent` grouping comparison. Leave output type, list/table choice, `pick`, truncation and operation UNKNOWN unless independently established by an existing proof. Plural wording alone does not certify a table. Preserve the known measure and period and unrelated existing evidence.

The new grouping obligation must remain UNKNOWN when its cue overlaps an observed source identity or a quoted/metalinguistic operand, is negated, belongs to a different clause, competes with another ask/group, or lacks the source/name completeness needed to establish ownership. This is a local ownership check; do not rewrite the question or let an unrelated note erase independently proved fields. Initial and model/repair revalidation must use the same proof. No canonical source plan may be created by this change.

Future TDD should start with the existing per-staff question: the ungrouped executable counterplan must gain a grouping contradiction, while the existing staff-grouped plan remains admissible and output stays UNKNOWN. Add conservative source-name/quote/negation/multiask/incomplete-proof controls before accepting any positive span; keep the current measure/period behavior and original evidence offsets. Revalidate the same contracts through `validate_evidence` and the deterministic consumer. Preserve both repeat-count representations as compatibility controls.

## Explicit limits

Grouping alone does **not** reject counting staff groups instead of returning their workday values. It does not reject an extra repeat threshold, prove a bare `plate_count` request, settle standalone paid-visit semantics, or choose an answer format. Those need separate request/equivalence proofs and design review; they are not bundled into V65. Do not globally ban grouping, `pick.count` or `having`, which have legitimate uses elsewhere.

This design uses frozen V64 source and existing fictional tests only: 31 existing controls, nine schema/intent observations and nine local fictional executions. There were no actual TRAIN/PUBLIC question bodies, references, labels, model calls, network calls, remote native calls or production edits. Source pins identify commit `9d2cfbc747afb46c9a9b4091a46ce0e87af4a854` and source59 `a9e4e7058f84a7966fd220a884fc7e6f11573eec2046754e3abd49cd6ee81ec5`.
