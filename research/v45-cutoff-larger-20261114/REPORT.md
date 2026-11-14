# V45: existing larger cutoff recovery

The native comparison completed: **both arms score 18 correct, zero wrong and two
abstentions, PA 0.900**, with byte-identical final submissions. This is the
selected TRAIN20 screen, not a public score. The selected release remains unchanged.

**The larger recovery branch was never activated.** All 83 actual requests use
4,096 tokens. The larger arm has zero cutoffs, zero context-fit checks and zero
8,192-token retries; the legacy arm has two cutoffs. This completed policy screen
does not establish recovery efficacy or support a promotion decision.

Both arms use the original R0-238 pool, two retrieved examples, the same frozen
source, prepared caches, model checkpoint, seeds and early stopping. Only
`cutoff_recovery` changes. The model runs on one owned, offline service, with
interleaved arm/question tasks and separate request/reply audits.

`larger` is an existing V45 capability. After a token cutoff, when a repair slot
remains, it reconstructs the original question context with a concise-plan
request. The original client must confirm that the prompt plus an 8,192-token
output allowance fits the actual served context. Recovery consumes one existing
repair slot. It is attempted once per sample; later repairs return to 4,096.
This changes the total output cap with thinking enabled, not a dedicated
reasoning-token cap. A cutoff on the final attempt cannot trigger it.

The 20 questions contain two from each business in the completed TRAIN100
cohort. All three questions with prior `finish_reason=length` events are included;
remaining slots use a stable ID hash. Selection never uses predictions, scores or
reference contents. Original raw sources and prepared artifacts must exactly
match their previous protected hash maps. Receiving businesses stay disjoint
from all original demonstrations.

This is a cutoff-enriched, historically observed TRAIN screen. Its aggregate
score is not an estimate of untouched TRAIN or public-test performance. A pilot
gain would require broader paired validation before promotion. References remain
outside native inference and are used only for post-exit scoring.

The earlier `short` recovery screen regressed on an older source/configuration.
It is excluded here. V69's four fictional Qwen budget probes do not establish
Gemma accuracy or validate this different recovery policy.

Run state, worker/model ownership, immutable inputs, raw request/reply journals
and actual process exit are saved separately. Private Hugging Face checkpoints
preserve complete journal lines during inference and on termination. A running
process or a successful unit test does not establish a score.

## Observed behavior

Legacy uses 42 calls and 41,447 completion tokens; the larger-policy arm uses 41
calls and 30,923 completion tokens. All 38 initial requests match across arms,
including messages and generation parameters, yet only 23 final-content strings
match. Generation differs before a recovery trigger. The token difference cannot
be attributed to the larger recovery mechanism. Eight concurrent workers preserve
paired task submission, not identical execution ordering.

Both unanswered questions remain unsupported. One requests an unsold-item count;
the existing DSL can compose quantity, previously sold items, a zero threshold and
group counting. Original-pool demonstrations of that composition are admissible,
but the unweighted whitespace-token retriever ranks unrelated order-count examples
higher. Another question reaches a stock calculation, then fails the controller's
original-question source-absence proof and becomes unsupported. A larger allowance
does not itself supply the missing proof contract.

The historical cutoff question used as a regression sentinel answers directly
under both policies. A different question introduces an invalid price selector in
the larger arm, then repairs to the same accepted plan at the original allowance.
These observations motivate semantic composition, retrieval and source-proof work;
they do not demonstrate a benefit from raising token limits.

## Verification and recovery

The actual worker exits zero after **601.912 seconds**; paired inference takes
428.839 seconds. All 58 source, 70 raw split and 40 prepared-file hashes remain
unchanged. Both arms have 20 terminal records, no infrastructure failures, and
complete request/reply journals. Independent analysis verifies configs, selected
identities, row/sample seeds, retrieved examples, actual prompts/schema hashes,
usage, plans and artifacts before decoding the pinned TRAIN references.

The pod becomes inaccessible after the pause, returning HTTP 403. Autonomous
backup preserves the final [private checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/001bcdbef583f502f7cad05f8107bed95b3a622b/experiments/v45-cutoff-larger/2026-11-14/pilot20/checkpoints/20-20-1.tar.gz).
All 32 archive members and all eight executable input targets verify on independent
local download. The checkpoint omitted the non-executable launch report; its exact
local launch copy matches the recorded hash and is preserved separately. This
exception is explicit in [the readback receipt](HF_COMPLETE.json).

[Offline analysis](analysis/ANALYSIS.json) preserves per-case classifications,
telemetry, zero treatment exposure and input hashes. Numeric reference values stay
outside the committed analysis. The final focused suite passes **30 tests**;
independent review also checks all 83 native calls and the pre-reference gates.

No model training, selected configuration change or leaderboard submission occurs.
The 0.95+ objective remains unmet. Further GPU validation requires a replacement
Molab endpoint; source-only retrieval screening can continue locally.
