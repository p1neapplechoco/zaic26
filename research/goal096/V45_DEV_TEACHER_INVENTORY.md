V45 contains **1,779 DEV cases with 3,496 clean initial-only, selected-answer-aligned positive DSL samples**. These are candidates for later semantic certification, not certified teachers. They collapse to 1,932 distinct `(case, plan)` pairs; repeated samples are not independent questions. This is a fresh V45 inventory, separate from the historical V38 1,809/3,512 inventory.

| Mutually exclusive answer-correct case inventory | Cases |
| --- | ---: |
| Saved DEV answer-correct cases | 1,822 |
| Excluded: no model sample (9 `source_plan`, 8 `source_verified`) | 17 |
| Model-bearing cases, each with at least two exact selected-payload-aligned samples | 1,805 |
| Excluded: no clean initial success in any aligned sample | 26 |
| Initial-only positive-DSL candidate upper bound | **1,779** |

“Clean initial” means the historical sample is answered, has exactly one attempt at index0/mode`initial`, one dictionary plan, no recorded errors/cutoff/call/repair error, and a saved post-validation plan hash matching that plan. Alignment is exact saved typed answer-payload hash equality with the selected prediction, using the existing saved score=1 mask. No scorer, validator, executor or numerical-answer computation ran. These conditions do not prove that all request dimensions were understood or that the plan remains valid under current source.

All 3,496 candidate samples retain original message lists exactly matching their saved initial `message_hash`, and all have `schema_hash` and matching `plan_hash`. **Zero store the raw decoder schema.** A later study must reconstruct and hash-check the frozen schema; current V56 prompt/profile compatibility is not implied. Eleven answer-correct model-bearing cases also have a different successful answer payload in another sample. Eighty-nine have a repair somewhere in their sample set; a clean sample in a mixed case is counted individually, rather than treating the whole case as repair-free.

The answer-correct cases contain 3,628 model samples and 3,764 recorded attempts: 3,628 initial plus136 repair attempts. Historical attempt buckets are34 cutoffs,77 schema/surface failures,8 intent contradictions,1 parse/extraction failure,21 post-validation source/execution/other failures, and3,623 with no recorded error. These are telemetry-derived buckets, not new diagnoses. The fixed initial-sample checks exclude120 multi-attempt samples, with overlapping error/hash exclusions reported in COUNTS.json. The candidate output types cover boolean/date/list/number/percent/string/table. Existing upstream `category` metadata spans change/count/debt/inventory/other/ranking/ratio/revenue; this is not a new semantic-family certification.

The complete DEV denominator remains1,897:1,822 correct,12 wrong,63 abstained. Both record and saved-score scans decode only those1,897 DEV rows; root `id`/`business_id` fields are extracted structurally first. All1,103 HOLDOUT bodies in each input stay opaque, with no PUBLIC input. Two fictional controls verify opaque skipped bodies and rejection of repair/cutoff/hash-drift samples. No training targets, canonicalized teacher continuations, corpus edits or model/native/teacher calls were created.

PROVENANCE.json pins the exact V45 source131/config29 lineage, complete trace/score/run manifests, frozen split and structural helper. The existing reference-free terminal verification is reused; no reference file was opened. A later clean study should start from the1,779-case upper bound, independently certify required source/question dimensions, preserve business/template fences, resolve alternative-plan semantics, and deduplicate/cap samples per case before any export or training.
