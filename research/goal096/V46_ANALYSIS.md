# V46 regression audit

V46 is **0.921 PA (944 correct, 23 wrong, 33 abstain)** versus V45 **0.931 (948/17/35)**. Keep R1 and V47 R1 unpromoted. This saved-run comparison does not isolate a corpus treatment effect.

| Retrieval stratum | Questions | Regressions | Improvements | Net signed points |
| --- | ---: | ---: | ---: | ---: |
| New R1 example selected | 66 | 6 | 6 | 0 |
| Retrieval unchanged | 869 | 11 | 2 | -10 |
| No model samples | 65 | 0 | 0 | 0 |

All **13 changed-score questions with unchanged retrieval had identical initial prompts**. Among 1,886 common question/sample keys, 1,680 had identical initial messages, schema, seed and request settings; **187 (11.1%) nevertheless produced different first parsed-plan hashes**. Thus generation variation is directly observed before execution. The model/tokenizer revisions, configuration, 32 workers and 0.6 temperature match; the driver changed from 580.178.04 to 595.71.05 and batching was uncontrolled. These records cannot separate driver, scheduling and sampling effects.

All 3,826 saved sample first-call messages were reconstructed from the first two stored messages and matched their recorded initial hash. Across shared samples, system messages, rendered profiles and schemas are identical. Beyond examples, 78 name-candidate blocks differ: 44 only reorder candidates; 34 change candidate values/roles. Replacing names and examples makes all remaining user content equal. **None of the 25 changed-score questions has candidate drift.** Unordered DISTINCT enumeration and unresolved ranking ties in `grounding.py`/`fuzzy_normalizer.py` offer a plausible cold-rebuild pathway; they are not a demonstrated cause of the PA loss.

The separate parity receipt confirms 97 raw inputs/fingerprints unchanged, all 14 rendered profiles equal, identical context fingerprints, and 912 shared answered-plan executions with zero saved typed-answer mismatches. Of 56 prepared files, 24 bytes hashes match and 32 differ. Physical byte differences alone do not prove changed query semantics. Root’s completed native replay returned **1,877/1,877 exact typed outputs across 1,060 unique executions, zero errors, in 47.08 seconds**, with all source/prepared/raw artifacts unchanged. It covers every saved answered V45 sample plan (1,831) plus 46 direct source plans on actual V46 contexts, including labels and output order. It does not prove every possible query, novel V46-only plan or source fact. Receipts: `v46-context-parity/pod-summary.json`, `pod-contexts.json`, `pod-results.jsonl`; verified compressed archive SHA256 `cc0dd315776a7c6d778fcfe0a2bbedfe50e1e413dc6f5a0fae7408acea01566c`.

## Does source-capability mismatch explain regressions?

It is a real eligibility defect, but **does not explain the measured ten-point loss**. R1 contributes 75 unique question/example placements over 66 questions. A necessary engine-contract screen flags **36 placements on 33 questions**: missing recorded measures/fields or required capability relations. These are receiving-profile checks, not judgments from fictional business names. Across the whole pool, questions exposed to an ineligible example rise from **75/935 to 99/935**; invalid unique placements rise from 107/1,870 to 132/1,870. R0 already has this issue.

The earlier 9/12/12 fictional-profile counts used authored teacher requirements. They are not universal operator requirements: `customer_pays` can be source-backed by recorded order totals without a phone-device ledger. Row 238 is compatible on all five public questions where it was selected, including two regressions and two improvements.

Only **three regressions** combine a newly selected ineligible example with changed scores, all correct→abstain; one similarly exposed case improves wrong→correct (subgroup net -1). In those three regressions, generated plans do **not** use the new example's missing operator/field/capability signature. The logs instead show cutoffs, missing-period repairs and disagreement between a valid result and another shape/population. No changed case copies a fictional example literal absent from the question. This does not rule out indirect prompt influence; it fails to establish the proposed direct capability-leak mechanism.

Two correct→wrong cases with compatible row 238 are more consistent with a semantic-prior hypothesis: one switches debt collection to `customer_pays`; another emits total payable plus ordinary order average for a requested single average. A capability-only filter would retain these examples. A repair-count regression also uses source-compatible demonstrations. These are research observations, not permission to add public-derived synonyms or question-specific rules.

## Minimal future retrieval guard

For a controlled DEV study, apply the same generic screen to **both** corpus arms: require each example leaf's measure, explicit predicate/grouping fields and engine-declared conditional relations to be supported by the receiving semantic profile. Use actual `profile.measures`/rendered `recorded_measures`, not the rulebook-wide enabled tool list; accept `available` and `empty`, reject `absent`/`error`. Reuse compiler contracts instead of maintaining a second domain-name allowlist. Conditional source-grain compatibility may need explicit template metadata.

This filters demonstrations only. It must not remove target tools, infer target unanswerability, or turn unknown operators into known ones. Unknown requests remain unsupported; source absence remains the executor/source-proof decision. Do not require fictional literal names to exist in the receiver. No filter counterfactual, new inference or PA gain was measured.

`V46_ANALYSIS.json` contains input hashes, row-level exposure, all 25 paired changes and plan/error evidence. Inputs are the independently scored terminal runs and `v46-context-parity/payload/manifest.json`. This audit made no main/frozen/runtime edits or model/network/GPU calls; the V47 R1 freeze remains unchanged.
