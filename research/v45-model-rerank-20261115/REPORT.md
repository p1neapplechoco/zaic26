# Model selection of demonstration indices

The completed source-only proxy is promising: joint top-two coverage rises
from **89.3162% to 94.0171%**, with 17 gains and six losses. Joint matching-neighbor
agreement rises from **79.9145% to 91.0256%**, top-one agreement from **82.4786%
to 92.3077%**, and equal-operation macro agreement from **65.7170% to 81.3646%**.
These are stored-plan-tag retrieval metrics, not numerical-answer accuracy or
signed competition scores. The selected V45 release remains unchanged.

The original fixed Gemma model chooses exactly two eligible demonstration indices
from a stable bank containing masked questions and code-derived measure, operation,
output, grouping and unit summaries. The query receives no own-plan-derived
entities or tags, and every demonstration from its business is excluded. The
original R0-238 pool is unchanged; the four new fictional stock examples do not
enter this first proxy. Query support membership is frozen before GPU loading.

The selector uses temperature zero, seed zero, thinking disabled and a 512-token
output cap, with an actual context-budget check and strict index validation.
Fallback is the original lexical ranking. Cache keys use masked text, eligible-bank
identity, count, policy and checked model identity; there are no question-ID or
business-answer lookup rules. No model weights are trained or updated.

All **234 queries** complete, using **230 actual generation requests**, four cache
hits and **zero fallbacks**. Maximum observed prompt budget is 11,309 tokens.
Actual usage is **2,559,288 prompt tokens and 3,012 completion tokens**, with zero
reasoning tokens. Worker exit is zero after **260.551 seconds**, and its owned
model service is cleaned up. Prompt token totals include reused context and are
not a wall-time or billing estimate.

The improvement is not uniform. Aggregate joint coverage improves from 150/162
to 156/162; threshold coverage from 9/14 to 14/14. Share coverage declines from
11/11 to 10/11. Ordered-item coverage stays 4/6, and ranking coverage improves only
from 13/19 to 14/19. Full micro, macro, per-operation and paired statistics are
saved with the analysis. Similar cross-business templates in this original corpus
can make the proxy optimistic; it does not validate dates, thresholds, predicate
scope, unit semantics or executor correctness.

The post-exit analyzer checks actual process identity/exit, offline launch,
model ownership/runtime, immutable 58-file source and 238-row pool, frozen query
indices, approved executable byte pins, journal hashes and run identity before
grading query plans. It reconstructs each eligible bank and replays the pinned
context guard/parser using the recorded raw model reply, schema, budget and
usage. Normalized reply content must equal the original reasoning-stripper output.
Selections, fallback order and cache groups must agree with that evidence.

Twenty-eight fictional selector/runtime tests pass, independently confirmed.
Review fixes close raw-response binding, approved-code and exit-PID checks,
isolated launch/import handling, and terminal-snapshot races. These fixes precede
the real model run. No receiving TRAIN/public question or reference enters this
proxy, and the native worker performs no target-plan grading.

[HF_COMPLETE.json](HF_COMPLETE.json) verifies all **98** members of the
[private terminal archive](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/c673a22debc66bca453e2ddc1300386a99b4eed4/experiments/v45-model-rerank/2026-11-15/r0-v1/checkpoints/234-COMPLETE-1.tar.gz),
SHA256 `998c2f6564ad4f839d96fd59b80812d987873fbe1a1f438e49bc1581e4cee665`.
The post-exit [summary](analysis/SUMMARY.json) and manifest retain exact inputs
and outputs; full raw selector journals stay in private recovery storage.

Next is actual answer generation on the fixed 20-question inventory source
stratum, with the same V2 source and model selector in both arms, differing only
in the original versus four-example-augmented corpus. A native preselection gate
must first show the vector demonstrations can be selected. Public-score or
generalization gains require broader pipeline evaluation; the 0.95+ objective
is not fulfilled by this retrieval proxy.
