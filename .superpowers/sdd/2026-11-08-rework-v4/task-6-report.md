# Task 6 — comparable controls and diagnostic entry point

Implemented by root in exclusive submit/eval/notebook/experiment files. No inference, new dependencies, raw-data edits, public answers or individual HOLDOUT inspection.

## Interfaces

- `preset_config(name, **overrides)` returns the single PlanConfig used for source-only/tools/planner/v4 treatments. The source-only default equals PlanConfig(); tools adds only extended_tools; planner adds short cutoff recovery, intent retrieval and deterministic intent checks; v4 combines them. Structured decoding remains explicit opt-in.
- `submit.main(..., *, cfg=None, examples_path=None)` and `eval.run_split(..., *, examples_path=None)` fingerprint and execute the same config/pool. Existing omitted-keyword call shapes remain compatible. CLI adds --preset/--config-json/--examples; passing both cfg and CLI configuration rejects ambiguity.
- Notebook constructs one PLAN_CONFIG from PLAN_PRESET (source-only default) and PLAN_OVERRIDES JSON, then passes it and EXAMPLES_PATH to DEV/HOLDOUT/public and the public gate identity. It prints the effective config. HOLDOUT stays local except aggregate summaries.
- `partition_businesses` gives deterministic hash-ranked 50/25/25 business groups with no production business routing. The CLI run command enforces disjoint nonempty DEV-only groups and overrides the complete example pool allowlist to discovery businesses.
- `preparation_report` builds every requested business with llm=None, records failures and source metadata/capabilities, and never reads questions/answers. CLI prepare returns2 for incomplete preparation.
- `load_run_records` requires the adjacent .run.json and selects the newest record for its exact run ID. `paired_report` scores all expected questions through the official scorer, counts missing as abstention, and reports per-business C/W/A/PA, paired transitions, actual candidate coverage/selector regret, observed attempts/cutoffs/samples and known versus unknown usage. No hypothetical third candidate receives credit. Intent calls are separate. Latency quantiles are observed question latencies, not throughput estimates.
- CLI compare is DEV-only, uses the manifests' requested question-hash union (including missing terminal records), flags input/runtime/example/model differences and implementation/config changes. Unequal inputs are visible confounders, not an asserted ablation.

## RED / GREEN and limitations

Initial new experiment tests: **8 failed**, missing module/CLI/config-passing behavior. First GREEN attempt exposed fixture's n_samples=1 conflicting with the preserved 2-vote rule; fixture changed to 2, implementation voting unchanged. **63 passed** (new initial8 + identity55),14 existing fork warnings. Added tests for unknown historic telemetry, comparability and independent intent-call accounting; latest targeted result recorded by root after completion. Marimo check and Python compile passed. Full frozen integration suite remains Task7; no GPU performance or actual full-schema server compatibility claim.

Entry point: `.venv/bin/python scripts/diagnostics/rework_v4.py --help`; exact run/preflight commands will be included in docs/REWORK_V4.md with final measured offline results.

## Review fixes

Independent review found unresolved manifest hashes silently shrinking N, failure placeholders counted as samples, and failed preflights discarding saved provenance. Four new regression cases observed RED; after targeted fixes the experiment/eval/identity group is **73 passed in8.75s**,22 existing fork warnings. CLI compare now fails before scoring unresolved hashes, terminal placeholders are excluded while real attached samples remain, and failed preflights retain saved checks/bindings/capabilities (saved-artifact/current flags distinguish earlier failures). An additional packaging integration case observed RED then GREEN: submit now honors PLAN_PRESET/PLAN_OVERRIDES/EXAMPLES_PATH environment defaults when cfg is not explicitly supplied, so predict.sh and notebook use the same configuration mechanism. CLI options take precedence; explicit cfg bypasses environmental config. No inference or new packages.
