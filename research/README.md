# Pipeline research and releases

Selected **V45 public PA is 0.931**: 948 correct, 17 wrong and 35 abstentions
against the owner-provided 1,000-answer reference. Its recorded full training-split
PA is 0.954. Later research has not replaced the selected source or Docker release.
The current research checkout must not be substituted for that frozen release.

The latest paired PUBLIC1000 experiment rejects global model selection of examples:
the concurrent original V45 control scores **0.925**, versus **0.917** for the selector.
The earlier retrieval proxy improved, but full answer quality regressed. The source
audits separate demonstrated failures from unproved aliases and display ambiguity.

- [Full paired evaluation and diagnosis](v45-model-rerank-public-20261115/REPORT.md)
- [Compact paired metrics](v45-model-rerank-public-20261115/SUMMARY.json)
- [Conservative sales-cost proof audit](v45-sales-cost-proof-20261115/REPORT.md)
- [Paired TRAIN20 stock-example pilot](v45-rerank-stock-pilot-20261115/REPORT.md)
- [Selected V45 submission](../submissions/pipeline_v45_e370cafc/submission.jsonl)
- [Frozen Docker release](../docker/README.md)

V38's historical **0.900 public PA** and 32-question TRAIN diagnostic
(0.78125 PA) remain available below. Its source is preserved in commit `a00e4d3`.

- [V38 public evaluation](v38-goal/PUBLIC_EVALUATION.md)
- [V38 TRAIN evaluation](v38-goal/TRAIN_EVALUATION.md)
- [V38 source archive](v38-goal/v38-source-e83c2f9c67ce.tar.gz)
- [V38 final test receipt](v38-goal/FULL_SUITE_VERIFICATION.json)
- [Historical V38 submission](../submissions/pipeline_v38_d3b143c5/submission.jsonl)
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
Complete recent journals and checkpoint archives are verified on private Hugging Face;
their receipts pin immutable revisions and hashes. Redundant local recovery copies may
be removed after verification. Raw business data and model weights are not committed.
Historical diagnostic reports may refer to local artifacts that require restoration.
