# Molab experiments

Use `notebooks/molab_plan.py` as the GPU entry point. It calls the versioned helpers
`scripts/molab_study.py` and `scripts/molab_runtime.py`; the extra controller cells from the v4 pod
are no longer needed. The answering model, planner, executor and voting APIs are unchanged.

The default is one **`tools` preset, DEV-only** experiment. The notebook keeps its verified model
server running between experiments. Put `HF_TOKEN` and `GH_TOKEN` in Molab secrets/environment;
keep credential values out of committed notebook cells.

## First run

Open the notebook, attach the GPU and configure the environment **before starting the kernel**.
Use Molab's environment controls, or export variables in the same shell that launches marimo.
Exports in another terminal do not update an already running kernel. For later configuration-only
iterations, update the kernel environment and rerun the configuration cell.

```bash
unset PLAN_EXPERIMENTS PLAN_OVERRIDES DEV_BUSINESSES PUBLIC_LIMIT
export STUDY_NAME=rework-v5
export OUTPUT_REPO=pineapplechoco/zaic26-molab-plan
export PLAN_PRESET=tools
export RUN_DEV=1
export RUN_HOLDOUT=0
export RUN_PUBLIC=0
export CODE_REF=main
```

`CODE_REF` selects the helper/source checkout independently of the notebook's URL. It accepts an
origin branch name or a full 40-character commit SHA. Bootstrap fetches that ref and checks out its
resolved commit in detached mode, including when it discovers an existing checkout. It refuses
tracked edits, including staged edits; commit or stash them first. It validates that both workflow
helpers exist before importing them. Authentication is passed to Git without storing tokens in its
clone URL or printing remote diagnostics.

With `CODE_REF` unset, bootstrap preserves the current discovered checkout or existing `~/zaic26`
checkout without pulling. Only a fresh clone uses the remote default branch, normally `main`.
Opening a branch/commit notebook URL alone does **not** select that version of the helpers.
Bootstrap prints and exposes `CODE_COMMIT`; each study also records Git/source provenance.
Use the resolved commit, rather than a moving branch name, to reproduce a later run.

Run top to bottom. Train data is downloaded with bounded retries and verified ZIP integrity.
Public data is downloaded only when `RUN_PUBLIC=1`. A healthy server is reused after checking its
pinned model identity. The report identifies the exact arm, run identity, output directory and HF path.

## Quick comparisons

Use a small fixed **DEV business cohort** during iteration:

```bash
export STUDY_NAME=v5-quick
export DEV_BUSINESSES=biz_102,biz_103
export PLAN_EXPERIMENTS='{"control":{"preset":"tools"},"candidate":{"preset":"tools","overrides":{"temperature":0.3}}}'
```

Keep the cohort, examples, source code, model revisions, workers and service settings fixed across
arms. Override `EXAMPLES_PATH` when comparing a deliberate example pool. Cohort results are a fast
diagnostic; they cannot authorize HOLDOUT/public execution or establish unseen-business performance.
The existing `scripts/diagnostics/rework_v4.py partition/run/compare` commands support separate
business partitions and discovery-only examples when that is the research question.

For the four existing treatments:

```bash
export PLAN_EXPERIMENTS='{"source-only":{"preset":"source-only"},"tools":{"preset":"tools"},"planner":{"preset":"planner"},"v4":{"preset":"v4"}}'
```

`PLAN_OVERRIDES` still supplies JSON PlanConfig overrides for single-arm `PLAN_PRESET` runs.
An explicit `PLAN_EXPERIMENTS` mapping supplies each named arm's own preset/overrides. Use another
study name to keep research questions organized. Each configuration and complete input/model/code
identity gets separate records, even if a name is reused. Source caches can be shared.

## Checkpoints and restart

Checkpoints run during inference, every `CHECKPOINT_SECONDS` (default **180**), with a forced final
backup. Uploads use fresh snapshots containing only complete JSONL lines and explicitly selected
artifacts. The HF repository must be private, including when reusing an existing repository.
Failed final uploads are reported as failures rather than silently claiming the run is backed up.

Notebook outputs use `runs_plan/<STUDY_NAME>/<arm>/<DEV-run-id>/`. HF uses:

```text
studies/<STUDY_NAME>/<arm>/<DEV-run-id>/
```

