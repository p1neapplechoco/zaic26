# Independent next-contract review

What this change does: The request patch prevents decimal source identities inside a proved date from authorizing entity filters, and permits a tightly bounded terminal `rồi` after an existing order-count noun. The native patch upgrades one existing `order_time` unknown boundary to absence after checking original XLSX dates and their raw population.

Reviewed actual patches, copied implementations, independent fixtures, `question_evidence`/`check_scope` callers, `_source_preflight`, source-inventory checks, README parsing, and the real loader's file/sheet lineage. Main source/tests, frozen/running artifacts, and author patch bytes were not edited. No model, GPU, network, public inference, answer rescore, or PA measurement was performed.

## Must fix

1. **Non-colon clock text permits false absence** (`v45-residual-abstain/native_date_prototype.py:20`, `:58`, `:115`).
   - **What this is:** The native scan is the final guard against clock information that the raw inventory's coarse documented roles can hide.
   - **Problem:** With original and raw `Tên khách = "Cedar - đặt lúc 18h10"`, valid original date TEXT, matching fingerprints, and exact raw dates, V45 returns `unknown/raw_order_date_may_include_clock_values`; the proposed gate returns `absent`. `18 giờ 10` and `6 pm` also falsely close. These cells record usable order hours. The otherwise identical `18:10` control remains unknown because `CLOCK_TEXT` only recognizes colons.
   - **Fix:** Keep the unknown decision for clock-bearing native text across supported hour spellings and explicit clock cues. Add these mixed-role controls to the native suite; closing a documented customer/item role must not erase readable clock content. If that cannot be proved conservatively, withhold the absence upgrade.
   - **If we skip it:** A source containing order-hour evidence can produce an authoritative unanswerable answer. This matters directly to penalized accuracy.

The isolated review repro is `review-next-contracts/test_native_clock_sidechannels.py`. It preserves source hashes and raw/native population equality, uses fictional data, and creates every fixture under the required external TMPDIR. Current result: two controls pass, three clock subcases fail the expected-unknown assertion.

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests PYTHONDONTWRITEBYTECODE=1 \
  .venv/bin/python research/goal096/review-next-contracts/test_native_clock_sidechannels.py
```

## Verification and boundaries

- Request patch: **112 passed** in its isolated prototype. Additionally, **361 passed** with the patched copied source against the repository's period, intent, semantic-dimension, repair-scope, question-contract, counter-channel, colloquial-count, and ordered-payment suites. These runs overlap; counts are not unique coverage.
- Native patch: **10 passed** in its existing fictional suite, copied outside the repository for fixture isolation. Existing tests did not catch finding 1. The existing readable `Nội dung` note case is already blocked by the baseline's opaque-note gate; mixed content in a documented customer role exercises the new native guard.
- Request patch has no public signature break: `_matches` gains a keyword-only default and `_without_period_spans` is shared by intent/scope. Exact source text, integer offsets, deterministic origin and known period are checked. Nonnumeric full aliases and independent numeric mentions survive. Unknown/corrupt/model period evidence remains conservative. Main pipeline callers supply the independent deterministic contract.
- Scope still allows its existing unknown accented-table fallback. General initial item/customer filters are not newly rejected by this patch; its direct unconditional rejection applies to job/table filters, with repair/share checks covering their existing paths. This is a bounded repair, not complete entity grounding.
- Native pipeline wiring uses the existing split's `data/<business_id>` directory and keeps the existing source-fact switch. `solve()` consumes preflight absence before any model sample, so the proposed change reaches production decisions. The wrapper re-runs the baseline verifier; only the exact date-granularity boundary can upgrade. Other facts and baseline decisions are returned unchanged. Direct `run_sample()` typed-unanswerable validation still calls the old verifier, so tests of that entry point alone do not cover the upgrade.
- Native support is deliberately all-XLSX. A mixed CSV/XLS/SQLite source, missing source/fingerprint, nontext native order date, ambiguous header, mismatch, formula, colon clock or clock format stays unknown. Actual loader single-file tables have no `_source`, so those stay unknown; family unions provide it. Monthly sheet-union lineage also need not equal native `file / sheet` keys. Existing fixtures construct lineage directly, so they do not establish general loader compatibility.
- Performance: every eligible call hashes all originals twice and stores cells from every workbook/sheet in memory; there is no native-proof cache. `_source_preflight` can be called repeatedly during source-plan processing. That is a concrete repeated full-source scan, but runtime/peak memory at production scale was not benchmarked in this review. A cache must bind evidence to source/README fingerprints and retain per-question request binding.
- The CSV error-sentinel shortcut remains unsafe and withheld. This review does not authorize it or any public-derived Q→A/synonym mapping.

Verdict: **Request patch is ready for separate candidate integration and combined CPU regression checks. Native patch must fix finding 1 first.** Neither result is a fresh PA claim; V45 remains selected until a frozen candidate is freshly measured.

Not checked: applying both patches with the in-progress per-day changes, end-to-end patched pipeline execution, native peak memory/runtime, non-tabular workbook objects, and fresh full public inference.
