# Frozen V38 pilot diagnostic

The pilot shows a few concrete planning failures and substantial repeat-run variation. It does **not establish a reliable ablation effect**. The unchanged baseline repeated at .87 PA versus .91 initially; all reported business-cluster intervals include zero, with only 10 clusters. These are previously examined historical holdout businesses.

Independent read-only QA re-scored all 748 terminal records with the frozen evaluator and byte-matched official reference. All nine condition summaries, business summaries, eight paired transitions/deltas/bootstrap intervals, and two sensitivity intervals match [result.json](analysis/result.json). No new inference or source change was made.

| Original-wording condition | C/W/A, n=100 | PA | Paired delta versus baseline | Cluster percentile 95% CI |
|---|---|---:|---:|---|
| Baseline | 92/1/7 | .91 | — | — |
| Baseline repeat | 90/3/7 | .87 | −.04 | [−.12, .00] |
| No examples | 91/2/7 | .89 | −.02 | [−.06, .00] |
| No intent checks | 90/3/7 | .87 | −.04 | [−.09, .00] |
| Neither | 89/3/8 | .86 | −.05 | [−.10, .00] |

The polite wrapper baseline is .88, delta −.03 [−.09, .00]. Its neither arm is .84 versus original/neither .86, delta −.02 [−.11, .07]. For the **same 24 IDs**, all baseline paraphrase predictions are exactly unchanged: 23 correct, one abstention, PA 23/24=.9583 in both wordings. The [0, 0] observed-change interval does not prove broader robustness. Paraphrase/neither is .875 versus .9167 for its matching 24 original/neither records, delta −.0417 [−.125, .00]; one abstention became wrong. Wrapper and paraphrase sensitivity contrasts also include zero.

The intervals use 5000 business resamples, seed 20261111, pooling paired sums/counts after equally sampling businesses. The 24 paraphrases contribute two or three questions per business. They are never compared with a 100-question aggregate.

Changed-outcome trace examples below use line numbers in the pinned [terminal journal](checkpoints/b56edcc255564f7d816bda4394db5d71/files/journal.jsonl). C/W/A mean correct/wrong/abstain. The mechanisms describe saved plans, not certain causal effects of removing a component.

| Question and saved comparison | Outcome | Visible mechanism |
|---|---|---|
| `q_5f5c3b11314d`, baseline→repeat, lines 19→200 | C −14.45%→W −6.28% | Explicit prior Tết (`year:2025`) became `same_period_last_year`. SQL changed the reference window from 2025-01-22–02-07 to 2025-02-10–02-26. The same error appears without intent checks and with the wrapper. |
| `q_43bd6fa219e8`, baseline→repeat/wrapper, 111→673/588 | C 24→W 620667 / A | Plans dropped `pick.output=count`; the selected monetary balance replaced a customer count. The wrapper produced one failed sample and conflicting 620667/24 answers. Both repeat regressions are in biz_123 and fully explain its four-point overall PA drop. |
| `q_117dc29c5798`, baseline→no-examples/neither, 647→251/351 | C 54→W 7477800 | “so bill hnay” changed from `order_count` to `revenue`. Deterministic intent was unknown even in baseline. Wrapper/neither recovered `order_count` (552). |
| `q_3efec8fce698`, baseline→neither, 270→400 | C 5.45%→W 100% | Two samples omitted `where rx=true`, making the revenue share the whole-store share. Wrapper/neither restored the prescription filter (97). |
| `q_e5536fb31bab`, baseline→neither→paraphrase/neither, 188→746→266 | C 6→A→W 0 | Baseline used `sold_before:true` plus grouped `pick.output=count`. Neither declared zero-sales counting unsupported; the paraphrase emitted quantity plans without the required count output. This is the sole paired paraphrase/neither score change. |
| `q_8f503c0b707e`, baseline→no-intent, 142→475 | A→W table | After `shop data has no debt_left`, repair substituted `revenue` filtered by credit payment. That answers a different measure from outstanding debt. A successful execution and sample agreement did not certify question semantics. |

The requested slow case, `q_e5a946177875`, is a **cost outlier with an unchanged correct outcome**. The official label is `{type:percent, answer:3.87}`. Its question asks the November 2025 antibiotic revenue share.

| Condition | Journal line | Wall seconds | Calls | Length cutoffs | Completion / reasoning tokens | Final status / answer |
|---|---:|---:|---:|---:|---:|---|
| Original baseline | 116 | 20.6494 | 2 | 0 | 543 / 435 | agree / 3.87% |
| Paraphrase baseline | 520 | 33.2316 | 2 | 0 | 862 / 737 | agree / 3.87% |
| Original neither | 742 | 237.7791 | 4 | 0 | 8545 / 8181 | agree / 3.87% |
| Paraphrase neither | 748 | 456.7068 | 7 | 4 | 21045 / 20716 | agree / 3.87% |

In paraphrase/neither, sample 0 incorrectly used grouped `pick.output:share`; validation reported `pick share needs having`, followed by two cutoff repairs. Sample 1 immediately produced the valid scalar `compare.kind:share`. Sample 2 exhausted two cutoff replies before recovering the same scalar plan. Each cutoff consumed 4096 completion tokens, 4095 reported as reasoning. There were zero call errors; summed call latency was 456.2502 seconds. The successful SQL numerator was 9,240,000 and denominator 239,008,800, yielding 3.87%. The observed delay is consistent with repair and reasoning-token work; this trace does not establish a serving fault.

Fine-tuning could target shorthand-to-measure selection, retained entity filters, count versus value outputs, explicit holiday comparison plans, and concise valid DSL generation. These traces identify candidate supervision themes, not measured training gains. Correct answers still need plan-level certification: the baseline debtor count included a date-omitting sample that happened to return 24. Training on that answer match would preserve a scope error. Weight changes cannot supply missing source bindings, certify quantity/debt coverage, or establish executor/calendar correctness; those require separate contract checks. Preserve source proofs and validate repairs against the original question. Keep this holdout pilot and public data outside target construction and tuning; [the DEV readiness audit](FINETUNING_READINESS.md) describes the separate candidate pool. No weight training was started.

Evidence pins: study `0a8e315ccba90790d0dca70a910edbe848324d691520ca9817022de292daefe2`; journal `a2d58b1e12f5815e3ed31f46faa0bf1ace79fb7e46674fdf6a74510721cd8d5f`; analysis JSON `ff078e844ab15c8ccf6745ed9388d86230441259c675daa2891bb39d48f0faf1`. Full evaluator, reference, split, runner and analysis-script pins are in result.json.
