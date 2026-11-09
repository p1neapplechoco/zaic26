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

## Combined configuration

The combined configuration is pending complete DEV evidence. Its aggregate diagnostics will be added after completion. No score, cost or latency improvement is claimed from an incomplete arm, and these diagnostics do not change the frozen selection/adoption rules.
