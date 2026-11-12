# Separate TRAIN-reference evidence tier

`exporter.py` remains byte-identical at `0a240a7a…`. `exporter_train_reference.py` has the same pure assembly/writer interface and retains the original independent-source certificate checks. Its additional tier is standard TRAIN supervision; it does **not** claim independent raw numerical recalculation. The new adapter also rejects contradictory label declarations or unknown tier names.

For this tier, the caller supplies an externally approved `expected['training_reference_sha256']`. The pinned provider certificate must bind the selected case, business, full frozen-question identity and context, plus the original content/reasoning/plan hashes already required by the strict exporter. It must explicitly contain:

```json
{
  "evidence_tier": "semantic_source_binding_plus_TRAIN_reference",
  "labels_used": true,
  "independent_raw_recalculation": false,
  "full_scope_reviewed": true,
  "full_thought_supported": true,
  "source_pins_unchanged": true,
  "reference_scope": "selected_TRAIN_cohort_only",
  "reference_sha256": "<externally approved frozen TRAIN-reference SHA256>",
  "comparison_after_all_acquisition_terminal": true,
  "typed_reference_match": true
}
```

The normal empty contradictory/unsupported-thought review remains required. A certificate cannot simultaneously claim labels were unused or independent raw-result agreement. Registry/proof/certifier pins remain the semantic authority: this module does not create reviews, compare reference answers, infer terminal timing, or verify a provider's truthfulness. The caller must supply the approved TRAIN reference identity; arbitrary/public/HOLDOUT/unknown reference authority is not an eligible substitute. Existing TRAIN-only eligibility and protected-context checks remain in force.

Rows retain their actual evidence tier and label-use/reference provenance. The manifest reports accepted counts by tier and whether any accepted row used labels. Unresolved registry entries remain in the fixed128 quarantine denominator. The original raw request, full prompt mask, exact original continuation, one existing terminal106, 16K no-truncation policy, model/revision identity, acquisition/replay distinction and fresh disjoint writer are unchanged. Neither tier appends an answer/reference to the raw token sequence.

Only fictional tests ran: four new boundary methods plus inherited controls. No actual reference, prompt, target, model, native or network operation was performed. Root review and a separately authorized real export remain pending.
