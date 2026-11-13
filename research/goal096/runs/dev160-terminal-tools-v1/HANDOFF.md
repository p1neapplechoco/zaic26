Prepared offline helper only. No actual terminal bundle, reference or grading run has been opened here. The eight tests use wholly fictional questions, terminals and 3,000 reference rows. Source/test HOLD passed independent source/fictional review: 16/16 controls, no remaining blocker.

One helper performs closure first, then selected-only grading. It reuses the pinned unchanged strict-record/infrastructure guard and JSON span parser from the bundle, and the unchanged `src.evaluator.score_single_prediction` (SHA957c99df). It does not rewrite predictions, retry inference, prepare contexts, change the DSL or call native/model/HF/network APIs.

Required inputs before a real invocation:

- A complete tar.gz mirror of the native pilot root, including BINDING/COHORT/tools/configs/controller, all three inference output/control directories, `control/inference/COMPLETE.json`, `ROOT_INFERENCE_LAUNCH.json` and `ROOT_INFERENCE_POLL.json`.
- Root's poll receipt must state `ACTUAL_OWNED_INFERENCE_CONTROLLER_EXIT_ZERO`, actual `pid`, `start_ticks`, integer `returncode=0` and `root_launch_sha256` matching the original launch receipt. Every child also needs its real integer-zero wait result and matching output/result hashes.
- The existing private uploader's `HF_UPLOAD_RECEIPT.json` and its independently supplied SHA. It must report `uploaded_and_download_verified`, `private=true`, `all_files_redownloaded_and_sha256_verified=true`, a 40-character revision and exact bundle basename/bytes/SHA in `files`. This is an opaque pre-label checkpoint, not a new backup system.
- Existing body-free actual cold PREPARATION metadata (SHAc2930a2c) and MODEL_BEFORE_SERVICE metadata (SHAa00b3ada). They join snapshot prepared120 and model7 to the actual closed preparation/model proofs. Neither file contains reference answers.
- The unchanged TRAIN reference (SHA0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d), an unchanged evaluator file and a fresh output directory.

Closure requires the exact frozen binding/cohort/driver/controller, all 160 unique ordered cohort questions per arm with exact original cohort row hashes, complete strict journals/submissions without infrastructure/exclusions, exact run/config/model identities and raw-source/implementation joins to PREP/snapshots, identical before/after/cross-arm source/prepared/protected snapshots and stable runtime. The whole checkpoint and proof inputs are rehashed before and after grading. The reference is not opened, including for hashing, until closure succeeds. Its header IDs are scanned; only the selected 160 whole reference objects are JSON-decoded. Other reference values remain opaque.

Invocation, only after the actual all-three closure and verified durable checkpoint exist:

```sh
python -B terminal.py --bundle TERMINALS.tar.gz \
  --checkpoint HF_UPLOAD_RECEIPT.json --checkpoint-sha256 RECEIPT_SHA \
  --preparation ACTUAL_COLD_TRAIN_PREPARATION.json \
  --model-proof ACTUAL_MODEL_BEFORE_SERVICE.json \
  --reference /home/pineapple/Desktop/projects/zaic26/data/train/answers.jsonl \
  --out FRESH_GRADING_DIRECTORY
```

`GRADING.json` records PA `(C-W)/160`, business/type groups, all three paired signed-transition matrices, known token subtotals and missing-usage counts, observed cutoffs/missing finish reasons, inspection activation/unsupported/preview/resource counters and wall time. Sparse inspection fields keep presence counts; absent values are not certified zero-cost/absence findings. No raw reference answers are emitted. These are descriptive paired results, not a causal or population-quality claim.

Local evidence: initial missing-helper RED4, then six controls passed. Peer review exposed missing original-row/source identity joins; two genuine coherent-substitution REDs were reproduced and fixed with seven direct guard lines. All eight current controls pass. The complete fictional control covers signed wrong-to-correct and correct-to-wrong transitions, exact abstention preservation, explicit missing token usage and unselected-reference decoding tripwires. The other controls reject missing terminals, boolean exits, changed submissions, runtime drift and an unverified checkpoint before the reference reader is reached. Earlier source/test/receipts are preserved under pre-row-proof. The peer additionally confirmed the source-only prefix metadata shapes (93 source files, 60 implementation files, 93 raw inputs) and all 160 original question-line hashes. Actual all-three terminal closure remains required; no live grading results are claimed here.
