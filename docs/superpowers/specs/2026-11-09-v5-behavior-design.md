# V5 source and planner behavior changes

The user approved implementation of the six improvements in the diagnostic follow-up, with pipeline behavior tests on molab. The diagnostic and prior submission remain the immutable control. This work implements candidates and measures them; a candidate must not become the production default merely because it is implemented.

## Scope and constraints

- Keep the pinned Gemma4-12B weights/tokenizer, fixed DuckDB executor, typed answers, three seeded samples, bounded repairs, and two-answer agreement.
- Most tests, source replays, and all inference experiments run on molab. Local agents may edit isolated source files and inspect evidence.
- Keep raw datasets, historical predictions, and the original notebook cells intact. Use marimo code mode for notebook edits. Keep credentials out of artifacts.
- No public-label tuning or HOLDOUT question-level inspection. Validate behavior with synthetic cases and DEV labels; public sources support a source-contract audit only.
- Preserve conservative failure: unknown identity, ambiguous facts, corrupt sources, and unsupported operations cannot become invented values or unanswerable claims.
- Keep the rejected full-document appendix and within-sample short cutoff configuration off by default.

## Source identity and role contracts

Build one roster-backed staff identity mapping used by order/line staff values, commission joins, full-name/nickname lookup, and grouping. Full names and recorded aliases must map uniquely. Calling-name normalization requires a declared source convention. Within that convention, fixed `a `, `a.`, and `anh ` honorific forms may resolve only when the roster calling-name is unique and the bare calling form is also observed; do not strip prefixes globally or invent unrecorded nicknames. Collisions remain errors. Display names must be source-backed and documented, and previous spelling aliases remain resolvable.

For repair visits, positive ticket money may establish non-warranty only under a source-defined free-warranty convention. Unknown zero-money visits remain unknown; explicit warranty with nonzero money remains an error. Delivery dates/batches/drivers with a vehicle plate cannot establish a repair-ticket ledger by themselves. The semantic cache version must change once for all source-normalization changes.

## Fact checks and semantic intent

Add an opt-in `source_fact_checks` configuration. A model may request `{"type":"unanswerable","fact":"<supported fact>"}`; its text is not evidence. Accept it only when the original question independently requests that fact and a complete, readable source contract proves absence. Present, ambiguous, incomplete, malformed, or unbound sources reject that request and leave the normal repair/abstention path intact. Keep `unsupported` distinct and reject nested fact requests initially. Certificates must record the requested fact, question span, source evidence, and decision.

Supported fact names are `customer_address`, `customer_gender`, `customer_group`, `payment_method`, `staff`, `staff_rating`, and `cancellation_reason`. This is a bounded initial vocabulary, not arbitrary natural-language absence inference. Explicit source negation is sufficient only if not contradicted by recorded fields. Semantic-profile omission alone is insufficient proof; inspect the raw/declared source inventory and preserve uncertainty about free-text records.

Extend existing deterministic `intent_checks` with strongly established output shape, metric, explicit period/unit, comparison direction/base/denominator, and required predicates. Ambiguous phrases remain unknown. Repairs and successful plans must satisfy the same contract. A literal entity mention alone must not be assumed to be a mandatory filter; ordered comparisons may distribute entities across leaves. Model-origin non-entity claims remain hypotheses.

## Tool documentation and decoder

Add `tool_docs="legacy"|"compact"`, default `legacy`. Compact cards derive names, allowed arguments, output constraints, required facts, and one valid example from the live executable surface; use an index plus relevant cards with a conservative fallback. Do not append the full v4 narrative or advertise unusable `area` support. Expose the fact-request contract only when its checks are enabled.

Keep `build_plan_json_schema` as the authoritative semantic JSON Schema. Add a separate serving-compatible structural schema, preserving explicit required fields and recursive lists. Do not rely on `if`/`then`, `uniqueItems`, or `allOf` for decoder correctness on the current backend. Existing procedural schema/surface/engine checks stay mandatory. `structured_output=True` uses this decoder; its default remains false until measured.

## Narrow executor and correctness changes

- Honor an explicit year with integer month; reject conflicting year representations and reversed/invalid intervals.
- Allow valid expiry horizons beyond 100 days with an expiry-specific, date-safe bound; retain the existing price-effect window bound. Do not make an absent lot source into zero inventory.
- Add `customer_purchase_days`: distinct counted purchase dates by canonical customer, excluding walk-ins, cancelled and returned orders. Require a customer scope or customer grouping. Guard it with the approved customer-loyalty rule; do not reuse staff active-day semantics, which include other visit types.
- Audit and test the advertised-but-unimplemented area field; keep unsupported fields off the executable surface.

## Validation and adoption

Write failing behavioral tests before implementations, run red/green on molab, and finish the full default suite. Rebuild source artifacts on the new semantic version. Replay saved DEV plans before new inference to separate executor changes from planner changes. Use fresh paired controls for model comparisons: the prior diagnostic cohort had material rerun variation. Use a frozen DEV discovery/evaluation business partition and discovery-only examples for generalization checks. Preserve complete per-question/call/token/error identities and checkpoint only explicit artifacts to private HF.

No automatic submission, public re-generation, or production-default promotion is part of implementation. A full DEV confirmation and aggregate HOLDOUT confirmation are the adoption gates after the candidate is frozen.
