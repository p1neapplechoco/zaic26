# V38 generalization pilot

The user approved comparing the frozen baseline with/without examples and handwritten interpretation rules, and testing new wording and schema variations. They also asked whether to fine-tune now. This work measures component effects and readiness; it does not train model weights.

Use the independently verified V38 source/config/model and prepared contexts from `research/v38-goal/evaluations/20261111T0355`. Production source and original evaluation artifacts remain unchanged. New experiment companions live in `scripts/diagnostics`; evidence lives in `research/generalization-v38-20261111`.

The following pilot choices are the implementer's calls:

- Select ten questions by salted hash order in each of the ten historical TRAIN holdout businesses, using question inputs only. All 100 questions remain in every arm's denominator.
- Evaluate original wording with baseline, zero examples, deterministic intent checks disabled, and both disabled. Repeat the baseline freshly to expose serving variation. Keep original question IDs for sampling seeds; identify cases separately by condition and variant.
- Evaluate a polite wrapper around all 100 questions with baseline and both disabled. This measures wrapper sensitivity. Separately author and review up to 24 true paraphrases without reading labels, preserving dates, numbers, entities, units, scope and output requests.
- Preserve the SQL/business engine, aliases, source fact checks, scope validation and rulebook gates in all arms. Disabling intent checks is not a rule-free pipeline. No production patch or unsafe removal of source validation is part of the comparison.
- Use independent synthetic sales facts to test documented column/file renaming with frozen native adapters and exact execution. Label source-only preparation probes separately from production automatic metadata recovery.
- Use the existing model service, at most 24 concurrent solves, same sample/repair/token settings. Freeze study, code, model and prepared inputs; journal every case, resume only matching runs, and parse answer references only after all scheduled cases are terminal. Score missing/failed questions explicitly.
- Report correct/wrong/abstain/PA, paired transitions, uncertainty by business, control-repeat variation, calls/tokens/cutoffs, scope limits and all evidence hashes.

Every available business has already been examined. These are historical-holdout and perturbation results, not untouched business generalization. A newly collected blind set remains unavailable.

Fine-tuning decision: assess which residuals are model planning errors, which are metadata/join/executor defects, and whether current logs can form valid supervised planner examples. Keep public and historical holdout data outside a proposed training corpus. No weight update is authorized merely by asking whether it is advisable.
