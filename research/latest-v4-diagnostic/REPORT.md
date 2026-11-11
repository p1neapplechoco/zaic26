# Latest v4 submission: diagnostic and improvement research

The next improvement should strengthen the contract between the question, source facts, planner documentation, and executable tools. More sampling or weaker acceptance alone is not supported by the saved results. The diagnostic found a concrete prompt/executor mismatch, a broken structured-decoding path, source-backed repair-ledger identity candidates, and a gap between missing-source evidence and typed `unanswerable` answers.

All dataset preparation, saved-run calculations, source probes, decoder requests, and fresh model experiments ran on the connected molab pod. Local work consisted of code/literature inspection, artifact editing, and review. The original submitted bytes and production pipeline were preserved. Candidate experiments are separate artifacts.

## Verified baseline and evidence boundaries

| Population | N | Correct | Wrong | Abstained | PA | Answered precision |
|---|---:|---:|---:|---:|---:|---:|
| Saved tools DEV, freshly rescored | 1,897 | 1,851 | 15 | 31 | 0.96784 | 0.99196 |
| Existing aggregate HOLDOUT | 1,103 | 955 | 56 | 92 | 0.81505 | 0.94461 |
| Saved public submission | 1,000 | Unknown | Unknown | 117 | 0.66100, owner reported | Unknown |

The public artifact has **883 attempts and 117 abstentions**, SHA256 `566afe1f64a59500a4dcd6f76284a66cc842ca0618751f06975a36041929315c`. The restored records reproduce every submission line. The final saved-run analyzer passed **18/18 checks**, including unique IDs, run/question identity, official scoring, cached scores, and submission consistency. All 14 public businesses prepared successfully on the fresh pod. No HOLDOUT question-level analysis or public correctness labels were used. The DEV score leaves only 61 possible net points before perfection, while HOLDOUT is materially lower; business-disjoint confirmation therefore matters more than saturating the same development examples.

Under the official metric, PA = (correct − wrong)/N = coverage × (2 × answered precision − 1). **Conditional inference only:** if the reported 0.66100 scored exactly this file under that metric, its aggregate totals imply 772 correct and 111 wrong attempts, or 87.43% attempted precision. These are not measured question labels. They show why precision and generalization deserve at least as much attention as the remaining coverage gap.

The source checkout is `1b84cd2fd45dc2ca54d2243a6bdaf8914d8008c7`; historical artifacts were restored at HF revision `f95d303e824ee5720e647fcb36e6fdf4d5ff4dda`. The model/tokenizer revision is `43c9d014b231474fa7212dbb48a762566c2b255d`. Runtime versions and GPU details are in [runtime.json](runtime.json). This pod has one RTX PRO 6000 Blackwell with about 96 GB, which does not establish performance on the competition's two RTX 5090s.

## What the 117 abstentions actually contain

The [complete case inventory](saved_analysis/public_abstentions.jsonl) contains the question, saved plans, errors, attempts, and evidence flags for every abstention. The notebook also exposes a searchable table.

| Primary observed mechanism | Questions | Interpretation |
|---|---:|---|
| Model-declared unsupported DSL or source | 52 | A terminal model decision; its explanation is not independent proof that data is absent |
| Schema or execution failure | 39 | Includes invalid arguments, source guards, identity resolution, and unsupported combinations |
| No two-answer quorum | 23 | 14 have only one valid candidate; nine have competing answered candidates |
| Cutoff as the sole recorded mechanism | 3 | Each exhausts all nine planning attempts with cutoffs |

These primary labels partition the population; underlying symptoms overlap. **84/117** encountered a cutoff, **53** had observed missing/unreadable-source errors, **30** had grounding/filter errors, and **25** had schema/parse flags. A cutoff can follow repeated deterministic argument errors, so increasing tokens does not necessarily repair its cause. The exact final flag counts and definitions are in [diagnostic_summary.json](saved_analysis/diagnostic_summary.json).

Public inference used 2,803 observed calls and 3,838,973 completion tokens for 1,000 questions. There were 308 cutoff calls across 115 questions, including 84 eventually abstained questions. DEV used 4,080 calls and 2,871,888 completion tokens for 1,897 questions, with 83 cutoff calls across 43 questions. No call errors were recorded in either saved run. A separate repair-cost probe found 90 public cutoffs after a previous cutoff in the same sample, 658,955 completion tokens spent on calls immediately following cutoffs, and 43 identical failed-plan/error repeats within samples across 20 public questions. These are observed costs, not guaranteed savings from an early-stop policy. See [repair_cost_diagnostic.json](repair_cost_diagnostic.json). These totals are historical accounting, not a target-hardware wall-clock benchmark.

