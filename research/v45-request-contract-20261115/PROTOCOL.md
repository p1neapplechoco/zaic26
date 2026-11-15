# V45 request contract implementation plan

> **For agentic workers:** Use subagent-driven-development for the independent evidence helpers; root owns integration and native execution.

**Goal:** Test whether independently proved rolling windows and explicit totals improve complete pipeline answers beyond selected V45, toward public PA 0.95+.

**Architecture:** Derive a research candidate from immutable V45 source58. Add two question-evidence helpers and narrow integration in `intent.py` and `scope.py`; execute through the original planner, validators, SQL engine and voting. Unknown wording preserves the original contract, rather than adding an UNKNOWN field to all prompts.

**Tech stack:** Existing Python, marimo, DuckDB and pinned Gemma/vLLM environment. No dependency or weight change.

**Spec:** `research/v45-model-rerank-public-20261115/REPORT.md` and its three post-grade source-audit matrices; user authorization to solve pipeline mechanisms and perform Molab experiments.

## Constraints

- Preserve original R0-238, config29, CACHE8/SEM36, model revision, repairs, voting and abstention.
- Never edit frozen V45 or the selected Docker source. Generated candidate source is isolated and ignored.
- No question/business/answer rules, public synonym pairs, reference-driven aliases or reference access during inference.
- Explicit source identity collisions, conflicting/quoted/negated/ambiguous requests remain unknown.
- Raw/model/prepared inputs are shared read-only on Molab; do not duplicate large files locally.
- Positive total evidence must not outlaw legitimate daily averages. The known snapshot restriction is not imported as another bundled candidate.

## Review focus

- Daily averages containing the word total must not become total-only requests.
- A rolling count must not authorize a table with the same number; an independently requested table remains meaningful.
- Mixed/ordered/nested requests must not inherit a total statistic into an unrelated child.
- Model-provided annotations must not manufacture evidence or mutate unknown contracts.
- Ambiguous request prompts must remain byte-identical to V45; only advertised evidence may change.

## Task 1: Explicit period-total evidence

**Files:** `research/v45-request-contract-20261115/statistic.py`, `test_statistic.py`.

**Interface:** `total_evidence(question, names, profile, base) -> dict | None`; return a known `statistic` entry with value `period_total` and exact question spans only for a complete explicit-total flow request. No new UNKNOWN entries. Default `per_day` and explicit false are equivalent.

- [ ] Write and run failing fictional positive/counterexample tests.
- [ ] Implement the helper without debt synonym or answer rules; preserve rate, mixed and unexplained requests as unknown.
- [ ] Run tests and review request/source-name collision boundaries.

## Task 2: Inclusive rolling-day evidence

**Files:** `research/v45-request-contract-20261115/rolling.py`, `test_rolling.py`.

**Interface:** `rolling_evidence(question, names, profile, as_of, calendar=None) -> dict | None`; return a known `period` entry using existing `last_n_days` plus its owned span. Prove one nearest-day window under rulebook §2, or an explicit inclusive-today rolling phrase. Check resolvable date bounds. Only the new owned rolling span is reserved against entity admission.

- [ ] Write failing fictional boundary, ambiguity and numeric-identity tests.
- [ ] Implement the helper using existing date resolution, preserving unknown for conflicting scope.
- [ ] Run tests; retain independently written entity requests and equivalent explicit ranges.

## Task 3: V45-only integration and native evaluation

**Files:** research-only `build_candidate.py`, integration tests, native study helpers, `PROTOCOL.md`.

- [ ] Verify source58/R0/config pins; build exactly the two helpers plus narrow `intent.py` changes.
- [ ] Independently rederive proofs in evidence validation; check `period_total` during the original intent gate and only reserve new rolling spans.
- [ ] Prove positive repairs are constrained, rejected claims cannot alter evidence, and unrelated prompts remain unchanged. Run existing relevant controls.
- [ ] Freeze code and protocol before native source-only coverage. No labels in runtime inputs.
- [ ] Run a fresh concurrent baseline/candidate TRAIN pilot only when the changed contract is exercised; report both outcomes and actual costs.
- [ ] If evidence warrants a full PUBLIC1000 test, keep all questions and references local until actual terminal closure and private archive verification.
- [ ] Publish verified essentials privately, preserve selected V45 unless complete evidence improves it, commit/push important results and remove redundant recovery copies.

## Initial decisions

The two helpers are separate implementation tasks; root alone edits the generated integration. Existing repair identity is retained: repeated plates do not prove equivalence of model categories. The prior goal turn made progress by completing and preserving the full selector comparison; it established a regression, not achievement of the 0.95+ objective.

Ruling: reserve a newly proved rolling span in both intent entity admission and scope checking. Scope independently matches source labels and would otherwise still authorize table 13 from a 13-day count. This requires a narrow second modified module, `scope.py`, and does not import the historical general numeric-mask bundle. Model period annotations lose the new reservation metadata unless the original question independently rederives it.
