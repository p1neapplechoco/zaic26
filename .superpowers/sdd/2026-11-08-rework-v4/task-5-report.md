# Task 5 implementation report

Implemented the bounded planner experiments without model inference, public-answer rules, HOLDOUT inspection, new repository dependencies, or vote changes.

## Configuration and APIs

`PlanConfig` keeps the existing sample/temperature/thinking/token/example/early-stop defaults and two repair slots. New independent fingerprintable fields:

| Field | Default | Options |
|---|---|---|
| `extended_tools` | `False` | boolean |
| `cutoff_recovery` | `legacy` | `legacy`, `short`, `larger` |
| `retrieval` | `lexical` | `lexical`, `intent` |
| `intent_checks` | `False` | boolean |
| `intent_source` | `deterministic` | `deterministic`, `model` |
| `structured_output` | `False` | boolean |
| `allowed_example_businesses` | `None` | list/tuple normalized to sorted unique tuple; sets rejected |

Invalid enum choices and repair counts outside 0..2 fail configuration. Task 6 owns CLI/preset/notebook propagation and records identity via the actual configuration instance. Source-only planning intersects rulebook-enabled measures, fields, grouping, and argument keys with frozen `CORE_MEASURES`, `CORE_FIELDS`, `CORE_BY`, `CORE_ARGS`. Extended arguments come from the live `ARG_PROPERTIES`/`MEASURE_ARGS` catalogue; reserved keys are excluded until a selected measure supports them. `enabled_fields(rulebook, profile)` feeds procedural validation, example compatibility, decoding schema and recorded-field filtering. Existing default output instructions and lexical tie ordering remain unchanged.

`LLMClient.chat(..., response_format=None)` omits the HTTP parameter when absent, preserving existing scripted clients. Its existing exact served-template `context_budget` helper is retained. The client adds provider reasoning-token usage and response ID. The pipeline records attempt mode, budget, thinking, temperature, schema/message/plan hashes, finish/usage/latency, errors and intent findings. Unknown usage/finish/latency stays null; compatibility sums have a separate accounting-completeness flag. Raw reasoning is not added to traces.

`ExamplePool.pick(..., policy='lexical', intent=None, allowed_businesses=None, audit=None, fields=None, extended_tools=None)` excludes same-business and all non-allowlisted businesses before scoring, validates nested plans, excludes model unsupported/unanswerable children and keeps the existing default k=2. Intent ranking is lexical Jaccard plus matched known measure/role/output/operation dimensions divided by four. Unknown tags do not penalize examples; without known tags ordering equals lexical control. Audit rows retain business, row digest/index and score components. The existing two-example count budget is unchanged; no tokenizer-based example compaction is introduced.

`build_plan_json_schema(enabled, comparisons=None, *, extended_tools=False, fields=None)` builds recursive plan/list, aggregate, numeric comparison leaf, all period/comparison/filter/pick/having/argument and unsupported definitions from the live catalogue. Argument syntax is measure-specific. Source absence never removes enabled measures. Model-written unanswerable is excluded at every depth. Procedural validation and execution remain authoritative for cross-field/unit/availability facts. Structured final mode requests/parses exactly one whole bare JSON object, keeps response_format on repairs, and terminates visibly on HTTP400 rather than downgrading.

## Recovery and evidence

Only `finish_reason='length'` activates fresh recovery, once per sample. Short recovery replaces one existing repair call with fresh nonthinking1024; original question/profile/candidates/examples survive and truncated output/reasoning is not appended to that fresh request. Larger recovery requests thinking8192 only when the exact rendered fresh request fits the served context. Missing/malformed/insufficient budget records `cutoff_large_skipped_context` and uses the legacy repair slot, never a silent short retry. Samples still use at most three planner calls with unchanged CRC32 seeds, vote and early agreement stopping.

`intent.py` records original code-point spans and source references, known values and explicit unknown fields. Deterministic extraction only establishes exact boundary-aligned names with unique identities/roles and complete bound source provenance. Missing bindings, source errors, ambiguous names and paraphrases remain unknown. A mentioned name does not force a filter. Comparison checks cover nested leaves, comparison filters and denominators; known curated fields compare measure, canonical unit, grouping, operation, output/cardinality and period/current comparison-base ASTs. Corrective changes in measure or role remain legal when they resolve the actual contradiction.

