# Current-source planner token export

This research exporter rebuilds accepted DEV and fictional source contexts under
the frozen V48 production source. It makes no model, network, GPU or training
calls. The 153-row demonstration pool contains only 135 accepted DEV training
plans and 18 certified fictional training plans. All 96 reserved DEV contexts
and six fictional validation contexts are excluded from both supervised
training and demonstrations. Prospective validation has 88 DEV and six
fictional targets. Targets that fail a current gate are quarantined unchanged.
The DEV candidates originate in the existing 238 worked examples; these splits
do not represent all 3,000 training questions. All accepted targets are
answerable plans, so unanswerable supervision is absent.

The exporter verifies existing request-review/source certificates, replays the
target with current grammar, JSON decoder schema, intent, scope, source absence
and rating guards, and requires the typed execution to match its previous
source-certified execution. It reads no public questions or answers and does
not read any held-out business sources. The provided public policy is used
only for the previously authored fictional worlds.

Initial system/user messages and `response_format` use the same existing native
helpers as `PlanPipeline.run_sample`. A focused interception test verifies their
exact equality without calling an LLM. Each row records the actual retrieved
teacher IDs. These are reconstructed initial contexts, not observed model
trajectories; direct deterministic source-plan branches are disclosed.

Tokens use the pinned Gemma revision and all four tokenizer/template file
hashes. `thinking=True` native prompt prefixes are checked against a completed
chat. Only the contiguous assistant JSON plus `<turn|>` continuation receives
loss; prompts receive `-100`. No truncation, padding, answer fields or validation
demonstrations are allowed. The existing runner validates the generated rows
and dataset control hashes before any later use.

Run from the checkout root, with fresh output/work directories:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -u research/goal096/finetuning/current-export/export.py \
  --work local/goal096-current-export/native-v1 \
  --output local/goal096-current-export/dataset-v1 --workers 4
```

The CPU runtime uses DuckDB2.0. Its binary caches stay local. Molab uses1.5.4;
receiving native source rebuild and prompt/execution parity are a separate
required check. This export alone proves no BF16 memory feasibility, adapter
serving support, model-quality gain, or public score improvement. No pretrained
weights are loaded or updated.

## Verified export

The completed CPU export contains **153 training and 93 validation loss rows**.
All 223 DEV targets and all 18 fictional training targets passed. The single
quarantined fictional validation target, `pharmacy_nonrx`, encounters the known
incorrect source-absence preflight. Its plan is preserved unchanged. The
**end-to-end validation denominator remains 94**; removing this target from
teacher loss does not remove the known pipeline failure from evaluation.

Training has 1,375,409 prompt/target tokens and 6,134 supervised tokens; the
longest actual training sequence is 14,449. Validation has 811,186 total and
3,645 supervised tokens, maximum 11,876. Six training and two exported
validation rows disclose deterministic source-plan bypasses. Those rows do not
represent observed model calls.

`DATASET_VERIFICATION.json` records a successful independent pass through
`runner.load_dataset`, all target/split identities, exact unchanged plans,
actual demonstration identities, and the final inventories of 20 DEV businesses
and 24 fictional case sources. The combined focused exporter/runner/data-gate
suite passed **18 tests**. Runner tests use tiny random CPU models; no
pretrained weights were loaded or updated.

The portable seven-file text archive is located by `ARTIFACTS.json`; its SHA256
is `d1d85270afe0b2f190618b17cbdf588d55a8debe0174ac69cdd0ed1d8f726f4d`.
`CONTROLS.json` keeps pretrained training disabled and pins the new V48 dataset.
Before a real run, rebuild source contexts under Molab's pinned libraries and
verify tokenizer/prompt/execution parity, run the actual 12B BF16 longest-row
gradient/memory probe with zero optimizer steps, and prove adapter serving.
Keep the full 94-case pipeline validation separate from the 93-row loss set.

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python research/goal096/finetuning/current-export/verify.py \
  --dataset local/goal096-current-export/dataset-v1 \
  --receipt local/goal096-current-export/new-verification.json
```
