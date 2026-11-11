# Independent review of saved v4 diagnostics

Status: **final independent review complete for the diagnostic claims, fresh comparisons, and report; the parent owns final archive/backup completeness checks**.

Reviewed on 2026-11-09 by a separate audit agent, refreshed after the final analyzer rerun was transferred. This review read the analyzer, saved JSON/JSONL/CSV artifacts, contract probes, period prevalence, source-capability and repair-source summaries, and all three schema-compatibility probe stages. Checks consisted of static source inspection, file hashes, line counts, and read-only aggregation of existing artifacts. No analyzer, tests, source preparation, SQL, model inference, or local experiment was run by this reviewer.

## Core counts are internally consistent

- `saved_analysis/public_abstentions.jsonl` has 117 rows. Independent aggregation reproduces the final primary buckets **52 model-declared unsupported, 39 schema/execution, 23 without an answer quorum, and three token-only failures**. The overlapping observed flags reproduce 84 cutoff, 53 missing/unreadable-source errors, and 30 entity/filter-grounding errors. The summary reports 18/18 internal checks passing.
- `dev_failures.jsonl` has 46 rows: 15 wrong and 31 abstained. All 15 wrong predictions have `status=agree`. Fifteen abstentions have gold type unanswerable; none has a typed-unanswerable sample answer.
- The DEV CSV totals reproduce 1,851 correct / 15 wrong / 31 abstained out of 1,897. Public output has 883 predictions and 117 abstentions. No public correctness labels are present or inferred.
- All six wrong predicted-table answers have the wrong output type: three gold lists and three gold numbers. The 11 gold-table questions are all correct. Calling this evidence of poor table arithmetic would be misleading; the measured defect is output-shape planning.
- Selector regret is 14 questions: five wrong finals and nine abstentions with an actual correct saved candidate. Thus 1,851 existing correct questions + 14 regrets = 1,865 questions with a correct candidate.
- First-valid-sample selection gives 1,850C / 28W / 19A. Relative to 1,851C / 15W / 31A, that is **−14 net points**. Its transitions explain the result: ten C→W, four A→W, eight A→C, and one W→C. Coverage alone would give the wrong policy conclusion.
- The gold-aware, free-abstention oracle is 1,865C / 0W / 32A: **+29 net points**, not +14. It adds 14 correct answers and avoids all 15 wrong answers. This is not a deployable selector. It uses only actual saved candidates and does not manufacture third samples omitted by early stopping.

## Material interpretation corrections

1. **The 23 no-agreement cases are not 23 conflicting-answer cases.** Fourteen public records have one valid answered candidate and one answer group; six have two competing answers, and three have three. The final analyzer now labels this bucket `no_answer_quorum` and separately reports 14 singleton versus nine conflicting cases. This resolves the original categorical overstatement.

2. **Only three cases are token-only.** They are `q_45d6cbc135b3`, `q_c810dcd56aa3`, and `q_dd2362109dd4`, each with nine cutoff calls. The final analyzer correctly moves three mixed cutoff/argument cases into schema/execution: `q_6c4f54f5fb85` has `bad args.n` and `expiring_items needs args.n`; `q_c3439f11c9b0` and `q_fb409424a396` have `bad args.n`.

   **Specific deterministic gap:** These three mixed cases request expiry horizons of 150 days (08/08/2026 through 05/01/2027), 180 days, and 120 days, respectively. Their saved plans preserve those values. The shared `args.n` definition caps the value at 100 (`src/plan/schema.py:44`), and `_args` enforces the maximum (`:122`). They therefore fail even when the planner emits the appropriate existing expiry primitive. The expiry SQL uses a date endpoint rather than per-day iteration (`compiler_relations.py:156`). This justifies a narrow expiry-horizon candidate, not a claim that the answers are recoverable: required lot quantity/cost/return-timing capabilities must still be checked. Keep price-effect horizon semantics separate when changing the shared argument property.

   A fourth source-request-aligned case, `q_393267cfdee1`, requests an expiry-value window through 06/12/2026 and emits `n=120`, but its primary bucket is unsupported. Do not count the unrelated `q_7e5199bfe720` as another genuine horizon gap: that question asks about monthly imports, while a wrong-tool plan emits an invalid expiry argument.

3. **Missing/unreadable-source flags do not prove facts are absent from the raw source.** The 53 count is based on recorded error strings. A wrong field, role, plan, or incomplete binding can produce the same error. Model-generated unsupported reasons are weaker evidence and are correctly marked `independent_source_proof=false`. Keep the 84/53/30 flag counts overlapping and separate from the mutually exclusive primary buckets. Neither primary buckets nor flag occurrences are causal recovery estimates.

4. **Typed-unanswerable consensus is a proven mechanism, not an observed wrong-final cause here.** The contract probe confirms that different reasons agree, but the DEV prediction-type CSV shows 38 typed-unanswerable final predictions, all correct. The 15 missed gold-unanswerable questions have no typed-unanswerable candidate; they must not be presented as examples of wrong typed-unanswerable consensus.

