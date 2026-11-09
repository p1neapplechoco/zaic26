# V6 evaluation on the new Molab pod

Status: automatic scoring is live and both fresh public runs are complete. Source-aware reference PA is **0.674 → 0.678 → 0.689** for V5, frozen V6 (B), and the extras correction (C). C passed all 1,429 Molab tests and complete typed-file validation with zero unresolved infrastructure failures. Code is on `work/v6-newpod`; the original concurrent checkout is preserved.

The pipeline baseline is the V5 file with user-reported leaderboard score **0.674**, SHA256 `c76b5423799dc3a9abcfc8f1826b04e2c9f35aa5c53637fea93825ff2377560e`. The new source-aware reference evaluator reproduces **0.674** on both Molab and the local workspace.

## What changed

- Recognize recorded customer catalog headers and attach customer groups by their recorded IDs.
- Bind staff codes to roster identities. Keep different employees separate when their names match, their names overlap other codes, or roster names conflict. Block ambiguous commission rates.
- Resolve existing repair-job aliases only when their canonical job occurs in the source.
- Stop a three-sample solve after two samples without answers, because one remaining answer cannot meet the two-vote quorum. This preserves the vote for those saved samples; infrastructure retry status and fresh inference can differ.

The six implementation files, complete before/after hashes, model revision and scope are in [source-freeze.json](source-freeze.json). Production examples and configuration stay fixed. Concurrent name/value hints, the public diagnostic reference parser and the optional teaching pool are excluded.

## Verified behavior

The final full Molab command `python -m pytest tests research/v5-submission/test_release.py -q` returned **1,351 passed, 2 skipped, 1 deselected** in 594.40 seconds. The excluded test uses the existing `slow` marker. The 268 warnings concern Python 3.13 forking from a process with threads. The phase driver separately passed 20 synthetic checks on Molab and the local project environment. See [readiness.json](readiness.json).

A source-only comparison of the released public catalogs used separate SEM25/SEM28 caches, no LLM and no answer labels:

| Released business | Orders with a customer group, V5 | Candidate | Recorded customer IDs | Groups |
|---|---:|---:|---:|---:|
| `dev_003` | 0 | 37,849 | 220 | 3 |
| `dev_006` | 0 | 22,633 | 320 | 3 |

Order counts, distinct IDs, totals, per-order money hashes and line-money hashes match between implementations. In `dev_006`, all three exact staff codes and their full names select the same source-backed staff totals in six explicit checks. These establish data binding improvements, not public answer accuracy.

The independently verified [audit summary](catalog-audit-summary.json) records the source hashes, conservation checks, worker hashes and private backup receipt for the full audit.

Remaining source/tool limits: `customer_type` is recognized during role inference but is not exposed by the semantic/query schema; neither audited business has commission-rate data; `dev_003` has staff codes without roster names. Null customer groups in these two sources are exactly walk-ins. Missing source facts remain unsupported.

## Evaluation protocol

V5 control commit: `ca5aed435c7b86fe959a61919aac7216e411aa57`. Candidate implementation commit: `65c7b77404f333c4a655baba6ef4478887815434`, pushed on `work/v6-newpod`.

The pod candidate started as a V5 clone with the frozen patch applied, so its native provenance records the baseline Git HEAD and a dirty tree. Run identities and native code snapshots bind the actual implementation bytes; all 53 source-file hashes match the committed candidate. The live notebook retains baseline imports and launches candidate processes separately.

Both arms use the pinned Gemma model/tokenizer revision `43c9d014b231474fa7212dbb48a762566c2b255d`, context 32,768, workers 64, tools plus legacy planner, three seeded samples, temperature 0.6, 4,096 completion tokens and two repairs. Each implementation runs in a fresh subprocess on Molab. Separate semantic caches prevent stale source bindings. Raw DB reuse is restricted to unchanged importer output.

