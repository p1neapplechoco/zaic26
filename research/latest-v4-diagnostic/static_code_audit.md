# Static diagnostic of the latest v4 structured-plan pipeline

What this repo does: Gemma emits a bounded JSON plan, Python validates it, and fixed DuckDB queries produce a typed answer. Two matching answers authorize a prediction. This review assumes one offline submission batch, concurrent questions, sequential samples within each question, and the selected `tools` configuration.

This is a **static audit**, written on 2026-11-09. No local inference, preparation, tests, or benchmark experiments were run. No production code or existing research material was changed. The accompanying `probe_contracts.py` is a small read-only pod probe; its assertions had not been executed when this audit was written. File references below refer to the checkout inspected for this report.

## Evidence boundaries

- **Proven behavior** means a direct consequence of the cited implementation. It does not imply that a benchmark question encountered it.
- **Hypothesis** means an explanation to test against actual saved records or paired fresh inference on Molab. No public question has a correctness label here.
- Current selected-arm evidence is 1,851 correct / 15 wrong / 31 abstained on DEV; aggregate HOLDOUT is 955 / 56 / 92; public has 883 attempted / 117 abstained and owner-reported PA 0.66100 (`docs/REWORK_V4.md:18`, `:24`, `:26`). These are documented existing results, not new measurements from this audit.
- A missing auxiliary relation is not automatically an implementation defect. The source audit's 153 absent family/business instances (`docs/REWORK_V4.md:50`) are not 153 recoverable questions.

## Must fix or explicitly resolve before a new production run

1. **The tools prompt drops the detailed tool contract and retains contradictory unsupported instructions.**

   **Proven behavior:** `src/plan/prompt.py:190` finds the `## Parser side` heading and `:193` retains only the preceding part of `dsl.md`. All recorded-catalogue/debt documentation at `src/plan/dsl.md:157` onward and auxiliary-tool documentation at `:225` onward is omitted from the actual extended prompt. The retained text at `dsl.md:45` still calls `net_profit` and lot/expiry measures unsupported, while the retained measure table advertises them at `:61` and `:71`. `dsl_text` filters table rows and comparisons, not this unsupported sentence (`prompt.py:200`).

   **Concrete consequence:** A `tools` planner sees an executable `net_profit`/expiry measure and an instruction to mark it unsupported in the same system message. It sees `price_change_date`, `delivery_orders`, and `warranty_events` in the profile's enabled measures (`prompt.py:259`) without their detailed definitions in the retained measure table; `min_batches`, event selection rules, and additional restrictions are supplied only in the omitted section (`dsl.md:207`, `:225`). Procedural errors can eventually teach some constraints during repairs, but an initial `unsupported` exits immediately (`pipeline.py:213`).

   **Smallest candidate:** Render the relevant v4 contract sections, remove the obsolete unsupported sentence, and add explicit measure/argument rows for every enabled tool. Keep source-only's frozen prompt unchanged. Do not dump provenance into the prompt.

   **Hypothesis / pod test:** A prompt-only arm improves new-tool execution and reduces immediate unsupported outputs. Compare it against unchanged `tools` on a fixed DEV cohort with tool questions and core controls. Track first-attempt validity, unsupported outputs, repairs, C/W/A, and actual request tokens; then validate the whole chosen arm on business-separated/full DEV. Extra text may increase latency or harm core planning, so no score gain is assumed.

2. **An accepted month representation silently discards an explicit year.**

   **Proven behavior:** The decoder permits an optional integer `year` for month periods (`src/plan/json_schema.py:116`). Procedural period validation checks the kind and required keys only (`schema.py:83`). The integer-month branch computes the year from `as_of` and never reads `p['year']` (`periods.py:79`).

   **Concrete case:** At as-of `2026-06-16`, `{kind:'month', month:3, year:2025}` resolves to March 2026; `{kind:'month', month:'2025-03'}` resolves to March 2025. Both forms pass the current procedural validator. This can produce a valid, wrong numeric answer rather than a repair.

   **Smallest candidate:** Choose one contract: honor the optional year consistently, or reject/remove the extra field and require `YYYY-MM` for explicit years. Retain year inference for a genuinely yearless integer month.

   **Hypothesis / pod test:** First run `probe_contracts.py`; then scan actual DEV plans for integer `month` plus `year`, including repair plans and comparison bases. Measure incidence and outcome before claiming any score relevance. A small language probe can compare the emitted forms for explicit prior-year months.

