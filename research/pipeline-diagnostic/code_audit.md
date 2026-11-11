# Structured plan pipeline: code diagnostic

Audit date: 2026-11-09. Checkout inspected: `1b84cd2` (clean production tree at audit start). Scope: local read-only inspection of `src/plan`, relevant ingestion/client code, tests and project documentation. No remote notebook/model calls; no production edits; no HOLDOUT question-level records or labels inspected. Public rulebook and source capability documentation are contracts, not measured public answer labels.

## Findings that matter most

The architecture sharply limits executable mistakes, but successful execution and two agreeing answers do not establish that the plan answers the question. The selected `tools` preset retains this distinction: syntax, capability, name and SQL checks are active, while intent checks are disabled. Improving public PA requires distinguishing **wrong interpretation**, **unsupported expression**, **missing recorded fact**, **source normalization failure**, and **temporary infrastructure failure**. Collapsing these into a single abstention bucket obscures both precision risks and recoverable coverage.

Three defects were reproduced without a model: incomplete sales facts can pass semantic health checks and produce partial numeric totals; reversed date ranges pass validation and return zero; mixed model-call failure can become a permanent ordinary abstention. Their prevalence in the selected production run is unmeasured here. They should not be claimed as explanations of a particular public wrong answer without DEV/source evidence.

## Metric and evaluation boundaries

`README.md` and `docs/EVALUATION_METRIC.md` specify PA = `(correct - wrong) / N`, with abstention worth zero. For an added answer with correctness probability `p`, expected incremental score is `2p - 1`; the break-even point is 0.5. At coverage `c` and answered precision `p`, PA = `c(2p - 1)`. Wrong→correct gains two points; wrong→abstain and abstain→correct each gain one. The DEV ≥0.90 precision gate is an operational release criterion, not the PA-optimal per-question threshold.

The latest completed result belongs to `docs/REWORK_V4.md`: DEV tools 1,851 C / 15 W / 31 A, PA 0.96784; aggregate HOLDOUT 955 C / 56 W / 92 A, PA 0.81505. The public 0.66100 score is owner reported; public question-level truth is unavailable. `docs/DEVELOPER_GUIDE.md:11` still describes the older v3 status and should not be used as the current score source.

The split is business separated but also strongly shifted by industry. `src/plan/splits.json:29` puts all six pharmacy businesses in the industry definition, and `src/plan/splits.json:71` places all six in HOLDOUT; DEV has zero pharmacies. Bakery and invoice-only businesses have no HOLDOUT representatives. This is a demonstrable evaluation coverage limit, not label leakage or proof that pharmacy caused the observed gap.

The 238 rows in `src/plan/examples.jsonl` all come from the 20 DEV businesses and none from HOLDOUT. `src/plan/examples.py:62` excludes the current business but permits examples from other evaluated DEV businesses. This avoids direct same-business retrieval; it does not make full-DEV preset selection a fresh unseen-business estimate. For future comparisons, freeze discovery/calibration/evaluation businesses and restrict the *entire* selectable example pool to discovery businesses (`PlanConfig.allowed_example_businesses`, `src/plan/experiments.py:23`). Preserve the existing HOLDOUT and public constraints: no question-level HOLDOUT tuning, no threshold/example/tool selection from public answers or leaderboard feedback. Use HOLDOUT aggregate confirmation only after the treatment is fixed.

## Reproduced defects

### 1. Incomplete base sales facts fail open

**Classification:** proven correctness/precision defect on synthetic inputs; production incidence unknown.

Root causes:

- `src/plan/semantic.py:1106`: `dated_orders` succeeds whenever at least one order has a date. Undated orders are removed before the calendar-bound check at line 1108. A failed parse therefore remains compatible with semantic status `ok`.
- `src/plan/semantic.py:1112`: line arithmetic only considers rows with all three of quantity, unit price and amount; fewer than 20 complete rows skip the check. This is reasonable as an arithmetic heuristic, but there is no independent completeness check for the fields a query needs.
- `src/plan/semantic.py:1120`: order reconciliation is skipped when no header goods total exists. It cannot protect ledger-only sales with missing amounts.
- `src/plan/semantic.py:1175`: revenue/order-count/average capability is enabled unconditionally. Quantity availability at line 1180 needs only one non-null base quantity.
- `src/plan/compiler.py:520`: SQL date predicates silently exclude null dates. `src/plan/compiler.py:528` sums nullable amounts without checking completeness. The quantity expression at line 553 rejects known quantity with unknown conversion, but not a missing quantity itself. SQL SUM ignores those missing values.
- `src/plan/compiler.py:291` checks sale-line cost completeness for gross profit but does not check quantity or amount completeness; a nullable `amount - qty * cost` has the same partial-sum risk. The extended net-profit path is stricter about quantity (`compiler_relations.py:134`), so the behavior is inconsistent.

