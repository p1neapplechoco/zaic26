# Independent paired94 evaluator review

The evaluator is suitable for the controlled base/adapter validation after the
configuration binding fix below. This is a local CPU review, not a model result.
The real paired evaluation, served adapter identity and pipeline PA remain
unmeasured by this review. The frozen V48 pipeline remains the evaluation source;
the current SEM37 development changes are outside this experiment.

## Resolved finding: a declared hash did not bind the actual configuration

The original `prepare.build` accepted a copied V48 configuration with only
`n_examples` changed from 2 to 0. It wrote the original `29f198…` configuration
header while recording the changed file hash `16800c…` in its input snapshot.
The source-freeze manifest still named `29f198…`. Both arms could therefore use
the same changed configuration and satisfy common-control equality. Initial
request controls require the correct sampling settings, but do not independently
establish the original number of demonstrations or adaptive sample budget.

The isolated reproduction used the actual native receipt, dataset manifest,
source58 files, questions and 153-row pool. Only the unavailable model artifact
gate was stubbed; native work and DEV directories were empty. It demonstrates
the configuration certification error, not a completed native inference run.
See `runs/validation-eval-review/config-pin-red/proof.json`.

With root authorization, `frozen_config` now verifies all three bindings:

- Actual source-freeze bytes equal the fixed V48 manifest hash.
- That manifest's configuration entry equals the fixed `29f198…` hash.
- Actual configuration bytes equal `29f198…`.

Preparation, `arm` and `paired` call this guard before model or adapter access.
The paired entry also validates the declared frozen-control headers before its
early model-card requests. `PlanConfig` uses the already verified dictionary.
The existing whole-input snapshots and input-file hash checks remain active.
The same real-metadata reproduction now rejects the altered configuration and
accepts the original configuration with identical actual/declared/snapshot
hashes. The focused tests and another agent's read-only review confirm the
guard's placement. No production source, dataset or training worker was edited.

## Controls checked

| Property | Evidence and boundary |
| --- | --- |
| All 94 cases retained | Independently checked the frozen question-only IDs/contexts against all 94 native evaluation targets and references: 88 DEV + 6 fictional. The one teacher-loss quarantine remains in the questions and scoring denominator. The loss split stays 153 train / 93 validation. |
| No labels in inference inputs | Each runtime question has exactly `id`, `business_id`, `question`, `as_of_date`; production `submit.plan` receives `gold=None`. The 153-row demonstration pool has no reserved validation context. Hashing reference assets does not decode their contents. |
| Both arms finish before references | In recommended `paired` mode both `run_arm` calls defer references. Their 94 terminal records and actual request controls are checked before `derive_references` parses plans/outputs. The later comparison independently recalculates all 94 references. Separate `arm` mode scores after its own 94 cases and therefore has a weaker blinding boundary. |
| Frozen V48 execution | Source58 bytes, native fingerprints, fixed pool and CACHE8/SEM36 import identity are checked. The current development source is rejected. |
| Same live input context | Paired mode reuses the same pipeline dictionary, semantic, NameIndex and Grounder caches; it changes only each pipeline's LLM client. Actual first messages and response schemas must match for samples 0 and 1 and each shared adaptive sample 2. Seeds, temperature, thinking, token budget and output mode are checked. Unilateral adaptive sample 2 is recorded as an outcome. |
| Bypass drift rejected | Deterministic status, prediction, intent and source certificates must agree. A source bypass/model-call-set change rejects attribution. Candidate enumeration differences cannot silently count as an adapter gain. |
| Model/adapter identity | Seven exact unquantized 12B files, weight size/architecture, base card, adapter parent/root, adapter payload pins, native dataset/source identity and the completed 20-update/153-example training receipt are validated. |
| Resume and retries | Journals bind run ID, question digest and CACHE/SEM identity; terminal questions cannot be retried, infrastructure attempts are bounded and partial tails are preserved. A changed server process or input identity rejects resume. Completed scores are preserved. |
| Gain attribution | Pair analysis checks common identity, question order, terminal journals, file pins, actual requests, deterministic bypasses and source-derived references before reporting signed-point/PA deltas. A control mismatch is not reported as an adapter gain. |

The service process and complete argv are shared and pinned across both arms.
The evaluator does not independently inspect effective tensor dtype. Training
loads BF16 explicitly; the root-owned evaluation launch should likewise include
an explicit `--dtype bfloat16` in its pinned argv when reporting BF16 identity.
Asynchronous batching and timing remain uncontrolled, as the evaluator records.

## Verification and portable handoff

The original nine author controls passed independently. The new regression
controls first produced 10 failures and one already passing source-freeze
preparation check; after the fix all 20 controls passed. Tests use a real tiny
V48 source pipeline and a scripted planner, with one CPU and no GPU/network/model
calls. Machine receipts and logs live under
`runs/validation-eval-review/`; the saved-artifact question audit is
`question-controls.json`. No repository-wide suite was run by this reviewer.

The replacement archive contains seven regular files and an independently
checked payload manifest. The question and metadata hashes are unchanged.

- Archive: `local/goal096-native-parity/paired94-evaluator-bf2c77ca22e6.tar.xz`
- Archive SHA256: `113e7f64f3705af2e0ac08ef266e412782df4c1a237c4d472d6a27ea16624a74`
- Package manifest SHA256: `bf2c77ca22e62e67d5916116a4f9c7a8b9596f90a5e234b71679f78086dc0cbc`
- Evaluator SHA256: `5a262d74f72d09ff06a4d857da956722b12d42238f7b9b316bc1596d0f56bafb`

The old archive `paired94-evaluator-3d4380842e9c.tar.xz` remains unchanged at
`3610a3db4ec1387cd6498e7f3ce033fdf9a1587b6420d8a425aed5a3906c731d`.
Use the replacement and rebuild `evaluation-inputs.json` and serving controls;
do not reuse an input snapshot that pinned the older evaluator files. The
package README contains the copyable preparation, serving-control and paired
evaluation commands. A real result still requires both 94-case arms and the
subsequent independent source-scored comparison. It does not replace full TRAIN
or public evaluation, and does not select a new baseline by itself.
