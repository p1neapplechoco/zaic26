# Fresh V38 versus frozen V43

**V43 scores 930 correct / 25 wrong / 45 abstained, PA .905.** Fresh V38 scored
934/23/43, PA .911. V43 loses six signed points. Reaching .960 now requires
**55 additional signed points**, versus 49 from fresh V38. Neither current V44
nor the isolated clause prototype has a fresh inference score.

This is a read-only analysis of the two independently scored, completed runs.
The [JSON inventory](V43_ANALYSIS.json) contains all nine paired ID groups,
43 actual source-plan IDs, all 70 V43 residuals with physical record lines and
saved final plans, input hashes, and the calculation checks. It contains no
selected/reference answer values or SQL result rows. No model call, production
edit, selected-prediction rescoring or test suite was run here.

## What changed

| V38 → V43 | Correct | Wrong | Abstain |
|---|---:|---:|---:|
| Correct | 919 | 5 | 10 |
| Wrong | 2 | 18 | 3 |
| Abstain | 9 | 2 | 32 |

There are 14 improved questions contributing +16 points and 17 regressions
contributing −22. Thirty-one predictions change; the other 969 are exactly
equal. Eighteen wrong answers and 32 abstentions recur with the same outcome.
Fifty-five identities are residual in both runs, including five W/A switches;
15 previously correct identities become residual and 11 prior residuals resolve.

The actual direct-execution subset succeeds, while the modeled remainder regresses:

| Fixed ID subset | V38 C/W/A | V43 C/W/A | Signed change |
|---|---:|---:|---:|
| V43 `source_plan`, 43 IDs | 41/1/1 | **43/0/0** | **+3** |
| Source-absence preflight, 15 IDs | 15/0/0 | 15/0/0 | 0 |
| Remaining modeled, 942 IDs | 878/22/42 | 872/25/45 | **−9** |

All 43 `source_plan` records have zero samples. Their two improvements are
`q_5df03c21af61` (W→C, order-count shift comparison) and `q_d08785ea5577`
(A→C, average sold-device revenue). The other 41 were already correct in fresh
V38. The earlier source-plan replay's +17 points used V34 as comparator; it is
not the measured improvement over this fresh V38 run. All **25 V43 wrong
answers are modeled `agree` results**. Six of those questions have another
distinct accepted sample answer, so repeated agreement still misses request fidelity.

## Remaining evidence

The seven newly wrong questions expose ordinary, general failure mechanisms:

| ID | Transition | Saved V43 behavior |
|---|---|---|
| `q_4b82c6814a0d` | C→W | Two samples omit the requested new-device numerator. |
| `q_77085d36e011` | C→W | Two stock-value samples invent `per_day` scaling. |
| `q_b362a46fa102` | C→W | Two quantity samples retain size but omit the diaper group. |
| `q_d3ed369d528c` | C→W | Debtor count loses `pick.output=count`; one sample also loses cutoff. |
| `q_d76d6563e547` | C→W | Gross profit becomes revenue in both samples. |
| `q_393d0d4ee0e2` | A→W | Whole can quantity is narrowed to two beer items. |
| `q_95aa9007198f` | A→W | Customer rating becomes an average-order-value proxy. |

Seventeen of the 25 wrongs concern measure, operand, output/count grain,
rule-defined criterion, unit/cohort, numerator or unrequested arguments. One
further wrong is the qualitative proxy above. Three concern repair model/job
membership. The remaining **four are the exact previously source-audited
customer-alias predictions**, preserved byte-for-byte under identical prepared
manifests. [That source audit](../v38-goal/evaluations/20261111T0355/PUBLIC_SOURCE_AUDIT_OTHER.md)
does not authorize global accent removal, phone stripping or reference-specific
name selection. Official accepted alias sets remain unavailable.

Of 45 abstentions, 15 have an unanswerable reference, eight concern literal
item/job resolution, and 22 concern representation/source-capability interactions.
Examples include debt-age list versus table, month winners versus scalar lists,
threshold direction, numeric hour versus string output, import-minus-sale
operand/unit preservation, net payable, instalment snapshots and price selectors.
The JSON groups these cases without claiming corrected source answers.

Cutoffs occur on **16 abstentions and four wrongs**, with overlapping validation
errors. **No residual has every recorded attempt truncated.** More token budget
alone has no demonstrated 20-case recovery bound. Existing accepted plans also
add `per_day` to instalment balances and debt-age amounts. The live argument
catalogue currently admits this argument broadly; a narrow catalogue/runtime
contract is a more concrete experiment than another repair-prompt sentence.

## What the unscored fixes can establish

| Documented candidate coverage on V43 residual IDs | Wrong | Abstain | Conditional error mass |
|---|---:|---:|---:|
| V44 scalar quantity contract | 1 | 0 | 2 |
| V44 reviewed customer criteria | 2 | 0 | 4 |
| V44 expanded absence proofs | 1 | 3 | 5 |
| Isolated monthly-clause prototype | 1 | 0 | 2 |
| Distinct union | **5** | **3** | **13** |

“Error mass” is arithmetic: W→C contributes two points, A→C one. It assumes
every covered case becomes correct with no regression; **it is not a gain
forecast**. Absence coverage now includes one V43 wrong rating proxy, rather
than four abstentions as in V38. The month prototype supports the enumerated
monthly amounts in `q_62010007db00`; it deliberately excludes winner-month
requests such as `q_0537f6e4f5ab`. Its TRAIN anchor regression is outside this
public denominator. Debt-action and import-minus-sale extraction are not yet
implemented by that prototype.

Even perfect recovery of this documented eight-case union leaves **42 of the
55 required points**. The metadata/quantity-cost fixes address demonstrated
TRAIN infrastructure defects, but this analysis establishes no additional
public recovery count for them. In particular, correcting arithmetic coverage
does not repair V43's gross-profit question planned as revenue.

The broad question-fidelity/tool-representation inventory contains 17 wrongs
and 21 abstentions: 55 points of error mass. That is the only single broad
family with enough observed mass to span the entire new gap. It includes many
different failure modes and unresolved source interactions, so recovering it
all is **not an evidence-backed expectation**. The other disjoint families
contain 17 points for absence/qualitative dependency, seven for repair source
membership, eight for literal resolution, and eight for the recorded-alias
scoring boundary. These totals describe residuals, not additive planned gains.

The strongest next experiments are therefore original-question contracts for
measure/operation and ordered output; source-proved numerator, denominator,
unit and item cohorts; and measure-specific argument permissions that prevent
unrequested snapshot scaling. Continue source absence and identity reconciliation
independently. Freeze initial model plans only as diagnostic history: the debt
collection trace starts with an incorrect returned-order interpretation.
The validated DEV target exporter remains a prerequisite for a planner LoRA;
this run supplies no evidence of a training gain or a defensible .960 forecast.

## Comparability

All 1,000 business/question/as-of/hash/data-version identities and reference types
match. Config, example pin, declared 32-worker runtime, raw source inputs after
root-path normalization, all 56 prepared-manifest entries and source context
fingerprints match. Input hashes are unchanged after analysis. The model and
tokenizer revisions agree; V43's manifest has `model.local_files=null`, so this
slice does not independently rehash model bytes. Different source implementations
and fresh serving runs prevent attribution of modeled changes to one component.
The verified run results remain the evidence; current V44 is unscored.
