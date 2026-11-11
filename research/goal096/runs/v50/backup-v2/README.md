# V2 observer correction

V1 failed before its first frame: the generated startup retained a V48 predicate
requiring launch `workers` and `expected_questions`, fields absent from the actual
immutable V50 launch. V2 preserves the actual launch, binds its exact raw SHA,
checks the explicit CLI flags, and uses pinned preflight worker/count controls.
A new regression executes that generated metadata block against the actual
unchanged launch/PF/run-manifest; it failed RED on V1 and passes GREEN on V2.
V1 helper files and the actual evaluation are unchanged.

# V50 full-public snapshots

Adaptation of the existing V48 producer and pipeline watcher, using the unchanged
pinned same-origin policy/downloader. This helper changes no runner, evaluator,
source, dataset or serving process. Auth stays in `MARIMO_URL` / `MARIMO_TOKEN`.
Root owns remote execution.

`build_checkpoint.py` accepts a reviewed launch identity with these fields:
`pid`, `pgid`, `start_ticks`, `argv`, `workers` (32), `expected_questions` (1000),
`run_id`, `manifest_sha256`, `preflight_sha256`, `source_freeze_sha256` (064edd…),
`control_config_sha256` (29f198…), `data_version` (`8:37`), `base_alias`
(`gemma-43c9d014b231-43c9d014b231`), `questions_sha256` (b33ae…),
`source_root` (`/marimo/zaic26-v50`), `run` (absolute `full-public-v50` directory),
`launch_path` and `preflight_path` (actual immutable remote receipts).
It independently verifies the local official question-file SHA and adds its 1000
ordered question hashes. It does not archive the raw questions or any references.

```bash
.venv/bin/python research/goal096/runs/v50/backup-v2/build_checkpoint.py \
  --identity REVIEWED_IDENTITY.json --identity-sha256 REVIEWED_SHA \
  --output research/goal096/runs/v50/backup-v2/pinned-launch
```

The generated `HELPER_PINS.json` provides hashes for this exact invocation:

```bash
.venv/bin/python -u research/goal096/runs/v50/backup-v2/watch_v50.py \
  --identity research/goal096/runs/v50/backup-v2/pinned-launch/identity.json \
  --identity-sha256 IDENTITY_SHA \
  --checkpoint-script research/goal096/runs/v50/backup-v2/pinned-launch/checkpoint_v50.py \
  --checkpoint-sha256 CHECKPOINT_SHA \
  --evidence-root research/goal096/runs/v50/checkpoints-v2 --interval-seconds 90
```

Use `--once` for a single root-authorized mirror or `--session SESSION_ID` when
required by the active notebook. Capture watcher PID/start ticks/argv and all
helper hashes in its launch receipt. Never put tokens in argv or receipts.

The producer snapshots only complete newline-terminated journal prefixes, derives
canonical records in exact official question order, and verifies launch PID/PGID/
start ticks/argv. Both producer and local verifier require the exact V50 source
freeze/config/base-model identity and CACHE8/SEM37. They reject foreign contexts,
contaminated top-level fields, any repeated terminal row (even identical), and
more than two infrastructure retries before the terminal attempt. No source row,
model weights, credentials or raw reference contents are captured. Score metadata
is accepted only after the pinned process exits with all 1000 noninfra cases,
stock canonical bytes, coherent submission/metrics/evaluation and unchanged
before/after pins. Root must compose this backup proof with the separate strict
journal checker and independent scorer before accepting public PA.

Limits: 128 MiB/file, 256 MiB total uncompressed, 64 MiB compressed; fixed flat allowlist,
no symlink input/extraction, UUID destinations preserving earlier snapshots.
The local watcher records only validated receipts/statuses and redacts subprocess
output and exception text. It stops on a terminal verified archive, an exited
incomplete run, or three consecutive failures; transient active-file races retry.
This observer is a backup, not a notebook lifetime guarantee.
