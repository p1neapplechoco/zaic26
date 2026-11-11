# Pinned V48 pretrained worker

This worker is implemented and tested on tiny random CPU models only. The author
made **no pretrained-weight load, GPU, model-service, remote or network call**.
The default mode is a **zero-optimizer-step GPU preflight**, never training.
`--train` is explicit and cannot run before the matching completed preflight.

The immutable source is frozen V48/CACHE8/SEM36, SHA
`5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a`.
Later main SEM37 changes are outside this experiment. The model/tokenizer revision
is `43c9d014b231474fa7212dbb48a762566c2b255d`, Google Gemma4Unified12B, with
23,919,549,408-byte `model.safetensors` SHA
`5a84cb313260ac447237b890387116dfa8682e49a6b44bc585ae8353abbff18d`
and six separately pinned metadata files. The actual model is **unsharded**;
this worker checks its real files directly instead of calling the generic
runner's index-file-only verifier or inventing a shard index.

`worker.py` uses the SHA-pinned `../pilot_runner/runner.py` primitives. Keep that
sibling directory when copying the tools outside the frozen source tree.
No changes to the inference environment or source tree are needed. Use only the
separate `/marimo/zaic26-training-venv` interpreter. Supported prospective
profiles are Torch2.14.0, Transformers5.20.2 or5.22.1, PEFT0.21.2; the exact actual
Python prefix/version and tokenizers version are captured by the CPU probe and
must match every subsequent invocation. Compatibility is measured, not assumed.

## Root execution sequence

1. Run the final worker's tiny random CPU probe in the dedicated training venv.
   This uses the pinned local tokenizer, a capped random Gemma4Unified model and
   forward/backward only. It takes zero optimizer steps and masks CUDA.

   ```sh
   /marimo/zaic26-training-venv/bin/python -B worker.py --cpu-compat \
     --output /marimo/goal096-training/cpu-compat-v48
   ```

2. Finish native1.5.4 preparation with **explicit native re-export**, all247 cases
   terminal, matched typed executions/request/source/direct-branch decisions,
   unchanged quarantine,153 training/93 token-loss validation rows and94 full
   pipeline validation questions. The summary must be
   `native_context_export_verified`; a comparison-only replay is refused.
   CPU context/token drift is allowed only through that explicit native
   re-export with a new native manifest, never CPU-token fallback. The worker
   pins native worker/bundle identity and receipt contract
   `302dd6c554ababa792106ea9559d0a60b8ae12345fb7afab43ce8fcb755b4539`.

3. Wait for the pinned V48 full benchmark to terminate. The worker checks its
   completed1000/no-infrastructure metrics, launch pins and process state.
   Root stops the inference service separately when appropriate; this worker
   never kills or changes it. It refuses another compute process on the GPU.

4. Freeze controls using the completed native dataset, CPU compatibility probe,
   original source/model files and terminal benchmark. Replace the descriptive
   paths/hashes below with their actual pinned values:

   ```sh
   /marimo/zaic26-training-venv/bin/python -B build_controls.py \
     --native-receipt NATIVE/summary.json --native-receipt-sha256 NATIVE_SHA \
     --cpu-compat CPU/CPU_COMPAT.json --cpu-compat-sha256 CPU_SHA \
     --source-root /marimo/zaic26-v48 --model-root MODEL_SNAPSHOT \
     --dataset NATIVE_EXPORT --benchmark-run V48_RUN \
     --benchmark-launch V48_START_JSON --output v48-training-controls.json
   ```

   This step streams all seven actual model hashes and all58 source hashes,
   freezes native dataset/model/runtime/benchmark controls and creates no model
   or GPU object. The builder prints the new controls SHA.

