# V6: public reference and pipeline diagnosis

**Later result (2026-11-10):** after a separate all-1,000-question audit and second pass,
the owner reported that the double-checked submission achieved the maximum public score
(PA **1.00000**). Use [`data/public_test/answers.jsonl`](../../data/public_test/answers.jsonl)
for future offline comparisons; the [versionable copy](../public-test-double-check/reference/answers.jsonl)
has SHA256 `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`.
The [result receipt](../public-test-double-check/leaderboard-result.json) preserves the report and audit paths;
the [offline workflow](../../docs/DEVELOPER_GUIDE.md#offline-public-reference-evaluation) needs no leaderboard attempt.
The third pass was stopped after that report and did not change the successful submission.
The V6 candidate and results below describe the earlier investigation and remain historical.

This earlier investigation catalogs all 1,000 public questions, replays their saved plans against all 14 businesses, audits 348 proposed answers with source calculations, and improves the general pipeline. Its remaining 652 answers retain unverified V5 predictions. Public answers are not official labels; source agreement and model agreement alone do not establish a 1.000 score.

The [historical candidate](deliverables/submission.jsonl) contains 977 answers and 23 source-unanswerable entries, with zero abstentions and 117 changes from V5. Its SHA256 is `50fb4f115e050ca85009e23824a293751424c51adc60a338cd6acc8932cd603b`. The [portable ZIP](deliverables/zaic26-public-reference.zip) includes that candidate, provenance, a fast comparator and a 348-question audited reference. This earlier candidate is superseded by the successful double-checked answers above; the later maximum-score report does not apply to its hash.

## What V5 actually does

The exact submitted V5 file has SHA256 `c76b5423799dc3a9abcfc8f1826b04e2c9f35aa5c53637fea93825ff2377560e`. Every restored terminal prediction matches that file after converting null predictions to submitted abstentions. The recorded outer public run and internal identity IDs differ by design and are consistent with the adjacent manifests.

V5 answers 904 questions and abstains on 96: 83 `all_failed`, 13 `no_agreement`. The owner reported public PA 0.674, versus V4 0.661. **If that score covers the full 1,000-question file**, 904 attempts and net 674 imply 789 correct and 115 wrong. That algebra cannot identify individual wrong answers and does not establish whether the leaderboard grades a subset.

Under that same full-file assumption, this candidate's 96 newly filled abstentions and 21 changed attempted answers can improve PA by at most `(96 + 2×21)/1000 = 0.138`, giving an upper bound of **0.812**. Thus this conservative candidate cannot be a 1.000 reference under that assumption. A perfect reference requires further corrections among inherited V5 answers or clarification of the leaderboard's scoring subset. The file is useful for the requested external test and source-backed regression checks; its zero abstentions do not establish correctness.

The complete traces contain 2,138 samples, 2,706 planner calls, 568 repairs, and 234 token-limit cutoffs across 98 questions. All call token counts are present; there are no recorded call errors. Completion usage is 3,443,619 tokens, including reasoning. Do not add reasoning tokens a second time.

The [saved-trace report](submission/SAVED_TRACE_REPORT.md), [all-question catalog](public-oracle/artifacts/CATALOG.md), and per-question artifacts retain the actual questions, plans, errors, SQL and evidence. Lexical family tags help navigation; they are not semantic ground truth.

## Verified failure mechanisms

**Agreement does not protect against a shared interpretation error.** Both samples interpret `th 7/26` as July 26 rather than July 2026; other traces confuse a month with a quarter. Both samples sometimes choose revenue when the question asks for an order count. Raw-source recalculations and the saved plans establish these mechanisms directly.

**Repairs can silently change the question.** In the October cafe-revenue case, one sample computes the independently confirmed 861,691,500, while two introduce `table = Bàn 10` and agree on 2,928,000. In the tube-patching case, a failed job spelling is replaced by a different job and two samples agree on that result. In a Wednesday-visit average, a misspelled word for visits becomes an invented tube-repair filter. More tokens or more samples do not by themselves repair this drift.

**Some source facts are available but not bound.** Customer-group catalogs and explicit staff rosters exist in the raw sources, yet V5 sometimes reports that those fields are absent. These are source-role/join failures, not proof of unanswerability. The current patch recognizes generic customer catalog headers, customer group columns, and explicit staff code/name rosters while preserving ambiguous identities. Semantic version 26 rebuilds affected caches. Source-only audits verify 220 dev_003 customer groups and 320 dev_006 customer groups, plus all three dev_006 staff code/name bindings.

**Literal identity is incomplete for new domains.** Repeated identical plates independently connect vehicle spellings in the repair ledger. The repair reference groups those source-supported identities. Existing generic job aliases were also hidden from the name index when that exact spelling was not observed. The production patch exposes an already-declared job alias only if its canonical job actually occurs in the shop. Public-derived new job synonyms are not added to production.

**A supported tool may be selected with the wrong grain.** The engine can calculate distinct mechanic working days and paid repeat-plate visits; the model sometimes selects ticket counts instead. The reference distinguishes paid visits, warranty visits, distinct plates, workdays and ticket money. A handwritten correct plan demonstrates tool coverage; it does not demonstrate that the planner will choose it.

**Some capabilities need stronger raw-source adapters.** The manual residual analysis found additional receipt-date and import-role gaps, notes that encode debt snapshots, and chained pack/unit conversions. Diagnostic references use explicit source calculations for these cases. They are not silently converted into business-specific production rules.

## Changes and their evidence

1. **Stop an impossible third vote.** After two samples produce no answer in a three-sample run, the final sample cannot reach the existing two-answer quorum. This branch preserves submitted answers. Replay of all 1,897 saved DEV and all 1,000 public sample sets verifies zero answer changes. It skips 19 DEV and 86 public third samples. Three terminal statuses in each set change from `no_agreement` to the truthful `all_failed`; traces and diagnostic flags are not byte-identical.

   In the historical public run the avoidable third samples used 200 calls and 498,068 completion tokens, or 14.46% of completion usage. These are measured historical call/token savings under the saved voter, not a measured target-hardware wall-clock speedup.

2. **Restore recorded catalog and roster joins.** Generic role aliases and context-bound staff roster handling repair the source seam. A duplicate staff code with conflicting names stays ambiguous. A normal order-header customer name is not retyped as staff. New synthetic end-to-end regressions and the existing role/identity tests cover these boundaries.

3. **Expose sanctioned job aliases.** The name index now exposes existing aliases for recorded canonical jobs. Missing jobs remain missing; this does not expand the public-derived alias dictionary.

4. **Add experimental, bounded repair hints.** `PlanConfig(value_hints=True)` can append at most eight real values from the failed field, in at most 600 characters, to an existing repair turn. Exact name resolution remains authoritative. Hints default to false because the actual traces show that nearby names can encourage a wrong-scope substitution. A fresh paired DEV screen tests this option separately.

5. **Add a fast provisional-reference comparator.** `scripts/evaluate_reference.py` reuses the repository scorer, rejects duplicate/unknown IDs and mismatched answer provenance, and reports agreement by evidence class. It labels every score as comparison with a provisional reference. Inherited V5 rows cannot independently validate V5. Use the audited reference with abstentions outside its reviewed coverage for an honest development check.

6. **Preserve a train-only teaching corpus.** Seventeen DEV failures contain an executable gold-correct saved candidate. The separate curriculum and optional 255-example pool preserve those targets. All 17 replay correctly with the current executor against explicitly historical semantic-v24 contexts. Same-business example exclusion was checked across all 1,897 DEV questions. Production examples and model weights are unchanged. Fresh business-separated inference is required before adopting the optional pool.

7. **Batch source-provenance lookups.** Auxiliary relation loading repeatedly selected a full pandas row to retrieve a few source-identity columns. The localized patch aligns those columns once, retaining existing resolved-row iteration and scalar boxing. Low-precision floats, missing values, boolean indices, duplicate columns/indices and group-local filldown have regressions. Broader record conversion was rejected because it changed pandas values. The paired real-row benchmark shows identical serialized output and a 1.96× improvement for this loading/classification step; semantic version remains 26 because generated facts are unchanged in the verified cases.

The [Datamate comparison](architecture/datamate-comparison.md) explains the small transfers and the negative evidence against copying its unrestricted generated-code fallback or unfamiliar-rule LLM router. The selected changes retain bounded plans and deterministic execution.

## Reference evidence and limits

The independent raw parser covers ordinary revenue/count/cancellation/average questions. Separate reviewers recompute the repair ledger, missing-source requests, shift/channel totals and residual questions. The independent question parser also runs its own parameterized SQL against semantic tables; its evidence is explicitly marked as sharing source normalization.

The final reference includes 192 ordinary raw-source calculations, 60 independently recomputed and reviewed cases, 15 source-inventory/rulebook interpretations, all 80 residual questions manually resolved by two agents, and one additional raw instalment-schedule check. These 348 references cover all 96 V5 abstentions and 21 changed attempted answers. The other 652 candidate rows inherit V5 and cannot independently validate that system. Source-unanswerable entries include an explicit reason; they are distinct from abstentions.

All 80 manual resolutions include question-level evidence and uncertainty notes. Checks use original spreadsheets where normalization could change the result: actual receipt dates, deduplicated receipt/order identifiers, stock-card and lot reconciliation, chained package conversions, customer groups and debt notes. Fourteen additional original-XLSX cross-checks confirmed shard B calculations. Diagnostic reference aliases are preserved in 16 rows so a valid source spelling is accepted by the comparator; upload rows contain only official answer fields.

V5 compared with the selected 348-reference cohort has 231 matches, 21 differences and 96 abstentions. This is a deliberately investigated cohort, not an estimate of public accuracy. The candidate matches its audited reference by construction; that self-comparison is only a packaging check. Use [the fast-evaluation instructions](deliverables/README.md) for future predictions and inspect differences by evidence class.

The broad parser was developed against train labels: its final calibration answers 1,054 of 3,000 train questions, with all 1,054 matching train gold. That is development evidence, not held-out or public accuracy. The initial diagnostic builders themselves had errors: continuation rows were dropped, `Q1` was read as January, and some threshold amounts lost suffixes. Independent review found these before adoption. Final changes to the candidate require explicit reviewed overrides; broad parser hypotheses do not automatically replace V5.

The initial local source tree was missing all eight dev_004 files despite containing its 96 questions. The official archive restored those files without overwriting existing sources. All fourteen source directories are now present.

A full V5-reproduction build using semantic version 25 replays all existing answered samples with zero answer mismatches. It flags 69 questions with independent intent contradictions; these are diagnostic flags, not 69 established wrong answers. A separate Molab build using patched semantic version 26 also replays 2,122 plans with zero saved-answer mismatches and flags 71 questions. Its [receipt](validation/molab/public-audit-summary.json) and results are retained separately. Do not conflate those versions or claim that a replay tests fresh planner behavior.

An additional [review of the 36 flagged questions still inherited from V5](intent-review/README.md) classifies all 67 emitted conflict instances as checker false positives: cumulative endpoints become same-day periods, equivalent explicit dates conflict with relative dates, the first month is imposed on every multi-month subplan, and a revenue threshold becomes the requested output measure. These are concrete reasons to keep deterministic intent checks disabled by default. They do not establish answer correctness. The review also finds sample-level unit/entity instability beyond the emitted flags. A stricter guard needs question-scope and period-equivalence tests before adoption.

One extra raw check exposes a further evaluation trap: a question asks for instalment periods due, but both plans count sales orders. The submitted answer happens to be correct at four. A full customer/phone/contract scan and independent due-date enumeration establish that coincidence. This reference is included in the 348 reviewed entries. Correct output alone does not certify a plan as a suitable teaching example.

## Runtime and reproducibility

Source preparation is a material cost. The local V5 source build plus all-question audit took 1,908 seconds; the pod's version-26 audit took 440 seconds on different hardware and under different contention. This is not a controlled speed comparison. A sampled profile finds expensive per-row pandas access in auxiliary relation loading, including sales tables producing no invoice-extra facts. In a [paired same-process benchmark](architecture/relation-load-paired.json), loading/classifying 500 real rows takes median 0.388 seconds with the original code and 0.198 with the final patch across three runs each. All six outputs have the same serialized hash. This 1.96× result applies to the measured step, not end-to-end preparation or inference. Larger preliminary speedups used a subsequently rejected broader conversion and do not describe the delivered patch.

The notebook uses Gemma 4 12B with model/tokenizer revision `43c9d014b231474fa7212dbb48a762566c2b255d` and explicit source snapshots. The new pod completed the initial full test command with **1,331 passed, two skipped and one deselected**. After deploying the reviewed loader patch and its 20 regressions, the final full run completed with **1,351 passed, two skipped and one deselected in 581.33 seconds**. The final tested source and tests match this local checkout byte for byte. The run emits existing multiprocessing/fork deprecation warnings. Source hashes remained unchanged within each validation run. Fresh GPU inference and public replay apply to the pre-optimization source; the subsequent change is confined to the separately tested loader implementation.

The fresh paired DEV screen uses 12 historical failures and 20 correct business sentinels, with the same 32 questions and seeds in each arm:

| Arm | Correct | Wrong | Abstain | PA on this cohort | Calls | Completion tokens | Cutoffs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Hints off | 22 | 5 | 5 | 0.53125 | 97 | 155,216 | 12 |
| Hints on | 22 | 4 | 6 | 0.56250 | 108 | 180,118 | 18 |

Only two repair turns actually used hints, both on the same question, which still abstained. Two other questions gained a correct answer and two lost one; none of those four emitted a hint. The hints arm spends 16.0% more completion tokens, adds six cutoffs and has no net increase in correct answers. It is not promoted; hints remain off by default. The [paired per-question results](validation/molab/dev-screen/paired.json) show why aggregate differences cannot be attributed to hints. This failure-enriched cohort cannot establish population accuracy. Full DEV, aggregate HOLDOUT confirmation and offline target-hardware timing remain necessary before releasing a newly selected planner configuration. No HOLDOUT question records were inspected in this investigation.

The [final artifact receipt](final-receipt.json) records which source revision and verification results apply to the delivered files. No leaderboard upload is performed by this session.

## Recovery

Concurrent cleanup removed experimental parent edits and two preexisting research directories. The parent edits were recovered from the Molab source snapshot. The exact pre-cleanup local archive restored all 186 original research files, verified against both saved hashes and archive bytes. See [the recovery receipt](recovery/local-research-restore-receipt.json). No original research content was recreated from guesses.
