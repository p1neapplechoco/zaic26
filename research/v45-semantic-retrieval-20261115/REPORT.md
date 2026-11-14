# Frozen E5 retrieval screen

The tested encoder configuration is **not selected**. On the 234 supported
original R0 queries, same-business-out joint top-two coverage falls from
**89.3162%** with original lexical retrieval to **79.9145%** with E5.
There are eight gains and thirty losses. These are source-plan-tag retrieval
proxies, not model answer accuracy or signed competition scores.

Joint matching-neighbor agreement falls from **79.9145% to 71.1538%**; joint
top-one agreement falls from **82.4786% to 76.0684%**. Equal-operation macro
matching-neighbor agreement falls from **65.7170% to 58.9799%**. Aggregate-query
coverage loses thirteen net cases out of 162; share-query coverage loses four
out of eleven. Small improvements in selected dimensions do not establish an
overall advantage.

The encoder is the one fixed public multilingual-e5-small revision declared in
[ENCODER_ASSETS.json](ENCODER_ASSETS.json). It uses CPU inference, masked-mean
pooling, L2 normalization, symmetric `query: ` prefixes and batches of sixteen.
There is no encoder or generation-model weight training. All six assets are
verified by exact inventory, size and SHA256 before and after the screen; extra
tokenizer/adapter files and symlinks are rejected. The 492,794,646 asset bytes stay
on Molab and are not copied into Git or private experiment backups.

The wrapper preserves the complete original eligibility gate and audit fields
before reranking eligible examples. It reuses the original entity/numeric masker
exactly. Queries receive no plan-derived entities or intent, while the stored
example index uses its normal entity masking. Query plan tags are used only to
grade selected neighbors. Neither TRAIN/public questions, references nor added
fictional teachers enter this corpus screen. All 58 original source files remain
byte-identical. Actual native exit is zero after **15.840 seconds**.

This result applies to the tested representation, not to every semantic
retriever. The inherited accent stripping can discard Vietnamese distinctions,
and the proxy does not test thresholds, date scope, unit meaning or executor
correctness. The frozen corpus also contains related cross-business templates.
There is no parameter/model search or public-score optimization in this screen.

Twenty-two fictional wrapper/aggregation/asset-guard tests pass. An independent
review confirms the final thirteen wrapper tests. The native run uses the real
pinned encoder; no Gemma generation requests are made.

[SUMMARY.json](SUMMARY.json) preserves aggregate, per-operation and paired
statistics; [MANIFEST.json](MANIFEST.json) binds code, source and assets.
[HF_COMPLETE.json](HF_COMPLETE.json) records independent verification of all
79 members in the [private completed archive](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/39d498bc63e4b4a680bbd63455b97d59c132d704/experiments/v45-semantic-retrieval/2026-11-15/r0-proxy-v1/complete.tar.gz).
Its SHA256 is
`92b726f1b0be45c8f8d1499fd1661e2adabbe8c310ec050c26190efa760533a0`.
Full neighbor audits remain private; only compact verified metadata is extracted
locally. The selected V45 release and competition submission remain unchanged.
