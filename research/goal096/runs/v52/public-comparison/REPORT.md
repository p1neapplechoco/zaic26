# V52 versus accepted V45: completed public1000

V52 scored **947 correct, 19 wrong, 34 abstain; PA .928**. V45 remains **948 correct, 17 wrong, 35 abstain; PA .931**. The observed difference is **−3 signed points / −.003 PA**; V45 remains selected and the .96 goal is unmet.

Rows are V45; columns are V52. C = correct, W = wrong, A = abstain.

| V45 → V52 | C | W | A |
|---|---:|---:|---:|
| C | 937 | 4 | 7 |
| W | 4 | 12 | 1 |
| A | 6 | 3 | 26 |

25 case scores changed: 11 improved, 14 regressed; 975 unchanged. Gains contributed +15 signed points; losses contributed -18. Exact changed IDs and score transitions are in COMPARISON.json; no question text or answer bodies are included.

| Business | V45 C/W/A | V52 C/W/A | Δ signed points |
|---|---|---|---:|
| dev_001 | 84/1/2 | 85/0/2 | +2 |
| dev_002 | 41/0/0 | 41/0/0 | +0 |
| dev_003 | 121/3/5 | 120/4/5 | -2 |
| dev_004 | 94/0/2 | 93/0/3 | -1 |
| dev_005 | 86/0/1 | 86/0/1 | +0 |
| dev_006 | 103/2/6 | 101/4/6 | -4 |
| dev_007 | 56/2/2 | 56/1/3 | +1 |
| dev_008 | 91/4/4 | 91/4/4 | +0 |
| dev_009 | 21/0/0 | 21/0/0 | +0 |
| dev_010 | 58/0/1 | 58/0/1 | +0 |
| dev_011 | 39/0/1 | 39/0/1 | +0 |
| dev_012 | 42/4/4 | 43/4/3 | +1 |
| dev_013 | 55/1/1 | 53/2/2 | -3 |
| dev_014 | 57/0/6 | 60/0/3 | +3 |

| Reference type | V45 C/W/A | V52 C/W/A | Δ signed points |
|---|---|---|---:|
| boolean | 11/0/0 | 11/0/0 | +0 |
| date | 40/0/0 | 40/0/0 | +0 |
| list | 59/4/1 | 58/4/2 | -1 |
| number | 571/10/16 | 573/9/15 | +3 |
| percent | 184/0/5 | 182/1/6 | -3 |
| string | 54/2/1 | 54/3/0 | -1 |
| table | 10/1/0 | 10/1/0 | +0 |
| unanswerable | 19/0/12 | 19/1/11 | -1 |

| V52 stored-message exposure | n | Changed scores | Improved | Regressed | Δ signed points |
|---|---:|---:|---:|---:|---:|
| advice_present | 692 | 23 | 10 | 13 | -3 |
| planner_messages_without_advice | 243 | 2 | 1 | 1 | +0 |
| no_planner_samples | 65 | 0 | 0 | 0 | +0 |

Exposure comes from the pinned TELEMETRY.json ID-to-true/false/null map. It describes stored planner messages; null means no planner samples. This observational grouping does not isolate advice effects, establish semantic correctness, or establish exposure separately for every repair attempt.

Both independent score files cover exactly the same 1000 official IDs and use the same authorized owner reference 39928db3… and question file b33ae585…. Submission hashes match accepted terminal proofs; scorer dd1baae6… and evaluator 957c99df… are unchanged. Automatic and independent aggregate, business and type results match for each run.

This is an observed comparison, not an isolated causal effect of model advice. Both used 32 workers, capacity 48 and infra retries 2. The config changes intent_source from deterministic to model; model_intent.py, pipeline.py and schema.py differ. Raw-input hashes and context fingerprints match, while 32/56 prepared-file hashes differ. Timing, batching and separate invocation state remain uncontrolled; there are no repeat runs to estimate run variance.

These are repository metric results against the same owner-authorized reference; official accepted alias sets remain unavailable. No predictions, reference answers or question texts were decoded for this comparison, and no new score, inference, production change or remote call was made.
