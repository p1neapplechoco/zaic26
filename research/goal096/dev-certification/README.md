# DEV source and request certification

This is a research-only, offline certification artifact for the supplied TRAIN
DEV20 businesses. The verified result is **223 accepted: 135 training,
34 template-validation, 54 business-validation; 15 quarantined; 0 pending**.
All 234 nonlegacy plans execute to their supplied DEV references, including
one native unanswerable result. That native unanswerable case remains
quarantined for separate fact review, as do four legacy unanswerable targets
and ten unresolved encoding differences detailed in
`semantic-disagreements.jsonl`.

It measures neither model quality nor public PA, and performs
no model inference, optimizer step, or serving change. The current counts are
recorded in `summary.json`; each of the 238 original candidates has a separate
decision and reason in `execution-receipts.jsonl`.

`certify.py` imports only `research/goal096/frozen-v45/src`, checks all 58 frozen
source hashes against the teaching source manifest, and uses native CACHE8 /
SEM36 contexts built in `local/goal096-dev-certification`. The old available
TRAIN semantic caches were SEM15 and were not reused. Raw and semantic caches
are isolated from production. There are three CPU build workers, no LLM, and
no GPU use. Policy is the original `data/train/rulebook.md`, with the original
TRAIN calendar and each business's physical source files and README.

All 238 examples map one-to-one to original supplied DEV requests by exact
business, question text, and as-of date. The question reader filters business
metadata before JSON decoding; the reference reader filters allowed question
IDs before decoding. No public or HOLDOUT question/answer row, synthetic
validation target, public maximum-reference target, or external model is used.
`source-provenance.json` pins the policy, calendar, every DEV physical file,
native cache artifacts, and frozen source58. Receipts separately pin each
original supplied reference, target plan, authored request review, and native
execution/SQL trace. Prediction values exist only in audit receipts; supervised
targets contain plans and original requests, with no answer target.

The proposal's outcome-independent split remains frozen: 139 eligible training,
36 template-validation, and 59 business-validation candidates. Four legacy
unanswerable/reason targets are always quarantined pending separate fact proof.
The five business-validation businesses are biz_107, biz_108, biz_112, biz_118,
and biz_126. Accepted IDs/plans are in `accepted-train.jsonl` and
`accepted-validation.jsonl`. `serving-retrieval-pool.jsonl` contains only the
accepted training rows. Every validation candidate, including an unaccepted
one, is excluded from both supervised training and this proposed retrieval
pool. Structural validation families and exact masked template overlaps are
also checked. `template-mask-audit.json` records expected template reuse across
the *business* split and the limits of the exact-mask check.

Request reviews are separately authored in `authored-review-*.jsonl`, with
explicit measure, period, scope, unit, ordering, and output-grain bindings and
literal request quotes. The second reviewer derived indices 60–237 without
candidate targets or reference answers. The first reviewer had already
inspected correspondence examples, so its records do not claim blinding.
Supplementary unit reviews include physical cohort and conversion evidence;
four supplement records explicitly disclose inherited candidate correspondence.
The authoring scripts read request-only inputs and source documents, never copy
candidate plans. A reviewed request alone is not certification: native
execution must match the supplied reference, the complete independently
authored plan must bind, and provenance must pass. Ambiguous or mismatching
encodings remain quarantined, including plausible aliases or redundant unit
constraints; no numerical coincidence is used to resolve those disagreements.

Reproduce from the repository root:

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python research/goal096/dev-certification/certify.py
TMPDIR=/home/pineapple/.cache/zaic26-tests \
  .venv/bin/python research/goal096/dev-certification/certify.py --verify
TMPDIR=/home/pineapple/.cache/zaic26-tests \
  .venv/bin/python -m pytest -q research/goal096/dev-certification/test_certification.py \
  --basetemp=local/goal096-dev-certification/test-repeat
```

The verifier checks artifact tampering, source58 and physical file pins,
original reference/target identity, authored review bindings, native trace
hashes, and split isolation. The six small tests exercise source tampering,
validation leakage into either destination, missing or contradictory semantic
review, native version/model/source caps, repointed source provenance, and
invented evidence quotes. `test-results.txt` and `verification.json` retain the
fresh results.

The repository's existing production example pool is unchanged. A future pilot
must explicitly select this proposed retrieval pool; reusing the original 238
rows would expose the reserved validation targets. Initial-prompt/tokenizer
export, training, adapter serving, and independent base-versus-adapter
evaluation remain separate work. Exact-mask checks do not prove the absence of
all paraphrase similarity, and certification supplies no PA gain estimate.