Public artifacts and resume records have another namespace for the public run identity. Local public
prediction records use `local/studies/<STUDY_NAME>/<arm>/<DEV-run-id>/public/<public-run-id>/`,
so two studies cannot share prediction progress accidentally. HOLDOUT
records, source caches and credentials are never included in upload mappings; only its all-row
aggregate summary is exposed. Recreating the same code/data/config/model/examples on a fresh pod
restores the exact DEV and public record files before continuing unfinished questions. Existing local
progress is retained. Incomplete final JSONL fragments are removed before resume.

A study lock rejects a second overlapping launch. Stop/cancel the running study and let cleanup
finish before changing settings or restarting cells. The new notebook runs the study synchronously;
it does not spawn an unguarded background inference thread. A checkpoint thread stops on exit.
The persistent `.study.json` owner marker also prevents reusing one output directory for a different
study name after the lock is released; give a new study its own directory.

The old v4 flat HF directories remain historical artifacts. The new runner does not silently import
them into a changed experiment namespace. Preserve their pinned revisions and manifests when
comparing them with a new run using the existing paired comparison CLI.

For the CLI, run from the selected repository checkout against the same verified model service.
Set `MODEL_ALIAS` to the exact served alias reported by the notebook:

```bash
python scripts/molab_study.py \
  --train-dir data/train \
  --output-dir "runs_plan/$STUDY_NAME" \
  --local-dir local \
  --study-name "$STUDY_NAME" \
  --output-repo "$OUTPUT_REPO" \
  --model "$MODEL_ALIAS" \
  --preset tools
```

`--output-dir` is already the dedicated study directory; the runner appends only the arm and run
identity, not the study name again. `--local-dir` is a shared parent because prediction work includes
the `studies/<study>/...` prefix. The CLI has explicit `--run-holdout` and `--public-dir` options;
omitting them runs DEV only. Notebook environment phase flags do not enable CLI phases.

## Full confirmation and submission

Clear `DEV_BUSINESSES` and finish all canonical DEV businesses before production inference.
The selected whole arm must have complete matching validation with answered precision at least
0.90, no missing records and no preparation/solve failures. Selection uses DEV PA, then precision
and simpler configuration. Failed/ineligible arms retain their own diagnostic evidence.

```bash
unset DEV_BUSINESSES PUBLIC_LIMIT
export RUN_DEV=1
export RUN_HOLDOUT=1
export RUN_PUBLIC=1
```

After full DEV exists, `RUN_DEV=0` restores/reuses it only if the current canonical full DEV identity
matches exactly. HOLDOUT is aggregate confirmation after selection; do not use its individual
questions or labels for tuning. When requested, HOLDOUT must also pass the matching identity,
completeness and 0.90 answered-precision gate before public inference starts.
Public generation writes the submission and verifies expected unique
IDs and terminal statuses. `PUBLIC_LIMIT` is a public preview setting; use the full population for
the actual submission. The report and metadata distinguish the generated artifact from a reported
leaderboard score.

Keep `KEEP_SERVER=1` for subsequent tests. The kernel retains its owned process handle across
configuration/model-cell and ordinary bootstrap reruns. `KEEP_SERVER=0` stops that owned server
when startup/model preflight fails or the study finishes or raises. Healthy externally managed services return no owned handle and
are never stopped by this cleanup. A fresh kernel cannot inherit the old kernel's ownership: any
still-running healthy service is external to the new kernel and requires its original owner or an
explicit manual shutdown. Health and pinned model checks still apply before reuse.

## Code changes made on Molab

Before updating the checkout, finish the active experiment. Commit and push useful code changes
from the pod to the intended GitHub branch using the existing `GH_TOKEN` authentication. Keep
generated results in HF. On another pod, use that exact source commit and the recorded pinned model
and tokenizer revisions before resuming. Restart the notebook kernel after updating its source so
loaded modules agree with the checkout. Ordinary bootstrap reruns deliberately preserve the runtime
module and its process registry; deleting/reloading it discards ownership. Finish the current study
with `KEEP_SERVER=0`, or call `stop_server(SERVER)` after it is idle, before restarting if the next
kernel should manage a new server.

Each run records source identity and orchestration provenance. Its explicit code snapshot provides
a recovery copy of inference source and runner helpers, including uncommitted candidate code.
It excludes notebook credentials, environment files, Git internals and raw datasets. It is a recovery
artifact; normal experiment reuse should use committed source. Inspect a recovered snapshot before
applying it to an isolated checkout. A recorded Git commit alone does not reproduce uncommitted edits.

The initial v4 submission remains associated with its original immutable source and HF revisions.
Workflow changes do not establish a new inference or leaderboard result.
