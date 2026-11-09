# Rework v4

Rework v4 addresses source loss, incomplete validation and executable coverage before changing planner behavior. Its selected **`tools` preset scored 0.66100 on the public leaderboard**, reported by the owner on 2026-11-09, up from v3's 0.59200. The submission SHA256 is `566afe1f64a59500a4dcd6f76284a66cc842ca0618751f06975a36041929315c`. Public gold is unavailable; this score is owner reported.

The model remains Gemma4-12B. It emits a bounded JSON plan; code owns parameterized DuckDB queries, answer formatting, at most two repairs per sample and the two-answer agreement rule. No new model, dependency or model-generated SQL/Python is introduced.

For future GPU runs, use the [versioned Molab experiment workflow](MOLAB_EXPERIMENTS.md).
It defaults to `tools` on DEV, supports named comparison arms and small cohorts, and backs up
identity-scoped progress and source snapshots to private HF storage.

## Completed GPU comparison

All four arms completed the same 1,897 DEV questions across 20 businesses with matching recorded input, implementation, model, examples and runtime identities. Every arm passed the complete DEV gate without preparation or solve failures.

| Preset | Correct | Wrong | Abstained | DEV PA |
|---|---:|---:|---:|---:|
| `source-only` | 1,835 | 18 | 44 | 0.95783 |
| **`tools`** | **1,851** | **15** | **31** | **0.96784** |
| `planner` | 1,835 | 19 | 43 | 0.95730 |
| Combined `v4` | 1,836 | 19 | 42 | 0.95783 |

Selection used one whole preset by DEV PA, then precision and simpler configuration. The selected `tools` arm retains legacy cutoff recovery, lexical retrieval and disabled intent checks. The combined planner treatment loses 19 net DEV points versus `tools`; these bundled arms do not isolate the individual planner changes.

After selection, aggregate HOLDOUT confirmation recorded all 1,103 questions across 10 businesses: **955 correct / 56 wrong / 92 abstained**, PA **0.81505**, answered precision **0.94461**, with no infrastructure failures. HOLDOUT question records were not inspected or uploaded. The DEV-to-HOLDOUT gap remains material; this is one selected-arm confirmation, without a paired HOLDOUT treatment comparison.

Public inference produced 1,000 unique predictions, including **883 attempted / 117 abstained**. The fresh official public bundle contained all 14 business folders, including `dev_004`, and public preparation had no failures. The owner-reported PA gain versus v3 is **+0.06900**, with 63 fewer abstentions; hidden public answers cannot be reconstructed as measured labels from this aggregate score.

The submitted file and metadata are in `submissions/rework_v4/`. Pinned HF run revisions and comparisons are recorded in the [experiment log](EXPERIMENT_LOG.md). Local download manifests verify remote byte sizes and Git/LFS hashes; the independent artifact audit passed 17 checks. Historical-plan replay results below remain separate executor-only counterfactual evidence.

## Source and execution changes

- Dotted monthly worksheet names are recognized without merging unrelated same-schema sheets. Filename bindings use exact/Unicode-normalized identity or strictly reversible encoding repair; ambiguous matches fail visibly. Physical source names and provenance remain available.
- Metadata failures are saved. Real-server token budgeting counts the rendered request, compacts repeated schema families and bounds output to the remaining context. A failed optional source affects its dependent capability; missing shared sales still fails preparation.
- Preparation failures and solve crashes get retryable terminal records. DEV validation checks expected businesses/questions, missing records, preparation/solve failures and count-derived precision/PA, together with the exact run identity.
- Recorded catalogue attributes retain unknown prescription flags, exact ingredient combinations, explicit blank sizes and canonical item codes. Debt filters use the requested cutoff, due dates and explicit age buckets; receipts retain source identity rather than collapsing equal-looking payments.
- Auxiliary tools use separate fixed-grain relations for invoice adjustments, repair tickets/jobs, devices/warranty visits, instalments, trade-ins, lots, price events and expenses. Unsupported conventions and missing facts remain explicit failures or source-backed unanswerable results. Each tool also requires an approved rulebook row; public `unit_price` remains disabled.
- Role binding uses paired ledger schemas and table-scoped conventions for effective prices, expense dates and recorded medicine attributes. Verified single-sheet metadata can establish a declared sheet when row-level sheet provenance is absent. Duplicate lot representations require verified physical-source identity and an explicit unique-lot contract; unknown costs remain separate from quantity and expiry availability.
- Auxiliary dates reuse ingestion-owned parsed date columns. Documented ordinal order references resolve consistently in debt books and receipts, with exact canonical IDs taking priority and unmatched references remaining errors. Monthly-file provenance is checked against the verified filename and its own sheet without changing event identities.
- Average-import-price and stock unit annotations require recorded units matching the existing native or base result. Mismatches, missing evidence and conflicting conversion factors are execution errors. The average's original mixed-unit guard remains in place.
- Planner context includes compact capability summaries while full row provenance stays in the semantic cache. Invoice-header reconciliation indexes adjustment totals once rather than rescanning every event for each header.

