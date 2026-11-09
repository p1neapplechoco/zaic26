# V5 implementation and behavior results

Implemented and tested on molab. Planner options remain opt-in; this diagnostic does not authorize a new public submission or production-default promotion.

## Changes

- One roster-backed staff identity across orders, lines, commission rates and name lookup; ambiguous aliases stay unresolved.
- Whole-ticket free-warranty evidence determines positive paid visits; zero-money unknowns and contradictory sources remain guarded. Driver/plate and delivery ledgers cannot create repair tickets.
- Independent, bounded source-fact certificates for seven requested facts; complete documented raw inventories are required. Mixed descriptions, free text, missing documentation and source errors prevent absence claims.
- Deterministic metric, output, period, unit, comparison and predicate checks survive repairs. Ambiguous/composed scopes remain unknown; equivalent equality syntax and name casing are accepted.
- Compact executable tool contracts and a separate serving-compatible structural decoder. Runtime semantic and source validation remains mandatory.
- Explicit month/year and interval validation, positive date-safe expiry horizons beyond 100 days, customer purchase-day counting, a reviewed loyalty-rule guard, and removal of the unimplemented area field from the executable surface. Semantic cache version is 25.

## Verification

Full default molab suite: **1313 passed, 2 skipped, 1 deselected, 268 warnings in 605.46s (0:10:05)**. The unchanged control had 1,146 passes, two skips and one failure because its launcher test assumed port 8000 was unused. Candidate test resolution and launcher isolation are corrected.

Final independent review: all five findings resolved; 120 focused tests and the original counterexamples passed. Additional task-level RED/GREEN logs are preserved under `outputs/v5-verification/`.

Pinned-server protocol: 8/8 parsed and passed the structural and semantic JSON schemas, 7/8 passed runtime validation, 6/8 matched expected synthetic shapes, zero cutoffs or retries. Both top-k mismatches are retained; syntax validity does not establish question correctness.

## Source-only rebuild

Prepared 14/14 public businesses without reading public questions or answers. All 6,060 repair tickets join to one recorded staff rate, versus 2,027 previously. Four canonical staff groups replace twelve ledger spellings. Warranty groups are 164 true and 5,896 false under the recorded convention.

Capability states: `{'empty': 7, 'absent': 228, 'available': 27, 'error': 4}`. Four remaining source errors concern missing lot costs and missing return timing. They require recorded facts and cannot safely be filled with assumptions.

The 98 synthetic global fact requests over real public inventories produced `{'unknown': 82, 'present': 16}`. No absence certificate was accepted. This validates conservative rejection here; it does not demonstrate recovered public abstentions.

## Complete saved DEV-plan replay

This is a counterfactual execution of actual historical plans, not fresh inference or a prompt comparison. All 1,897 requested questions remain in the denominator; missing or failed predictions abstain.

| Executor | Correct | Wrong | Abstained | PA |
|---|---:|---:|---:|---:|
| Historical | 1851 | 15 | 31 | 0.967844 |
| V5 replay | 1850 | 15 | 32 | 0.967317 |

The sole changed answer loses a malformed `YYYY-MM` range vote. Its remaining valid vote returns unchanged monthly totals but cannot form agreement. See [replay diagnosis](replay-diagnosis.md). Do not relax date validation to retain that coincidentally correct historical vote.

## Fresh paired model screen

Fixed DEV partition: ten discovery, five calibration and five evaluation businesses. Four label-blind hash-selected questions per calibration/evaluation business give 20 questions per phase. All examples come from discovery businesses. Each run retains three seeded samples, existing early stop and voting, 4,096 tokens, two repairs, temperature 0.6, thinking on and legacy cutoff handling. Calibration isolates each option; evaluation compares the predefined combined candidate with a fresh control without retuning. Arms run in a fixed order on one server with a warm prefix cache, so latency comparisons are exploratory.

