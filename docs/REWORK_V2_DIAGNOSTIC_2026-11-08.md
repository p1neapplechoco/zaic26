# Rework v2 pipeline diagnosis and improvement plan

What this repo does: Gemma converts a Vietnamese business question into a JSON analytics plan. A fixed compiler executes that plan over normalized DuckDB tables, and an agreement vote decides whether to answer or abstain. This review assumes one offline competition batch with concurrent question processing.

**Verdict:** keep this architecture. Rework v2 is a substantial improvement, but source coverage, shared business semantics and preservation of the question's intent are the next priorities. More samples cannot repair the same wrong data or calculation shared by every sample.

Reviewed 2026-11-08, starting from clean Git `main` at `13cfef6`. `rework_v2` names the submission artifact; it is not the checked-out Git branch. No production code, weights, original documentation or submission files were changed by this diagnostic.

## Measured state

| Metric | Rework | Rework v2 |
|---|---:|---:|
| Rows and unique question IDs | 1,000 | 1,000 |
| Answered, including unanswerable | 584 | 751 |
| Abstained | 416 | 249 |
| Reported public PA | 0.220 | **0.533** |
| Implied correct answers | 402 | **642** |
| Implied wrong answers | 182 | **109** |
| Implied precision among answers | 68.84% | **85.49%** |

The owner supplied v2's leaderboard score in this session; the experiment log records rework's score. Correct/wrong counts follow `C=(answered+PA*N)/2` and `W=answered-C`, assuming those displayed scores are exact. These are aggregate counts, not public per-question labels.

Both artifacts contain exactly the expected public IDs in question order, without duplicates, missing IDs, unexpected IDs or detected answer-schema violations. There are **349 changed predictions**: 206 newly answered, 39 newly abstained and 104 different answers where both runs answered. V2 includes 20 `unanswerable` answers, which are scored predictions rather than abstentions.

Within `submissions/rework_v2/`, only `submission.jsonl` exists. The IDE-listed `submission(1).jsonl` is absent. The on-disk v2 file matches its downloaded counterpart, SHA256 `7a0231a097b599b5b5b4fcd7518ef4211e954073b3a60f01848dea2e65311c32`.

Coverage recovered for dev_005 (70/87), dev_006 (76/111) and dev_012 (42/50). **Dev_014 now abstains on all 63 questions**, including 36 previously answered. That identifies an important investigation boundary, without establishing whether the old answers were correct.

Saved DEV records were independently rescored against `data/train/answers.jsonl`: their embedded references match on all 1,897 IDs. Result: **1,715 correct, 45 wrong, 137 abstained; PA 0.880337; accepted precision 97.44%**. These are historical saved predictions, not fresh inference at the reviewed commit. The documented HOLDOUT result, PA 0.640979 on 1,103 questions, is likewise historical and aggregate-only.

## Current execution path

```mermaid
flowchart LR
    F[Business files and README] --> D[Canonical source DuckDB]
    D --> S[Roles and semantic tables]
    R[Split rulebook] --> V
    S --> P[Profile and exact name candidates]
    Q[Question and as of date] --> G[Gemma JSON plan]
    P --> G
    E[Examples from other DEV businesses] --> G
    G --> V[Validation and bounded repair]
    V --> C[Fixed SQL compiler and typed result]
    C --> A[Two agreeing samples out of three]
    A --> O[Answer or abstain]
```

`predict.sh:25` invokes `src.plan.submit`. The main structured notebook is `notebooks/molab_plan.py`; defaults are three seeded samples, temperature 0.6, thinking enabled, 4,096 tokens and two repairs per sample. This path does not train weights, run the learned encoder or fit the legacy logistic gate.

The 238 example plans cover the 20 DEV businesses and exclude the question's own business during retrieval. All 307 oracle plans are also DEV. No direct HOLDOUT leakage was found in the current structured inference path. DEV is consequently useful for development regression checks; untouched-business evaluation is needed for generalization.

## Must fix