3. **Ordinary reversed date ranges are accepted and can become a zero answer.**

   **Proven behavior:** `schema.py:83` does not check date order; `periods.py:56` returns the two dates unchanged. `engine.py:71` checks whether the endpoints lie outside business coverage, not whether start is after end. A reversed range entirely inside coverage reaches contradictory SQL predicates (`compiler.py:520`), whose revenue/order-count aggregates return zero (`:528`, `:534`). Only the trend path explicitly rejects reversed ranges (`engine.py:355`).

   **Concrete case:** A shop covering June accepts June 10 → June 1 for unfiltered revenue and can return 0. There is no named-filter zero guard in that case. Two such answers can agree.

   **Smallest candidate:** Reject reversed ranges once in period resolution, so initial and comparison periods share the check. Avoid silently swapping dates because that changes the model's plan.

   **Hypothesis / pod test:** The probe establishes acceptance/resolution without benchmark data. On the pod, inspect saved plans for reversed spans and invalid `last_n_days` values, and replay the affected DEV plans through a candidate check. This is a correctness hardening case; its occurrence in the selected submission is unknown.

4. **The official entrypoint defaults to a different preset from the selected submission.**

   **Proven behavior:** `predict.sh:28` calls `src.plan.launch`; `launch.py:85` delegates to `submit.main`. When no explicit config or environment override exists, `submit.py:178` chooses `source-only`. The notebook chooses `tools` (`notebooks/molab_plan.py:181`), as does the study CLI (`scripts/molab_study.py:362`). `tools` enables the extensions and `source-only` disables them (`experiments.py:14`).

   **Concrete consequence:** A container invoked with only the documented data/result mounts runs a different algorithm from the selected tools submission unless its image/environment explicitly sets `PLAN_PRESET=tools`. The inspected tree contains no Dockerfile or dependency lockfile establishing that production setting.

   **Smallest candidate:** Pin the selected preset and model/runtime settings in the production image/entrypoint. Keep experimental defaults explicit. Verify the effective config in the generated run manifest.

   **Pod test:** The read-only probe inspects both defaults through Python AST. The subsequent packaging acceptance test should invoke the real `predict.sh` with the intended offline image environment and assert the manifest configuration equals the selected validated arm. No claim is made about an existing external image that was not inspected.

5. **Mixed infrastructure failures are preserved as ordinary abstentions, and the direct CLI still exits successfully.**

   **Proven behavior:** A chat exception immediately ends that sample as `llm_error` (`pipeline.py:190`). The runner creates a retryable `solve_failed` only when *all* samples are `llm_error` (`submit.py:147`). Resume retries only a retryable record or an all-`llm_error` sample set (`submit.py:89`). A question with one valid answer and two failed model calls becomes `no_agreement`, without `retryable`; the DEV gate counts `solve_failed` records, not individual attempt errors (`eval.py:59`). The direct submission CLI writes those outcomes and returns 0 unconditionally after inference (`submit.py:209`, `:231`).

   **Concrete consequence:** A temporary server failure affecting two of three samples can permanently remove an otherwise correct question from resumable coverage. Even all-sample failures cause a successful direct CLI exit after writing abstentions. The study public wrapper is stronger: it retries unresolved infrastructure failures up to three times (`scripts/molab_study.py:199`), but that protection is absent from the official direct launch path.

   **Smallest candidate:** Record mixed infrastructure loss distinctly, allow bounded same-seed recovery of missing sample slots, and make direct CLI completion reflect unresolved infrastructure failures. Preserve legitimate unsupported/exec-error abstentions separately.

   **Hypothesis / pod test:** Count mixed `llm_error` records and their candidate answers in existing DEV/public traces. If nonzero, use an isolated interrupted/fault-injected pod smoke run to verify resume behavior and final exit status; do not regenerate successful slots or credit hypothetical answers. Network/OpenAI retries may hide some failures but do not change this terminal-record behavior (`src/agent/llm.py:26`).

## Should investigate on the pod before changing the vote or adding broad tools