Full CSV→canonical source DB→semantic build→engine reproduction: three distinct orders of one item, each amount 15,000 and quantity 1, all within June. Every variant below retains `sem.status == "ok"`.

| Input variant | Revenue answer | Quantity answer | Interpretation |
|---|---:|---:|---|
| Complete control | 45,000 | 3 | Expected control |
| One date is `gibberish` | 30,000 | 2 | One sale vanishes from every dated query |
| One amount is blank | 30,000 | 3 | Partial sum is presented as complete revenue |
| One quantity is blank | 45,000 | 2 | Partial sum is presented as complete quantity |

For incomplete source facts the true total may be unknowable; the defect is asserting a complete numeric result. Repair should preserve raw facts and distinguish parse failure from legitimate missing optional fields. Prefer query-scoped completeness guards: invalid amounts should block affected money scopes, while complete order counts and unrelated periods can still execute. A global rejection of every business with any optional null would unnecessarily reduce coverage.

Validation needed: synthetic missing/invalid date, amount and quantity fixtures; selected DEV source incidence; executor replay with wrong→abstain/correct and correct→abstain transitions; fresh inference if the profile changes. Do not impute missing sales values merely to restore the previous score.

### 2. Reversed date ranges return a valid zero

**Classification:** proven validation/execution defect; occurrence in model plans unknown.

`src/plan/schema.py:83` checks period kind and required keys only. `src/plan/periods.py:56` resolves a range without ordering its endpoints. `src/plan/engine.py:71` checks whether the range lies wholly outside business coverage but does not reject a reversed range that overlaps the coverage envelope. `src/plan/compiler.py:520` then generates mutually exclusive upper/lower date predicates and `SUM` is coalesced to zero.

Reproduction on the complete control business:

```json
{"type":"number","measure":"revenue","period":{"kind":"range","from":"2026-06-30","to":"2026-06-01"}}
```

Both `validate` and `evaluate` accept this; output is `{"type":"number","answer":0}`. The intended behavior is a repairable invalid period, not a plausible zero. Trend plans already reject reversed resolved ranges at `src/plan/engine.py:355`; ordinary leaves need the same invariant. The same validator accepts `last_n_days.n = 0`, which may be mislabeled as data-backed unanswerable downstream. Check positive integer N, month/quarter domains, real dates and nonempty resolved ranges consistently, including comparison periods.

Validation needed: ordinary scalar/grouped leaves and both comparison sides; malformed periods must reach the bounded repair path, while valid zero-sales days and valid partial-month windows remain valid.

### 3. Mixed infrastructure failures are sticky abstentions

**Classification:** reproduced operational/coverage defect; scope is narrower than all model outages.

`src/plan/pipeline.py:191` exits a sample on a model-call error. `src/plan/submit.py:147` upgrades a question to retryable `solve_failed` only if **all** samples are `llm_error`; `src/plan/submit.py:95` likewise resumes only the all-error case unless already explicitly retryable. A record with one valid answer, one model-call error and one unsupported sample becomes `no_agreement`, then `pending(...)` returns no questions. The infrastructure loss cannot be recovered by normal resume. `src/plan/eval.py:60` counts only `solve_failed`, so a mixed-error abstention does not count as a failed solve in DEV validation.

This does not mean an agreeing answer must be discarded whenever another call fails. The important recovery target is a question that lacks sufficient evidence specifically because a scheduled sample never completed. Preserve completed samples and their seeds, retry only failed slots with bounded backoff, and make sample-level incomplete execution visible separately from semantic abstention. The client already performs two HTTP-level retries (`src/agent/llm.py:26`); extra retries need measured elapsed-time limits.

Validation needed: mixed timeout/valid/unsupported cases, resume without duplicated successful samples, identical seeded settings, complete attempt/token accounting, and official-wall-clock budget impact.

The runnable evidence is [code_repros.py](code_repros.py); [code_repros.json](code_repros.json) contains the recorded outputs. It uses synthetic scratch files and no model or hidden evaluation examples.

## Verified architecture limitations, not newly proven bugs

