# Ordered clause prototype (isolated, not merged)

Baseline: current main working-tree src snapshot, 58 files verified in BASELINE_MANIFEST.json. Main production is untouched. An explicit /tmp snapshot was authorized, so no worktree metadata or commit is created. Baseline focused intent checks: 9 passed. Existing dependencies and data are symlinked read-only by convention; source/tests are independent copies.

## Root cause

The current contract has one value per field. check_intent walks all plan leaves and applies a global known measure/period to each. TRAIN q_0183529f9d61 describes N consecutive months ending at an anchor; extraction mistakes the anchor month for the complete period. Its valid April/May/June children are all required to use June. The public counterpart q_62010007db00 enumerates months but gets no period/output contract, allowing weekday filters and a ranked month table.

The other three public mismatches are distinct atomic semantic gaps: q_0a9819711554 asks new-debt then collected-debt in order, but the first child becomes revenue; q_bfbe25641230 asks collection but an initially wrong returned-order interpretation survives repairs; q_b4171cc74531 asks import-minus-sales but loses the import operand. An ordered contract provides slots for the first case. The second needs debt-action extraction, and the third needs a separate operator/operand contract, not an ordered answer list. They are not claimed as covered by this month prototype.

## Contract

A native deterministic ordered_clauses proof contains ordered child field contracts and original-question/source evidence. Root fields state ordered_items/list-items. Child i owns its measure, period, operation, scalar output, empty grouping and exact unfiltered predicate scope. A model-supplied ordered_clauses annotation is ignored by validate_evidence; it can only be reconstructed independently from the original question and source.

The checker requires one flat list with exactly N children. It aligns index i to child i, combines inherited common facts with that child's owned fields, recursively runs the existing field checker, and prefixes findings with the actual child path. Unsupported, unanswerable, nested, missing, extra and reordered children fail explicitly. Common facts not overridden by the child remain checked. Lists without this proof retain all existing intent checks.

## First closed extraction

Only unfiltered revenue requests are extracted: explicit enumeration of 2..12 month tokens followed by an each-month amount request, or 2..12 consecutive months ending at one month with an explicit oldest-to-newest/newest-to-oldest order. Full matching consumes the entire request. Yearless month tokens are resolved by the existing native period resolver using as-of; no independent year heuristic is introduced. Mixed explicit/implicit years, duplicate months, ambiguous short dates, alternatives, winner requests, extra measures/filters, quotes and source-name collisions do not authorize a closed proof. Readable complete source bindings, a dated amount source and the recorded revenue capability are required. No source_plan shortcut is added.

An ending-month cue independently marks its month as an anchor rather than a complete global period. That one period fact stays unknown even when a compound or unsupported series cannot be fully closed. Other fields and all ordinary lists keep their existing checks.

## Validation

New fictional tests first demonstrate wrong global-anchor enforcement, then valid rolling series across year boundaries, explicit reversed enumeration, per-position measure and period changes, exact lengths, unsupported/nested children, shared entity facts, missing sources, literal overlaps and compound/negative requests. Validation does not use question IDs, gold answers or benchmark numeric parameters. No model call, full suite, merge or commit is authorized for this prototype.