See [the diagnostic](REWORK_V3_DIAGNOSTIC_2026-11-08.md), [implementation plan](superpowers/plans/2026-11-08-rework-v4.md) and [DSL](../src/plan/dsl.md) for the detailed contracts. Final verification evidence belongs in [the experiment log](EXPERIMENT_LOG.md).

## Offline verification

The source audit uses frozen implementation `1bccaaa`, source cache version 7 and semantic version 24. All **20/20 DEV businesses** and **13/13 existing public businesses** prepare successfully. Requesting all 14 public businesses correctly reports the missing `dev_004` folder as the sole failure.

The final default suite passed **1,055 tests** in 850.89s (one slow test excluded by default). The separately requested slow DEV oracle also passed. Independent whole-branch review approved final implementation `b01bf69`. Its compiler/schema compatibility correction leaves the audited source transformations and semantic version unchanged. CLI checks produced 1,000 valid unique stub abstentions and rejected an unavailable model server without writing a submission. Notebook, shell and Python syntax checks passed. Historical v3 submission bytes are unchanged.

Across 14 relation families × 13 public businesses, the audit found **23 available, 6 empty and 153 absent capability instances**, with **zero base-capability errors** and no source errors. Five derived fields retain scoped errors: lot cost and historical return timing in two businesses, and repair warranty in one. These match the limitations described below. No public questions, labels or answer calculations were used in that audit.

The successful-only historical-plan replay used the same **1,897 DEV questions**, historical run identity and 3,771 actual saved sample slots:

| Full requested scope | Historical v3 | Current executor |
|---|---:|---:|
| Correct | 1,567 | 1,573 |
| Wrong | 24 | 18 |
| Abstained | 306 | 306 |
| PA | 0.813390 | 0.819715 |

All previously correct answers remain correct; six wrong answers become correct, for 12 additional net points under the official scorer. Of the saved samples, 3,217 execute and answer, 553 historically unsuccessful samples stay skipped, and one incompatible plan fails validation. No failed-sample recovery or new third samples are credited. The executed-question intersection is 1,604; it is reported separately and does not replace the full population. Actual candidate answers cover 1,585 correct-candidate questions, with 12 selector regrets.

This replay cannot measure coverage gains from fresh planning: 119 old preparation-failure questions have no plans, and 118 questions have no historical records. All remain abstentions; newly written diagnostic rows do not recover predictions. Historical source paths also differ for five reversibly encoded filenames, each with identical content hashes; the source-path fingerprint mismatch remains disclosed. These are executor-only counterfactual results, not a new inference or leaderboard score.

Local checks also measured the following stages; they do not establish GPU throughput or a fresh score:

| Check | Earlier implementation | Corrected implementation |
|---|---:|---:|
| Capability projection, one real no-example prompt snapshot | 2,544,488 characters | 16,158 characters |
| Header adjustment matching, 8,000 headers | 2.32s | 0.185s |
| Cross-source adjustment reconciliation, 1,000 header groups | 14.39s | 0.007s |

These are local stage measurements. Header-matching checks verified row counts, distinct keys and signed totals; the reconciliation benchmark asserted full output equality in paired runs under the same load. Synthetic compatibility checks also preserve the previous signed-sum behavior. Full provenance stays in the cache.

## Run comparable treatments

| Preset | Core/source corrections | Extended tools | Short cutoff recovery, intent retrieval/checks |
|---|---|---|---|
| `source-only` (default) | yes | off | off |
| `tools` | yes | on | off |
| `planner` | yes | off | on |
| `v4` | yes | on | on |

Structured decoding is off in every preset. The optional blind-model intent extractor is also off; deterministic intent checks leave ambiguous evidence unknown. The vote, seeds and early stop stay unchanged. Short recovery uses a fresh nonthinking 1024-token request within the existing repair budget. `cutoff_recovery="larger"` is a separate explicit 8192-token arm that requires sufficient reported context.

The control uses the previously executable core selector/argument surface and the frozen legacy DSL prompt. Shared source and ordinary-debt correctness fixes apply to all arms; this is not an exact replica of the v3 executor. Core mode excludes debt queries on businesses that require the new obligation/instalment ledgers, and excludes catalogue-size filters while retaining known café suffix sizes. Extended mode enables those capabilities under their rule/source guards.

