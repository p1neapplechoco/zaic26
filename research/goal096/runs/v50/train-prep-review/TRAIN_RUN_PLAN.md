# Full TRAIN measurement after selecting the baseline

No TRAIN model evaluation has been launched. V45 remains selected at public PA 0.931 until V50 completes all 1,000 cases and both acceptance checkers verify a higher result. Raw staging is candidate-independent; semantic preparation and inference must use the eventual selected source. Never reuse SEM37 caches for V45/SEM36.

The official split contains 3,000 unique questions across 30 businesses: DEV 20 has 1,897 questions; HOLDOUT 10 has 1,103. “TRAIN” is the dataset split name. The selected base model has **zero optimizer updates in this work**; prior 135 SFT-training and 88 loss-validation counts do not describe this base run. Vendor pretraining exposure is unknown.

| Fixed R0-238 bank overlap | All 3,000 | DEV 1,897 | HOLDOUT 1,103 |
| --- | ---: | ---: | ---: |
| Exact business/question/as-of context | 238 | 238 | 0 |
| Exact question text | 294 | 276 | 18 |
| Exact text available from a different business | 59 | 41 | 18 |

All 238 bank contexts are unique and belong to DEV 20; there are 235 unique question texts. ExamplePool.pick excludes every own-business row, so an exact self-context example cannot actually be selected. Bank membership is provenance, not proof of prompt exposure. Structural/paraphrase overlap is not measured by these literal counts. During the eventual run retain each sample's `example_audit`: `row_index` joins to the SHA-pinned238-row bank, and `business_id`, lexical scores and matched/known dimensions explain actual selection. Report question/sample-level selected exact-text exposures and deterministic bypasses separately. Do not equate the 59 eligible cases with 59 actually selected cases.

## Source-only raw restore: complete

The old raw-input freeze has 162 TRAIN entries; questions.jsonl and answers.jsonl are QA, so the raw-only manifest contains **160 entries**:158 business files plus calendar/rulebook,193,542,163 bytes. Of the business files, 91 belong to DEV and 67 to HOLDOUT. Manifest SHA is a6eb229786881cd1e78299d7950d7fd0407c686e46e827b8acb7f55f150e17b7. The source archive is the already available official-train.zip SHA c1adbc654a301c30e4cf20b55d301381025f49db1162d88322b552d7472fea01.

restore_train_sources.py derives from the reviewed DEV-only restorer SHA b972854b…. The ZIP/path/size/per-file SHA/fresh-destination logic is reused. Only official ZIP binding and role metadata change: `QA_payloads_opened=0` replaces the misleading former QA-or-HOLDOUT wording, and DEV/HOLDOUT raw businesses are recorded explicitly. It never restores questions or gold. Root completed it at `/marimo/goal096-train30-raw`; RESTORE_RECEIPT.json SHA af758b91b2482de3d784c0f6ed803324281953a18b3624dcb1fc4d1616d13af9 confirms 160 sources, no QA/cache/model calls and all source pins. Do not rerun into that existing destination.

## Selected-source semantic preparation: not launched

prepare_train.py prepare verifies the chosen frozen payload, R0 corpus/config, all 160 raw pins, CACHE8 and the explicitly selected semantic version, then calls stock `src.plan.submit.prepare(...,llm=None)`. It imports no answer content and requires no question or answer file in the raw split. It requires native DuckDB1.5.4, a fresh source-specific work directory and zero metadata cards. It preserves all 30 business outcomes and writes native context hashes plus a V38-compatible `preparation.json` schema bridge. This does not choose the winner automatically. Exact alternatives are in COMMANDS.json; run only the selected one after public acceptance.

The current public preflight contains 28 db and 28 sem artifacts and zero metadata cards. Therefore use V38's **full_train.py source-only variant** as the reuse template. full_train_production.py deliberately adds automatic metadata model calls and is a different preparation experiment; do not silently use it here.

## Minimal existing-runner port, before any TRAIN model launch

The unchanged V38 CLI is invalid for the selected newer source. Its main loop/cohort/evaluate_complete/retry/telemetry helpers can be reused in an external, separately pinned research copy; do not edit the selected frozen tree. Required bindings are:

1. Replace research/v34-goal, FREEZE_SHA, helper SHA map and DATA_VERSION8:34 with the selected research folder/source hash and8:36 or8:37. Import that selected full_public.py/runner_readiness.py, not V38 helpers. Remove the candidate_dev dependency except for a small postterminal official-label reader. Keep exact config 29f, corpus 5062…, base alias/root/revision and serving-process identity.
2. Use the projected160-source manifest. The old raw verification loop includes all 162 entries and would wrongly require answers inside runtime. Hash the official question file separately (b258ebd9…). Freeze source 58, runner, questions/splits, config, R0 corpus, prepared 30 artifacts and serving identity before/after inference.
3. Add an external `--reference` evaluation-only path. Original gold SHA is 0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d. A byte hash may bind it before inference, but **no JSON label decoding** occurs until the exact 3,000-record terminal gate; never pass labels to solve, plan, append_records, retrieval, profiles or repairs.
4. Restore the official questions separately to runtime, stream/hash without changing bytes, and project only id/business_id/question/as_of_date for solve. Restore/retain answers in an evaluation-only directory, outside the runtime split. Both are excluded from raw-only restoration. The raw ZIP's exact known members are train/questions.jsonl and train/answers.jsonl; source prep requires neither.
5. Reuse `plan(...,gold=None)`, bounded infrastructure retries and the existing 3,000/30/DEV 1,897/HOLDOUT 1,103 cohort guard. Preserve preparation failures/exhausted infrastructure cases in the full denominator as visible abstentions; no successful-business-only score. Require the external strict journal→canonical checker adapted to 3,000 plus an independent scorer before accepting metrics. No fragile grader monkeypatch or source change is needed.

An eventual source-only inference argv retains the existing shape: Python full_train_selected.py --root SELECTED_FROZEN_ROOT --parent TRAIN_RUNTIME_PARENT --work SELECTED_TRAIN_WORK --out FRESH_TRAIN_RUN --reference EXTERNAL_OFFICIAL_ANSWERS --workers 32 --server-max-num-seqs 48 --infra-retries 2. This names a future reviewed external port, **not a runnable unchanged V38 command**. Native source preparation can be inspected independently now; no model run may co-load the active public queue.

## Required measured output

Report all 3,000, DEV/HOLDOUT, per-business/type, exact-bank-context/text and actual selected-demo exposure strata with C/W/A, PA=(C-W)/N and non-abstain coverage=(C+W)/N. Preserve the raw plans, repairs, seeds, token/usage completeness, cutoffs and infrastructure history. Official-reference unanswerable rows need their own official C/W/A/PA/coverage plus predicted-unanswerable counts and type-detection recall, computed only postterminal. Preserve existing source-proof metadata; a narrative reason audit is optional where source evidence supports it, with no new model judge or reason grader required. Expose false unanswerable answers and unsupported numeric/entity answers rather than folding both into abstention.

Choose and freeze the candidate before opening HOLDOUT labels; report HOLDOUT aggregates as confirmation, not another fitting/selection signal. A bank-overlap report or handwritten-plan source replay is not model performance. No new training, public/HOLDOUT fitting, reference rewrite, model/network/GPU or remote action was performed by this author.
