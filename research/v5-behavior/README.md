# Frozen v5 behavioral diagnostics

This harness measures a candidate. It does not select, tune, promote, submit, or inspect HOLDOUT questions or labels. Do not run inference until the parent workflow declares the production-code freeze.

The fixed salt is `v5-behavior-2026-11-09`. The existing `partition_businesses` helper splits canonical DEV into discovery 10 businesses, calibration 5 and evaluation 5. Within each held-out DEV business, the four lowest salted SHA-256 question digests form the cohort: 20 calibration questions and 20 evaluation questions. Selection is independent of answers and input order. `selection.json` preserves complete selected question identities, the partition, full example-pool SHA-256 and discovery-filtered row fingerprint. Existing examples are used only through `allowed_example_businesses=discovery`; no new examples are created.

Every arm uses the candidate source preparation, extended tools, three seeded samples with the existing early-stop/voting behavior, 4096 tokens, at most two repairs, temperature 0.6, thinking on, lexical retrieval and legacy cutoff handling. Calibration has six fixed arms:

| Arm | Difference from source-control |
| --- | --- |
| source-control | None; candidate source/executor, legacy planner settings |
| intent | deterministic intent checks |
| facts | source-fact checks |
| compact | compact tool docs |
| structured | structural decoder |
| combined | All four options above |

Evaluation runs only fresh source-control and the unchanged combined arm. It does not adapt the combination to calibration scores. Run one arm at a time; an existing process lock prevents concurrent harness invocations in the same output directory.

From the candidate root on molab:

```bash
python research/v5-behavior/run_paired.py --action plan
python research/v5-behavior/run_paired.py --action prepare --phase calibration
# After the parent declares the code/model freeze, run each of the six arm names:
python research/v5-behavior/run_paired.py --action run --phase calibration --arm source-control
python research/v5-behavior/run_paired.py --action report --phase calibration
# Evaluation is fixed, regardless of calibration scores:
python research/v5-behavior/run_paired.py --action prepare --phase evaluation
python research/v5-behavior/run_paired.py --action run --phase evaluation --arm source-control
python research/v5-behavior/run_paired.py --action run --phase evaluation --arm combined
python research/v5-behavior/run_paired.py --action report --phase evaluation
```

`--workers` defaults to 32. Connection/model settings come from `VLLM_BASE_URL`, `MODEL_NAME`, and `MODEL_PATH`/`MODEL_ID`, or matching CLI flags; no credentials are embedded. A run requires an expected model artifact and either local artifact fingerprints or explicit `MODEL_REVISION` and `TOKENIZER_REVISION`. All standard run identities include selected question hashes, all source-file hashes, source-code hashes, config, full example-file hash, model/tokenizer identity and runtime. The harness hash and frozen selection/pool fingerprints are added to the run identity. Resuming an arm with changed identities fails rather than mixing results.

Artifacts default to ignored `outputs/v5-behavior/`. Per arm, `records.jsonl` preserves complete pipeline records and existing attempt/request/token/error identities, `records.run.json` preserves provenance, `preparation.json` records preparation failures, and `completion.json` records completeness and extra behavior telemetry. Preparation uses the shared cache with `llm=None`, so preparing does not invoke the model. Reference answers are opened only by `report`, then filtered to selected DEV IDs. Paired reports reuse `paired_report` for C/W/A, transitions, net points, tokens, cutoff counts, sample counts and latency, adding fact requests/certificate decisions and independently enforceable intent conflicts. Comparisons reject changes to fixed inputs, model/runtime or source implementation.

Synthetic tests (no inference or dataset access):

```bash
python -m pytest -q research/v5-behavior/test_run_paired.py
```

## Ordering repair and confirmation

The first frozen matrix is preserved, including the failed combined arm. See `model-diagnosis.md`. Native grammar checks proved its sorted example fields conflicted with the backend's required property order. The repaired version aligns structured worked/card examples and retains strict required-key and duplicate-key checks.

`run_order_confirmation.py` runs fresh source-control and combined pairs in `outputs/v5-order-fix/`, reusing the frozen cohorts explicitly for diagnostic confirmation. See `order-confirmation.md` for complete outcomes and cost. The final default suite passed 1,313 tests on molab.

Use a new `--output` directory for a new implementation or study; frozen manifests intentionally reject mixed-code resumes. `run_paired.py` is the portable per-arm interface. `run_matrix.py` is this session's initial orchestration and expects the saved replay/preparation exit artifacts.

`package_results.py --source-commit <commit>` verifies completed jobs, source fingerprints and unchanged raw inputs, renders `REPORT.md`, scans selected artifacts for loaded credentials, rebuilds the source snapshot and checkpoints only explicit artifacts to the existing private HF repository. It does not run inference. Raw caches, live notebooks and credential files are excluded.
