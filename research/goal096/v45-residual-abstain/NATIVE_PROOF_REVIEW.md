# Native proof review after independent counterexamples

The native absence upgrade is withheld for dev_005. Its original date-only strings are verified, but the full source does not satisfy the stricter native cell-closure contract. The revised helper fixes the independent review's false absences; this is a research artifact, not a promoted candidate or a recovered public answer.

The original unsafe boundary was concrete: a documented customer-name cell containing `Cedar - đặt lúc 18h10`, `18 giờ 10`, or `6 pm` passed the raw verifier's coarse name role. The native helper recognized only colon clocks and incorrectly declared absence. `native-clock-review-red.txt` reproduces those three failures. Expanded fictional controls also exposed word-based times, Unicode forms, and readable prose. Additional source-structure controls found two further failures: a populated preheader or an unmapped native worksheet could be omitted from raw tables and ignored by the proposed proof.

The revision requires affirmative whole-cell closure across every populated native table sheet. Values must fit a bound existing numeric/date/identifier contract, or a deliberately narrow documented literal domain: one Latin token, no digits/punctuation, and no embedded temporal/numeric/prose cues. A coarse customer/item/supplier/category role alone cannot close readable multiword content. All native data cells must map to declared table columns. Unclosed preheaders, extra cells, ambiguous headers and unmapped populated sheets keep the decision unknown. Formulas, clock values, normalized numeric hour spellings, dayparts, word-based clocks and clock number formats also retain unknown. Broad lexical matches are conservative ambiguity blockers; they are not claims that a source cell actually records a clock. The narrow literal domain intentionally rejects many legitimate names/products rather than authorizing a false absence.

The date proof still requires the unmodified V45 verifier to reach exactly `unknown/raw_order_date_may_include_clock_values`, independent original-question binding, complete raw inventory, all original XLSX files and cache SHA-256/size matches, exact README day-only date descriptions, native date TEXT, per-source/sheet date histogram equality including blank continuations, and unchanged fingerprints after the scan. Native midnight datetimes, numeric serials, datetime text and date-plus-time formats never prove day granularity. Non-XLSX originals, missing source lineage, mismatches and read failures preserve unknown.

Verified source facts remain: the 17 dev_005 sales workbooks contain 40,330 original `dd/mm/yyyy` string cells and 35,640 blank continuation cells, covering the 75,970 raw rows exactly. These facts alone do not establish absence across all other text. The current native replay returns `unknown`; `native-date-replay.json` records the failed closure. The earlier absence certificate is superseded. No native public abstention recovery is now claimed.

Verification artifacts:

- `native-clock-review-green.txt`: the independent review's 3 methods, including all three non-colon cases, pass.
- `native-text-closure-green.txt`: 8 methods cover 20 added clock/prose spellings, coarse item-role prose, undeclared cells, preheaders and an unmapped sheet; `native-text-closure-red.txt`, `native-text-single-token-red.txt` and `native-structure-closure-red.txt` preserve the failing hypotheses.
- `native-date-green.txt`: the original 10 fictional date/formula/fingerprint/population controls pass.
- `error-granularity-green.txt`: all 13 spreadsheet-error granularity controls pass. Literal CSV #VALUE!/#N/A text remains insufficient; the unsafe V1 shortcut stays rejected.

The portable `native-date-review.patch` is generated and applicability-checked only in an isolated frozen-V45 tree. It changes `_source_preflight` wiring in the review artifact, not production files. `solve()` consumes preflight absence before sampling. Direct `run_sample()` typed-unanswerable validation still calls the original source verifier; it does not exercise the native upgrade. Passing direct sample tests therefore cannot establish end-to-end native preflight correctness. Combined patched-pipeline execution and a fresh score were not run.

This prototype still reads/hashes whole workbooks and has no production evidence cache. Non-tabular workbook objects are not proved closed. These are further reasons to withhold promotion, rather than relax a source proof to recover a particular example.

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests PYTHONDONTWRITEBYTECODE=1 .venv/bin/python research/goal096/review-next-contracts/test_native_clock_sidechannels.py
TMPDIR=/home/pineapple/.cache/zaic26-tests PYTHONDONTWRITEBYTECODE=1 .venv/bin/python research/goal096/v45-residual-abstain/test_native_text_closure.py
.venv/bin/python research/goal096/v45-residual-abstain/test_native_date_prototype.py
.venv/bin/python research/goal096/v45-residual-abstain/test_error_granularity_review.py
.venv/bin/python research/goal096/v45-residual-abstain/replay_native_date.py
```