Full DEV has 1,897 questions across 20 businesses. Selection ranks integer correct-minus-wrong, answered precision, then lower fully known completion-token cost. Unknown or equal cost retains control on a preceding tie. Completeness, identities, configuration, source scope and zero infrastructure failures are mandatory. [dev_gate.py](dev_gate.py) recomputes scores and verifies these conditions.

Both fresh DEV runs completed all questions with zero preparation, solving or transport failures:

| Arm | Correct | Wrong | Abstained | Net points | PA | Answered precision | Completion tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| V5 control | 1,848 | 18 | 31 | 1,830 | 0.964681 | 0.990354 | 2,915,450 |
| Frozen V6 | 1,851 | 15 | 31 | 1,836 | 0.967844 | 0.991961 | 2,768,529 |

V6 won by **6 net points**, or **0.3163 PA percentage points**, using **5.0394% fewer completion tokens**. Coverage stayed 98.3658%. Planner calls fell from 4,076 to 4,025; repairs from 222 to 194. These are observed token/call differences, not dollar or isolated wall-time savings. The [DEV gate](evidence/dev-gate.json) verifies configuration, source scope, input/runtime identities, recomputed scores and fully known completion usage.

Across paired questions, 16 outcomes improved and 11 worsened: 8 wrong-to-correct, 5 abstain-to-correct and 3 wrong-to-abstain, offset by 7 correct-to-wrong, 3 correct-to-abstain and 1 abstain-to-wrong. Gained points total 24 and lost points total 18. The gain is not six independently fixed questions.

The exploratory paired business bootstrap gives a 95% PA-difference interval of **−0.495 to +1.319 percentage points**. It includes zero. This single run does not establish a statistically reliable accuracy improvement or a causal effect of an individual feature. Changed staff profile metadata also changes model prompts; the source bundle and resulting generated plans must be evaluated together.

The [sanitized diagnostics](evidence/dev-diagnostics.json) show 31 remaining abstentions: 23 all-failed and 8 without agreement. Forty-three questions encountered a completion-token cutoff. Regressions include output-shape and measure changes, an omitted explicit base unit, schema failures and cutoffs. Selector-regret statistics are censored by the new early exit and cannot be interpreted as a selector-quality improvement.

The independent [mechanism audit](evidence/dev-mechanisms-summary.json) found that all 1,897 first-sample initial prompt hashes changed. New `staff_codes` and changed `staff_label_basis` survive the serialized profile. Neither arm had a DEV `job not found` error, and none of the improved-to-correct DEV plans used a job filter. This run therefore provides no direct demonstration that job aliases caused the accuracy gain. Alias behavior is covered by regression tests; customer/staff catalog bindings are covered by the separate real-source audit.

An isolated replay of the **same saved control samples** confirms the early-exit efficiency mechanism: 23 third samples, 42 planner calls and **85,970 completion tokens (2.9488%)** can be removed while preserving every final prediction. This replay cannot measure fresh decoding or infrastructure-retry changes. It also censors four correct third candidates that could not win quorum; apparent selector regret drops from 16 to 12 through censoring alone. The fresh cross-arm change from 16 to 7 is not evidence of a better selector.

A DEV winner must then pass aggregate confirmation on the **reused** 1,103-question split, with precision at least 0.90 and net points no lower than the fresh control. This split has been evaluated before and a separate quarantined diagnostic parser used its labels. It is not unseen evaluation. The production candidate does not use that parser or its derived teaching examples.

The original promotion gate requires confirmation nonregression. [advance.py](advance.py) preserves that decision, source immutability, private backups and typed public-file validation. Following the owner's new maximum-score reference, the frozen candidate will also receive a complete **evaluation-only** public run if confirmation rejects it. This supplies its benchmark score without promoting a rejected pipeline or overwriting the original decision. The [protocol extension](evidence/reference-evaluation-protocol.json) was recorded before candidate public generation.

## Automatic public performance tracking

