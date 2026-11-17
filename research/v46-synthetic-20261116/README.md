# Archived V46 synthetic evaluation

This directory preserves scripts, provenance manifests, aggregate scores and
verification receipts from the completed nine-suite evaluation.

The 668-case aggregate records 41 correct, 46 wrong and 581 abstentions, with
penalized accuracy -0.007485. The 564-case aggregate records 34 correct, 39 wrong
and 491 abstentions, with penalized accuracy -0.008865. The smaller aggregate
excludes synth and synth2 because they partition synall questions. The terminal
summary records 501 source-preparation failures across the 668 cases. See the
[detailed results](artifacts/results/REPORT.md).

The saved independent verification reran scoring and aggregation using the
frozen evaluator. The receipts retain source, archive and result hashes. See the
[verification receipt](artifacts/results/local-independent-verification.json).

## Execution context

The scripts expect the original `/marimo/v46-synthetic-eval-20261116` runtime
layout and frozen source tree. `export_checkpoint_remote.py` and
`export_complete_remote.py` are marimo notebook snippets with top-level async
execution. Run those snippets through the notebook code-mode runner.

## Known rerun limitations

- `bootstrap_model.py` trusts completed download status before checking the final
  checkpoint. Reuse requires verification against the pinned size and SHA256.
  Interrupted checkpoint rename and status persistence require reconciliation
  of the final checkpoint and download state.
- `run_evaluation.py` persists preparation failures. A transient failure requires
  recovery of its preparation cache and associated attempt state before retrying
  the affected business.

The scripts retain their recorded hashes for provenance. These limitations
apply to future reruns of the archived experiment.
