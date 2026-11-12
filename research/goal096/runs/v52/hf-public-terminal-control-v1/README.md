# Prepared V52 terminal-stage builder — not run

The builder is prepared while inference continues. No terminal stage or upload config has been created. Only `self_check.py` has run, using fictional metadata and no experiment files. Do not invoke the builder until root has the actual terminal-provenance PASS, independent unchanged official full score and combined verification.

Required inputs:

- `--checkpoint`: the exact immutable terminal checkpoint directory containing `receipt.json` and `checkpoint.tar.xz`.
- `--provenance`: actual `PASS_terminal_provenance` output from checker SHA `54c94294463df4c220b9510c8e4927f6832679828f651382151490f4784141e2`.
- `--independent-summary`: the unchanged generic official scorer's stdout JSON, which omits `details`. It must contain all 1,000-case aggregates and metadata.
- `--independent-full-score`: that scorer's full `--out` JSON. The builder streams its hash only, never decodes or stages it. Its reference-bearing details would duplicate those already preserved privately in the compressed terminal checkpoint.
- `--root-verification`: a completed receipt following `ROOT_VERIFICATION_TEMPLATE.json`. Fill every input pin with the exact file's byte size and SHA256, and replace the pending status only after root independently verifies the real completed evidence.

The required completed status is exactly `PASS_root_terminal_and_independent_official_score`; both audit/agreement booleans must be true. Keep `candidate_promoted=false`: this artifact measures the candidate and compares it with the prior best before a separate selection action.

The seven `inputs` pins refer respectively to the supplied checkpoint archive/receipt, provenance report, `evaluation.json` and `metrics.json` inside the provenance report's `verified_files` directory, safe independent summary and opaque independent fullscore. No file paths or question bodies are required in the receipt. `aggregate` is the exact official `all` object: `n`, `correct`, `wrong`, `abstain`, `PA`.

The builder rejects incomplete/exited-incomplete checkpoints before reading archived members. It requires all 1,000 cases, exact run/source/config/checker/scorer/evaluator identities, exact 16 regular terminal members, matching archive/receipt/member hashes, automatic versus independent counts/partitions/input hashes, and PA = `(correct - wrong) / 1000`. It carries source, tooling, native and test proofs forward only when they match the already verified private live upload at revision `0fc131c598685f4979833a4c02cd5c533f9b921b`.

After actual inputs exist, root may invoke:

```bash
python -B research/goal096/runs/v52/hf-public-terminal-control-v1/build_stage.py \
  --checkpoint PATH_TO_ACTUAL_TERMINAL_CHECKPOINT \
  --provenance PATH_TO_ACTUAL_TERMINAL_PROVENANCE_JSON \
  --independent-summary PATH_TO_SAFE_OFFICIAL_STDOUT_JSON \
  --independent-full-score PATH_TO_OPAQUE_FULL_OFFICIAL_SCORE_JSON \
  --root-verification PATH_TO_COMPLETED_ROOT_VERIFICATION_JSON
```

The fixed destination is fresh `research/goal096/staging/hf-v52-public-terminal-v1`; prefix date is actual UTC sealing date. The builder writes an immutable manifest, uploader config and handoff only after validation. It records the actual score and comparison with prior PA 0.931; it keeps V52 unpromoted and derives any 0.96 comparison solely from those completed counts. It performs no scoring, inference, authentication, network calls or production changes. Root owns credential scanning, private upload and forced-redownload verification.
