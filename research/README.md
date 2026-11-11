# Pipeline research and releases

V38 reached **0.900 PA** on all 1,000 public questions against the owner-provided reference.
Its frozen source and selected submission are preserved together. The matching TRAIN diagnostic
contains 32 questions and scored **0.78125 PA**.

The current checkout contains V43 experimental source. It passed **3,460 tests** and has
no fresh inference score. V38's evaluated implementation is preserved in commit
`a00e4d3` and the archive linked below.

- [V38 public evaluation](v38-goal/PUBLIC_EVALUATION.md)
- [V38 TRAIN evaluation](v38-goal/TRAIN_EVALUATION.md)
- [V38 source archive](v38-goal/v38-source-e83c2f9c67ce.tar.gz)
- [V38 final test receipt](v38-goal/FULL_SUITE_VERIFICATION.json)
- [Selected submission](../submissions/pipeline_v38_d3b143c5/submission.jsonl)
- [V43 source replay and verification](v43-goal/SOURCE_REPLAY.md)
- [V43 source archive](v43-goal/v43-source-9754449ff3d7.tar.gz)
- [Pinned model metadata](v11-goal/reconnect-20261110/model/metadata-manifest.json)
- [Authorized reference receipt](public-test-double-check/leaderboard-result.json)
- [Earlier source and planning diagnosis](v6-diagnostic/REPORT.md)
- [Restored code audit](pipeline-diagnostic/code_audit.md)

The source archive contains the exact Python implementation, tests, evaluation utilities and
embedded file hashes used for V38. It is independent of the current checkout. The public scoring
command in the main README works after the official question file is supplied locally.

The independent run verifiers retain their original absolute paths and hashes as provenance.
Raw business data, DuckDB caches, complete journals, model weights and checkpoint archives stay
in the local workspace. Historical diagnostic reports may refer to those local artifacts.
