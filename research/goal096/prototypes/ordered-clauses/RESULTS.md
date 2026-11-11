# Ordered clause prototype evidence

This prototype remains isolated at `/tmp/goal096-clauses-prototype`. It has not been merged or committed. Main production was not edited. Only the snapshot copy of `src/plan/intent.py` and a new isolated test file differ from the copied baseline; DESIGN.md records the contract and its limits.

## Reproduction

- Baseline intent SHA256: `fa9ca2cd82862b66553f2f48f35790a940447b9c1bb992c62423c5cc522093bf`.
- Prototype intent SHA256: `f84c39b1ab1a5d1a425fecc76962abdab4c8ae3376914af646a05790900aac62`.
- Patch: `ordered-clauses.patch`, 162 lines, relative target `src/plan/intent.py`.
- New tests: `tests/test_plan_ordered_clause_prototype.py`.
- All 58 baseline src files were byte-verified after copying; hashes are in `BASELINE_MANIFEST.json`. The patch baseline was separately checked against the unchanged main intent.py before patch generation.

## Observed checks

1. Baseline: 9 existing intent checks passed.
2. Red: two new tests failed for the intended reasons. An ending-month anchor was globally known, and an ordered pair with distinct child periods was rejected against a common global period.
3. Prototype: 193 focused tests passed, comprising 33 new cases plus existing generic intent, scalar quantity, customer ranking and shift suites.
4. Two additional real native pipeline/executor cases passed. Fictional November/December/January source rows yield the independently specified ordered answer `[11, 17, 23]`. Repeating January in all three positions produces `intent_conflict` before SQL. The planner reply is a test double; no model service is called.
5. Final new suite: 35 passed.

The extraction deliberately resolves yearless month tokens with `periods.resolve`; it does not assume the current calendar year. Tests cover November/December rolling into the previous year, January-ending series crossing a year boundary, reversed order, mismatched lengths, swapped measures/periods, nested lists, unsupported children, extra root/child filters, explicit winner requests, alternatives, extra clauses, missing sources and literal identity collisions. Original question spans are checked against exact accented text. Lists without a native ordered proof retain existing global checks.

## What is and is not covered

The two monthly wording families are prototype mechanisms for the q_0183529f9d61 anchor failure and q_62010007db00 enumeration failure. Their full source prerequisites and fresh model outcomes have not been replayed or scored here. No observed answer or benchmark numeric value is a runtime parameter.

The generic per-index checker can enforce different child measures and periods, demonstrated with a fictional debt-added/debt-collected pair. It does not extract real debt-action language or certify its payment-event sources. q_0a9819711554 therefore remains a motivation for later source-backed debt clause extraction, not claimed coverage. q_bfbe25641230 is a separate debt-action classification failure, and q_b4171cc74531 needs a binary import-minus-sale operand contract rather than an ordered-answer list.

No source-plan shortcut, aggregation arithmetic change, disabled list-check blanket, model call, network call, new dependency, fresh scoring, full test suite, merge or commit was performed. No PA or generalization gain is claimed.

Independent read-only review found no concrete correctness or false-generalization issue in the added paths and independently reran all 35 new tests successfully. It checked source-name normalization, native year resolution, future-month reordering, model annotation exclusion, strict list shape and inherited known fields. The reviewer made no edits.