5. Run the default preflight with the same actual paths/pins:

   ```sh
   /marimo/zaic26-training-venv/bin/python -B worker.py \
     --controls v48-training-controls.json --controls-sha256 CONTROLS_SHA \
     --native-receipt NATIVE/summary.json --native-receipt-sha256 NATIVE_SHA \
     --cpu-compat-receipt CPU/CPU_COMPAT.json --cpu-compat-sha256 CPU_SHA \
     --source-root /marimo/zaic26-v48 --model-root MODEL_SNAPSHOT \
     --dataset NATIVE_EXPORT --benchmark-run V48_RUN \
     --benchmark-launch V48_START_JSON --output GPU_PREFLIGHT_OUTPUT
   ```

   It loads only the pinned local unquantized BF16 base, freezes it and injects
   text q/v LoRA rank8/alpha16/dropout0. The reviewed primitive checks the exact
   88-module/5,193,728-adapter-parameter layout. Non-reentrant checkpointing,
   input gradients and cache-off are enabled. The longest **actual native**
   training row is used (CPU parent maximum14,449 tokens, cap16,384). A completed
   receipt records finite loss, nonzero finite adapter gradients, no base
   gradients, GPU UUID, peak allocated/reserved memory and unchanged file pins.
   **No optimizer is created and no optimizer step occurs.**

6. To train, repeat those exact flags with `--train`, a fresh output directory,
   `--preflight GPU_PREFLIGHT_OUTPUT/GPU_PREFLIGHT.json` and
   `--preflight-sha256 PREFLIGHT_SHA`. Native, CPU, preflight, controls, package,
   GPU and source/model/dataset identities must still match. Root already has
   task authorization; these are runtime integrity gates, not a permission flow.

## Training and recovery

Training is fixed: microbatch1, accumulation8, AdamW lr1e-4/weight-decay0,
clipping1.0, seed20261111 and one epoch over153 training targets: **20 optimizer
steps**, with a final one-example group normalized by its actual size. Each
global group is shuffled deterministically by the reviewed primitive with
`seed + group_index`; validation never enters optimization. Python, NumPy,
Torch CPU and CUDA generators are seeded and checkpointed. GPU kernel bitwise
reproducibility is not claimed.

Every complete group creates a new `training/group-0001` through `group-0020`:
SHA-pinned adapter/config/identity, AdamW state, all RNG states, completed teacher
IDs, group history and a terminal `checkpoint.json`. Files are flushed before
publication; the receipt appears last and `latest.json` updates afterward.
An interrupted group is rerun only from the last complete group, never skipped.
Incomplete or existing output paths are preserved. No optimizer-resume state
is loaded before its externally pinned checkpoint and every payload hash pass.

Explicit continuation adds `--resume OLD_GROUP_DIRECTORY` and
`--resume-sha256 CHECKPOINT_JSON_SHA` to the same `--train` invocation with a fresh
output directory. Resume requires the same experiment identity, row order and
completed-group prefix; a completed20-group checkpoint is not trained again.
The latest complete checkpoint is self-contained, so it is the essential
recovery upload; retaining every local group is optional for archival purposes.
No automatic overwrite, existence-only skip, restart or optimizer continuation
from an unverified adapter exists.

The worker records teacher-forced loss on93 validation rows before and after
training. The unchanged pharmacy_nonrx quarantine stays visible in the **94**
question end-to-end denominator. Full-pipeline validation/public PA and actual
adapter serving are always marked **unmeasured/unverified** here. A later
no-adapter/adapter comparison must use the same153-row pool, native contexts,
prompts, schemas, thinking mode, seeds, budgets, repair policy and serving
configuration. V48's public R0-238 run is not an adapter-only control.

## Verification boundary

The ten CPU checks cover default preflight, missing controls with no output,
strict native/preflight gates, real single-file model layout, exact continuation
against uninterrupted tiny-random training, optimizer/RNG restoration, partial
groups, validation exclusion, existing output preservation, checkpoint corruption,
live benchmark rejection and final dataset tampering. No project full suite was
rerun for this isolated research worker. Real12B loading, BF16 memory/gradients,
actual training-env compatibility, pretrained training, serving and PA remain
root-owned runtime checks. The author did not execute the real worker.