6. **Answer agreement does not establish agreement about the question.**

   **Proven behavior:** Every sample uses the same candidates, retrieved examples, base prompt, and semantic tables (`pipeline.py:166`, `:170`, `:276`); only sample seed changes (`:148`). The selected tools configuration has intent checks disabled (`experiments.py:15`, `pipeline.py:41`). Validation checks the plan language, not its interpretation of the original question. Repairs append failed content and an error string (`pipeline.py:269`); preservation of measure/entity/unit/period is a prompt instruction (`prompt.py:22`), not a tools-arm invariant.

   **Concrete consequence:** Two plans that omit the same group filter, choose the same wrong period, or replace a missing item group with an item can yield an agreed wrong answer. Voting sees only answer values (`vote.py:12`). It returns the first member of the largest matching group (`:23`) and stops after the first two agreeing samples (`pipeline.py:281`). It does not consult plan shape, SQL lineage, repair drift, or independent source evidence.

   **Special case, proven:** All typed `unanswerable` answers agree regardless of their reasons or requested facts: vote calls the official scorer (`vote.py:4`), which treats matching unanswerable types as correct (`src/evaluator.py:219`). This is explicitly covered by `tests/test_plan_vote.py:34`. A missing-customer plan and an out-of-range-period plan can therefore provide the two votes, even when neither interpretation matches the question. Typed unanswerable is a scored answer, not abstention.

   **Smallest next step:** Diagnose disagreement/consensus by plan semantics and error transitions before adding a new selector. Do not replace the vote solely because the nondeployable candidate oracle is better.

   **Pod tests:** On DEV, classify agreed wrongs into wrong primitive/role/filter/time/unit/output/source treatment; compare initial and successful repair plans. Separate wrong typed-unanswerable answers and reason/measure/period mismatches. Disable early stop only on a fixed diagnostic arm to obtain actual third samples; report added calls and any change in accepted predictions. A candidate using unsupported factual checks must abstain rather than hallucinate missing evidence.

   **Important limit:** Turning on the existing deterministic intent checker does not add broad semantic checking. `question_evidence` initializes every field unknown (`intent.py:105`) and establishes only exact, source-bound entity roles (`:159`). Missing optional sources suppress that evidence (`:108`). The bundled planner treatment also changes retrieval and cutoff recovery (`experiments.py:16`); its DEV regression does not isolate any one change (`docs/REWORK_V4.md:22`).

7. **Several real question families remain outside the executable surface; one advertised field cannot execute.**

   **Proven boundaries:**

   | Request | Current path | Exact reference |
   |---|---|---|
   | New registrations / cash receipts | Schema reserves `new_members` / `cash_in`, but neither has a rule-enabled template | `schema.py:10`; no entries in `rules.py:85` or `compiler_relations.py:10`; `dsl.md:230` |
   | Most loyal customer by purchase days | `active_days` rejects customer filtering/grouping; staff/time only | `compiler_relations.py:102`; public rule defines customer loyalty at `data/public_test/rulebook.md:51` |
   | Deliveries by customer/item/staff/time, or ranking batches | `delivery_batches` rejects every filter/group; `delivery_orders` supports a bounded order-cohort count/list | `compiler.py:92`; `compiler_relations.py:100`, `:126`; `schema.py:251` |
   | Stock by catalogue brand/ingredient/size | Stock accepts only item/item_group filters and item grouping | `compiler.py:65`, `:162` |
   | Imported quantities/amounts by catalogue group or brand | Imports accept item/supplier filters and a small group set | `compiler.py:62`, `:143` |
   | Area filter | Extended schema allows and DSL advertises `area`; no semantic area column or compiler predicate exists | `schema.py:18`; `dsl.md:92`; `semantic.py:61`; `_cond` falls through at `compiler.py:277` |

   **Concrete consequence:** A syntactically valid extended `revenue` plan using `where area = ...` reaches an execution error. Other rows above are explicit conservative boundaries, not regressions. Adding a field name to the schema or enabled profile does not implement its source grain or rule semantics.

   **Smallest next step:** Remove/document the unusable area surface; choose the next tool only after counting actual request families with source evidence. Customer purchase-day ranking is especially narrow but needs its own approved rule guard and counted-order semantics; it must not reuse staff active-day semantics, which intentionally includes warranty tickets (`public_test/rulebook.md:55`).

   **Pod test:** Build an abstention taxonomy from actual traces and source availability. Keep unsupported operator, missing source, ambiguous entity, invalid plan, cutoff, and vote disagreement separate. Use this to estimate addressable *questions*, not counts of error strings or absent relation families.

8. **Grounding supplies only a small view of names, while zero guards deliberately reject some exact source-backed zeros.**

   **Proven behavior:** The raw-data Grounder excludes values with fewer than three letters, leading digits, length outside 2–80, or columns exceeding 3,000 distinct values (`src/agent/grounding.py:28`, `:44`, `:53`); retrieval returns at most eight candidates (`:78`). Profile examples of item/customer/staff/supplier values are limited to eight (`semantic.py:1172`). The semantic NameIndex can resolve codes/catalogue/import items (`names.py:26`), but it does not supply all those identities to the prompt.

   **Concrete consequence:** A valid numeric-leading code, short staff name, or less frequent catalogue-only item can be executable but absent from the explicit candidate list and profile examples. The model may copy an exact question code successfully, so this is a visibility gap rather than a guaranteed failure.

   **Additional deliberate boundary:** An exact named filter yielding zero in both the requested period and all history raises an error for revenue/qty/order_count/gross_profit (`engine.py:26`, `:144`), even for a recorded catalogue item never sold or a customer whose only order was cancelled. The latter behavior is explicitly tested (`tests/test_plan_engine.py:150`). This guard is a deliberate anti-misread policy; changing it requires source-backed identity and coverage evidence, not simply returning zero on all failed matches.

   **Pod test:** For abstentions and repaired wrongs, measure whether the requested exact entity was in Grounder candidates, top values, semantic NameIndex, and actual source bindings. Separate unresolved identities from valid zero-sales entities. A narrow candidate union of role-bound exact code matches can be tested without broad fuzzy guessing.