### 1. Mixed workbook sheets and incomplete roles can block an entire business

**What this is:** `src/agent/data_layer.py:149`, `:218` and `src/plan/roles.py:246` determine which sheets and columns become sales data. Dev_014 combines a catalog sheet with 15 monthly sales sheets, and its README defines repeated `STT` as an order identifier.

**Problem:** Fresh preparation with `llm=None` produces `norm_fail` and zero orders: bare date/item/customer/price columns remain unresolved and `STT` is treated as a line sequence. Correcting these roles only in memory still fails because the monthly sheets remain 15 competing sales sources (`semantic.py:648`).

**Fix:** Union compatible monthly sales schemas within each workbook while preserving source/sheet provenance; resolve short column names and order grouping from table context and README conventions. Keep the existing guard against genuinely competing, unrelated sales sources.

**If skipped:** Entire valid ledgers remain unavailable. This is a reproduced current-executor limitation; absent v2 traces prevent attributing all 63 saved abstentions to this exact path.

### 2. Accent folding mistakes a repair note for a return

**What this is:** `src/agent/canonical.py:193` and `src/plan/semantic.py:676` infer order status from free-text notes when a status column is absent.

**Problem:** `map_status("kiểm tra lại tuần sau")` returns `returned`. Accent folding makes an innocent inspection note match `tra lai`; the current dev_012 semantic cache drops **50 tickets worth 10,739,500**, reducing revenue from 1,301,809,500 to 1,291,070,000 and ticket count from 6,060 to 6,010.

**Fix:** Recognize unambiguous status phrases in notes and preserve information needed to distinguish `tra` from `trả`. Add synthetic regression cases for inspection notes, actual returns, cancellations and payment notes.

**If skipped:** Revenue and ticket counts are wrong before planning starts, and unanimous samples can submit the same wrong result.

### 3. Repair averages and rule guards omit the industry exception

**What this is:** `src/plan/engine.py:89` computes average order value as revenue divided by ordinary order count. Public rulebook line 115 requires repair-ticket averages to divide by **paid tickets**, excluding warranty visits.

**Problem:** Dev_012 has 164 free warranty tickets. The current all-data average is **214,820**, versus **220,795** from source revenue divided by 5,896 paid tickets; this discrepancy combines the denominator error with finding 2. `rules.py:89` tracks general averaging rows but omits the applicable repair exception.

**Fix:** Carry the ledger's averaging policy into semantic execution and include relevant industry rules in dependency guards. Test ticket count and average separately because the former includes warranty visits.

**If skipped:** A healthy-looking business can pass checks while its averages systematically violate the rulebook.

### 4. Gross profit invents a sale-time cost from the catalog

**What this is:** `src/plan/compiler.py:227` checks costs for selected sale lines.

**Problem:** Lines 231–232 substitute current catalog base cost when sale-line cost is absent. Both supplied rulebooks require cost recorded on each sale line; a temporary catalog-only fixture nevertheless returns profit **58,000**, and `tests/test_plan_engine.py:217` explicitly expects this fallback.

**Fix:** Remove that substitution, distinguish completely absent costs from partially missing selected costs, and update the test to the rulebook contract. Catalog cost remains appropriate for stock valuation, which has a different rule.

**If skipped:** Executable, agreed answers can use the wrong cost basis; the current test protects the incorrect behavior.

### 5. Stock valuation silently skips missing item costs

**What this is:** `src/plan/compiler.py:376` joins stock to catalog costs; line 381 sums positive stock times cost.

**Problem:** SQL ignores NULL products. Removing only milk's cost from a temporary positive-stock fixture returns total value **25,000** and milk-only value **0**, instead of reporting missing information.

**Fix:** Check every selected positive-stock item for a usable cost before summing. Missing costs outside the requested scope should not block a valid answer.

**If skipped:** Incomplete valuations look like precise totals, including false zero values.

### 6. Zero-sale grouping ignores filters and can fail before filling zeros

