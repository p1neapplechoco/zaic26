# V45 zero examples: abstention, repair and runtime mechanisms

Offline audit of all 64 null predictions in the completed 1,000-question run. The preserved evaluation is 865 correct, 71 wrong, 64 abstain (PA 0.794). This analysis traces observed terminal paths; it does not attribute the difference from another run to examples. No new model calls or production edits were made. Source questions, answers, names, and source-cell literals are omitted.

## Every abstention has an explicit terminal mechanism

| Mutually exclusive mechanism | Questions | Calls | Output tokens | Median question latency, s | Questions with a correct candidate |
|---|---:|---:|---:|---:|---:|
| No candidate: both samples return model unsupported | 19 | 68 | 112,311 | 238.77 | 0 |
| No candidate: both samples end at token limit | 7 | 42 | 155,567 | 915.16 | 0 |
| No candidate: both samples end at intent guard | 3 | 18 | 28,256 | 265.00 | 0 |
| No candidate: mixed contract failures/unsupported | 12 | 63 | 141,854 | 407.06 | 0 |
| One candidate; other two samples fail/decline | 9 | 62 | 188,946 | 860.19 | 7 |
| Two candidate answers disagree; third fails/declines | 5 | 28 | 77,867 | 775.20 | 2 |
| Three candidate answers all disagree | 9 | 30 | 56,856 | 219.74 | 8 |

The 41 `all_failed` records contain **zero candidate answers**. All stop after two samples: with only a third sample left, a two-answer quorum is impossible. The 23 `no_agreement` records contain 46 candidate answers: nine records have only one candidate, five have two, nine have three. Calling all 23 semantic disagreement would misclassify the nine singleton cases.

The voter groups mutually matching typed answers and requires a group of at least two (`vote.py:12–25`). The runner stops after two failures or two matching answers (`pipeline.py:465–470`). This directly explains the null predictions. It is a deliberate selection rule, not an absent response caused by a missing record. The 19 `source_verified` predictions of type `unanswerable` are answers and are not counted among these abstentions.

### Correct samples that the quorum cannot select

Seventeen abstentions retain exactly one candidate that matches the preserved reference: 7/9 singleton records, 2/5 two-candidate records, and 8/9 three-candidate records. In six other `no_agreement` records no candidate matches. This is an oracle availability bound of 17 recoverable outputs from the existing samples, not a safe gain from reducing quorum. For example, accepting every singleton would currently select seven correct and two wrong answers; the labels are unavailable at inference.

Four especially direct examples retain one correct first sample while both remaining samples exhaust all three calls at the same token limit: `q_4c24acd737a8`, `q_51b4d4e4e063`, `q_6d42e3d7b79b`, `q_b33016c0dd71`. The last of these first repairs one cutoff before answering. Thus they have 6, 6, 6, and 7 cutoff calls respectively. Their failure to meet quorum is directly explained by the other samples never producing a complete candidate.

## Cutoff is one mechanism, not the explanation for all 64

- 27/64 abstentions have any cutoff; 37/64 have none. The 27 consume 528,820 output tokens and contain 89 cutoff calls.
- Only two abstentions consist entirely of cutoff calls: `q_78b9ca050ca1`, `q_a8d7ce013c6d` (six calls each). The other 25 also contain completed calls or different failures.
- Seven records end both samples at cutoff. Five of those first encounter another contract/runtime error, so only two are pure cutoff records.
- Twenty abstentions have at least one terminal cutoff sample; seven cutoff-associated abstentions have recovered from every cutoff by their terminal attempts but still fail on disagreement, unsupported output, or a different contract.
- Across the full run, all 144 length calls request and emit 4,096 tokens with thinking enabled. Their 589,824 output tokens include 583,661 reasoning tokens (99.0%). Median call latency is 187.84s for length vs 25.57s for stop.

`pipeline.py:232–234` rejects every `finish_reason=length` before parsing the content. Therefore a cutoff attempt cannot supply a candidate even if its visible prefix happened to contain useful text. The legacy recovery (`config-zero.json:10`) resets the next call to the original thinking and token budget (`pipeline.py:344`), while the fresh no-thinking/1,024-token or larger-budget branches require a non-legacy setting (`345–365`). The retained trace has no fresh cutoff mode. Of 104 retry transitions immediately after cutoff, 60 cut off again. This proves repeated budget exhaustion under the actual recovery path; it does not prove a different recovery would produce correct plans.

## Repairs often repeat the same request or alternate incompatible plans

There are 328 repair calls over 232 repaired samples in the full run; 122 repaired samples eventually answer. In the abstentions, 100 samples require repair and only ten eventually answer. Repair is selected by prior failure, so these rates are descriptive and do not show repairs make an otherwise easy question fail.

The configured feedback is `repair_context=false` with `intent_checks=true` (`config-zero.json:12,19`). The next prompt is the original base messages plus the latest error (`pipeline.py:375–378`); it does not retain the last candidate plan or cumulative diagnostics. The same seed is reused throughout one sample (`162–164,212`).

The trace directly confirms the resulting repetition:

| Loop observation | Full run | Within 64 abstentions |
|---|---:|---:|
| Samples with an adjacent exactly repeated error | 59 | 42 |
| Three calls all return the exact same error | 33 | 29 |
| Exact A → B → A error oscillation | 11 | 9 |
| Repair 1 and repair 2 have identical message hashes | 45 | 32 |
| Identical-prompt samples still end without an answer | 36 | 31 |

