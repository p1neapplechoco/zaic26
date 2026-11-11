# V45 full TRAIN evaluation

Selected V45 achieved independently verified **PA 0.954** on all 3,000 official TRAIN questions. The public best remains V45 **0.931**; the public 0.96 goal is unmet. This evaluates the base model with zero optimizer updates.

| Cohort | Questions | Correct | Wrong | Abstain | PA |
|---|---:|---:|---:|---:|---:|
| All | 3,000 | 2,882 | 20 | 98 | 0.954000 |
| DEV | 1,897 | 1,822 | 12 | 63 | 0.954138 |
| HOLDOUT | 1,103 | 1,060 | 8 | 35 | 0.953762 |

PA is `(correct − wrong) / questions`; coverage is 0.967333. Every question stays in the denominator. All 30 native source contexts were healthy; preparation failures, infrastructure failures and retries were zero. All 3,000 cases have exactly one terminal journal row.

The run used unchanged V45 source1313/CACHE8/SEM36, config29f, original R0-238 and the pinned Gemma base revision43c9. Official references were external and first decoded after all 3,000 terminal records passed strict checks. The terminal process exited; a fresh root archive extraction verified all11 terminal file pins. The sealed independent scorer reproduced every score, exposure detail, aggregate and submission against unchanged source/runtime/prepared inputs.

The DEV/HOLDOUT PA gap is 0.000376 on this business partition. HOLDOUT has no same-context entries in R0. Across all TRAIN, 59 questions actually selected an exact-text demonstration from another business; those59 scored1.0, while the remaining2,941 scored0.953077. Same-business examples are excluded. These partitions do not establish untouched historical development or unknown vendor pretraining, and public PA remains lower.

Unanswerable detection is the largest measured residual: 13 of70 correct, with57 abstentions and0 wrong. List outputs have177 correct,3 wrong and13 abstentions across193 questions. The audit keeps unresolved source absence checks strict.

Telemetry:6,418 model calls,108 cutoffs,3,883,115 completion tokens,60,618,854 prompt tokens; no optimizer updates.

[V45_TRAIN_VERIFICATION.json](V45_TRAIN_VERIFICATION.json) binds the full results, model/config/source, submission, terminal archive and independent score. The independent score SHA256 is `45a3c2df539fdcc8e76075b657fa93cbaa4585690951e4603d5c3bbc38a57088`. The verified TRAIN submission is `submissions/evaluations/v45-train-5575ab8e/submission.jsonl` (SHA3358543ecb29…).

The separate V51 DEV88 candidate scored87 correct/1wrong/0abstain, PA0.977273, matching the historical V45 baseline with zero signed-point gain. All88 intent extractions failed JSON parsing and fell back to deterministic evidence; no question received model advice. This does not demonstrate useful model-intent advice, and V51 receives no full-public promotion. The V52 output-protocol fix is a separate candidate. Lookup and date-domain experiments remain unpromoted.


The TRAIN essentials are [uploaded privately and fully download-verified](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/dfd42bd3e441e3e4dd006c172eed2d06bed67948/experiments/goal096/2026-11-11/verified-v45-train-terminal-633fe4f5e6a5). The44-file receipt is [HF_V45_TRAIN_TERMINAL_UPLOAD_RECEIPT.json](HF_V45_TRAIN_TERMINAL_UPLOAD_RECEIPT.json); revision `dfd42bd3e441e3e4dd006c172eed2d06bed67948`.
