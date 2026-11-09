# Correct duplicate invoice extras

The independent original-workbook audit found 11,399 extra rows, including 55 exact duplicates. Both frozen A and B reproduce the six known voucher/shipping/points errors on all 12 saved answered samples. Removing only exact repeated original rows in isolated audit copies makes every sample match the maximum-score reference. Rulebook section 8 specifies identical original-cell rows within an invoice; non-invoice ledgers are exempt.

Keep the running B experiment immutable on Molab. Reuse the existing isolated local worktree for the next correction; preserve the concurrent original checkout. A separate Molab source checkout uses raw cache 8 and SEM29. Preserve original equality evidence before importer type inference, trimming and filling; declare its internal annotation to the absence checker. Reconcile local headers before cross-source deduplication.

- [x] Write regression tests before implementation: identical original invoice rows count once; distinct original cells, equal amounts, different invoices and non-invoice rows remain separate.
- [x] Deduplicate extras with preserved original-row evidence before role projection or invoice filling. Preserve the first source row and its provenance. Never deduplicate only `(order_id, kind, amount)`.
- [x] Bump the semantic cache version and verify connected tests, the full project suite on Molab, and the six raw-source query replays.
- [x] Freeze the new source hashes before fresh end-to-end public generation. Reference answers remain evaluator-only; generate predictions independently.
- [ ] Run the corrected pipeline as a separately labeled benchmark variant, score automatically against the frozen maximum-score reference, preserve regressions and compare with B/V5. Execution-only replays do not substitute for a fresh pipeline score.
- [ ] Commit/push tested code, reproducible receipts, aggregate results and clear limits.

The correction is a general source-normalization rule. No question IDs, expected answers, reference aliases or numeric reference values may enter production code.
