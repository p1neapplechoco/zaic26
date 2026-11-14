# V45 zero retrieved examples: diagnostics while matched control runs

Full PUBLIC1000 local score: **0.794**, with **865 correct, 71 wrong, 64 abstain**. Fresh two-example control remains pending; these observations do not attribute the difference from historical V45 to examples.

| Cohort | Questions | Correct | Wrong | Abstain | PA | Calls | Output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| source_only | 65 | 64 | 1 | 0 | 0.969 | 0 | 0 |
| model_attempted | 935 | 801 | 70 | 64 | 0.782 | 2293 | 2,554,106 |
| with_length_cutoff | 61 | 29 | 5 | 27 | 0.393 | 318 | 995,553 |
| without_length_cutoff | 939 | 836 | 66 | 37 | 0.820 | 1975 | 1,558,553 |
| with_repair | 146 | 76 | 15 | 55 | 0.418 | 671 | 1,509,715 |
| without_repair | 854 | 789 | 56 | 9 | 0.858 | 1622 | 1,044,391 |
| with_intent_rejection | 24 | 15 | 1 | 8 | 0.583 | 126 | 226,500 |
| with_scope_rejection | 10 | 5 | 0 | 5 | 0.500 | 54 | 111,663 |
| latency_over_600s | 46 | 17 | 3 | 26 | 0.304 | 271 | 866,509 |

The 1,965 model samples made 2,293 calls: 1,965 initial calls and 328 repair calls. There were 144 length cutoffs. Every retrieved-example audit was empty. Output tokens total 2,554,106, including 2,427,128 reasoning tokens (95.0%); 4,105.728 seconds is the runner wall time.

Question latency median is 46.95s, p95 531.76s, maximum 1402.44s. The longest 20 questions and their call, cutoff, error and terminal-status counts are saved in ZERO_DIAGNOSTIC.json.

Recorded repair mechanisms (one category per repair error):

- token_limit: 144
- intent_contradiction: 59
- other_tool_or_schema_contract: 41
- period_schema: 31
- unresolved_identity: 19
- unit_conversion_contract: 18
- absence_proof_missing: 17
- scope_contradiction: 15
- unsupported_per_day_grouping: 14
- incompatible_price_selectors: 13
- rating_dependency_missing: 10
- source_capability_missing: 9
- answer_type_coercion: 8

Enforced intent contradictions affected 59 calls; their field counts are {"ordered_clauses": 3, "output": 20, "period": 22, "unit": 14}. Scope checks rejected 15 calls.

Among 71 selected wrong answers, 70 had at least two individually wrong samples; 18 also had an individually correct sample. Agreement can therefore select a wrong answer; independent source interpretation is still needed. Wrong list cardinality: {"different_output_type": 2, "same_length": 16}.

One source-only wrong answer (`q_b38db1ef2bcc`) matches the reference name after removing its parenthesized phone suffix. Historical V45 returned the same answer. This is a candidate alias mismatch; the local score is preserved.

Business and answer-type aggregates, statuses, all call-count distributions, and historical transitions are in ZERO_DIAGNOSTIC.json. The weakest answer type is list (43 correct, 18 wrong, 3 abstain; PA 0.391). Historical V45 scored 0.931 locally; the different historical environment prevents causal attribution.

- 61 cutoff questions (6.1%) consumed 39.0% of output tokens and ended in 27 abstentions. This directly shows a costly token-limit tail, not the cause of all errors: 66 of 71 wrong answers had no cutoff.
- 146 repaired questions (14.6%) consumed 59.1% of output tokens and account for 55 of 64 abstentions. Hard questions need more repairs; this association does not prove repairs harm answers.
- All 144 length-cutoff calls requested and emitted4096 tokens with thinking enabled. Frozen legacy recovery reuses the configured thinking/token budget rather than the alternative fresh short recovery.
- 70 model-selected wrong answers passed the two-answer agreement quorum. In 18 of these, a third sample was individually correct; agreement is not an independent semantic verification.
- One source-only local wrong answer equals the reference name after stripping a parenthesized phone suffix, and is identical to historical V45. This is a candidate alias mismatch, not a newly introduced zero-example failure.

Limits:

- Fresh two-example control remains in progress; no change is attributed causally to retrieved examples here.
- One stochastic run; within-run cohort associations are descriptive and overlap.
- All scores use the preserved local owner reference, without official accepted aliases; official .941 remains artifact-unbound.
- A recorded length cutoff is direct evidence of token-budget exhaustion. Trace-reported contract rejection explains a repair, not proof that the question is impossible.
- Question latency includes model generation and execution; overlapping question latencies and model-call latencies cannot be summed into wall-clock runtime.
- Wrong-list cardinality separates only shape errors; same-length identity/order/alias disagreement needs item-level source review.
- No raw question, answer, entity or source-cell literals are emitted; this report neither modifies production nor changes inference.
