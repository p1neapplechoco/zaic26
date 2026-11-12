# V52 residual mechanisms

This is an offline audit of the completed, independently verified V52 public run `76df6424…`: 947 correct, 19 wrong and 34 abstentions, PA 0.928. It reads the sealed result and frozen source `19073279…`; it makes no inference, native execution, source arithmetic or production changes. Primary classifications cover exactly the 53 residual IDs. They describe these traces, not general detection rules.

**No wrong final answer has a correct saved sample.** Eighteen wrong decisions agree on wrong samples; one wrong answer comes from a deterministic source plan and differs in displayed customer identity. Replaying ordinary voting reproduces all 52 sample-based residual decisions. Eight of the 34 abstentions contain exactly one independently scored correct sample; none reaches the normal two-answer quorum. Those eight cover a price window, stock and daily-threshold cardinality, ordered debt buckets, share population, due-date scope and overdue-instalment money. This is evidence of existing candidate coverage, not a justified minority selector or reason to lower quorum.

| Wrong primary mechanism | Cases |
|---|---:|
| Measure or arithmetic operation substitution | 6 |
| Output shape or requested ordering | 2 |
| Missing unit cohort | 1 |
| Missing requested month | 1 |
| Dropped return-reason qualifier | 1 |
| Display-label discrepancy | 5 |
| Model/job identity or scope discrepancy, not raw-replayed | 3 |

The six operator cases replace a requested debt addition, import-minus-sales expression, gross profit, redeemed points or ticket money with a different measure. The DSL already declares the relevant measures; `schema.py` explicitly supports `import_qty` minus `qty` with a common unit and item scope. Existing syntax is not proof that a newly handwritten plan would execute correctly on raw data. The two shape cases are particularly narrow: the saved item-table quantities sum exactly to the scalar reference, and saved debt-bucket values match the ordered list reference after ordering by the requested intervals. These checks use saved numbers only and are not new raw calculations.

Actual model-advice exposure is present in 18 of the 19 wrong cases; the remaining wrong case is the direct source plan. Five wrong measure hypotheses agree with the wrong final operator, while another supplies one flat operand for a requested subtraction. Other exposed hypotheses invent item grouping or an all-time period. A quote anchors text but does not establish that interpretation. Exposure is confounded with question difficulty and these observations do not establish that advice caused the failures.

The five label cases visibly differ in accent spelling or retained phone suffixes. A saved table also preserves its reference money values. The renderer builds customer labels through `_cn`, which strips phone tails; source identities and presentation labels therefore need separate treatment. This audit does not establish accepted official aliases, uniqueness of an identity after removing a suffix, or a safe universal replacement. The grader remains unchanged. Three additional numeric identity/scope discrepancies select model or job literals but disagree with the owner reference; no native replay here proves the required merge or correct raw aggregation.

| Abstention primary mechanism | Cases |
|---|---:|
| Owner reference unanswerable, no accepted source certificate | 11 |
| Literal or job-scope resolution | 10 |
| Temporal shorthand or ordered-month interpretation | 3 |
| Quantity unit semantics | 1 |
| Group cardinality or threshold | 3 |
| Ordered bucket output | 1 |
| Share population scope | 1 |
| Debt scope/filter or required period | 2 |
| Price-window boundary and quorum | 1 |
| Planner cutoffs in other samples | 1 |

Of the 11 owner-reference-unanswerable abstentions, nine have UNKNOWN certificates and two have none. There is also one wrong, reference-unanswerable return-reason case: its certificate is UNKNOWN, yet quantitative plans count every returned order and omit the requested reason. The current dependency veto covers `RATING_FACTS`; it does not require that non-rating reason qualifier to be consumed. A general required-fact/tool-dependency check could reject an unrelated quantitative answer while still preserving UNKNOWN absence. This audit supplies no new closure proof and does not justify UNKNOWN→ABSENT.

Eight of the ten resolution abstentions contain an actual item-not-found error. Two job cases are blocked by original-identity scope checks. They do not demonstrate a genuine model misspelling of an observed value, and do not justify new public-derived synonyms. One share case shows route asymmetry: an initially accepted, independently correct item-group denominator is rejected when introduced during another sample’s repair. The trace establishes the asymmetry; a generic source/group relation is still needed before relaxing that guard.

A separate request-span ownership failure is directly visible. In `q_014cdcc1da6e`, the leading month token is recorded as a known numeric table entity. A repaired, month-correct plan adds that unrequested table filter and is allowed by the scope checker. Top-k and month numerals also become table entities in `q_575157e63e1c` and `q_e2e4e0639619`. Temporal and ranking spans must be distinguished from source identity mentions; repeated literal equality is not enough. Positive tests must preserve explicitly requested numeric tables while excluding numerals owned by dates, ranks and counts. No fix is implemented here.

Cutoffs are an overlapping contributor: **34 planner cutoffs occur in 16 residual questions**, including two wrong answers and 14 abstentions. They are not an additional primary bin. The pure cutoff/quorum case has one correct saved sample and seven cut-off attempts overall (six in the other samples). More tokens alone would not resolve wrong operators, missing qualifiers, source identities or output contracts.

Next useful generic tests are span ownership, required qualifier dependencies, successful-candidate semantic review, and source-bound display-label preservation. Keep time/unit/clause ownership explicit and distinguish input metric from counted output grain. All require separate controlled implementation and evaluation; this classification establishes no recoveries or quality gain.

`audit.py` verifies pinned inputs, selects the exact residuals, recomputes saved-sample scores with the unchanged evaluator, replays voting, and writes `MECHANISMS.json` plus `VERIFICATION.json`. The reproducible audit decodes 53 selected inference/question bodies; its earlier exploratory assembler parsed all 1,000 question JSON rows, while semantically inspecting only the selected 53. The full independent score JSON contains 1,000 reference details; only residual answer contents were inspected. The separate original owner reference was not opened. `CASES.private.json` contains detailed question/answer/prompt evidence and must remain outside Git; the report, mechanism metadata and verification contain no question or answer bodies.
