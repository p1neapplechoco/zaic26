# Frozen semantic retrieval screen

The lexical preview of the four certified inventory demonstrations retrieves
one scalar-stock row and zero `stock_big` rows across the source-defined TRAIN20
cohort. The intended vector-output lesson is therefore not exercised, and its
GPU experiment is held. Teacher wording stays frozen.

This screen compares original masked-token Jaccard with one fixed, pretrained
multilingual encoder. Use the original R0-238 pool only: 234 supported queries,
with all same-business demonstrations excluded. Neither method receives query
plan labels, plan-derived query entities, predictions or reference answers.
Source plans supply evaluation tags only after neighbor selection. Both use
the original question masker; its accent stripping is an explicit limitation
for the pretrained encoder.

The fixed encoder is [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)
at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`. Follow its model-card
symmetric-retrieval convention: `query: ` on both sides, attention-mask mean
pooling, L2 normalization and 512-token truncation. Vectors have 384 dimensions.
All six assets are pinned in `ENCODER_ASSETS.json`; its own SHA256 is
`1ff78d4a4f6236bae1937cd9a42fa0b3aa526c6686bb95f10c0118166506cf25`.
Download the 492,794,646 bytes only to the Molab experiment. Encode on CPU with
local files, no remote code and no weight updates. Reuse every original
eligibility gate and row audit before reranking eligible rows. Use deterministic
ties and preserve original intent bonuses if explicitly requested.

Report neighbor agreement, at-least-one-neighbor hit and top-one agreement:
micro, equal-operation macro and per operation, including paired gains/losses.
Protect all 58 original source files before and after. Store full neighbor audits
privately; retain compact summaries and exact hashes locally. This proxy does
not validate numerical answers, predicate scope, units or executor behavior.
There is one fixed encoder and no model or parameter search.

Only after this source-only proxy screen should the frozen four-teacher pool
receive a new native retrieval preview. Receiving TRAIN questions may establish
potential exposure, with no references or example rewriting. Model accuracy and
causal effects require a subsequent paired inference run with measured actual
exposure. The selected V45 release and competition submission remain unchanged.