## Why agreement and simple fallback do not solve the problem

All **15 wrong DEV finals have agreement**. Six predicted-table errors are answer-shape or aggregation-grain mismatches: three references require ordered lists and three require scalar numbers. All 11 gold-table questions were answered correctly. Other errors involve the metric, denominator/direction, unit, entity/filter substitution, or comparison period. This is a question-to-plan problem rather than evidence that table arithmetic generally fails.

Fourteen failed finals contain a saved correct candidate: nine abstentions and five wrong answers. This is a gold-aware diagnostic ceiling, not a deployable selector. The free-abstention candidate oracle has 1,865 correct answers and no wrong answers, gaining 29 net points by both finding candidates and avoiding wrong answers. It cannot be used at inference.

| Policy applied to the same saved candidates | Correct | Wrong | Abstained | Net points vs current |
|---|---:|---:|---:|---:|
| Current two-answer rule | 1,851 | 15 | 31 | 0 |
| First valid candidate | 1,850 | 28 | 19 | −14 |
| First saved sample | 1,840 | 26 | 31 | −22 |
| Accept only one equivalence group, including singleton | 1,840 | 11 | 46 | −7 |

Fifteen DEV abstentions have gold `unanswerable` references and **no typed-unanswerable candidate**. Conversely, all 38 accepted typed-unanswerable DEV predictions are correct. The vote's theoretical reason-insensitive handling of unanswerable answers is real, but it was not an observed wrong-final cause. A source-backed missing-fact tool is promising; blanket conversion of unsupported plans or executor errors is not justified.

## Concrete tool and source limitations

**Planner documentation omits implemented tools.** `prompt._dsl(True)` cuts `dsl.md` at `## Parser side`, omitting the v4 catalogue/debt and auxiliary-operation sections. The retained text simultaneously advertises and calls `net_profit`/expiry operations unsupported. Instructions for `delivery_orders`, `price_change_date`, `warranty_events`, `min_batches`, and cross-measure `diff.other` are missing. This was reproduced on the pod. The documentation experiment exposes the existing contracts and removes the stale contradiction; it does not add computation tools.

**The repair ledger fragments staff identity.** On `dev_012`, the current rate join covers only **2,027/6,060** tickets. The source declares calling names in the ledger and full names in its four-row staff roster. Names such as `An`, `A.An`, and `a An` remain distinct. A diagnostic honorific normalization plus unique roster lookup maps all **6,060** ticket rows to one roster person each. This is proposed evidence for a generic, collision-checked alias relation, not permission to infer arbitrary nicknames. Canonicalize identity consistently for filters, grouping, commission joins, and full-name lookup; attaching rates alone would leave staff totals fragmented. See [repair_source_diagnostic.json](repair_source_diagnostic.json).

**Warranty detection lacks negative source evidence.** All 164 marked repair warranty visits have zero charges. The other 5,896 tickets have unknown warranty flags but strictly positive charges. Under the declared free-warranty convention, positive money can establish a negative warranty flag without assuming that every blank note means false. A candidate must bind that convention, retain unknown zero-charge visits, and reject contradictory records. Current business-wide warranty capability errors block otherwise usable job/repeat-plate queries.

**Some schema bounds mask missing-source handling.** Two DEV residual questions request 120-day expiry horizons and have unanswerable references; the global `args.n ≤ 100` check rejects their plans before source capability evaluation. Four public abstentions also request expiry horizons above 100 days; there is no public correctness claim. A separate fifth public `bad args.n` case is a wrong-tool repair with `n=0`, not a valid horizon request. Consider an expiry-specific supported bound without widening price-effect windows indiscriminately. Validate source availability and temporal coverage before crediting recoveries.

**The source audit is complete but capability coverage is uneven.** Across 14 businesses × 19 family/derived-field checks, the fresh audit reports 26 available, seven empty, 224 absent, and nine error states. These are capability instances, not recoverable question counts. `dev_004` also exposes a false role binding: a delivery table with vehicle plates is considered a repair-ticket source, generating four irrelevant conflict states. Gate repair roles by their economic meaning and grain; a plate column alone is insufficient. Other scoped failures include lot cost, historical return timing, and repair warranty flags. See [source_capability_summary.json](source_capability_summary.json) and the [compact delivery-source binding evidence](dev004_source_diagnostic.json).

