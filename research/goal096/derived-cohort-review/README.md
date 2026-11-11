# Derived cohort source-fact binding review

Frozen V46 falsely certifies `synth_dispensary_validation:pharmacy_nonrx` as unanswerable. The original fictional source records an Rx flag and the complete non-prescription complement, but has no catalog group column. The request asks for revenue from products outside the cohort marked prescription. Its authored plan `revenue(2047-06, rx=false)` executes to **920000**. The baseline instead binds the text `nhóm đ` to an absent stored `item_group` and exits `solve()` as `source_verified` before any planning.

The isolated candidate changes only `_question_span` in `src/plan/source_facts.py`. The existing relative-clause grammar now recognizes passive `được`, and filters derived cohort mentions individually. A separate literal group in the same question still requires its own source fact. There is no Rx-specific phrase, product/business mapping, answer lookup, planner/engine/vote change, or weakening of the raw inventory proof.

The occurrence-local filter matters: a whole-question `được` guard erased a separate literal `nhóm Chăm sóc` requirement and allowed an unrelated 920000 answer. `mixed-cohort-red.txt` preserves that counterexample. The final fixture requires the correct source-verified unanswerable result for that mixed request.

Verification:

- `baseline-red.txt`: the exact business-answer regression fails under frozen V46, along with three generic passive cohort cases and a purity-cohort false absence. The authored plan already executes correctly before the fix.
- `candidate-green.txt`: **12/12** source-native regression methods pass. `candidate-pipeline-records.json` records actual `solve()` outputs, source certificates and executed SQL. The exact original request now returns `number:920000`, status `agree`, with no fabricated group certificate.
- `focused-regressions.txt`: **257 passed** against the isolated candidate across source facts, required facts, literal bindings, request closure, absence contracts and preflight tests.
- `derived-cohort-review.patch` passes `git apply --check` against an isolated frozen-V46 source tree. It is unapplied to main/frozen/runtime sources. `verification-manifest.json` confirms that `plan/source_facts.py` is the only changed copied source file, pins the original fictional CSVs/README, and independently sums the native CSV revenue to 920000.

The new tests rebuild raw DuckDB and semantic data from the actual fictional CSV bundle under `local/goal096-sft-export-v45/synth_dispensary_validation/split`. Existing serialized databases are never copied. This local run used DuckDB **2.0.0**; test caches are separated by runtime version, so a run under 1.5.4 rebuilds its own source cache. The control implementation is frozen V46; examples are disabled to isolate preflight. A deterministic authored-plan chat transport is the only stub. Source verification, `solve()`, voting, compiler, engine and typed output all run normally. Tests assert business answers, not chat-call counts.

Negative controls preserve a genuinely missing catalog group, a genuinely missing customer group, a recorded literal group and its real revenue, a quoted literal group whose label contains passive words, a negated group mention, active relative cohorts, actual medical-suitability requirements, and an unrelated unavailable attribute. Unknown derived attributes remain unbound/unsupported; they do not acquire an absence certificate merely because a stored group field is absent.

No model, GPU or network calls were used. No production source, production tests, frozen source or live runtime was edited. This is not a model-quality, full-public PA, or promotion claim. The grammar remains bounded; this fix does not claim to understand every possible cohort paraphrase.

```bash
# Expected RED control; uses frozen V46.
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python research/goal096/derived-cohort-review/test_derived_cohort.py

# Isolated candidate, source-native rebuild and real pipeline execution.
DERIVED_COHORT_SOURCE="$PWD/research/goal096/derived-cohort-review/candidate" \
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python research/goal096/derived-cohort-review/test_derived_cohort.py
```
