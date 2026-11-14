# V45: four fictional inventory demonstrations

This is a retrieval-only experiment, with no weight training. The hypothesis is
that source-certified demonstrations can teach direct `stock_big` vector output
and reduce failed composition. The original R0-238 pool has no `stock_big` leaves.
The preceding stock adapter and argument-contract pilots did not produce a final
new stock answer, despite verified source coverage and a correct V1 sample.

Both arms use the exact same V2 59-file source, CACHE8/SEM37, model checkpoint,
prepared inputs and configuration. Source freeze:
`50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe`.
Configuration:
`29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8`.
Keep two retrieved examples, original seeds, thinking, 4,096 output tokens,
two repairs and original early stopping. The candidate pool preserves all
original R0 bytes and appends exactly four fictional question-to-plan rows.

The cohort is all 20 questions belonging to the two businesses whose profiles
changed in the pre-inference inventory preparation proof. Membership uses that
source-defined stratum, not question wording, stock attempts, predictions or
reference values. It is a historically observed diagnostic TRAIN cohort, not
untouched validation or an estimate of public accuracy.

Teacher businesses, products, units, dates and transactions are fictional.
Certify their raw sources with the actual V2 adapter and executor, separate
integer arithmetic, executable wrong-plan mutants and source perturbations.
The nested-list composition must remain rejected. Only the four normal
demonstration fields enter the example pool; certificates and numerical oracle
values stay outside model examples. Any failed certificate blocks inference.

Run both arms against one owned, offline model service with separate source
processes and four workers per arm. Record raw requests/replies, retrieved row
identities, seeds, token usage, plans, run manifests and actual process exits.
Record exact parent bindings for the already-verified prepared cache subset;
avoid copying databases locally. Preserve incremental and terminal journals on
private Hugging Face.

After actual exit and provenance gates, score with the original pinned scorer
and local TRAIN references. Report signed PA, correct/wrong/abstain counts,
paired transitions, completion tokens, cutoffs, new-row retrieval exposure and
accepted stock-plan exposure. Distinguish sample correctness from final agreement.
No gain claim is justified when the new rows are not retrieved or the relevant
tool is not successfully selected. A small single pair does not establish
generalization; the selected release remains frozen pending broader validation.