**What this is:** `src/plan/engine.py:170` fills missing item groups with zeros; line 106 rejects empty grouped results earlier.

**Problem:** A query filtered to `Bánh mì` can return `Cà phê sữa` as a zero-sale item, or count two items where one is eligible. On a covered date with no sales, an unsold-item count errors before zero filling, although the fixture has two eligible catalog items.

**Fix:** Construct the eligible item universe with applicable item restrictions, then fill zeros and apply `having`. Allow an empty aggregate to reach this path while retaining errors for a requested winning row that does not exist.

**If skipped:** Low-sales, zero-sales and threshold questions can produce wrong groups or unnecessary abstentions.

### 7. Resume identity does not identify the complete run

**What this is:** `src/plan/submit.py:18`, `:73` and `:81` accept records by question ID and two code-version integers. Pending work is selected before source preparation.

**Problem:** A temporary saved `q1` record returning `123` is reused after changing that question's text, business and date. Rulebook, raw files, examples, prompt, model revision and planning configuration are also absent from the identity; rebuilding source fingerprints cannot invalidate a question already skipped by resume.

**Fix:** Require a run manifest covering inputs, rulebook, prompt/examples, model/tokenizer, configuration and code versions; reject mismatched records. Verify the active model server as well: `molab_plan.py:237` currently reuses any healthy server under alias `gemma`.

**If skipped:** A run can appear complete while combining predictions generated under different inputs or settings.

### 8. Offline startup remains an outstanding deployment deliverable

**What this is:** `predict.sh:23` requires an already running vLLM server. The structured design explicitly delegates Docker packaging to the owner.

**Problem:** No inspected Dockerfile or cold-start wrapper launches local model weights. Failed model requests can become abstentions while `submit.main` still returns exit code zero; the local entrypoint alone therefore does not demonstrate a runnable offline package.

**Fix:** Complete model/server startup and readiness, identify the served artifact, fail visibly on a globally unavailable model service, and perform a cold network-disabled container run. Keep per-question failures isolated once the service is healthy.

**If skipped:** A well-formatted submission can contain mostly abstentions when reproduced in a cold container. This is a known unfinished deliverable, not evidence that the uploaded v2 file was generated without a server.

## Should fix

### 9. Repairs can change the question instead of correcting its plan

**What this is:** `src/plan/pipeline.py:123` sends an execution error back to the planner, without enforcing preservation of the original measure, entity role, unit or output shape.

**Problem:** The saved DEV errors partition into 18 wrong output types, 10 delivery-batch questions answered as order/status counts, seven item-group substitutions, four missing cup-unit filters, three price-effect mistakes and three other temporal/measure mistakes. **22 of the 45 wrong answers are unanimous across all three samples.**

**Fix:** Make output shape and compatible `type`/`pick.output` combinations explicit, improve relevant examples, and log semantic changes across repairs. If a requested primitive is unsupported, abstain instead of substituting an easier measure.

**If skipped:** Additional sampling reinforces correlated interpretation errors. A single-database answer match also cannot prove that a training plan has the right semantics.

### 10. Exposed language and implemented capabilities disagree

**What this is:** `src/plan/dsl.md`, `schema.py:12`, `:78`, rule dependencies and compiler support jointly define the plan language.

**Problem:** The prompt retains descriptions of unsupported comparisons/industry primitives. All 14 boolean-reference DEV questions abstain with rejected trend comparisons; delivery batches remain unimplemented despite the ten wrong substitutions above.

**Fix:** Use one explicit capability contract for supported syntax and implemented operators, with separate information about whether each business records the required data. Add trend and delivery batches one at a time, with oracle and synthetic tests; never convert missing implementation into a claim that source information is absent.

**If skipped:** The model is invited to produce plans that cannot run, or learns to express unsupported questions through a misleading supported measure.

### 11. Unanswerable decisions need role and grain evidence

**What this is:** `compiler.py:67` correctly rejects item-level queries over ledgers without item lines, but the rejection only establishes what the chosen plan requires.

