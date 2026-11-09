# Full DEV behavior diagnostics

This diagnostic reads completed DEV records only. It never opens raw HOLDOUT records or calls the model. Metrics and candidate answers are rescored with the repository evaluator and checked against each saved validation and run identity. The aggregate artifact is `evidence/dev-diagnostics.json`; `diagnose.py` reproduces it on molab under `outputs/v5-submission/`.

## Current-code tools control

All 1,897 DEV questions completed: **1,849 correct, 17 wrong, 31 abstained**. PA is **0.965735** and answered precision is **0.990890**. There were no model call errors or unresolved preparation/solving failures.

The run used 4,072 planner calls, including 218 repair calls, for 3,854 actual samples. Two-sample agreement stopped 1,837 questions early. Recorded usage is 27,141,881 prompt tokens, 2,900,333 completion tokens and 2,607,744 reasoning tokens; reasoning is part of completion usage and must not be added again. All 4,072 calls have recorded token counts.

Per-question elapsed latency was 38.48 seconds at the median, 207.02 seconds at the 95th percentile and 1,205.69 seconds at the maximum. These are question latencies under concurrent serving, including waiting and repairs; they are not the full-run wall time or isolated model speed.

| Observed group | Questions | Median seconds | 95th percentile seconds | Maximum seconds |
| --- | ---: | ---: | ---: | ---: |
| At least one token-limit cutoff | 42 | 580.49 | 1,047.76 | 1,205.69 |
| No recorded cutoff | 1,855 | 37.88 | 158.03 | 544.36 |

All ten slowest questions had a recorded cutoff. This is an observed association, **not a causal estimate** of the delay caused by a cutoff: question difficulty, generated reasoning, repair attempts and queueing can affect both. A separately controlled experiment would be needed to establish a latency benefit from a changed recovery policy. The release keeps its frozen legacy recovery policy.

The 31 abstentions comprise 16 `all_failed` and 15 `no_agreement` outcomes. Their 93 sample traces contain 41 `unsupported`, 34 `failed` and 18 `answered` statuses, with 59 recorded cutoff errors. These are sample/attempt counts, not independent questions. An `unsupported` sample alone is not proof that the requested fact is absent from the source. Repair-error buckets in the JSON are lexical diagnostics and must not be read as verified root causes.

At least one correct saved candidate exists for **1,866** questions, compared with **1,849** final correct predictions. The difference exposes **17 quorum/selection opportunities** in the saved candidate pool. It is an oracle comparison using DEV labels, **not 17 guaranteed recoveries**: a production selector would need independent evidence to identify the correct candidate and preserve precision. Additional samples or a changed voting rule have not been shown to recover these cases.

## Compact documentation: full DEV regression

Compact documentation completed all 1,897 questions and is a **regression** on this evaluation. It has 1,698 correct, 28 wrong and 171 abstained; PA is 0.880337 and answered precision is 0.983778. Its net score is 162 points below the current-code control. The paired outcomes show both recoveries and substantially more losses:

| Control outcome | Compact correct | Compact wrong | Compact abstained |
| --- | ---: | ---: | ---: |
| Correct | 1,683 | 19 | 147 |
| Wrong | 2 | 7 | 8 |
| Abstained | 13 | 2 | 16 |

The observed failure mechanism is malformed query-plan structure. The 147 correct-to-abstain regressions contain 98 questions with no answer candidate, 41 with exactly one candidate, and eight with multiple candidates that failed to form an accepted quorum. These are not transport failures. Replaying the existing validator on saved plans, matching each failed attempt to its own recorded error, confirms:

- 363 attempts wrote `where` as an object where the executor requires a list.
- 182 attempts supplied malformed filter entries missing `field`; 146 of these also lacked `value`.
- 163 attempts omitted the comparison `kind`.
- 111 attempts omitted the plan `type`.
- 77 attempts supplied a malformed period; 76 saved period objects lacked `kind`.

These counts overlap across questions and attempts. They describe verified invalid saved structures, not an exclusive allocation of the 147 score losses. Within these regressions, 96 questions also hit a token limit. Across the complete arms, `where must be a list` occurs 398 times in compact and zero times in the control; malformed filter entries occur 193 versus one, malformed comparisons 179 versus zero, and malformed periods 169 versus 12.

The source offers a plausible explanation to test later: compact documentation represents filter syntax, period kinds and comparison kinds as metadata dictionaries, while the legacy documentation opens with an explicit full query-plan object. The observed omitted discriminators and object-shaped filters fit confusion between that metadata and an executable instance. The traces establish the malformed-output mechanism; they do not establish the model's internal interpretation or prove that one documentation sentence alone caused it. This diagnostic used saved traces without changing the frozen release configuration.

Of the 19 correct-to-wrong regressions, **ten return the wrong answer type**, which independently makes them wrong under the evaluator. The other nine return an expected answer type with an incorrect value. Stored correct-control and wrong-compact plans also show contract drift: three omit an explicitly named `base_unit`, and two omit an explicitly named payment-method filter. One changes `order_count` to `revenue`. These observations overlap with other plan differences and are not exclusive causal assignments. The literal-year check found zero verified cases where the control honored an explicit question year and compact did not; missing year is therefore not established as a cause of these 19 regressions.

Compact documentation also costs more in this run:

