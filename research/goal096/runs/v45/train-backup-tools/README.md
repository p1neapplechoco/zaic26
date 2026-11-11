# Frozen V45 TRAIN3000 backup observer

CPU-only snapshot/verification around the sealed TRAIN runner. No source,
serving, training or evaluation behavior changes; no label file is read by the
observer. Progress captures only complete journal lines and derives canonical
records in official question order. Terminal artifacts are read only after the
pinned process exits, all3000 identities exist and no budgeted infra retry remains.
Preparation failures/exhausted infrastructure stay visible in the full denominator.

The core imports the exact SHA-pinned TRAIN runner's strict journal functions.
It verifies source1313/config29f/rawa6eb/questionsb258/modelbase and actual launch
PID/PGID/start ticks/argv. TRAIN preflight590f has no workers/semantic_version
keys; the guard checks its actual schema, plus the single expected runtime-before
addition to the inference frozen snapshot. Both producer and local verifier use
this same core. Original reference bytes are never captured.

Bounds:512MiB per file,1GiB total uncompressed,64MiB archive. Retention deletes
only older verified `files/` extraction trees, keeping the newest2. Every compressed
archive, receipt, download pin and verification remains. Pending/non-UUID paths
are untouched; unsafe/symlink/inconsistent candidates reject before deletion.

After root launches inference, generate exact pins from its immutable receipts:

```bash
.venv/bin/python research/goal096/runs/v45/train-backup-tools/build_snapshot.py \
  --launch LOCAL_LAUNCH_JSON --launch-sha256 ACTUAL_LAUNCH_SHA \
  --manifest LOCAL_RECORDS_RUN_JSON --manifest-sha256 ACTUAL_MANIFEST_SHA \
  --preflight research/goal096/runs/v45/train-native-preparation/preflight.json \
  --preflight-sha256 590f87325560733a69a8776a6789cecb865e678e3928d61d5934743a9bf60511 \
  --launch-remote-path ACTUAL_REMOTE_LAUNCH_JSON \
  --preflight-remote-path ACTUAL_REMOTE_PREFLIGHT_JSON \
  --snapshot-root /marimo/goal096-train-evaluation-v45/checkpoints-v1 \
  --output research/goal096/runs/v45/train-backup-tools/pinned-launch-v1
```

Use generated `HELPER_PINS.json` for identity/snapshot hashes:

```bash
.venv/bin/python -u research/goal096/runs/v45/train-backup-tools/watch.py \
  --pins research/goal096/runs/v45/train-backup-tools/pinned-launch-v1/identity.json \
  --pins-sha256 GENERATED_IDENTITY_SHA \
  --snapshot research/goal096/runs/v45/train-backup-tools/pinned-launch-v1/snapshot_train.py \
  --snapshot-sha256 GENERATED_SNAPSHOT_SHA \
  --core-sha256 427f0f09d86161a41a677bfbda923b05a6be58bc79c1ce580eaa37d7d172ed0f \
  --retention-sha256 76155fdf829ae8787d728b811d9ce5cd78a8dd8a56b312ac4f84b8ff6b0c8b26 \
  --evidence-root research/goal096/runs/v45/train-backups-v1 --interval 90
```

Credentials remain in inherited `MARIMO_URL`/`MARIMO_TOKEN`; optional `--session`
selects the active notebook, `--once` performs one root-authorized mirror. Existing
same-origin policy/downloader are hash-pinned, stdout/error text is not persisted.
Root records watcher PID/start ticks/argv and helper hashes. The observer stops
on terminal verification, exited-incomplete inference, or three consecutive errors.
This observer does not guarantee notebook lifetime or compute an independent score.

Combined verification:51 CPU controls pass (17 core,20 filesystem retention,
14 actual-preflight/generator), including tampering, foreign contexts, terminal
replacement, bounds, completed-prefix framing, fixed-input drift and safe pruning.
The actual future generated helper must be checked against the real launch/run
manifest before starting the observer; no synthetic launch is used for inference.
