# Selected V45 TRAIN evaluation

The full 3,000-question TRAIN evaluation is running with selected V45, whose
verified public PA is 0.931. V50's 0.922 result remains unselected. TRAIN PA is
unmeasured; gold answers stay external and closed until all 3,000 terminal
records pass the completion checks. This is evaluation of the base model, with
zero optimizer updates and no use of the rejected adapter.

Source 1313/CACHE8/SEM36, unchanged configuration 29f and R0-238 are pinned. All 30
native contexts and 120 prepared artifacts passed preflight. The cohort contains
DEV 1,897 and HOLDOUT 1,103 questions. Actual selected demonstrations, literal bank
overlap, per-business/type scores, coverage and failure counts will be reported.
HOLDOUT is a business partition, not a claim of untouched historical development
or unknown vendor pretraining.

Run5575ab8e started2026-11-11T20:11:12Z with PID 6446/start 2565626. The runner,
independent scorer and observer are separate research tools; the selected frozen
production source is unchanged. The combined tooling suite passed 80 tests, and
the first native checkpoint was independently re-extracted and validated at 103
questions. Periodic backups run every 90 seconds. All compressed archives and
receipts remain; only the newest two uncompressed verified snapshots are kept.
The live notebook has a TRAIN panel and verified public submission downloads.

[V45_TRAIN_LAUNCH_VERIFICATION.json](V45_TRAIN_LAUNCH_VERIFICATION.json) binds
the actual process, manifest, preflight, source, tooling and initial checkpoint.
[V45_TRAIN_TOOLING_VERIFICATION.json](V45_TRAIN_TOOLING_VERIFICATION.json)
records the80-test root verification.

The [private live-run checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/5e1b44c0996c5d1df83aac60a9c794028de1fe32/experiments/goal096/2026-11-11/v45-train-live-84c976fa3cde)
has 25 files, 1,103,736 bytes, all re-downloaded and SHA256 verified. Its lineage
includes the prior 44-file source-readiness/diagnostic checkpoint and V50's full
terminal evidence. Raw workbooks, prepared databases, model weights and repeated
progress snapshots are excluded from these essential bundles.

The fictional money/lineage and source-name advisory probes remain unpromoted.
Neither has a measured PA gain. The public 0.96 goal remains unmet.