After source freeze and the DEV comparison, the owner supplied `submissions/public_test_answers_double_checked/submission.jsonl`: 1,000 answers, zero abstentions, owner-confirmed maximum score 1.0. Its frozen SHA256 is `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`. The reference stays outside generation inputs, retrieval, training and model examples.

All 97 reference source-file content hashes match the Molab data. One catalog has a ZIP filename encoding variant with identical bytes; the existing source-name resolver handles it, and no input file was renamed or duplicated. See [source alignment](evidence/reference-source-alignment.json).

Literal answer forms give V5 **785 correct / 119 wrong / 96 abstentions**, PA 0.666. A prediction-independent registry built from unique recorded source identities supplies 232 alternative spellings across 51 reference questions. With these source-verified aliases, V5 becomes **789 correct / 115 wrong / 96 abstentions**, PA **0.674**, matching the known result. Numeric, type and ordering rules remain unchanged. The registry is conservative; the full official accepted-alias set has not been released. Both metrics are retained as `PA_vs_reference`, with no fabricated new official leaderboard score. See [baseline metrics](evidence/v5-public-reference-summary.json) and [alias summary](evidence/reference-aliases-summary.json).

[public_eval.py](public_eval.py) validates reference hashes, exact question identities, formats and live alias-source fingerprints. [performance_watch.py](performance_watch.py) scores complete native study outputs automatically in fresh subprocesses, ignores partial/preview files, preserves immutable result versions and updates the live notebook. On Molab, 50 linked scorer/watcher/evaluator tests passed; the real 1,000-row baseline also passed end-to-end locally. Every new result is backed up to the existing private model repository. The reference, alias registry and detailed score histories remain private; repository evidence contains hashes and aggregate metrics.

The watcher is already running on the pod. Its launch command is:

```bash
python research/v6-pod/performance_watch.py \
  --output-repo pineapplechoco/zaic26-molab-plan-v4-tools
```

The default output root is `/marimo/zaic26/outputs/v6-newpod`; `performance-index.json` contains current comparisons, `performance/*.json` preserves versioned evaluations, and `performance-backup.json` identifies the acknowledged private checkpoint. Performance tracking no longer requires another leaderboard upload or a manually reported score.

[diagnose.py](diagnose.py) reuses the existing sanitized DEV diagnostics for gained/lost answers, abstentions, repair errors, token cutoffs and calls. Its paired business bootstrap is exploratory: one decoding pair cannot establish each change's causal effect or quantify model decoding variation. Overlapping source preparation, tests and audits also prevent a clean wall-time comparison.

The live notebook displays progress and gated downloads; its reusable cell bodies are in [notebook_dashboard.py](notebook_dashboard.py). No notebook credentials are included in repository artifacts.


## Completed confirmation and public benchmark

Both reused confirmation runs completed all 1,103 questions with zero preparation/solving failures. Control scored 959 correct, 50 wrong, 94 abstentions (PA 0.824116); B scored 963 correct, 49 wrong, 91 abstentions (PA 0.828649). Precision is 0.950446 and 0.951581. Net points increased from 909 to 914; the original promotion gate passed. See [confirmation evidence](evidence/confirmation-gate.json).

Frozen B independently generated all 1,000 public predictions, with 914 answered. Source-aware reference scoring gives **796 correct / 118 wrong / 86 abstentions**, PA **0.678**, compared with V5 789 / 115 / 96, PA 0.674. B gains four net points while producing three more wrong answers; answered precision decreases from 0.872788 to 0.870897. This is a small observed benchmark gain, not a strong or statistically established accuracy improvement. The exact prediction hash and acknowledged private checkpoints are in [B public evidence](evidence/b-public-summary.json). There was no new leaderboard upload.

## Public failure diagnosis and invoice extras