| Limit | Code evidence | Effect and next validation |
|---|---|---|
| Agreement is agreement on answers, not on meaning | `src/plan/vote.py:4`, `src/plan/vote.py:12`; selected preset `src/plan/experiments.py:14` | Two samples can agree on the same wrong measure/period/name role or the same erroneous semantic cache. Voting shares the model, prompt, examples and executor. Calibrate using business-separated DEV transitions; do not call it independent evidence of correctness. |
| Current deterministic intent checking knows only conservatively established entities | `src/plan/intent.py:105`, `src/plan/intent.py:159`; other fields start unknown at line 21 | Enabling the existing flag does not establish measure/unit/period/output intent. Entity checks detect a wrong role for a reused literal but do not reject an entity omitted from the plan or an extra unsupported filter (`intent.py:203`). Model-origin non-entity findings are intentionally not enforced (`pipeline.py:222`). The combined planner preset underperformed tools; isolate changes before enabling them. |
| Unsupported output ends the sample immediately | `src/plan/pipeline.py:212`, tests `test_plan_pipeline.py:61` | True DSL gaps and premature planner surrender look alike. First bucket by missing capability versus a feasible plan using the existing DSL. A specialized bounded re-plan can recover the latter only if validated on untouched DEV businesses. |
| A single correct candidate cannot win | `src/plan/vote.py:24` | One answer plus two failures, or three distinct answers, always abstains. This is a deliberate precision tradeoff. Measure candidate-correct coverage and selector regret, then calibrate any singleton policy by business and failure type. Simply removing the vote is not justified. |
| A normalization failure blocks every question in the business | `src/plan/pipeline.py:153`, `src/plan/submit.py:62` | Protects precision but turns shared-source problems into whole-business abstention. Optional relation failures are already scoped (`compiler.py:84`, `semantic.py:1436`). Preserve that pattern when adding completeness guards. |
| Successful global health checks do not trigger metadata role recovery | `src/plan/semantic.py:1392` | Optional role omissions or a plausible wrong mapping can survive when revenue/arithmetic checks pass, later causing false missing-capability or unanswerable conclusions. Add declared-role/source coverage diagnostics rather than asking the model to remap every healthy business. |
| Faithful customer loyalty remains unsupported | `src/plan/compiler_relations.py:102`, `src/plan/rules.py:133` | `active_days` permits staff/time scopes only. The public rulebook explicitly defines customer loyalty as distinct purchasing days (`data/public_test/rulebook.md:51`), but the current tool cannot group by customer and uses all orders for staff working days. Implement a separate counted-purchase-day contract rather than widening staff semantics unchanged. |
| Member registration and cash-by-shift are unimplemented | `schema.py:10` reserves names; `compiler_relations.py:10` has no templates; `semantic_relations.py:19` no member/cash ledger | `new_members` and `cash_in` do not become executable from a perfect plan. Add only after source-ledger and rule contracts are established. They currently have no direct DEV industry coverage for the new public-only sectors. |
| One grouping and one measure per table | `schema.py:157`, `engine.py:267` | Ordered scalar lists are supported, but a requested table with multiple measures cannot be represented faithfully. Additional dimensions, joins, arithmetic and grouped trend/gt/pct_vs are also intentionally bounded. Extend by observed held-out DEV need, not by giving the model arbitrary SQL. |
| Exact grounded identity is required | `src/plan/names.py:51`, `src/plan/names.py:58` | Accent folding works for ordinary names; attributes intentionally preserve exact combinations. Abbreviations not in catalogue aliases, ambiguity and unsupported names can consume every repair and abstain. Preserve code/alias uniqueness; do not substitute fuzzy matches without calibrated evidence. |
| Unanswerable is an attempted answer | `pipeline.py:229`, `engine.py:405`, `vote.py:12` | Source-backed absence may score +1, but false absence after a mapping failure can score -1. Keep this distinct from unsupported/abstain. Measure its DEV precision by cause, not just the overall precision gate. |

The frozen rulebook-hash contract (`src/plan/rules.py:177`) deliberately blocks unknown or changed semantics. This is a portability boundary: a private rule change can disable affected measures or even every measure for a changed global convention. Automatically allowing an unreviewed rule would trade predictable abstention for unvalidated answers. Preflight changed references and add explicit reviewed contracts.

## Performance and run integrity

The model-call budget dominates the architecture: three samples, up to two repairs per sample, at most **nine application-level planning calls** per question before optional intent extraction. Defaults are thinking on and 4,096 max tokens (`pipeline.py:30`), with sequential samples per question (`pipeline.py:279`). Two agreeing first samples stop the third (`pipeline.py:281`). The selected tools preset retains legacy cutoff recovery, so a cutoff is appended to the growing conversation and another thinking call is attempted (`pipeline.py:269`). This can repeat a long failed trajectory. Short fresh recovery already exists but its bundled preset lost DEV PA; test recovery alone on a predeclared DEV cutoff cohort and full DEV validation before adopting it.

Six hours means end-to-end elapsed time: model startup, data extraction/normalization/metadata repair, all planning and HTTP retries, SQL, logs and export. The saved question latency and aggregate sum of parallel question latencies do not prove compliance on 2×RTX 5090. `src/agent/llm.py:22` has a 600-second request timeout with two internal retries; application call counts understate actual HTTP attempts and latency tails. Profile model throughput, prompt/completion tokens, cutoff fraction, p50/p95/p99 latency and startup/preparation/export on the official hardware with offline assets.

