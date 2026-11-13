The frozen three-arm DEV160 pilot completed. Independent graders agree on all scores, business/type groups and paired transitions. All actual child exits and the notebook-owned controller were zero. The complete terminal bundle was privately uploaded and downloaded twice before reference access. Only the selected 160 reference objects were decoded; 2840 other values stayed opaque.

| Arm | PA | Correct / wrong / abstain | Attempts | Cutoffs | Completion tokens | Time |
|---|---:|---:|---:|---:|---:|---:|
| repair_context_and_source_inspection | 0.975 | 156 / 0 / 4 | 340 | 3 | 180,312 | 24.19 min |
| repair_context_no_thinking | 0.925 | 151 / 3 / 6 | 345 | 0 | 15,315 | 2.80 min |
| repair_context_only | 0.975 | 156 / 0 / 4 | 340 | 3 | 180,312 | 24.40 min |

Thinking disabled was about 8.7× faster in this sequential pilot and used 91.5% fewer completion tokens, but lost 8 signed points (PA−0.05): three correct answers became wrong, three became abstentions, and one abstention became correct. Retain thinking. Wall time is descriptive and includes run order/cache warmth.

Source inspection was eligible six times across three questions. Its three collection attempts all refused with `unsupported_limit`; no evidence reached the repair prompt. Both thinking arms produced byte-identical submissions. This failed activation test does not test evidence quality.

The inspector applies 256 KiB to semantic metadata that normally includes megabytes of profiling data. Source-only size checks find 26/30 TRAIN and 13/14 PUBLIC metadata files above that cap. An isolated patch separates the semantic cap, retains full JSON validation and reports metadata I/O. No source/model/config/alias/scorer/reference changes were made during this pilot.

Historical V45 scored 0.96875 (155 correct, 0 wrong, 5 abstained) on the same 160 questions: the current control gains one signed point. This posthoc descriptive comparison spans different source/config/serving conditions and does not attribute the gain to one patch.

**These are business-balanced DEV160 results, not full TRAIN or PUBLIC scores. Selected V45 remains PUBLIC 0.931 and last full TRAIN 0.954. The PUBLIC 0.96+ goal is unmet.** No optimizer update or selected-submission change was made.

Private terminal HF revision:`31297fbcd66a94f810527bbb3bf4e1fbe92d943d`. Bundle SHA:`c7310c65b0fdc08c86f6570c9f0ddf37c096b4976f442cfe001be62caad29398`. Raw traces/bundle stay private; aggregate results and essential tools are retained locally.