5. **The explicit-month/year defect is not a measured cause in these saved runs.** `contract_probes.json` establishes that an integer month with an explicit year is accepted and the year is ignored. `period_contract_prevalence.json` records zero such saved plans and zero affected questions in both DEV and public. Report it as a hardening issue with no observed saved-run incidence. Likewise, the reversed-range probe proves acceptance/resolution; it does not establish score impact without a prevalence/result audit.

6. **The prompt omission is proven; the tested blanket appendix does not improve the screening result.** The pod contract probe confirms the extended prompt excludes the appended v4 sections and retains the obsolete net-profit/expiry unsupported instruction. The completed documentation arm loses seven net points against the fresh control on the deliberately failure-enriched cohort. This does not make the contract mismatch harmless or establish that all compact documentation alternatives fail. It rejects this tested candidate and does not authorize production.

## Provenance check closed for saved-run analysis

The final transferred `diagnostic_summary.json` records analyzer SHA256 `56e24d2bb0db7380adaa08b87cf5ee1cc28ee21d368767bd36ee731f36961bd7`, matching the local analyzer bytes. Scorer and vote hashes also match. The earlier analyzer/output hash mismatch is resolved by the new Molab rerun; the final refined labels and original score/candidate counts agree with the transferred inventories.

The persisted identity checks still establish recorded-manifest consistency, not a fresh independent rehash of the inference host's original model/source/runtime files.

## Source evidence and its limits

- `source_capability_summary.json` records **14/14 prepared public businesses**, zero entries in `source_errors`, and **266 family/field checks: 26 available, seven empty, 224 absent, nine error**. Independent read-only aggregation confirms these totals. This denominator is 19 checks per business: 14 relation families plus five derived fields. It must not be compared directly with the older 14-family × 13-business audit.
- The nine errors are not nine independent root causes. `dev_004` has a repair-ticket parent error plus its warranty/plate/model child errors (four counted entries); `dev_005` and `dev_006` each have lot-cost and historical-return-timing errors (four); `dev_012` has unknown repair-warranty values (one). Successful preparation does not certify all dependent tools, and absent capability instances are not recoverable-question counts.
- The added `dev004_source_diagnostic.json` closes the specific binding-proof gap. Its embedded README bytes hash to the recorded `bf4beeba546322af4f82f1be89de60ae5d0da540091f436eef51fdbad1301881`. The source is explicitly a delivery ledger; the recorded `sogiaohang` binding includes delivery date, delivery batch, driver, quantity, and plate roles while appearing as the repair-ticket capability's source. The four related error states therefore support the false-family-binding finding. This establishes the binding defect, not a measured effect on public predictions.
- `repair_source_diagnostic.json` records 6,060 `dev_012` tickets. Exactly 2,027 currently join a commission rate. The proposed unique-roster lookup covers all 6,060, but it is a **candidate identity rule**, not an applied or accuracy-validated repair. The matching README hash was independently checked against the local README; its line 3 and line 13 declare calling names in the ledger versus full roster names. Stripping `A.`/`a` prefixes still needs a generic convention, uniqueness/ambiguity checks, and source-identity tests before implementation.
- Warranty groups contain 5,896 unknown flags, all on positive-money tickets, and 164 true flags, all on zero-money tickets. This is evidence for a narrowly documented free-warranty interpretation. It does not authorize blanket blank→false conversion across businesses or arbitrary ledgers. Preserve unknowns when the required convention, money, or source coverage is missing. No public answer correctness is measured by this source audit.

## Structured-decoding probe interpretation

- The initial native full-schema requests fail with HTTP 400 for unsupported `if`/`then` in both thinking modes (`structured_decoding_probe.json`). The subsequent compatibility-stage native and conditional-lowered requests fail for `uniqueItems`. These are actual API rejection observations, not proof that installed xgrammar lacks those features in every frontend/backend: the CPU frontend accepts the schemas separately.
- V2 removes conditional branches and uniqueness but retains other structural rules. API requests succeed, yet the revenue reply omits required `measure` and fails both runtime and original-schema validation; the top-k reply nests lists until cutoff. Therefore request acceptance and CPU grammar compilation do not establish constraint enforcement or usable plans.
- V3's structural prototype produces two complete replies that pass procedural validation, surface validation, and original native JSON-Schema validation. Both successful calls use **thinking=false**. This is two synthetic serving-feasibility observations only; neither query executes against business data and neither has a scored answer.
- V3 top-k has `expected_synthetic_shape=false` only because the exact expected `pick` dictionary contains `output:'key'` while the reply omits that field. The executor explicitly defaults list output to key (`src/plan/engine.py:258`), so this exact-dictionary mismatch is not an observed semantic failure.
- V3 also changes the system prompt to request compact output, inclusion of requested fields, and omission of unused optional fields (`probe_schema_compat.py:301`). Its message hashes differ from V2. The two valid replies support feasibility of this **combined schema/prompt prototype**; they do not isolate removal of `allOf` as the cause. They establish no benchmark accuracy, reliability, speedup, successful thinking-mode compatibility, or production readiness. Keep the existing procedural validator authoritative.