**Other genuine expressivity gaps remain.** Customer loyalty by purchase days, cash receipts/new registrations, several delivery groupings, and catalogue-attribute stock/import queries lack bounded implementations. The advertised `area` filter has no executable semantic binding. Prioritize a new operation only after a hand-written correct plan shows the existing DSL cannot express a source-backed DEV request. Preserve money/event grain and source identity. Detailed references and proposed acceptance tests are in [static_code_audit.md](static_code_audit.md).

## Decoder compatibility: accepting a schema is not enough

The native schema failed real serving requests with HTTP 400 for unsupported `if`/`then`; the full catalogue also exposed unsupported `uniqueItems`. Removing those constraints made requests acceptable, but the schema retaining `allOf` returned a response missing required `measure`, and a top-k request exhausted its output budget. Runtime validation rejected both. CPU grammar compilation had accepted the schemas while warning about `allOf` support, so compiler acceptance alone is insufficient. The serving documentation also describes backend-dependent feature support. [vLLM structured outputs](https://docs.vllm.ai/en/latest/features/structured_outputs/), [XGrammar backend checks](https://docs.vllm.ai/en/stable/api/vllm/v1/structured_output/backend_xgrammar/).

The final diagnostic uses a **structural decoder schema plus a compact-output prompt**, with explicit required fields, preserved recursive lists, and all omitted constraints logged. It passed two synthetic protocol probes and original JSON-schema validation with thinking disabled; the top-k output uses the executor's documented default `pick.output = key`. The strict literal-shape check remains false for that omission, which is different from a runtime-invalid plan. Both schema and prompt changed, so this does not isolate `allOf` removal as the cause. All per-measure/type/argument checks remain authoritative after decoding. This is feasibility evidence only; no task-level performance gain or production readiness is established. Native and failed intermediate probes are preserved under [schema_compatibility](schema_compatibility/), [v2](schema_compatibility_v2/), and [v3](schema_compatibility_v3/).

## Fresh molab experiment results

All 198 question/arm records completed with no preparation, solve, or call failures. The paired comparison passed its input/model/source/example/runtime identity checks.

| Arm | Correct | Wrong | Abstained | Net points vs fresh control | Correct sentinels |
|---|---:|---:|---:|---:|---:|
| Fresh tools control | 29 | 10 | 27 | 0 | 20/20 |
| Append v4 tool documentation | 27 | 15 | 24 | **−7** | 20/20 |
| Short cutoff recovery | 27 | 12 | 27 | **−4** | 20/20 |

| Arm | Observed planning calls | Cutoff events | Completion tokens |
|---|---:|---:|---:|
| Control | 285 | 48 | 578,224 |
| Documentation append | 283 | 57 | 595,388 |
| Short recovery | 279 | 43 | 496,886 |

**Neither candidate is adopted.** More answers or fewer cutoffs did not establish improved utility. The verified documentation mismatch remains a real contract defect, but this blanket appendix is not a validated fix. A compact registry-derived tool surface and source/value evidence are separate, untested candidates.

The historical predictions on these same selected IDs were 20 correct / 15 wrong / 31 abstained; the fresh control alone gains 14 net points over that historical slice. This rerun variation in a cohort selected using prior failures makes historical-only comparisons misleading. The historical and current serving headers both report vLLM 0.33.0; the cause of changed outputs was not isolated. See [the paired report](experiments/comparison.json), [per-question comparisons](experiments/question_comparison.jsonl), and [historical serving header](historical_serving_header.json).

The fixed cohort contains all 46 historical DEV failures plus one hash-selected correct sentinel from each of the 20 DEV businesses. Each arm uses the same source, examples, model revision, seeds, sample/repair budget, and workers. The docs arm changes only the documentation surface; the short-recovery arm changes only cutoff recovery. Runtime monkeypatches are explicitly fingerprinted in each experimental identity.

This is deliberately failure-enriched screening, not a population PA estimate or unseen-business test. Arms share the pinned service concurrently after the control's initial stages; [orchestration.json](experiments/orchestration.json) records the actual schedule. Preparation/prefix caches and shared contention prevent clean latency attribution. Comparison uses the **fresh control**, with historical replay differences reported separately. No public or HOLDOUT model inference was run for treatment selection.

## Implementation priorities and validation

1. **Build a source-backed fact/identity lookup.** Expose exact role-bound aliases, roster identities, units, and capability presence/absence. Add a narrow typed-unanswerable path only when the requested fact and source absence are independently established. Unsupported operations and malformed source values must remain distinct. The repair-ledger probes are a concrete starting point; task-level gains remain unmeasured.
2. **Synchronize the capability registry, documentation, decoder surface, and examples compactly.** Use per-tool contracts with arguments, required facts, output type, grain, a valid example, and rejection conditions. Test that compact alternative separately from the failed full appendix. Keep the structural decoder as another independent treatment.
3. **Preserve semantic intent through repair and selection.** Track requested metric, unit, grain, denominator, direction, period, mandatory qualifiers, and answer shape. Start with the six observed shape/grain cases and minimally changed counterexamples. A verifier using the same weights can share the generator's mistake; measure false rejections and unsafe promotions.
4. **Test one bounded, information-changing post-abstention rescue.** Supply newly verified source/value/intent evidence and preserve re-abstention. This differs from the tested within-sample `cutoff_recovery=short` configuration, which regressed. A complete cascade must be evaluated before adoption; do not repeatedly sample until accidental agreement or lower the global vote threshold.
5. **Improve business-semantic cards and structural example retrieval.** Preserve compact full-schema context when possible and emphasize likely fields rather than deleting the only required field. Retrieve by DSL operation/answer-shape signature with literal values kept separately.
6. **Resolve correctness/deployment contracts.** Integer month plus explicit year is accepted but ignores the year; reversed date ranges are accepted; direct `predict.sh` defaults to source-only while the selected pipeline is tools; mixed model-call failures may be nonretryable. The date defects are reproduced, but zero saved integer-month/year plans were observed on DEV/public, so they are not established score causes. Pin the selected preset/runtime and require complete offline packaging validation.

For generalization, partition canonical DEV by business into discovery/calibration/evaluation, allow examples only from discovery, and freeze the chosen treatment before evaluation. Audit same-business exclusions rather than alleging leakage: the saved example audits show no own-business violations, but the example pool spans the canonical DEV businesses. Use the untouched HOLDOUT only for aggregate confirmation after selection. A small enriched screen cannot authorize a new public run.

The research supports these mechanisms, not a promised DataMate gain. Especially relevant are [FLINT's business/value grounding](https://aclanthology.org/2026.emnlp-industry.42/), [Solid-SQL's structural demonstrations and advisory schema focus](https://aclanthology.org/2025.coling-main.654/), [Post-Abstention's selective rescue evaluation](https://aclanthology.org/2023.acl-long.55/), and [NatSQL's oracle-IR coverage diagnosis](https://aclanthology.org/2021.findings-emnlp.174/). The [six-phase research report](literature/phase6_report/report.md) contains 42 curated primary records, nine full-paper notes/PDF hashes, five official repository inspections, and explicit transfer limitations. Larger released multi-model stacks can exceed the 15B total-parameter constraint; their headline scores are not adopted here.

## Reproduce and inspect

- [Saved-run report and 18 checks](saved_analysis/README.md), [public case inventory](saved_analysis/public_abstentions.jsonl), [DEV failures](saved_analysis/dev_failures.jsonl), and [raw summary](saved_analysis/diagnostic_summary.json).
- [Read-only contract probes](probe_contracts.py) and [results](contract_probes.json); [repair source probe](probe_repair_source.py); [source audit](pod_source_audit.py).
- [Fresh experiment runner](pod_experiments.py) and [paired comparison](compare_pod_experiments.py). Run these on molab from the repository checkout with the pinned local model service. Their source hashes and input identities are part of the artifacts.
- [Research gate validation](literature/phase6_report/validation.json), [detailed paper notes](literature/phase3_deep_dive/deep_dive.md), [implementation survey](literature/phase4_code/code_repos.md), and [references](literature/phase6_report/references.bib).
- [Independent review](review.md), [artifact hashes](artifact_manifest.json), and [private backup receipt](backup_receipt.json).

Pod directory: `/marimo/zaic26/research/latest-v4-diagnostic/`. The durable notebook dashboard and abstention explorer read these artifacts. Private backups use the existing tools repository under `diagnostics/2026-11-09-latest-v4/`. Credentials, notebook source, raw datasets/caches, HOLDOUT rows, and model weights are excluded from the diagnostic upload.

No new leaderboard score is claimed. Full business-separated validation, a complete DEV run, aggregate HOLDOUT confirmation, and a cold-start offline benchmark on target hardware remain necessary before promoting a candidate pipeline.
