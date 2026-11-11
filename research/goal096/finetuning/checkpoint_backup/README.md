# Completed training checkpoint mirror

The self-contained `snapshot-training.py` runs only as a marimo scratch command.
It is pinned to the current V48/native4801 training job:PID41088, PGID41088,
start ticks1169295, the full launch argv, controls170c, preflight955b and native
receipta883. `PINS.json` contains the explicit receipts and153 training teacher
IDs; it contains no credentials. A different training/resume job needs new pins.

The helper selects only `training/latest.json` and its committed `group-NNNN`
directory. It never reads staging directories, model weights or raw data.
Every regular-file identity/size/hash, checkpoint commit, exact payload
inventory and metadata pointer is checked before/after capture. Symlinks,
foreign paths, base-weight filenames and oversized payloads are rejected.
Compression occurs after a coherent in-memory capture, so later training
updates may continue. A fresh UUID snapshot contains the completed adapter,
optimizer/RNG state, checkpoint commit, START/launch/controls/preflight/native
receipts, latest pointer and expected training-prefix record.

The scratch command uses `ctx.globals['mo'].download(...)` and emits one
`TRAINING_CHECKPOINT=` frame containing only the download component, byte/hash
pins, completed-update count and terminal flag. It does not import torch,
load a model, touch GPU state, change training files or expose environment
variables. Its immutable SHA256 is
`0787f2ee96f291dce2895c2bd601961be85c8b0f08525119934464ad7493c8a5`.

`watch.py` invokes that helper with the existing marimo-pair script and optional
session selector. Authentication comes only from inherited `MARIMO_URL` and
`MARIMO_TOKEN`. It uses the existing pinned URL policy and downloader: no
redirects, an authenticated same-origin URL, bounded bytes and exact SHA256.
No raw commands, environment, helper stdout or exception text are logged.

The local verifier validates the archive and every member before fresh
extraction. It then CPU-deserializes only the bounded optimizer/RNG dictionary
with `torch.load(weights_only=True,map_location='cpu')`, checking update count,
the exact seeded153-row training prefix and group history. It does not
instantiate a model or load adapter/base/pretrained weights. Existing extracts
are preserved. Actual GPU resume remains governed by the reviewed training
worker and its runtime/model/source/preflight checks.

Run once or poll every90seconds, using an ignored evidence directory:

```bash
.venv/bin/python -u research/goal096/finetuning/checkpoint_backup/watch.py \
  --pins research/goal096/finetuning/checkpoint_backup/PINS.json \
  --pins-sha256 180a991ac9fcc4121ec51a01a67ddcf41a6d0e516003e78cefffed09f54a371a \
  --snapshot-script research/goal096/finetuning/checkpoint_backup/snapshot-training.py \
  --snapshot-script-sha256 0787f2ee96f291dce2895c2bd601961be85c8b0f08525119934464ad7493c8a5 \
  --session <current-notebook-session> \
  --evidence-root research/goal096/runs/v48/training-checkpoints --interval 90
```

Add `--once` for the first manual mirror. The watcher stops after a verified
group20 plus `TRAINING_COMPLETE.json`, or reports `needs_attention` after three
consecutive transport/verification failures. It never stops the training job.
`verify.py` also checks an already downloaded archive without network access.

Eight CPU tests cover valid state-prefix extraction, corrupt payloads, path
escape, foreign/torn metadata and coherent checksums with a wrong training
prefix. Authoring performed no real remote/network/GPU/model operations.