## Boundaries for the eventual report

- DEV labels support measured error/counterfactual analysis; public traces support unlabeled failure inventories only.
- The analyzer's existing identity checks establish internal consistency of recorded manifests, not an independent rehash of inference-host sources, model files, or serving packages.
- Source-capability and repair diagnostics provide source/preparation evidence. They do not supply public gold or establish the accuracy gain of a proposed source repair.
- Saved latency is observational. Warm prefix caches, fixed arm order, cold model loading, source preparation, queue time, and target-GPU differences prevent a total-runtime conclusion.
- Counterfactual selectors use the early-stopped candidate pool and DEV labels descriptively. They neither authorize policy promotion nor establish performance of fresh inference.

## Main report draft review

The current `REPORT.md` correctly carries the refined 52/39/23/3 partition, overlapping 84/53/30/25 flags, first-valid −14 counterfactual, 1,865-candidate oracle, and all-38-correct typed-unanswerable boundary. Its call/token/cutoff totals match the summary: DEV 4,080 calls / 2,871,888 completion tokens / 83 cutoff calls / 43 questions; public 2,803 / 3,838,973 / 308 / 115. Neither saved run records call errors.

The conditional public inference is mathematically sound: if exactly this file scored PA 0.66100 on 1,000 questions, 883 attempts imply 772 correct and 111 wrong, with attempted precision about 87.43%. The draft explicitly marks this as an aggregate conditional inference and does not manufacture question labels. Keep that wording and do not use it for per-case attribution.

The report also correctly marks the structural-decoder result as a combined prompt/schema change, successful only in two nonthinking synthetic calls. It preserves source-repair proposals as unpromoted candidates and identifies the 66-question experiment as a failure-enriched screen with shared-service/cache timing confounders.

The two draft qualifications are closed: the `dev_004` causal source-binding assertion now links to a compact README/table-role diagnostic with a matching README hash, and the opening uses “source-backed repair-ledger identity candidates” rather than claiming measured recovery. The final report now includes the completed three-arm results and rejects both tested candidates. Final archive/manifest/link and private-backup verification remains with the parent.

## Fresh experiment review

Independent read-only aggregation of `experiments/question_comparison.jsonl` confirms **66 unique question IDs with all three arms**, not 198 different questions. Each arm completes without a recorded preparation/solve failure or attempt call error. Outcomes, call counts, cutoff counts, and sentinels agree with the paired report and per-arm status:

| Arm | Correct | Wrong | Abstained | Calls | Cutoff calls | Correct sentinels |
|---|---:|---:|---:|---:|---:|---:|
| Control | 29 | 10 | 27 | 285 | 48 | 20/20 |
| Documentation appendix | 27 | 15 | 24 | 283 | 57 | 20/20 |
| Short recovery | 27 | 12 | 27 | 279 | 43 | 20/20 |

The documentation transitions against fresh control are 24 C→C, four C→A, one C→W, nine W→W, one W→C, 20 A→A, five A→W, and two A→C. Their signed sum is **−7 net points**. Short recovery gives 25 C→C, three C→A, one C→W, nine W→W, one W→C, 24 A→A, two A→W, and one A→C: **−4 net points**. The sentinels remain correct, while the losses occur within the selected residual cohort. More answered questions in the docs arm and fewer cutoffs in the short arm are not gains under the official metric.

The manifests have identical recorded business/question/source/implementation/example/model/runtime fields. All three record experiment-runner SHA256 `ff36f0b582c959884b05791c4e3a36d700742060cd9b17b1ed41c0232ae880d7`, which matches the local script. The documentation arm's config equals control, with its prompt monkeypatch hashes recorded separately; short recovery changes the cutoff setting as intended. The pod comparator additionally checks manifest self-hashes, record stamps and completeness, no infrastructure errors, and per-arm script identity before producing the paired report.

Historical predictions on the same selected IDs were 20C / 15W / 31A; the fresh control is 29C / 10W / 27A, a **+14-point control rerun difference**. This cannot be credited to either treatment. The archived historical serving header and current runtime both report vLLM 0.33.0; the output variation's cause is unisolated. Matching seeds do not establish that the old and current executions had identical numerical/runtime conditions.

The report properly compares candidates with fresh control, rejects both, and states the failure-enriched selection, only 20 correct sentinels, shared-server concurrency, warm caches, and absence of public/HOLDOUT treatment inference. One realization of this enriched screen is insufficient for a general population treatment-effect estimate. Its negative screening result supports declining promotion. The per-question projection preserves predictions, gold, saved sample plans, and attempt telemetry but omits full messages; complete raw run records remain on the pod/private backup. It should not be described as a full raw prompt trace.

Final verdict: **Accept the diagnostic report's reviewed factual and experimental claims.** Core arithmetic, refined failure counts, analyzer/runner provenance, source evidence, serving limitations, and fresh paired transitions are internally consistent. Both tested candidates are correctly rejected. No material unresolved issue remains in the reviewed claims, and no treatment or production change is approved. The parent must finish final artifact-manifest/link and backup checks after this review is written.
