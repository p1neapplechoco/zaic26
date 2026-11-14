# Bounded model selection of demonstration indices

The lexical preview fails to retrieve any of the three certified vector-output
demonstrations. The fixed text-only E5 screen also regresses on the original
source-plan retrieval proxy. This test asks whether a model can select useful
examples when their operation and output structure are visible alongside the
masked question. No generator or selector weights are trained.

First run the original R0 leave-business-out proxy: 234 supported queries from
the unchanged 238-row pool. Before GPU work, freeze the supported row-index
manifest using only the original unsupported/unanswerable exclusion. Exclude
every example from the query's business. Query plan labels, entities and output
tags do not enter selector prompts or query masking. The legitimate candidate
bank contains code-derived summaries of eligible demonstrations only.

Use the original V45 58-file source and original Gemma checkpoint/release owner.
Compare unchanged lexical top-two selection with one auxiliary model selection
from the full eligible bank, sorted by original row index. Request exactly two
distinct eligible integer indices, most relevant first. Selection uses
temperature zero, seed zero, thinking disabled and at most 512 output tokens.
Check the actual served context budget before calling; do not truncate a bank
to make it fit. A cutoff, invalid index, duplicate, unknown identity or other
selector failure uses the fresh original ranking and logs the reason.

Cache by masked question, complete eligible-bank identity, requested count,
policy and checked model identity, without question-ID lookup rules. Distinct
queries may run concurrently; repeated identical keys generate once. Keep
auxiliary raw requests/replies, context/usage, selections and cache/fallback
events separate from any planner traces. Use four workers and one owned,
offline model service; disable hidden client retries. No final-answer solving,
TRAIN/public references or added fictional examples enter this first proxy.

The worker records indices and input hashes without grading query plans.
Require actual process exit zero, COMPLETE state, immutable source/cohort/pool,
owned model/runtime identity and complete journals before local post-exit
grading. Report micro, equal-operation macro and per-operation retrieval
proxies, paired transitions, fallback rate and actual generation/token cost.
These tags do not validate dates, thresholds, unit semantics or numerical answers.

Only a promising, exercised selector should receive a further frozen 242-row
inventory-preview test and paired pipeline evaluation. The selected V45 release
and competition submission remain unchanged. A retrieval-proxy gain alone does
not fulfill the 0.95+ public-score objective.
