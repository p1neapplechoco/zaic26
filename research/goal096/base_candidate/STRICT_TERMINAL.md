# Mandatory external V50 journal acceptance check

`strict_terminal.py` supplements the frozen064 inference/grader package. It does
not modify or refreeze that package, open owner-reference contents, compute PA
or contact a model. It must pass after a verified terminal download and before
any V50 PA is accepted. Use the same externally reviewed terminal pins and hash
that will be supplied to the existing independent grader.

```bash
.venv/bin/python -B research/goal096/base_candidate/strict_terminal.py \
  --run DOWNLOADED_TERMINAL_RUN \
  --questions data/public_test/questions.jsonl \
  --pins REVIEWED_TERMINAL_PINS.json --pins-sha256 REVIEWED_PINS_SHA \
  --frozen-root local/goal096-base-candidate/final-v50 \
  --output FRESH_STRICT_JOURNAL_VERIFICATION.json
```

The pins format is exactly the existing independent grader's four-key object:
`run_id`, `source_freeze_sha256`, `preflight_sha256`, `files`. Its nine terminal
file hashes bind both tools to the same records, journal, manifest, metrics,
submission, snapshots and runtime scoring artifacts. Preserve completed reports;
the checker refuses an existing output. No `PYTHONPATH` setup is needed.

The checker independently binds the official1000 question contexts/order/hash,
all frozen064 payloads, config29f/R0238 and the base revision/card without an
adapter. Each journal row must carry the exact context digest, run ID and
CACHE8/SEM37 identity, with no top-level reference fields. A question may repeat
only while its previous record is infrastructure-retryable, within the declared
maximum two retries. A second terminal row is rejected even if identical.
All1000 final rows must be nonretryable and exactly equal canonical records in
official order. Full JSON digests preserve distinctions such as boolean versus
numeric predictions. Terminal hashes and recorded counts are reconciled and
rechecked before the proof is written.

The proof records the checker code hash and reviewed terminal pins; it reports
counts, not correctness. Root must compose **all three** checks: strict immutable
backup validation, this external journal proof, and the existing frozen independent
grader. The backup enforces complete-line framing; this checker tolerates blank
lines or a complete final JSON row without a newline. Snapshot/preflight,
submission and reference-score semantics remain the independent grader's job.
None of these dependencies is waived by another check passing. Record the extra
proof and code hashes in `V50_VERIFICATION` separately; do not modify an old
score JSON to suggest that it originally checked these invariants.

Verification: **18 fictional CPU controls** changed from missing-helper RED to
18 passing. They cover unique1000 completion, bounded infrastructure prefixes,
identical/changed terminal replacement, foreign run/context/version, reference
contamination, retry budget, noninfra retry, unfinished results, canonical
change/order, source/config/adapter identity and terminal-file tampering. A
separate reviewer reran all18 and found no blocker in the composed proof. No
actual live inference records or owner-reference contents were inspected.