Every SQL/probe opens and closes a new DuckDB connection and starts a timer (`src/plan/compiler.py:586`). An isolated local synthetic 3-row benchmark, 50 repeats per condition, measured fresh-connection query median **26.240 ms** / p95 **30.427 ms**, versus a persistent read connection **0.711 ms** / p95 **0.954 ms**; ordinary monthly revenue evaluation was median **27.660 ms**. These are CPU microbenchmarks, not GPU throughput or a production speedup claim. A per-question/session connection can eliminate repeated startup across availability/profit/debt/label probes, but should rank below demonstrated LLM waste unless actual traces show material executor time. Do not share one mutable connection across worker threads without isolation and timeout tests.

Run identity is substantially stronger than historical versions: content hashes cover source files, question hashes, all relevant `src` implementation files, examples, config, model service/revision information and some runtime settings (`run_identity.py:27`); resume checks both run and question identity (`submit.py:80`). DEV validation recomputes PA/coverage/precision and enforces business/question completeness (`run_identity.py:73`). These are useful existing protections and should be preserved.

Remaining identity limits: runtime hashing includes workers and only three environment variables (`run_identity.py:55`), not installed pandas/DuckDB/vLLM/CUDA versions, actual GPU hardware or all generation-serving defaults; dependency/launcher files outside `src` are absent from implementation hashes. External service metadata alone cannot prove the actual weights revision. Derived semantic/metadata artifacts are not hashed into the run identity; metadata fallback can involve model calls (`semantic.py:1393`). These are auditability/reproducibility limits, not proof of a current stale-cache error. Record effective runtime and prepared-artifact hashes without invalidating unrelated source caches unnecessarily.

## Ranked opportunities

Ranking is by expected precision/coverage benefit and evidence strength; exact PA deltas are intentionally not invented.

1. **Make base-field completeness and period validity fail safely.** Strongest reproduced precision issues; likely small implementation scope. Measure incidence first and scope guards to affected measures/queries. Validation: failing synthetic cases, executor-only DEV replay, then fresh inference if profiles change.
2. **Separate abstention reasons and recover incomplete model calls.** Direct potential coverage recovery without changing arithmetic or guessing unsupported operations. Retain sample-level statuses, final pre-vote reason, capabilities, cutoff/repair error, and whether the needed operation was actually executable. Validation: deterministic mixed-error resume tests and complete request accounting.
3. **Test semantic interpretation changes as isolated arms.** Wrong-but-executable plans remain outside the strongest guards. Start from DEV error classes with minimal-pair checks for measure, period/base period, output and role; keep uncertain evidence unknown. Compare each treatment separately against tools on frozen business partitions. The existing bundled planner loss argues against blindly enabling every available planner option.
4. **Close narrow DSL gaps with source-backed contracts.** Customer purchase-day loyalty is a precise documented missing operation. Member registration, cash-by-shift and multi-measure tables need their own sources/grain semantics. Prioritize by safe DEV/synthetic contract coverage and aggregate demand, without inspecting held-out questions for tuning.
5. **Calibrate abstention/selection after semantic correctness.** Use candidate-correct coverage, selector regret and failure classes to determine whether any singleton/disagreement subclass reliably exceeds the PA break-even point. Preserve an untouched DEV evaluation partition. Agreement has correlated errors; its frequency is not a calibrated probability.
6. **Reduce measured inference waste, then executor overhead.** Isolate short cutoff recovery, compact prompt changes or different thinking budgets before changing voting. Require paired PA and actual calls/tokens/wall time. Persistent read connections and repeated-plan result caching are lower-risk engineering candidates only after profiling confirms their payoff.
7. **Complete runtime/identity evidence and target-hardware validation.** Required for a defensible reproducible submission, even if it does not increase offline PA. Record software versions, served model settings, preparation artifacts and end-to-end elapsed time.

## Verification performed

Existing tests run unchanged:

```text
.venv/bin/python -m pytest tests/test_plan_compiler.py tests/test_plan_pipeline.py tests/test_plan_identity.py tests/test_plan_eval.py tests/test_plan_vote.py -q
106 passed in 6.86s

.venv/bin/python -m pytest tests/test_plan_periods.py tests/test_plan_schema.py tests/test_plan_engine.py tests/test_plan_capabilities.py -q
174 passed, 1 warning in 45.36s
```

The warning is Python's existing multi-threaded `fork()` deprecation in the invoice-only source fixture. Passing tests establish existing regression coverage; they do not negate the new synthetic counterexamples. The standalone reproduction exercises the real ingestion/semantic/compiler path and records assertions for all three issues. No full-suite or fresh-model inference was run in this audit; no measured production/public incidence is claimed for the newly reproduced defects.
