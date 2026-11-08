# Rework v3: diagnostic and performance priorities

What this repo does: Gemma converts Vietnamese business questions into a JSON analytics plan. A fixed compiler runs the plan against normalized DuckDB tables; two agreeing samples decide whether to submit a typed answer. This audit assumes the current offline batch workload with 32 concurrent workers.

**Recommendation:** repair source preparation and field binding first, then add specific semantic relations and improve intent preservation. Keep Gemma4-12B, the bounded JSON language, code-owned queries, and the current agreement vote as the experimental control. Both tools and planning need work; there is direct evidence that some apparent tool gaps are existing data becoming invisible.

Reviewed 2026-11-08 against `main` at `418ce8a609494fcabe5ad5e370128fbdc4f17c7e`. This diagnostic changes documentation and isolated research artifacts only. It does not change production code, raw data, model weights, or submissions, and does not run model inference. Public traces establish demand and execution behavior, never individual correctness. HOLDOUT inspection remains aggregate-only.

## Measured state and provenance

Results are pinned to Hugging Face artifact revision `cfa153b84bbe89965a6dafc85112d28eb7360e29` in `pineapplechoco/zaic26-molab-plan`. The pulled public submission byte-matches the local v3 file, SHA256 `a08744c8e8425868509cafccb041a10c2e7b769bf257e5e73bc9c02fb742c43a`. All 43 implementation-file hashes and the example-pool hash match this checkout. Five source filenames differ in text encoding despite matching file contents; finding 2 explains why this matters.

| Run / evaluated scope | Correct | Wrong | Abstained | PA | Answered precision |
|---|---:|---:|---:|---:|---:|
| Public v2, owner-reported score | 642* | 109* | 249 | 0.533000 | 85.49%* |
| Public v3, owner-reported score | 706* | 114* | 180 | **0.592000** | 86.10%* |
| Historical unversioned DEV, 1,897 questions | 1715 | 45 | 137 | 0.880337 | 97.44% |
| Historical `4:11` DEV, 1,897 questions | 1707 | 47 | 143 | 0.875066 | 97.32% |
| Current `6:15` DEV, 1,897 questions | 1567 | 24 | 306 | **0.813390** | 98.49% |
| Current HOLDOUT, aggregate only, 1,103 questions | 688 | 27 | 388 | 0.599275 | 96.22% |

*Public C/W totals are inferred from the exact reported PA, attempted count, and `PA=(C-W)/N`; no public gold is available. V3 adds 64 correct and five wrong overall under that inference. It attempts 820 questions, including 13 typed `unanswerable` answers. Those 13 are scored predictions, not abstentions.*

The DEV log is append-only: 5,573 rows contain 1,897 unversioned, 1,897 `4:11`, and 1,779 current records. Only the current run ID `41115aacd5135d1272bfe0075f1f9ee1c93ebafa66c56e8fbff3f354a83e56d0` is used for current scores. The earlier 1,715/45/137 baseline must not be described as the exact `4:11` generation.

Current DEV has **188 recorded abstentions plus 118 missing records**, all missing records belonging to `biz_128`. All 119 questions for `biz_103` have recorded normalization failures. Together these two businesses account for **237 of 306 abstentions, 77.45%**. On the other 1,660 DEV questions, current results are 1,567C/24W/69A versus `4:11` 1,485C/45W/130A: +103 net points. This selected-subset comparison explains the concentrated regression; it does not replace full DEV PA.

The uploaded server identifies vLLM **0.33.0**, BF16, **TP=1**, context 32,768, and the `gemma4` reasoning parser. Model/tokenizer revision is `43c9d014b231474fa7212dbb48a762566c2b255d`. Planning used thinking, 4,096 output tokens, two repair attempts, two examples, and up to three samples with early agreement stopping. Actual runtime settings take precedence over launcher defaults when interpreting this run.

## Must fix

### 1. Dotted monthly sheets fail preparation for two DEV businesses