[The historical trace diagnostic](evidence/public-reference-summary.json) verifies all 1,000 saved predictions against the actual V5 file. Its 31 reference-unanswerable questions contain 1 correct, 12 wrong and 18 abstentions. There were **zero model-authored unanswerable plans discarded** in these traces. Unsupported choices also occur in 49 of 78 answerable abstentions, so converting unsupported plans to unanswerable would be unsound. Completion cutoffs occur in 70 of 96 abstentions; this is an association, not proof that a larger token budget would fix them. Twenty wrong answers have the wrong type, including five list-to-table errors; three of those retain the same numeric multiset.

An independent original-workbook audit isolated six financial errors in one business: two voucher, three shipping and one points case. The importer retains 11,399 extra rows, including 55 exact repeated original ten-cell rows. Every one of the 12 saved answered samples reproduces the old wrong value under both A and B. Removing only those repeated rows in audit copies fixes all 12 samples. Detailed source witnesses, queries and reference values stay in the private checkpoint.

C implements the general rulebook property: identical original business cells within the same confirmed explicit invoice count once. It preserves the first physical event key, distinct original cells and types, originally blank invoice IDs, different invoices, unbound IDs and non-invoice events. A source's full local event set is reconciled with its headers before cross-source overlap is removed. The importer captures equality evidence before numeric inference, whitespace trimming or invoice filling; metadata is declared to the bounded absence checker. Raw cache version becomes 8 and semantic version 29. Five production files differ from B; [the separate C freeze](extras-source-freeze.json) binds all 53 source files and the benchmark helpers.

The final fresh-import source replay removes exactly 55 extras, yielding 11,344 events. All 12 saved plans across the six cases match the reference; every cell and multiplicity of 11,834 orders and 20,643 goods lines remains unchanged. The extended [14-business conservation audit](evidence/extras-conservation.json) uses exact bidirectional SQL `EXCEPT ALL` with duplicate counts: every order and goods-line cell is preserved across all 14 businesses; the only changed extra events are those 55 repeats. It records both semantic-DB hashes for every business and a download-verified private checkpoint. This proves an execution correction on those sources and plans, not fresh end-to-end model accuracy. Regression tests cover importer trimming, type conversion, invoice filling, ignored-cell differences, cross-source partial overlap and header consistency. The connected local verification passes 135 tests, including 23 extras regressions and 15 benchmark safety checks. The final full Molab command adds scorer/watcher/benchmark tests to the project and release suite: **1,429 passed, 2 skipped, 1 slow test deselected**, in 623.52 seconds; the 268 existing fork warnings remain. [Correctness evidence](evidence/extras-correctness.json) records exact hashes and the private upload/download-verified checkpoint `3c4c542a6c838389f65274c043b7cb774c9f9893`. [Comparability evidence](evidence/extras-comparability.json) confirms identical data, questions, model, runtime, configuration and examples, with exactly the five declared source changes.

[extras_benchmark.py](extras_benchmark.py) runs C as a separately labeled, evaluation-only public benchmark using native inference, the pinned B runtime/configuration and fresh raw/semantic caches. It pins the source/data/examples/model identity and checks typed complete predictions, zero unresolved infrastructure failures and private checkpoints. It does not manufacture DEV or confirmation evidence for C. Public labels guided the diagnosis; this benchmark is not unseen validation. Automatic reference scores and [public_compare.py](public_compare.py) expose both gains and regressions after completion.


## Completed corrected benchmark

All 1,000 C predictions were generated independently using the frozen runtime. [Final benchmark evidence](evidence/extras-public-summary.json) and [paired trace comparison](evidence/public-comparison.json) record the following source-aware counts:

| Pipeline | Correct | Wrong | Abstained | Reference PA | Literal PA | Answered precision |
|---|---:|---:|---:|---:|---:|---:|
| V5 | 789 | 115 | 96 | 0.674 | 0.666 | 0.872788 |
| Frozen B | 796 | 118 | 86 | 0.678 | 0.670 | 0.870897 |
| Extras correction C | 799 | 110 | 91 | **0.689** | 0.681 | **0.878988** |