| Runtime measure | Control | Compact |
| --- | ---: | ---: |
| Planner calls | 4,072 | 5,151 |
| Repair calls | 218 | 1,152 |
| Prompt tokens | 27,141,881 | 37,423,082 |
| Completion tokens | 2,900,333 | 5,123,398 |
| Questions with a cutoff | 42 | 120 |
| Question latency, 95th percentile, seconds | 207.02 | 836.30 |
| Maximum question latency, seconds | 1,205.69 | 1,820.79 |

All token counts are recorded, and neither arm has a model call error. Even before repairs, the first sample's initial prompt is larger for compact on the same complete question population: mean 7,172.17 tokens versus 6,652.09, an increase of about 520 tokens. Total repair prompt usage rises from 1,497,866 to 8,703,955 tokens, and repair completion usage from 509,882 to 2,578,724. The configuration's name does not demonstrate shorter rendered prompts.

Compact has a correct saved candidate for 1,742 questions and 1,698 final correct predictions: 44 oracle selection/quorum opportunities, comprising 40 abstained and four wrong final outcomes. The control has 17 such opportunities, comprising 11 abstained and six wrong outcomes. The lower candidate ceiling also shows that changing the voter alone cannot restore the control's observed result from these saved compact samples. Neither ceiling establishes recoverable production gains.

## Combined configuration: structure improves, overall score regresses

The combined configuration completed all 1,897 DEV questions: **1,773 correct, 38 wrong and 86 abstained**, PA **0.914602**, answered precision **0.979017**. This recovers part of the compact arm's loss but remains **97 net points below the control**. The complete DEV ranking therefore freezes the **current-code tools control** for the release's fresh HOLDOUT confirmation and subsequent public-generation gate. Neither optional configuration is adopted.

| Control outcome | Combined correct | Combined wrong | Combined abstained |
| --- | ---: | ---: | ---: |
| Correct | 1,757 | 26 | 66 |
| Wrong | 5 | 11 | 1 |
| Abstained | 11 | 1 | 19 |

Combined has zero occurrences of the five structural error templates highlighted above: non-list `where`, malformed filter entries, malformed comparison objects, malformed period objects and missing/invalid plan `type`. This is consistent with the structural decoder enforcing those shapes. It does not establish semantic correctness: valid JSON can still ask for the wrong output, omit a requested unit, use an unsuitable comparison or encode the wrong time scope.

Of the 66 correct-to-abstain transitions, 44 have no answer candidate, 11 have exactly one, and 11 have multiple candidates without accepted agreement. Forty-two questions contain an intent-contradiction error and 42 contain a cutoff; these sets overlap. Their traces contain 259 contradiction errors, 108 cutoff errors and 85 terminal `intent_conflict` sample statuses. Across the full combined arm, 287 attempts record an intent contradiction, with 236 period-contradiction findings and 60 measure-contradiction findings; one attempt may contain multiple findings.

**These are not demonstrated guard false positives.** The combined arm changes documentation, structural decoding, intent checks and source-fact checks together. Its generated plans and repairs also differ from the control. Rejection counts show where the pipeline stopped or repaired plans; they do not establish that a rejected plan was correct or isolate the guard's causal contribution to a score loss. No additional inference or counterfactual execution was used to make such a claim.

Remaining semantic/execution error templates include 51 scalar-comparison constraint failures, 47 attempts providing both price-event selectors, 44 grouped-share plans without `denom_where`, 42 invalid ISO-date errors and 24 trend-output/period constraint failures. These counts span successful and unsuccessful questions and can include repaired attempts. Native structural validity does not enforce every one of these executable contracts.

The 26 correct-to-wrong transitions include **11 wrong final answer types** and 15 wrong values with an expected answer type. Four stored plans omit an explicitly named `base_unit`; three change a stored `ytd` scope to `today`; one changes `order_count` to `revenue`. These are overlapping observations of drift, not exclusive assignments of the 26 losses. The conservative literal-year check again finds zero verified cases of an explicit question year being honored by the control but lost by the combined plan.

The source-fact path emits **11 certificates: nine `staff_rating:unbound` and two `customer_address:unbound`**. None proves absence. There are zero certified-absence answers or recoveries from this path in the full DEV run. An unbound request is insufficient evidence for an `unanswerable` answer.

| Runtime measure | Control | Combined |
| --- | ---: | ---: |
| Planner calls | 4,072 | 4,513 |
| Repair calls | 218 | 594 |
| Prompt tokens | 27,141,881 | 32,830,026 |
| Completion tokens | 2,900,333 | 4,302,631 |
| Questions with a cutoff | 42 | 89 |
| Question latency, 95th percentile, seconds | 207.02 | 517.27 |
| Maximum question latency, seconds | 1,205.69 | 1,728.78 |

All recorded token counts are available, and combined has zero recorded model call errors. Its first-sample initial prompt averages 7,251.86 tokens. All ten slowest combined questions have a cutoff; the cutoff group's median latency is 822.17 seconds versus 47.36 seconds without one. These remain observed associations under concurrent serving.

Combined has a correct saved candidate for 1,796 questions versus 1,773 final correct predictions: 23 oracle selection/quorum opportunities, comprising 15 abstained and eight wrong outcomes. Its candidate ceiling also remains below the control's observed final correct count, so a voter-only change cannot restore that count from these saved combined samples.

The full DEV experiment does not support adopting compact documentation or the combined bundle as a performance improvement. It confirms useful structural enforcement while exposing unresolved instruction-format, semantic-scope, unit, output-type and repair-cost limitations. Public accuracy and leaderboard gains require separate evidence; no public correctness labels are read by this diagnostic.
