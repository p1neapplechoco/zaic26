# Order-alignment diagnostic confirmation

The corrected combined candidate restores scoped plans on the reused diagnostic cohorts. Against **new fresh controls**, it changes one calibration answer from wrong to correct and changes no evaluation outcomes. No defaults were promoted.

All four runs completed under `outputs/v5-order-fix/`. The paired reports confirm matching inputs/runtime and unchanged implementation within each control/candidate pair. The same frozen 20-question calibration and 20-question evaluation cohorts were reused after their original failures had been inspected. These are **diagnostic confirmation results, not unseen generalization evidence**. Only those selected DEV references were inspected. The reviewer performed read-only molab analysis in subprocesses and launched no model calls or source changes.

## Fresh paired outcomes

| Phase | Arm | Correct | Wrong | Abstained | Transitions versus new control |
| --- | --- | ---: | ---: | ---: | --- |
| Calibration | source-control | 19 | 1 | 0 | — |
| Calibration | corrected combined | 20 | 0 | 0 | 19 C→C, 1 W→C |
| Evaluation | source-control | 17 | 0 | 3 | — |
| Evaluation | corrected combined | 17 | 0 | 3 | 17 C→C, 3 A→A |

There are no final wrong answers in either corrected combined cohort. Calibration gains two net points (`correct - wrong`); evaluation gains zero. Neither phase has an A→C transition or an accepted source-fact absence certificate.

## The only changed outcome

Calibration `q_8c6b3bb85449` (`biz_126`) asks for the best-selling product in August 2025. The new control again uses `order_count by item`, selecting **Rau muống xào tỏi**. Corrected combined uses `qty by item`, selecting the gold **Bia Tiger lon**.

This W→C result requires three samples:

1. `type=list`, `measure=qty`, `by=item`, `pick k=1/output=key` returns `["Bia Tiger lon"]`, the wrong shape for one winner.
2. The equivalent `type=string` plan returns the correct string.
3. An initial grouped `trend` comparison fails `compare trend needs scalar values`; repair removes the comparison and returns the correct string.

The two correct string votes establish agreement. The ordering correction does not eliminate shape errors or the need for bounded repair and two-answer agreement.

## Remaining evaluation abstentions

All three are A→A against the new control.

| Question | Reference | Actual mechanism |
| --- | --- | --- |
| `q_3ad4ff264376` (`biz_105`), customer praise for staff | unanswerable | Control returns `unsupported` in all slots. Combined requests `staff_rating` twice, but both certificates are `unbound`: the staff-ranking question does not match the bounded standalone attribute-request contract. Both requests repair to `unsupported`; the third sample is also unsupported. No source absence is proved. |
| `q_97654148d172` (`biz_106`), imports minus sales for Bánh croissant in October 2025 | number 5 | Control declares cross-measure subtraction unsupported in all slots. Combined sample 0 correctly uses `import_qty`, `args.unit=cái`, exact item scope and October period, with `compare.diff.other` using `qty` in the same unit/scope/period, returning 5. Other slots use incompatible `base_unit`/`unit` arguments, omit scope, or omit the other leaf's period. They fail `diff.other needs common unit and item scope` or a valid period contradiction. One correct vote cannot form agreement. |
| `q_ec5c0d7eed96` (`biz_118`), cancellations specifically due to late delivery | unanswerable | Both new arms abstain with unsupported cancellation-reason filtering. Control also repairs an invalid status and has one cutoff; combined returns unsupported directly in all three slots. This is not a source-certified unanswerable answer. |

For the subtraction question, combined expands the correct candidate pool without improving the final prediction. Evaluation's `has_correct` rises from 17 to 18 and selector regret rises from 0 to 1 because the added correct candidate lacks a second agreeing vote.

The only other combined evaluation repair occurs on correct-answer `q_a77c5a478efe` (`biz_127`), the revenue share of item group **lẩu**. Two samples initially interpret it as `customer_group=lâu`; `shop does not record customer_group` rejects those plans. One repairs to `item_group=lẩu`, joining the other correct sample at **23.1%**. The final answer remains C→C. Entity-role mistakes therefore remain possible after serialization is aligned.

## Scope, shape, intent, and source-fact checks

- Calibration control has 16 nonempty `where` scopes across 40 non-null saved plan objects. Corrected combined has 16 across 42; all eight scope-requiring calibration questions retain filters in both ordinary sample slots.
- Evaluation control has 13 nonempty `where` scopes across 44 non-null saved plan objects. Corrected combined has 21 across 52. Counts include attempts and repairs, not only successful final plans; the wrong customer-group attempts above also count as emitted scopes.
- The original combined matrix emitted no `where` in 54 calibration and 70 evaluation non-null saved plan objects. The restored emission is consistent with the proven property-order mechanism documented in `model-diagnosis.md`.
- Previously failing percent, qualifying-group count, item-price, and top-five questions no longer produce wrong final shapes or omitted-scope answers in these cohorts. The calibration singleton-list sample shows that shape agreement still matters.
- Calibration has no enforced intent contradictions. Evaluation has one: the subtraction plan's `compare.other` omits the explicitly requested October 2025 period. The rejection is correct, rather than a false contract conflict.
- Calibration has zero fact requests. Evaluation has two `staff_rating` requests, both rejected as unbound on the same staff-praise question. There are **zero accepted absence certificates and zero source-fact answer recoveries**.

## Recorded cost

Latency figures are per-question median/p95 seconds; wall time is the complete arm. Token totals cover the saved planner attempts.

| Phase / arm | Calls / samples | Cutoffs | Median / p95 | Wall seconds | Prompt / completion tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration control | 40 / 40 | 0 | 25.64 / 56.15 | 78.82 | 256,986 / 18,980 |
| Calibration combined | 42 / 41 | 0 | 33.07 / 84.80 | 161.55 | 308,150 / 25,895 |
| Evaluation control | 45 / 43 | 1 on 1 question | 26.15 / 221.61 | 399.41 | 304,512 / 44,550 |
| Evaluation combined | 52 / 44 | 0 | 31.19 / 238.56 | 356.37 | 404,799 / 51,335 |

Combined uses more calls and tokens in both phases. It avoids the control's single evaluation cutoff, while its median and p95 question latencies are higher. These small, reused cohorts do not establish a stable speed or general accuracy advantage.

## Interpretation boundary

The native grammar tests prove that example serialization must follow decoder property order. The follow-up restores the expected scope fields and removes the original combined candidate's broad failure pattern on these diagnostic questions.

The old combined results (calibration 7 C / 11 W / 2 A; evaluation 6 C / 8 W / 6 A) came from a different implementation. Their difference from these corrected runs is mechanism evidence, **not a strict paired treatment gain**. The authoritative comparisons here are each corrected candidate against its new same-code fresh control.

Control variation is visible: the original evaluation control counted all cancellations and was wrong on the late-delivery-reason question; this new control abstains. That improvement cannot be credited to a combined-only flag. The observed calibration gain, unchanged evaluation outcomes, remaining abstentions, higher inference cost, and zero fact recovery should all be retained in any adoption decision. Full DEV and aggregate HOLDOUT gates remain separate from this diagnostic confirmation.