C gains **15 net points (+1.5 PA percentage points)** over V5, and **11 net points** over B. Against B, 20 outcomes improve and 15 worsen: 11 wrong-to-correct, seven wrong-to-abstain and two abstain-to-correct, offset by five correct-to-wrong, five correct-to-abstain and five abstain-to-wrong. Against V5, 31 improve and 19 worsen. This is a single fresh decoding run per variant on a reference that guided diagnosis; it is not unseen validation or a new official leaderboard result. The original B promotion gate stays recorded; C is explicitly a benchmark-only variant with no invented DEV/confirmation evidence.

The six audited financial cases were all wrong in B. Fresh C produces **five correct and one abstention**, contributing +11 net points; other changes cancel in aggregate against B. All 12 saved correct-tool plans still execute correctly under C. [The remaining case diagnosis](evidence/extras-behavior-summary.json) shows the abstention uses a goods-revenue item lookup for shipping fees in four plans, with two token cutoffs across six planner calls; it never selects the available dedicated shipping measure. The source calculation is corrected, while fresh tool selection remains imperfect.

All 1,000 first-initial-prompt hashes are comparable. B-to-C changes 76: 57 in the corrected business and 19 elsewhere. For those other 19, system text, business profile, examples and task are unchanged; 13 only reorder name candidates and six change candidate selection/content. The grounder reads unordered distinct raw values and has no final name tie-breaker for equal scores. This establishes a reproducibility gap and prevents attributing every changed prediction to invoice deduplication. The 14-business source audit separately proves exact order/line conservation and precisely the intended 55 extra-row removals.

C uses **2,737,040 planner completion tokens**, versus B 2,775,398 and V5 3,443,619: **20.52% fewer than V5**. Planner calls are 2,429 / 2,433 / 2,706 and repairs 393 / 389 / 568. Every counted planner call has known completion usage; all arms have zero call errors. These totals exclude source-preparation calls. They are observed planner token/call savings across bundles, not an isolated speed, dollar-cost or deduplication effect. Earlier same-saved-control replay isolates the quorum efficiency mechanism; fresh changes also include different prompts and decoding.

Remaining limitations are substantial: **110 wrong and 91 abstained** in C. Its 31 reference-unanswerable questions yield one correct, 11 wrong and 19 abstentions. Fifty-eight of 91 abstentions cooccur with a token cutoff; that is not proof that raising the budget recovers them. Priority follow-ups are evidence-backed absence requests, correct shipping/other auxiliary tool routing, deterministic candidate ranking, and separately controlled cutoff recovery. The earlier compact/combined regressions remain evidence against adopting those bundles wholesale.

The validated C prediction SHA256 is `12a5b37d92759ac9d9e73aae1b266d6fbcd4fce43c65dee949412bff627228b8`. Exact copies are in ignored `submissions/rework_v6_extras/submission.jsonl` in the isolated worktree, and `submissions/pipeline_benchmark_5a73e154/v6_extras_12a5b37d9275.jsonl` in the original local checkout. Local source-aware evaluation independently reproduces **0.689**. These are pipeline benchmark artifacts; the owner's maximum-score submission remains the evaluation reference.

The native public checkpoint is `63e389e7f6fa0b15421594e49c23a424d4f37f7d`. Final metrics, diagnostics, provenance and receipts were uploaded and downloaded/hash-verified in the private [final archive receipt](evidence/extras-final-backup.json), revision `62a5f8e369aa543fbfde6ce93f385e88988a383c` (18 files). The separate all-business conservation checkpoint is `be5211229e2e9274cbdf21da7fee95f4066ae9dd`. The live notebook shows all three scores, updated progress and validated prediction downloads; the watcher continues tracking future completed studies in the same output root. Reference answers and aliases remain evaluator-only.