The optional model extractor runs one blind nonthinking1024 temperature-zero call per `solve` question, before candidate retrieval/sampling, with original question/as-of/profile and DSL catalogue, without plans/examples/answers/gold. Structure/value/span/provenance failures become unknown and retain cost/error telemetry. Model interpretations are hypotheses: their semantic contradictions are observed, not trusted to reject valid plans. Only independently source-verified entity-role contradictions can enforce repair in that arm. Extraction is absent when intent/retrieval is inactive. Direct `run_sample` callers can supply an already validated `intent` contract to reuse it; question-level extraction caching lives in `solve`.

## RED to GREEN evidence

Observed missing-option/telemetry failures (7 recovery/config/attempt cases); missing schema/prompt interface failures (11 cases); HTTP-boundary tests against restored baseline client failed on the absent `response_format` parameter (2 cases), then passed with the implementation restored. Additional RED cases exposed broad schema output acceptance, invalid model values, non-entity false role conflicts, comparison-base/unit normalization and conflicting alternatives; targeted fixes passed.

Generic discriminating fixtures cover cups versus all units (executed quantity differs), revenue versus count (corrective repair executes count=1), group versus item, staff versus customer, totals versus rankings, ordered amounts versus tables, source ambiguity/errors, invalid model hypotheses, restricted example pools, recursive schema output and explicit null/default syntax. No benchmark-derived phrase classifier was added.

Final focused verification: `.venv/bin/python -m pytest tests/test_plan_pipeline.py tests/test_plan_prompt.py tests/test_plan_planning.py tests/test_plan_intent.py tests/test_plan_json_schema.py tests/test_plan_llm_format.py tests/test_plan_schema.py tests/test_plan_identity.py -q` → **158 passed in 14.44s**. `git diff --check` passed for the modified owned files. Full-suite execution is left to the frozen integration owner as explicitly requested; no actual server schema probe, GPU inference, accuracy uplift, runtime saving or full natural-language intent coverage is claimed. Period comparisons currently compare supplied ASTs rather than proving arbitrary calendar equivalence. The full recursive/conditional schema remains an opt-in, unprobed server experiment.

## Scoped review remediation

Addressed the two important findings in `task-5-review.md` and the source-only prompt integration observation. Eight focused regression cases were observed RED before implementation, then GREEN:

- Exact name spans are now resolved against every applicable named role through `NameIndex.resolve` before asserting a unique source-backed role. Accent/canonical cross-role matches and multi-identity ambiguity remain unknown; the existing unambiguous source-backed contradiction still repairs. This also protects the independently sourced entity slice in model contracts.
- `gt.other` numeric leaves accept omitted or explicitly null `by`, `pick`, `having`, and `compare` properties. Actual grouping, pick, threshold, or comparison objects remain rejected. Tests cover each selector in both direct and recursively nested plans.
- `dsl_text(..., extended_tools=False)` and `build_messages(..., extended_tools=False)` now select an immutable, fully rendered legacy DSL snapshot embedded in `prompt.py`. It was taken from pre-extension revision `175cdde`, preserving its existing measure/comparison filtering and source-control text rather than trying to remove new grammar with regexes. The selected core-measure rendering is pinned to SHA256 `5f2284484fc51940f5d4624180e2dda3f16d54c46a2bc74f4ff3f5860bc09764`, independently calculated using the baseline renderer and document. Explicit `extended_tools=True` reads the evolving live DSL; the pipeline forwards the configuration. New age-bucket syntax is visible only in that extended prompt arm.

Fresh scoped validation: `.venv/bin/python -m pytest tests/test_plan_pipeline.py tests/test_plan_prompt.py tests/test_plan_planning.py tests/test_plan_intent.py tests/test_plan_json_schema.py tests/test_plan_llm_format.py tests/test_plan_schema.py tests/test_plan_identity.py -q` → **166 passed in 17.80s**. Owned-file `git diff --check` passed. No full-suite repetition, inference, server schema probe, downloads, dependency changes, or edits to Task 3/4/6 ownership were made during remediation.
