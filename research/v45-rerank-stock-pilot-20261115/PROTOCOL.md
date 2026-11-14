# Paired inventory demonstration pilot

The completed original-corpus selector proxy improves joint top-two coverage
from 89.32% to 94.02%. That motivates testing actual planning; it does not
establish answer accuracy. The earlier lexical preview selected none of the
three vector-output stock teachers, so its answer-generation trial was held.

Freeze the same 20 original TRAIN100 questions from biz_121 and biz_122. These
are all questions in the two businesses whose source profiles changed before
inference in the lot-stock study. Do not select receiving question text,
predictions or reference outcomes. This historically exposed source stratum is
small and is not an untouched generalization set.

Both arms use the exact V2 59-file source, CACHE8/SEM37 prepared subset, original
configuration and original Gemma weights. Both use the same model selector from
the completed R0 proxy: temperature zero, seed zero, thinking disabled, maximum
512 output tokens, strict indices, context guard, original eligibility and
lexical fallback. Only the demonstration corpus differs: original 238 rows
versus the original byte prefix plus four already-certified fictional stock
examples. Do not revise the teacher wording or selector after viewing receiving
queries. No weights are trained.

Before answer generation, replay all four fictional worlds natively, including
wrong-plan mutants and source perturbations. Start one original model service
with its original source58 owner. Fresh source59 child processes keep planning
imports separate. Preselect over all 20 questions through actual production
sample construction, intercepting planner HTTP before generation. Record the
source-derived candidates, deterministic intent, admission hashes, selected
examples, auxiliary raw replies and request/schema hashes. This is diagnostic
metadata, not a question-ID rule or a prediction cache.

If no new stock_big demonstration is selected in this preselection, stop and
report a held trial. Otherwise run both complete 20-question arms concurrently,
with four workers each and fresh selector caches. Preselection choices are not
injected into either arm. Preserve original planner sampling, repairs, seeds,
voting, abstention rules and transport retries. Log selector calls separately
from planner calls and bind complete source admission profiles for replay.

References remain local. Require actual worker, preselection and both arm exits,
source/model/configuration identities, protected input hashes, complete journals
and private archive readback before decoding the original 100-row reference
file and filtering its 20 receiving IDs. Use the original scorer/evaluator.
Report C/W/A, penalized accuracy, paired changes, sample correctness versus
final quorum, actual new-teacher and stock-tool exposure, cutoffs, fallbacks and
separate auxiliary/planner costs. Keep preselection cost separate.

This comparison isolates the four added demonstrations conditional on the model
selector and V2 source. It does not isolate the selector's answer-quality effect
against lexical V45. Historical V1/V2 lexical results are contextual, not a
concurrent control. Promotion requires broader pipeline evaluation. The selected
V45 release, Docker payload and public submission remain unchanged.