On the GPU host, set these before running `notebooks/molab_plan.py`:

```bash
export PLAN_PRESET=source-only
export RUN_DEV=1 RUN_HOLDOUT=0 RUN_PUBLIC=0
```

Run source-only DEV first, then tools and planner separately, then v4. The notebook prints one effective config and passes it to all phases and their identities. Changing config, source, code, model or example contents invalidates the old DEV gate. After selecting an arm and completing matching DEV validation, run aggregate HOLDOUT confirmation and public inference. Preserve each arm's records and adjacent `.run.json` manifest before switching arms; use separate output repositories/directories when comparing runs.

`PLAN_OVERRIDES` accepts a JSON object of explicit PlanConfig overrides. `EXAMPLES_PATH` selects an example JSONL file. The same environment variables reach `predict.sh`; the direct submission CLI also supports `--preset`, `--config-json` and `--examples`. Keep the production configuration identical to the one validated.

## Offline preflight

No planning server is used by preparation-only diagnostics:

```bash
.venv/bin/python scripts/diagnostics/rework_v4.py prepare \
  --data-dir data/train --work-dir outputs/v4_preflight/dev \
  --out outputs/v4_preflight/dev.json
```

The default cohort is the 20 DEV businesses. For another source cohort, pass `--businesses` explicitly. Exit status2 means incomplete preparation. Reports retain saved source bindings/checks even for failed semantic builds; a flag distinguishes saved diagnostics that may be stale. Optional capability errors should be inspected separately from successful core preparation.

## Check business generalization

The ordinary full-DEV notebook is a development diagnostic. Use a discovery-only example pool for a business-separated comparison:

```bash
.venv/bin/python scripts/diagnostics/rework_v4.py partition \
  --salt rework-v4 --out outputs/v4_study/partition.json

.venv/bin/python scripts/diagnostics/rework_v4.py run --preset tools \
  --partition outputs/v4_study/partition.json --role evaluation \
  --records outputs/v4_study/tools/dev.jsonl \
  --work-dir outputs/v4_study/tools/work \
  --out outputs/v4_study/tools/validation.json
```

Repeat with `source-only`, `planner` and `v4`, using separate paths. The deterministic partition is 10 discovery /5 calibration /5 evaluation businesses. The run command restricts the entire selectable example pool to discovery businesses. Fix the partition, examples, sampling and service settings across arms. These are DEV-derived controls, not proof of unseen-domain performance; reserve HOLDOUT for aggregate confirmation after decisions are fixed.

Compare two completed or interrupted DEV runs:

```bash
.venv/bin/python scripts/diagnostics/rework_v4.py compare \
  --before outputs/v4_study/source-only/dev.jsonl \
  --after outputs/v4_study/tools/dev.jsonl \
  --out outputs/v4_study/source_vs_tools.json
```

Comparison uses exact manifest run IDs and the complete requested question-hash union. Missing terminal records count as abstentions; unresolved input hashes fail. It reports C/W/A/PA, per-business results, answer transitions and net points. Candidate-correct coverage and selector regret use only actual recorded answers. Attempt counts, cutoff events versus affected questions, known/unknown token usage and latency quantiles are separate. Old logs without attempt telemetry cannot establish actual call costs. Input/model/runtime/example differences are displayed as confounders.

## Remaining checks and coverage limits

Changed configurations require fresh inference to measure score, cost and throughput. The completed arms above do not test `structured_output`: before enabling it, probe the **full recursive schema** against the actual vLLM/Gemma stack with thinking on and off, then check procedural validation and executor behavior. HTTP payload tests alone do not prove server support. The option fails visibly on server rejection; it does not silently downgrade decoding. Recorded question latency does not establish startup time or official total-runtime compliance.

The older local public bundle has 13 business folders and lacks `dev_004`; the fresh official bundle used for the submitted GPU run has all 14. Runs using the older bundle still report visible preparation-failure abstentions. The selected extension batch also leaves `new_members` and `cash_in` unsupported. `active_days` supports staff/time scopes, and repeat-plate grouping supports plate only. These boundaries should remain explicit when interpreting coverage.

Recorded lots can support quantity and expiry queries while value remains unavailable. The current duplicate-lot guard keeps cost unknown if a representation records a price without a proven unit basis, even when another representation has a converted cost. It does not guess the conversion. Positive returns without recorded return dates also cannot support exact historical return timing. Repair warranty blanks remain unknown unless an explicit source convention defines them.