9. **Question latency and identity checks do not prove offline runtime or reproducibility on the target hardware.**

   **Proven behavior:** Per-question `latency_s` starts inside `solve` (`pipeline.py:275`), excluding model load, source preparation, identity hashing, and queue wait. Questions run in a thread pool (`submit.py:140`), with sequential samples/repairs (`pipeline.py:181`, `:279`). Each sample can make three chat calls, and each OpenAI request allows two SDK retries with a 600-second timeout (`src/agent/llm.py:22`, `:26`). Each SQL statement opens its own connection and starts a timeout timer (`compiler.py:588`).

   **Concrete consequence:** Summing/averaging question latency cannot establish a six-hour batch limit or a cold-start deadline. The notebook server uses GPU-memory utilization 0.85 and max-num-seqs 64 (`notebooks/molab_plan.py:260`), while official launch defaults to tensor parallel size 2 and leaves those scheduling settings unspecified (`launch.py:46`). Molab throughput therefore does not establish 2×5090 throughput or capacity.

   **Identity limit, proven:** `run_identity.py:55` fingerprints workers and only three runtime environment variables. It does not fingerprint installed vLLM/Torch/CUDA versions, actual server scheduling flags, GPU type, or driver. Study provenance records pandas/HF/OpenAI/DuckDB versions but not vLLM/Torch (`scripts/molab_study.py:113`), and comparability checks only the stored runtime dictionary (`experiments.py:131`). A healthy server is accepted after model alias/root checks (`notebooks/molab_plan.py:289`; `src/agent/llm.py:100`), without checking actual launch settings. Unpinned dependency installation (`notebooks/molab_plan.py:56`; `requirements.txt`) can change the served behavior while those comparison fields stay equal.

   **Smallest next step / pod test:** Preserve a serving fingerprint alongside each study, verify effective server flags, and pin production dependency versions. Run one complete cold-start offline packaging benchmark with the chosen config and target parallelism, measuring monotonic wall time from entrypoint start through final output/log creation, peak CPU/GPU memory, real tokens/calls, failure counts, and warm steady-state throughput separately. Avoid projecting completion time from mean question latency alone.

## Proposed Molab experiment order

1. Run `probe_contracts.py` on the current pod checkout. Save its JSON beside the exact implementation/model/runtime identity. It is a contract probe, not an accuracy result.
2. Use saved DEV/public traces for the diagnostic counts above. Public counts remain unlabeled; only DEV can measure C/W transitions. Do not inspect HOLDOUT questions for treatment design.
3. Run a narrow **tools control vs tool-contract prompt** comparison with identical sources, examples, seeds, workers, model revisions, and server. Include target-tool questions and core controls. Promote only after full DEV and business-separated evaluation; a small cohort cannot authorize public production (`scripts/molab_study.py:244`).
4. Isolate planner changes in separate arms: tools + short cutoff recovery; tools + intent retrieval; tools + intent checks. The prior combined planner/v4 result cannot identify the bad component. Keep structured decoding separate; first probe the full recursive schema on the actual server with thinking on/off (`pipeline.py:175`, `json_schema.py:95`).
5. Measure early-stop/repair/typed-unanswerable behavior with actual generated candidates. Do not credit nonexistent third samples or use gold for deployed selection. `n_samples=1` is not a speed baseline under the current vote: it can never meet the two-answer threshold (`vote.py:24`), although the study accepts positive sample counts (`scripts/molab_study.py:73`).
6. Only after fixing a candidate choice, run aggregate HOLDOUT confirmation and a separate cold-start offline runtime gate. Preserve whole arms; no per-question stitching.

Verdict: Fix the tools prompt/executor contract first; resolve temporal validation and production preset selection before deployment. Use trace-based attribution to decide whether the next accuracy gain comes from grounding, candidate selection, or a genuinely missing tool.

Not checked: live notebook/kernel state, actual GPU/server runtime, private HF artifacts, local environment credentials, hidden public gold, external production images, full raw-data/source recomputation, all ingestion/adaptor branches, or the entire test suite. Relevant existing tests were read but not run. This audit does not claim the current submission actually encounters every proven edge case above.
