# Existing larger recovery: bounded next experiment

The next pilot changes only `cutoff_recovery: legacy → larger` on the current frozen V45, original R0-238 and two retrieved examples. It does not use the older zero-example run, the rejected short treatment, V69 code, public-derived teachers or answer aliases.

## Current evidence

Completed TRAIN100 R0/R2 inference gives identical final predictions: each arm is **95 correct, 2 wrong, 3 abstain; PA 0.930**. R2 appears in six questions and does not improve final answers. The baseline uses 215 logical calls and 134,990 completion tokens, with four length cutoffs across three questions. Every cutoff emits 4,096 completion tokens, including 4,095 reasoning tokens, and no final content.

- `q_05aca83bd353`: baseline abstains. Initial cutoff is followed by a completed unsupported plan; the other sample also returns unsupported. Budget recovery might change the available candidates, but a complete plan is not yet evidence of the correct supported operation.
- `q_3aae102f4eb2`: baseline abstains. One sample cuts off twice, then hits a missing-stock/source-proof guard. Its other sample also reaches that guard. More budget alone does not establish a source-capability repair.
- `q_a814bfa8b39a`: baseline is correct. Its cutoff is on a repair call and legacy recovery eventually obtains the correct quorum. This is a regression sentinel for the recovery change.

Neither TRAIN100 wrong final answer has a cutoff. Both contain a correct minority candidate in the baseline, outvoted by two wrong answers: cross-measure subtraction is dropped in one case; debtor cardinality is replaced by a debt amount in the other. A cutoff-only change has no directly observed mechanism for those two failures.

The actual separate two-example PUBLIC control is 941C/18W/41A (PA 0.923). Its cutoff-associated cohort contains 50 questions: 29C/2W/19A and 101 cutoff calls. This is distinct from selected historical V45 PA 0.931 and from zero-example traces. These counts describe exposure and risk, not recovery forecasts.

## Exact existing semantics

Frozen `src/plan/pipeline.py:339–378` already implements larger recovery. A first length cutoff triggers it only when an existing repair slot remains. The sample gets one fresh retry from the original base messages plus a concise-plan request, with the same schema, temperature and sample seed. Thinking stays enabled; requested output allowance becomes 8,192 only when the served tokenizer confirms both `input_tokens + 8192 <= max_model_len` and `max_tokens == 8192`.

A failed/insufficient tokenizer check records `cutoff_large_skipped_context` and uses ordinary 4,096-token thinking repair. The recovery opportunity is still consumed. A later repair resets to the original 4,096-token setting. A cutoff on the final allowed attempt cannot trigger another retry. There are still at most three attempts per sample and three samples; the existing early-stop/quorum rules remain.

Each qualifying sample adds one tokenizer request and at most 4,096 tokens of output allowance relative to its replaced repair call. It adds no repair slot. Actual tokens and third-sample activation may change. TRAIN100 was served at context length 32,768; observed cutoff inputs of 8.4–10.7k tokens suggest headroom, but the exact fresh-request tokenizer result remains the required fit proof.

Legacy V45 with `intent_checks=true` already restarts repair from base messages plus current error and the original question/date. It does not retain truncated assistant text in those repairs. The larger treatment therefore changes the fresh repair instruction and allowance, not merely whether truncated history is dropped.

## Measured history versus unmeasured work

The older 66-case failure-enriched, two-example Gemma screen measured short recovery against a **fresh** control: control 29C/10W/27A versus short 27C/12W/27A, **−4 signed points**, despite 48→43 cutoffs. Its historical 20C/15W/31A comparison is not the treatment effect. That older source/config had `structured_output=false` and `intent_checks=false`; it is not current V45/config29. The short treatment was rejected.

No completed larger-recovery measurement was found among the inspected repository configuration, run-manifest and report files. Existing larger tests prove request fit checks and repair-slot behavior, not native quality.

V69 separately adds optional `thinking_token_budget`; its planned 2,048 reasoning cap is not larger recovery. Four fictional Qwen compatibility prompts went from one valid final/three cutoffs to four valid finals/no cutoffs at a 4,096 total output cap. V69 native evaluation and benchmark accuracy remained unexecuted in its progress receipts. This establishes neither Gemma compatibility nor current-baseline accuracy improvement, and its later source is not a V45 drop-in.

## Pilot20 and decision boundary

`run_cutoff.py::run_pilot(args, client=None)` selects two original TRAIN100 questions per business. It forces every prior baseline question with an actual `reply.finish_reason=length` event into that business's two slots; more than two event questions in a business is an error. Remaining slots use SHA256 of `cutoff-larger-pilot20-v1|question_id`, without reference or prediction-correctness selection. All three observed event IDs are retained; the remaining 17 slots are hash controls.

The runner requires exact prior source/raw/prepared hash maps, changes only the cutoff setting, interleaves fresh legacy/larger jobs on one service, preserves every terminal/infra result and actual request/reply audit, and leaves scoring until after the real worker exits. This 20-case mechanism/regression screen is cheaper than repeating 200 question-arm jobs. It is event-enriched and not an unbiased accuracy estimate. Fewer cutoffs or more answers alone is not a promotion gate: compare signed score transitions, accepted-answer regressions, tokens and actual larger-context fit decisions. Broader fixed-cohort evidence is needed before any production promotion.

## Input pins and local verification

These inputs were read-only; no model calls were made in this audit.

- TRAIN100 analysis: `13c4f60c1df8a9e3ec2707b246ad884dc1ff1a8001cf39e1793ddbe215dfdd39`
- TRAIN100 baseline records: `d6743be6f87396f7747e29c84affd1c3db66e64103843d2e6672a864cc95745f`
- TRAIN100 baseline calls: `fc70c9d2faebdce074312a872f3e4368e295cfa96206974a364936382d9af95d`
- Completed TRAIN100 selected reference (post-inference diagnostic only): `8fbf6ebd6b69efd47f77903a374f3f8b366663ec244159a50c8a799714d15d4b`
- Frozen V45 pipeline: `f7f9c3191be598d9920094b21f201422dabb56140926886eba550abbe2e436af`
- Frozen V45 LLM client: `232a64fe7fc59887b3af880260a7eeb08de0279a9d62922fb2937f8ffc0ee13a`
- Older fresh comparison, `outputs/v6-recovery/hub/diagnostics/2026-11-09-latest-v4/experiments/comparison.json`: `736a5284eb17702a08e7f0148f5c17e7ec353344ea67c85dc1bd102cec6b2e79`
- `research/goal096/V69_PROGRESS.md`: `b634af999cc0afa6b2359bb7f7fe93c0bbcc1fe5655a0af356c11d7a29f7b53a`
- Launch-ready runner: `ca964699f12bcad88a9d136039973d627178fd4d5ed7e76eab574553730712b7`

Twenty-two fake-only selection/config/order/completion checks pass. Actual local source/raw/prepared maps match the completed TRAIN100; the selected cohort has two questions per each of ten businesses. A fake endpoint setup failure preserves 20 infrastructure terminals per arm, empty call audits, unchanged protected inputs and FAILED status. No native larger result is claimed here.