**Problem:** V2 contains 13 dev_012 `unanswerable` reasons saying there are no order lines, including ticket-count questions; the README explicitly records one ticket per row. Another answer rejects a mechanic's revenue because customers are absent, although the ledger records mechanics and ticket money.

**Fix:** Put ledger grain, available roles and missing fields in the profile and constrain repairs to the requested role. Distinguish missing source information, missing implementation and an incorrectly selected plan.

**If skipped:** Avoidable planner mistakes become scored `unanswerable` predictions. Without v2 traces, the exact plans responsible for these answers cannot be reconstructed.

### 12. Evaluation controls and documentation lag the current pipeline

**What this is:** `molab_plan.py:325` runs public inference before the final DEV precision PASS/FAIL display at line 343. The optional structured path in `molab_train_infer.py:726` stores individual HOLDOUT records in the directory uploaded by its sync routine.

**Problem:** The advertised gate is informational, and the legacy notebook exposes data intended to remain aggregate-only. README and Developer Guide still describe ReAct as the main architecture, quote obsolete best scores/test counts, and falsely say `predict.sh` invokes the all-abstain baseline.

**Fix:** Enforce the documented preflight or require a compatible validated-run manifest for public-only runs; mirror the standalone notebook's local-only HOLDOUT record handling. Update the documentation entry point, workflow, metrics and provenance around the structured path.

**If skipped:** New work can follow the wrong notebook, reuse stale results or erode the separation between development and confirmation data.

## Research directions worth testing

The research inventory contains **39 primary-source papers**, with **eight full-paper readings**, three implementation inspections and current serving documentation. The full notes retain experiments and limitations; paper benchmark scores are not forecasts of this competition's PA.

