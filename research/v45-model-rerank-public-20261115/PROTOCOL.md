# Full public pipeline evaluation of example selection

The original-corpus retrieval proxy improved joint top-two coverage from 89.32%
to 94.02%, but that result does not measure answer accuracy. This experiment
compares full answer generation for every one of the existing 1,000 public
questions, using the user's already-provided reference only after inference.
The public set has been used historically; it is not an untouched holdout.

Control uses original V45 lexical retrieval. Candidate uses the exact frozen
LLMBasedExamplePool from the completed source-only proxy. Both use the original
238-row example bank, original 58-file source, CACHE8/SEM36 prepared inputs,
configuration and fixed Gemma weights. The four fictional stock examples and
lot-stock source changes do not enter this experiment. No weights are trained.

The only planning intervention is which eligible examples are selected. The
candidate selector uses temperature zero, seed zero, thinking disabled, maximum
512 output tokens, the checked served model identity, a complete eligible bank,
strict distinct indices, actual context guard and original lexical fallback.
Query entities and intent come from the original production source path.
Selector caching is keyed by query/bank/policy/model, without question-ID rules.
Keep original planner sampling, seeds, repair limits, early stop, voting and
abstention behavior. Separate auxiliary and planner call journals.

Use all 1,000 original question rows, with no filtering based on text, prior
predictions or scores. Bind the exact 97 raw input files and 56 original prepared
files to the already-verified public-input restoration receipt and its pinned
private parent archives. Keep both arms on those same prepared files; do not
rebuild caches using a later source version. Source preparation makes no model
calls.

One owned original model service serves concurrent arms, each with 16 workers.
This changes scheduling relative to earlier four-worker pilots equally for both
arms; batching may still cause run-to-run variation. Keep the original service
configuration. Run offline with no inference credentials. Checkpoint partial
journals privately every 25 completions and after the actual worker exit; a
partial snapshot is recovery evidence and does not establish the full score.

Decode the full local reference file only after successful worker and arm exits,
model cleanup, immutable source/model/configuration/input identities, complete
1,000-row journals and independent archive readback. Reconstruct actual example
eligibility, prompts and schemas from source admission metadata; replay selector
raw replies, parser, cache groups, fallback and usage. Bind planner calls, seeds,
repairs and original consensus before scoring with the original evaluator.

Report paired C/W/A, penalized accuracy and transitions for all 1,000 rows,
per-business results, sample correctness versus final quorum, selector fallback
and cache rates, cutoffs and separate auxiliary/planner token cost. Compare the
concurrent arms directly; retain historical V45 0.931 only as context. This local
reference score is not a newly measured official competition score. Promotion
and Docker changes require the completed result and review; no automatic public
competition upload is part of this experiment.