The 32 identical-prompt samples in abstentions occur across 20 questions and consume 101,500 output tokens on their third calls. Twelve of the 45 full-run identical-prompt samples also repeat the final parsed plan hash. Identical prompts and seeds do not guarantee identical generation: nine full-run samples still recover on these repeated requests. Therefore the duplicate calls cannot all be labelled wasted, and removing them has no proven accuracy benefit. What is established is that current feedback can reissue the exact same failed request instead of making the retry informative.

Representative loops:

- `q_c1a3be0d7376`, `q_fe2a9de157ee`: both samples repeat the output-intent contradiction three times. Independent source review by the architecture diagnostic finds these are valid guards against confusing group values with a count of groups.
- `q_d3390eedd851`: both samples repeat the period contradiction three times; independent review identifies a month shorthand interpreted as a day.
- `q_203767dd52af`: eight calls fail string answer coercion for a numeric hour; one sample changes output type and produces the correct number, but the two others never yield candidates.
- `q_c9afaa1f4f9e`: both samples oscillate missing base-unit cohort → unit-intent contradiction → missing cohort.
- `q_35b891c4eebe`, `q_e2e4e0639619`: a sample oscillates missing qualitative-rating dependency → unproved source absence → missing rating dependency.

The evidence for the first three examples being valid guards comes from the parallel architecture analysis; the local trace alone establishes repetition and the blocked field, not whether the guard is semantically correct.

## Unsupported, source absence, and runtime contracts are different

Fifty terminal samples in these 64 records explicitly return model `unsupported`; 35 do so after a prior repair error and 15 on their initial attempt. Nineteen questions have two such terminal samples, including 17 questions with prior repair errors. `pipeline.py:267–271` records these as non-answers and returns immediately. A model declaring unsupported does not independently demonstrate that the source lacks the required fact or that no legal plan could answer.

Explicit model `unanswerable` has a stronger condition: source-fact absence must be independently proven (`pipeline.py:246–260`). Likewise executor unanswerable needs original-question source absence proof (`321–328`). Twelve abstentions have reference type unanswerable: ten have an unknown preflight (eight opaque/free-text sources, one potentially clock-bearing raw order date, one documented/mixed content), while two have no preflight certificate. The present verifier cannot turn these unknown states into certified absence. This accounts for a conservative coverage boundary; it does not mean all unknown sources are truly answerable.

Observed runtime boundaries among abstentions include:

- Grouped `per_day` plans are explicitly rejected by `engine.py:157–159`; three abstentions encounter this (`q_aa47ce3a127a`, `q_d3ed369d528c`, `q_ff9f21f3aa6c`). The schema exposes both fields, so structural validity does not guarantee execution compatibility. Whether each question can be rewritten into an equivalent supported plan requires separate semantic review.
- `q_1bd68f25b288` repeats the unavailable shift capability five times, then produces a non-scalar comparison error. Compiler field availability checks distinguish absent source facts and unavailable execution capabilities (`compiler.py:68–78`).
- `q_7d236c308111` first fails a unit conversion proof, then scope/cutoff errors; its terminal cutoffs must not erase the initial unit constraint from the diagnosis.
- `q_f963e5fc774c` first combines mutually exclusive price selectors, then cuts off repeatedly. The exclusivity contract is enforced in `schema.py:309–316`.
- `q_f30748b72898` has one correct answer; both other samples try an unsupported item-group scope for the selected measure, then return model unsupported. This is quorum loss after an incompatible tool choice, not three conflicting successful calculations.

## Runtime attribution and limits

The 64 abstentions use 311 calls and 761,657 output tokens, 29.8% of the full run output budget. Seventeen of those questions expose a correct candidate but still have no selectable quorum. The largest directly identified cost mechanism is the cutoff/repair tail, reinforced by repeated fixed-budget calls and non-cumulative feedback. The largest terminal no-candidate category is model unsupported (19 questions with both samples declining), but that category contains diverse upstream problems and is not evidence of a single root cause.

Model call latency sums and per-question latency overlap because questions run concurrently. They cannot be summed into elapsed run time; the original reported runner wall time remains 4,105.728 seconds. No trace indicates network errors or retryable API failures in the retained terminal records.

This analysis covers one stochastic zero-example run against the preserved local reference, without official alias sets. Terminal mechanisms are directly observable. The completed matched 0/2-example comparison is documented in [paired verification](FINAL_VERIFICATION.json). Effects of increasing budgets, changing feedback, weakening guards, or changing quorum require separate controlled experiments.

## Reproduction and evidence

The companion [deep-abstention-analysis.json](deep-abstention-analysis.json) provides all 64 IDs, original JSONL line numbers, mutually exclusive classifications, reference types, per-sample candidate correctness, sanitized error sequences, token/latency totals, and hashes of every audited input. Candidate correctness uses the frozen `src.evaluator.score_single_prediction`; no answer literals are saved. Classification exhaustively accounts for 41 all_failed + 23 no_agreement = 64 records and verifies the full call/token totals against the original run.

Frozen source files referenced above are under `research/goal096/frozen-v45/src/plan/`. Configuration and raw traces remain unchanged.