| Phase | Arm | C/W/A | PA | Net points vs fresh control | Planner calls | Cutoffs | Completion tokens |
|---|---|---:|---:|---:|---:|---:|---:|
| calibration | source-control | 19/1/0 | 0.900 | +0 | 40 | 0 | 19,862 |
| calibration | combined | 7/11/2 | -0.200 | -22 | 56 | 2 | 42,229 |
| calibration | compact | 20/0/0 | 1.000 | +2 | 44 | 0 | 17,145 |
| calibration | facts | 19/1/0 | 0.900 | +0 | 41 | 0 | 23,431 |
| calibration | intent | 19/1/0 | 0.900 | +0 | 40 | 0 | 18,360 |
| calibration | structured | 19/1/0 | 0.900 | +0 | 44 | 0 | 21,321 |
| evaluation | source-control | 17/1/2 | 0.800 | +0 | 49 | 4 | 49,016 |
| evaluation | combined | 6/8/6 | -0.100 | -18 | 77 | 7 | 95,994 |

These small cohorts diagnose behavior and run-to-run variation; they do not establish a full-DEV or unseen-industry gain. No production default was promoted. Full DEV confirmation and aggregate HOLDOUT confirmation remain adoption gates.

## Native field-order repair and fresh confirmation

The initial combined arm above is a rejected prototype. Its generated plans systematically dropped filters and other optional keys. Native grammar membership tests exposed a concrete mismatch: the prompt sorted example keys, while the decoder required its declared order. `where` must precede `period`, `period` must precede `by`, and `pick` must precede `having`.

The installed backend behavior matches [XGrammar 0.2.8](https://github.com/mlc-ai/xgrammar/blob/v0.2.8/python/xgrammar/compiler.py) and [vLLM 0.33.0](https://github.com/vllm-project/vllm/blob/v0.33.0/vllm/v1/structured_output/backend_xgrammar.py). Switching XGrammar to arbitrary order also relaxes required-key and uniqueness checks, so this repair instead aligns worked examples and compact card examples with the strict native grammar and states the order explicitly.

Every live compact example and nested worked examples now pass the actual native grammar. Nonstructured prompt bytes and decoder schema bytes remain identical. Native required-key and duplicate-key controls still pass. The order regression suite first reproduced six failures, then the connected suite passed 101 tests.

Final complete molab suite: **1313 passed, 2 skipped, 1 deselected, 268 warnings in 605.46s (0:10:05)**. A separate frozen source audit and complete DEV saved-plan replay cover this repaired source snapshot.

Fresh controls and the repaired combined configuration rerun the same frozen calibration/evaluation cohorts. These are diagnostic confirmation on reused questions, rather than a new untouched generalization estimate. The original failed arms and all their records remain preserved.

| Phase | Fresh control C/W/A | Repaired combined C/W/A | Net points |
|---|---:|---:|---:|
| calibration | 19/1/0 | 20/0/0 | +2 |
| evaluation | 17/0/3 | 17/0/3 | +0 |

See [order confirmation diagnosis](order-confirmation.md) for retained filter/shape cases and remaining errors. All optional planner flags remain off by default pending full DEV and aggregate HOLDOUT adoption checks.

## Remaining limitations

- The bounded fact vocabulary and direct-request templates deliberately trade coverage for evidence. Real source ambiguity remains abstention.
- Deterministic language contracts are partial; unknown does not mean the model's plan is correct. Structural decoding cannot resolve semantic scope by itself.
- Missing source costs and historical return timestamps remain unresolved data limitations.
- No public regeneration, public-label tuning, HOLDOUT question analysis, model weight change or voting-policy change occurred.

## Reproduction and artifacts

See [experiment protocol](README.md), [model diagnosis](model-diagnosis.md), `run_paired.py`, `run_matrix.py` and `source_audit.py`. Per-call records retain seeds, request IDs, plans, repairs, token usage, finish reasons, example audits and fact/intent evidence. Run manifests pin source hashes, implementation, examples, model/tokenizer revision and runtime. The source snapshot excludes notebooks, credentials and raw caches. The JSON Schema validator used by the tests is explicitly declared in `requirements.txt`.

Private checkpoint: `pineapplechoco/zaic26-molab-plan-v4-tools`, prefix `diagnostics/2026-11-09-v5-behavior`. The prior v4 submission and diagnostics are preserved.