**What this is:** [`data_layer.py`](../src/agent/data_layer.py#L29) recognizes monthly sheet names before combining compatible schemas within a workbook. The separator pattern accepts spaces, underscores, slashes, and hyphens, but rejects dots.

**Problem:** `04.2025` and `2025.04` are rejected. Sixteen monthly sales sheets for `biz_103` and 18 header sheets for `biz_128` remain separate sources, triggering semantic source-coverage failures. The first business produces 119 `norm_fail` records; the second has 118 missing records, with the metadata exception path in finding 3 providing a reproduced explanation for how it can disappear.

**Fix:** accept dotted month/year names while retaining the same-workbook, matching-schema conditions and `_sheet` provenance. Build every business before inference and require unexpected source-coverage failures to be resolved or explicitly reported. Bump the canonical/semantic cache versions when implementing the fix.

**If skipped:** an entire business can abstain before any question plan or new tool is tried.

An isolated experiment changed only the regex in process and rebuilt into a separate research directory:

| Business | Semantic status after isolated change | Orders | Lines | Historical frozen-plan replay C/W/A |
|---|---|---:|---:|---:|
| biz_103 | ok; all reported checks pass | 18,133 | 45,534 | 112 / 1 / 6 |
| biz_128 | ok; all reported checks pass | 26,505 | 98,507 | 111 / 1 / 6 |

The combined **223C/2W/12A** replays previously successful, unversioned sample plans through the repaired data and current vote. It proves useful execution is restored. It is **not fresh inference, a repaired end-to-end DEV score, or a public-score prediction**. Existing failed/unsupported plans were not regenerated.

### 2. Filename encoding drops recorded roles and creates false unanswerables

**What this is:** [`roles._descs`](../src/plan/roles.py#L234) binds README column descriptions using exact source filenames or numeric filename templates. Several filenames on the GPU artifact are mojibake, such as `Danh s├ích h├áng h├│a.xlsx` instead of `Danh sách hàng hóa.xlsx`.

**Problem:** holding file bytes, README, and columns fixed, substituting the recorded garbled filename removes item-group roles for `biz_112`, `biz_118`, and `biz_130`, and delivery date/batch/quantity/vehicle roles for `biz_118`. Six accepted DEV delivery answers consequently say the shop does not record deliveries. The exact same six saved plans return the correct numeric answers on the correctly bound local cache.

**Fix:** preserve Unicode names during extraction, record original and extracted path identities, and bind declared files through an explicit verified mapping with collision checks. Fail visibly when a declared ledger cannot be matched; do not compensate with unconstrained fuzzy matches. Include bound roles and source identity in semantic provenance, then rebuild affected caches.

**If skipped:** correct plans execute against incomplete capabilities, and agreement accepts the same false missing-data claim.

The replayed delivery answers are 290, 946, 983, 985, 1,015, and 737, all correct under the official DEV scorer; the local semantic cache records 18,061 batches. Separately, 36 current DEV questions encounter the exact missing-item-group error: 2C/2W/32A. Two wrong repairs replace a group with one item. This is evidence of the binding problem's scope, not a claim that all 32 abstentions will become correct after rebinding.

### 3. Metadata overflow can remove a business, and the gate accepts lost coverage

**What this is:** [`metadata.py`](../src/agent/metadata.py#L518) puts the complete schema profile, README, and value overlaps in a fallback prompt. An exception from its first model call bypasses the second attempt and failed-record serialization. [`prepare`](../src/plan/submit.py#L62) removes that business; [`eval.py`](../src/plan/eval.py#L27) discards the failed-reason map and later counts missing answers.

**Problem:** the reconstructed `biz_128` prompt already contains **34,065 tokens**, using the pinned tokenizer with overlap evidence reduced to `(none)`, before chat wrapping; server context is 32,768. This is expected to fail without truncation. DEV's existing gate checks matching identity and answered precision, so 98.49% precision passes despite 306 abstentions, including 118 missing records.

**Fix:** resolve deterministic sheet grouping before metadata fallback; summarize repeated schema families, count the rendered request with the served tokenizer/template, and reserve output space. Persist preparation errors and a terminal record for every expected question. Add preparation completeness and per-business regression checks alongside precision and PA in the validation artifact.

**If skipped:** a high precision figure conceals missing businesses, and the next GPU run may spend time on an invalid preparation state.

The smaller `biz_103` reconstructed prompt has 24,219 input tokens. **Input plus requested 16,000 output is not proof of HTTP 400:** official vLLM 0.33 code clamps output to remaining context, at most 8,549 here before additional overhead. Input alone above context is the relevant rejection. Two HTTP 400 events occur in the saved server log, but their response bodies/request identities are absent; exact historical attribution to `biz_128` remains an inference. The context failure and exception propagation were independently reproduced/checked against the [tagged vLLM token limits](https://github.com/vllm-project/vllm/blob/v0.33.0/vllm/renderers/params.py#L224) and [output-budget utility](https://github.com/vllm-project/vllm/blob/v0.33.0/vllm/entrypoints/serve/utils/api_utils.py#L234).

### 4. Valid, agreeing plans can still lose the question's intent

**What this is:** schema validation checks the JSON plan, execution checks the selected calculation, and voting checks answer equality. None independently establishes that the plan preserves the requested calculation.

**Problem:** all 24 accepted wrong DEV answers fit these disjoint primary categories:

| Error | Questions | Concrete behavior |
|---|---:|---|
| Missing delivery evidence | 6 | Correct batch-count plans become false unanswerables |
| Output shape | 7 | Ordered amount lists become tables; requested totals become item tables |
| Omitted unit | 3 | A quantity requested in cups includes other units |
| Period interpretation | 3 | Price-change boundary starts D+1; last lunar Tet becomes preceding interval |
| Repaired role substitution | 3 | Item-group becomes item; staff becomes item |
| Wrong measure | 2 | Quantity change or bill count becomes revenue |

**Fix:** attach an evidence-bearing intent contract for measure, entity role, period, unit, grouping, and output shape. Use deterministic checks for clear contradictions, preserve unknown interpretations, and route unresolved cases to one bounded independent check or targeted repair. Teach list/top-k shapes with verified examples from separate DEV discovery businesses.

**If skipped:** more repeated samples can reinforce a shared wrong interpretation; successful execution provides no new corrective signal.

Do not reject all repaired plans: offline rejection of every repaired sample loses 65 correct answers and saves only five wrong answers. Rejecting all measure/role changes also lowers PA, losing 14 correct while saving three wrong. Repairs can legitimately correct an earlier mistake; checks must establish a specific contradiction with question evidence.

## Should fix

### 5. Cutoff recovery repeats the same budget without resolving the blocker

**What this is:** [`pipeline.py`](../src/plan/pipeline.py#L93) treats a length finish as a failed attempt and retries at the same 4,096-token cap. It appends returned final content and an error message; the separate reasoning channel is not appended and final content may be empty.

**Problem:** public traces contain **447 cutoff events across 153 questions**, including **391 events across 122 of the 180 abstentions**. Within abstentions, 117 samples cut off repeatedly and 21 cut off on all three calls. Cutoff overlaps tool and binding failures: 82 of those 122 questions request missing relations/operators, 33 involve existing primitives/planning/binding, and seven hit an information boundary.

**Fix:** test a fresh nonthinking, 1,024-token JSON retry after an actual length finish, replacing one existing repair slot. Compare it with a fresh thinking 8,192-token retry only when context permits. Reconstruct the original request, retain the source and intent evidence, and record per-attempt tokens, finish reason, mode, and cost.

**If skipped:** repeated incomplete responses consume budget without demonstrating higher PA.

The 122 are **not 122 recoverable answers**. Only two abstentions have cutoff as the sole logged error and no explicit unsupported plan anywhere; one still requires debt-age semantics and the other produces incompatible temporal interpretations. DEV similarly has 182 cutoff events across 76 questions, ending 22C/2W/52A; 28 of those 52 abstentions already lack item-group binding.

### 6. Some requested relations never reach the executable schema

**What this is:** source-role recognition is broader than the canonical semantic tables and compiler. Recognizing a prescription, vehicle, brand, or expiry column does not make it queryable.

**Problem:** the 180 public abstentions classify structurally as **115 needing an unexposed relation/operator, 50 involving existing capabilities/planning/source binding, and 15 reaching absent or subjective information**. The last group includes one request for source hours that are unavailable, even though hour grouping is implemented. These are reviewed intent categories, not causal attribution or expected score gains; several failures overlap in the traces.

**Fix:** implement a few reusable, typed relations in the deterministic engine, with source provenance, declared availability, rule dependencies, and synthetic acceptance cases. Prioritize source binding before adding duplicate operators.

**If skipped:** prompt changes cannot express calculations or filters that the executor lacks.

Recommended capability batches, ordered by reuse and evidence:

| Batch | Minimal addition | Public primary demand; not recoveries | Important invariant |
|---|---|---:|---|
| Source binding | Reconcile declared/bound/readable/populated roles; item/customer groups and payment tables | 21 group + 11 payment-replay cases | Missing binding must not claim the source never recorded data |
| Debt | Expose existing computed debt age as a filter/bucket; due-date predicate and dated payment replay | 11 age + 6 due-date cases | As-of date, partial payments, outstanding versus overdue debt |
| Catalogue | Fixed item attributes for prescription, ingredient, brand, size, model line | 16 drug + 10 catalogue cases | Blank/false distinctions; ingredient combinations; exact entity keys |
| Invoice extras | Separate signed shipping/voucher/points relation | 7 cases | Retain rows discarded from goods, without changing goods revenue |
| Repair | Ticket-to-job/vehicle relation, warranty state, staff rate | 8 ticket/job/vehicle + 4 commission cases | One ticket's money must not multiply across jobs |
| Phone | Instalment schedule/payments, IMEI warranty events, trade-in offsets | 12 instalment + 6 warranty + 3 trade-in cases | Separate due dates, payments, device identity, and order-level offsets |
| Later primitives | Lot/expiry, price-change event, cross-measure difference, grouped delivery threshold, expense-backed net profit | 8 + 5 + 4 + 3 + 2 cases | Event/lot/order grain and rule authorization remain explicit |

These rows cover selected categories, not all 180. The [full public audit](../outputs/research/rework_v3-2026-11-08/public/report.md) contains every disjoint category, all 13 typed-unanswerable execution explanations, and 16 proposed generic acceptance contracts. A zero-query availability rejection is not proof that raw sources lack the requested fact. Public pharmacy demand must be validated with synthetic fixtures: pharmacy training businesses are HOLDOUT and remain untouched.

Keep `unit_price` disabled for public under the current rule guard: the required rule row is absent. Public price-change discovery needs a separately authorized history/event capability; enabling the train-only measure is not a substitute.

### 7. Candidate repetition and broad acceptance changes have weak measured upside

**What this is:** current early stopping accepts two agreeing typed answers; otherwise a third sample may resolve disagreement. All samples retrieve the same two examples through masked lexical similarity.

**Problem:** only six of 24 wrong accepted DEV answers have a correct alternative among already generated samples; the other 18 do not. Selection cannot choose a correct plan that was never produced.

**Fix:** keep the current vote as control. Test role/output/operation-aware examples and distinct proposal paths at the same sample budget, then measure candidate correctness separately from selection quality. Calibrate any acceptance changes on separate DEV businesses using actual features, not placeholder confidence fields.

**If skipped:** extra copies or looser acceptance can increase wrong answers faster than correct answers.

| Offline policy on all 1,897 DEV IDs | C | W | A | PA |
|---|---:|---:|---:|---:|
| Current agreement | 1567 | 24 | 306 | **0.813390** |
| First valid sample | 1568 | 37 | 292 | 0.807064 |
| Agreement using only first two samples | 1552 | 14 | 331 | 0.810754 |
| Reject all repaired samples | 1502 | 19 | 376 | 0.781761 |
| Gold-assisted best candidate, abstain if none correct | 1579 | 0 | 318 | 0.832367 |

The last row is a **nondeployable oracle** over saved samples, not an upper bound on new data preparation, new tools, or new candidate generation. Missing records remain abstentions. No ungenerated third sample is credited.

## What the new v3 tools actually achieved

DEV cohorts containing `unit_price`, `trend`, and `pct_vs` produce 38/38, 11/11, and 16/16 correct accepted answers respectively. Delivery batches produce nine correct and six wrong, with all six wrong explained by the source-binding reproduction. These selected before/after cohorts are useful diagnostics, not isolated causal ablations. Scalar `gt` has no DEV uptake and no accepted public final plan, so this run supplies no accuracy evidence for it.

The public/DEV precision gap also matters: 86.10% inferred public precision versus 98.49% DEV, with different coverage and business distributions. Excellent DEV execution on a narrow capability cohort cannot establish public generalization. Track C/W/A and per-business PA, rather than optimizing only syntax validity, tool use, precision, or coverage.

## Research-backed experiments worth the GPU time

This review reuses the prior v2 research inventory of 39 papers, eight full readings, and three repository inspections, with targeted official-source verification for the actual serving version. New method checks are not presented as a fresh complete literature review. Transfer proposals below require local ablations.

1. **Constrain final JSON, after a compatibility probe.** Official [vLLM 0.33 structured-output documentation](https://docs.vllm.ai/en/v0.33.0/features/structured_outputs/) and the [Gemma4 recipe](https://docs.vllm.ai/projects/recipes/en/stable/Google/Gemma4.html#structured-outputs-with-thinking) document JSON Schema with thinking. Probe the actual 12B server using the complete nested DSL, including comparisons, periods, lists, and unsupported output; the recipe's family example alone does not validate this full schema. Use `response_format`/`structured_outputs`, align prompts to bare JSON, retain DSL validation, and compare validity and PA separately. [PICARD](https://aclanthology.org/2021.emnlp-main.779/) supports grammar enforcement as a syntax technique; it does not solve wrong intent.
2. **Retrieve examples by intent and structure.** Keep the two-example budget; compare current Jaccard retrieval with role/output/period/operation tags and one relevant contrasting example. [DAIL-SQL](https://vldb.org/pvldb/vol17/p1132-gao.pdf) motivates structure-aware selection and compact context. Existing entity masking and cross-business retrieval already implement part of that idea; adding retrieval again is not a new experiment.
3. **Use discriminating fixtures for semantic contracts.** Small synthetic databases should make omitted units, item-versus-group, ticket-versus-job, period boundaries, and scalar-versus-list plans produce different answers. [Distilled test suites](https://aclanthology.org/2020.emnlp-main.29/) explain why agreement on one database can be accidental. Fixtures validate the compiler; an independent question contract is still needed to select the intended plan.
4. **Improve candidate diversity before adding a general judge.** Compare direct planning, evidence-first planning, and contrasting-example planning within the same three-sample cap. Report whether any candidate is correct and how often the selector misses it. [CHASE-SQL](https://arxiv.org/abs/2410.01943) motivates diverse proposal strategies, but its trained selector is not equivalent to an untrained Gemma self-judge.

Capability-aware prompt compression and cutoff recovery can reduce wasted context; remove irrelevant grammar without hiding genuinely unrecorded requested measures. A short, allowlisted provenance lookup may help ambiguous roles, but first compare putting that same evidence directly in the prompt. A general SQL/Python agent or another model is not required by any finding here.

## Recommended next run sequence

1. **Preparation-only:** implement dotted-sheet recognition, reliable source-name binding, metadata budgeting, and persisted failures. Rebuild all DEV/public semantic artifacts without planning; require source reconciliation and expected-business completeness. Verify the six unchanged delivery plans and generic group/payment cases.
2. **Source-only baseline:** rerun DEV with those fixes and the existing planner, examples, sampling, and vote. Preserve legitimate zeros and source-backed unanswerables. This measures source recovery separately from strategy changes.
3. **Controlled strategy arms:** on fixed business-separated DEV discovery/calibration/evaluation partitions, compare cutoff fallback, constrained JSON, compact tagged retrieval, and intent checks individually. Log per-attempt input/output tokens, mode, finish reason, repair category, calls, and latency. Existing DEV already shaped the planner/example pool; a clean business-generalization claim requires excluding evaluation businesses from example curation and retrieval pools in both control and treatment.
4. **Add capability batches separately:** debt predicates and populated catalogue attributes first, then invoice extras and industry ledgers. Use generic fixtures where DEV coverage is absent. Report unexpected regressions on previously correct questions.
5. **Promote with paired evidence:** compare PA, C/W/A transitions, per-business results, precision, coverage, and measured runtime/token cost. Use business-level resampling for uncertainty. HOLDOUT stays aggregate-only; public scores confirm a frozen candidate rather than tune individual answers.

Under this metric, W→C is worth `2/N`, A→C `1/N`, and A→W costs `1/N`. Recovering coverage helps only when newly accepted correct answers outnumber newly accepted wrong answers. No particular new public PA is justified before these experiments.

## Reproduction and limits

Detailed local evidence is under `outputs/research/rework_v3-2026-11-08/` (ignored generated artifacts):

- [DEV report and all error categories](../outputs/research/rework_v3-2026-11-08/dev/diagnostic.md), with `diagnose.py`, `diagnostic.json`, and all 24 wrong-plan traces.
- [Public report](../outputs/research/rework_v3-2026-11-08/public/report.md), with `audit.py`, `audit.json`, and generic proposed acceptance contracts.
- [Independent context/source validation](../outputs/research/rework_v3-2026-11-08/strategy/independent_context_validation.md), including pinned official vLLM sources and tokenizer checks.
- [Strategy experiment details](../outputs/research/rework_v3-2026-11-08/strategy/strategy_proposal.md) and [primary-source notes](../outputs/research/rework_v3-2026-11-08/strategy/primary_sources.md).
- `source/replay_month_sheets.py` and `source/dotted_month_results.json` for the isolated monthly-sheet experiment.

From the repository root, `.venv/bin/python outputs/research/rework_v3-2026-11-08/dev/diagnose.py` and `.venv/bin/python outputs/research/rework_v3-2026-11-08/public/audit.py` reproduce their assertions and summaries. The monthly-sheet script rebuilds only in its isolated research directory, with no model calls. Downloaded tokenizer vocabulary is not model weights.

**Verdict:** source completeness and provenance are the first fixes; targeted semantic tools and evidence-based intent preservation are the next experiments.

**Not checked:** fresh generation after these proposals, full-schema constrained decoding on the GPU server, target-hardware performance/cold deployment, exact historical HTTP 400 bodies, public per-question correctness, or individual HOLDOUT data/traces. The production test suite was not rerun for this documentation-only diagnostic; its earlier passing result does not establish these unimplemented fixes.