| Direction | Evidence and limitation | Small local experiment |
|---|---|---|
| Better examples | [DAIL-SQL](https://vldb.org/pvldb/vol17/p1132-gao.pdf) studies masked intent and program-structure retrieval. | Current `examples.mask` removes accents/numbers but keeps names; compare entity masking and compact DSL-shape retrieval with two versus four examples. |
| Explicit evidence | [CHESS](https://github.com/ShayanTalaei/CHESS) and [E-SQL](https://arxiv.org/abs/2409.16751) motivate value/role evidence. E-SQL is a preprint; its small-model enrichment uses a proprietary model upstream. | Add concise grain, role, unit and capability hints; preserve exact final entity resolution. |
| Selective extra work | [ReFoRCE](https://github.com/Snowflake-Labs/ReFoRCE) concentrates exploration on unresolved candidates. It has workshop acceptance, and its unresolved random fallback is unsuitable for PA. | Permit bounded exact-value/date probes on disagreement; retain abstention. |
| Syntax constraints | [PICARD](https://arxiv.org/abs/2109.05093) separates formal validity from intent. | Measure parse/repair failures, then trial JSON-schema decoding; it cannot fix a wrong denominator or wrong role. |
| Semantic regression tests | [Distilled test suites](https://arxiv.org/abs/2010.02840) distinguish nearby interpretations by changing database contents. | Add tiny fixtures where order/line counts, list/table outputs, warranty denominators and cost bases produce different results. |
| Confidence and utility | [Selective classification](https://arxiv.org/abs/1705.08500) evaluates retained error versus coverage. Its guarantees require assumptions that business shift may violate. | Compare PA and risk/coverage curves on business-separated train calibration; validate on untouched businesses. |
| Later plan training | [Arctic](https://aclanthology.org/2026.findings-acl.1345/) supports execution-based learning with strong initialization. Its resources and model families differ substantially. | Trial small plan-SFT on business-disjoint training/calibration partitions within DEV after semantics are frozen; HOLDOUT remains untouched. Historical DEV PA then ceases to be an independent evaluation. |

Current [vLLM structured-output docs](https://docs.vllm.ai/en/latest/features/structured_outputs/) use JSON Schema/`structured_outputs`; old `guided_json` fields were removed in v0.12.0. Match the installed version and test Gemma reasoning-parser compatibility before changing requests. The [reproducibility docs](https://docs.vllm.ai/en/latest/usage/reproducibility/) also make clear that seeded online requests alone do not guarantee identical outputs across scheduling, hardware or serving versions.

## Recommended execution order

1. **Freeze the baseline:** attach the v2 hash and reported PA to a run manifest; preserve records, model/tokenizer revisions, exact prompt/examples, package versions, config and timing. New experiments use separate compatible work directories.
2. **Repair deterministic semantics:** findings 1–6, each with a small failing fixture. These are generic source/schema/rule fixes, never business-ID or question-ID exceptions. Replay existing DEV plans after each change and preserve the oracle's supported-plan accuracy requirement.
3. **Fresh end-to-end confirmation:** run DEV with frozen settings, then HOLDOUT in aggregate. Replaying old plans tests execution only; it does not test new profiles' effects on planning.
4. **Improve interpretation:** output contracts, repair preservation, role/grain hints and example retrieval as separate paired arms. Track typed-answer errors and false unanswerable decisions alongside PA.
5. **Expand bounded coverage:** implement the documented trend and delivery-batch primitives first; prioritize remaining measures using DEV errors. Reserve HOLDOUT aggregates for confirmation of frozen choices.
6. **Optimize compute and package:** sample two first and request the third only when they disagree. For fixed sampled outputs this preserves the present two-of-three decision; measure serving-side effects before deployment. Complete the offline cold start and target-hardware timing/reproducibility checks.

For every arm report correct/wrong/abstained, PA, coverage, precision, DEV business breakdown, normalization failures, unsupported plans, repairs, tokens and total wall time. Use paired seeds and business-level uncertainty estimates; avoid tuning thresholds against public scores or inspecting individual HOLDOUT mistakes.

At N=1,000, turning one wrong answer into correct adds 0.002 PA; turning an abstention into correct adds 0.001. The 109 implied current mistakes represent up to 0.218 PA from correction, while 249 abstentions represent up to 0.249 from perfect recovery. Those are arithmetic ceilings, not projected gains.

## Verification and artifacts

- Default plan tests: **308 passed**, one slow test deselected; 354.74 seconds.
- Remaining default tests: **126 passed**; 44.48 seconds.
- Explicit slow train-gold oracle: **1 passed**; 19.42 seconds. It requires at least 100 attempted plans and at least 97% accuracy; unsupported plans can be skipped, so passing does not establish full DSL coverage.
- Eleven targeted executor reproductions were rerun independently, including actual source-versus-semantic aggregates and isolated temporary databases. Fresh dev_014 preparation separately confirms both role and sheet-union barriers.
- Warnings concern multiprocessing `fork` from a multithreaded process; no test failures were observed.

[Raw diagnostic metrics and provenance](../outputs/research/rework_v2-2026-11-08/diagnostics/artifacts.json), [executor reproductions](../outputs/research/rework_v2-2026-11-08/diagnostics/pipeline_repros.py), [reproduced outputs](../outputs/research/rework_v2-2026-11-08/diagnostics/pipeline_repros.jsonl), [dev_014 diagnosis](../outputs/research/rework_v2-2026-11-08/diagnostics/dev014_diagnosis.json), [full-paper notes](../outputs/research/rework_v2-2026-11-08/phase3_deep_dive/deep_dive.md), [implementation survey](../outputs/research/rework_v2-2026-11-08/phase4_code/code_repos.md) and [paper inventory](../outputs/research/rework_v2-2026-11-08/paper_db.jsonl) are saved in the workspace. `outputs/` is gitignored; downloaded papers and raw traces are not added to source control.

**Not checked:** fresh GPU inference, new training, a network-disabled container, target RTX 5090 throughput or end-to-end rerun PA tolerance. No local v2 trace export or official public gold was found. Another participant's downloaded submission is not gold and was excluded from correctness metrics and improvement selection. Legacy training RNG behavior was inspected but is outside the current inference priority.
