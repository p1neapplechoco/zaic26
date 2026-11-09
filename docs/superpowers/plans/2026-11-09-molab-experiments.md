# Molab Experiments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the existing Molab experiment workflow reusable from versioned code, with fast DEV comparisons and reliable HF recovery.

**Architecture:** Keep inference APIs unchanged. The notebook calls a shared study runner under `scripts/`; a separate runtime helper owns process locks, immutable HF snapshots and official dataset downloads.

**Tech Stack:** Python standard library, existing pandas/huggingface_hub, marimo.

**Spec:** `docs/superpowers/specs/2026-11-09-molab-experiments-design.md`.

## Global Constraints

- No prediction/model/voting/source-calculation changes or new dependencies.
- Keep HOLDOUT question records and caches outside all upload mappings.
- Public requires the exact canonical full-DEV gate; a complete subset is insufficient.
- Preserve prior score metadata and immutable submitted JSONL bytes.

## Review Focus

- A fresh pod must restore public records into the real submit work directory.
- A crashed writer may leave an incomplete UTF-8/JSONL tail; resume must retain complete rows only.
- Existing public HF repositories must be rejected even when `create_repo` succeeds.
- A notebook rerun must not start overlapping inference or kill an externally managed server.
- A bad experiment must preserve its evidence without discarding good comparison arms.

### Task 1: Runtime helpers

**Files:** `scripts/molab_runtime.py`, `tests/test_molab_runtime.py`.

**Interfaces:** `experiment_lock(directory)` context manager; `copy_complete(source, destination)`; `HubCheckpoint(repo_id, prefix, files, interval_seconds=180, api=None)` with `restore()`, `flush(final=False)`, `periodic()` and inspectable upload/error state; `ensure_dataset(data_dir, split, url, attempts=3)`.

- [x] Write behavioral tests for lock contention/release, incomplete JSONL snapshots, upload failure/retry/privacy/allowlist/restore, corrupt download retries and unsafe archives; observe failures.
- [x] Implement minimal helpers; use fresh staging and transport-only test doubles.
- [x] Run focused runtime tests and review edge cases before integration.

### Task 2: Reusable study runner

**Files:** `scripts/molab_study.py`, `tests/test_molab_study.py`.

**Interfaces:** `experiment_configs(preset='tools', overrides=None, experiments=None)` returns ordered named PlanConfigs; `run_study(train_dir, output_dir, local_dir, *, experiments, base_url, model, workers=32, examples_path=None, output_repo, study_name='molab-plan', dev_businesses=None, run_dev=True, run_holdout=False, public_dir=None, public_limit=None, checkpoint_seconds=180)` returns a JSON-safe study report. `public_dir` non-null requests public inference. HF uses `studies/<study>/<arm>/<full-run-id>/`; outputs use `<output_dir>/<arm>/<full-run-id>/`.

- [x] Test config parsing/isolation, real synthetic split execution/resume, canonical-DEV gating, failed-arm preservation, aggregate-only HOLDOUT and fresh-public resume at external boundaries; observe failures.
- [x] Implement using existing evaluator, identity and submit APIs. Save summaries before applying eligibility gates; make final backup failure visible.
- [x] Add CLI with JSON experiments, explicit phases and existing model/server settings; run `--help` and focused tests.

### Task 3: Notebook integration and durable guide

**Files:** `notebooks/molab_plan.py`, `docs/MOLAB_EXPERIMENTS.md` and focused notebook checks.

- [x] Replace phase-specific orchestration with the shared runner; retain bootstrap and model pinning.
- [x] Add explicit named-study/experiment/cohort settings, DEV-only defaults, on-demand public download and keep-server behavior. Preserve owned processes across reruns, clean up requested servers in `finally`, and test dirty-safe `CODE_REF` branch/commit selection.
- [x] Document one-arm, quick DEV subset, comparison queue, resume and opt-in full confirmation/submission commands. Explain identity-scoped HF paths and canonical gate.
- [x] Validate notebook graph and run applicable existing experiment/identity/eval/submit/launch tests plus new tests.
- [x] Obtain independent whole-change review, resolve findings, integrate and verify repository/HF backups. Keep the completed pod study untouched.

## Verification

The selected existing/runtime/study regression suite passed 165 tests; notebook checks passed
27 tests. Marimo graph, CLI help and staged-source checks passed. Independent runtime,
runner, notebook and whole-change reviews approved the result. No inference source files changed.

The workflow was integrated into `main` and pulled onto the pod. Private HF backup
`workflow_releases/542bd78436f676e3c98038baf104b3dad5d5ebaf` includes the versioned
source and sanitized recovery copies of the completed controller cells. The exact released
checkpoint helper passed a synthetic upload and fresh restore on Molab at HF revision
`79ad0530f0d9af3134617f168832385a2b55325a`, without inference.

The live notebook now uses the versioned cells. Its study cell is disabled pending an explicit
next experiment. Marimo began preparation during the live migration; it was interrupted before
any DEV prediction record was written. The completed v4 submission remains byte-for-byte unchanged.
