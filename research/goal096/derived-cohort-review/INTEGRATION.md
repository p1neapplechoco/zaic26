# Main integration of derived-cohort source-fact binding

The reviewed patch is now applied to main `src/plan/source_facts.py`. Frozen V48 and the running pod were not edited. This integration changes one production file (4 additions, 3 removals), adds `tests/test_plan_derived_cohort_requirements.py`, and introduces no new dependency, cache version, source adapter, example, business rule, synonym map, or answer lookup.

## Mechanism and correction

`_question_span` interpreted the beginning of `nhóm được ...` as a stored catalog classification, allowing `_source_preflight` to certify the whole request as unanswerable merely because `item_group` was absent. The existing engine could already execute the actual requested Rx attribute filter. Separately, the existing early return for active relative cohorts erased other independently requested literal group fields anywhere in the same question.

The bounded relative-clause grammar now recognizes passive `được` and removes only the matching derived-cohort occurrences. A separate literal item/customer group remains required. The two callers of `_question_span` (`requested_source_facts` and `verify_source_fact`) share this correction. Raw inventory closure, source fingerprints, literal identity masking, medical requirements, engine absence proof, request/repair checks, and voting remain intact.

The new test module creates its own three small CSV source sets, reads no public questions/answers or teaching-export artifacts, and freshly rebuilds raw and semantic caches. Its original revenue expectation is hand-derived: non-Rx rows contribute **29 + 31 = 60**, while a cancelled 1000 row contributes zero; the total including the Rx sale is 73. The only test double provides an authored plan at the external planner boundary. Source proof, intent/scope checks, compiler, engine, and final typed prediction run normally.

Controls cover uppercase/accentless text, item/customer noun orders, active/passive mixed requests in both orders, missing literal groups, recorded quoted groups named “Được chọn” and “Khác” (29 and 44 revenue), an unavailable Rx attribute, an unknown purity cohort, incidental/negated group mentions, and an independently required medical-suitability fact.

## Evidence

- Untouched-main RED: **12 failed / 13 passed / 0 errors** across 25 new cases (11.87 s).
- Fixed-main GREEN: **25 passed / 0 failures/errors/skips** (13.24 s).
- Focused regression run: **371 passed / 0 failures/errors/skips** across the new module and ten existing source-fact, closure, literal-binding, request-entity, executor-UA and pipeline/preflight modules (101.23 s).
- A separate nonmutating countercheck demonstrates that adding only `duoc` to the old whole-question early return would erase a literal `nhóm Chăm sóc` dependency (`[]`); the actual occurrence-local fix retains `['item_group']`.
- `git diff --check` for the owned source and test module exited 0.

Exact logs, JUnit XML, mutation receipt and per-file SHA256 pins are in `research/goal096/runs/cohort-integration/`. The test temporary directories are outside the checkout on the main filesystem; no serialized cache is transferred to another DuckDB runtime.

| File | SHA256 |
| --- | --- |
| `src/plan/source_facts.py` | `067714eded7d13e3c79847abad92f9909bd9cdb48e37c624546c1f75513b2c79` |
| `tests/test_plan_derived_cohort_requirements.py` | `6c8905d2bd2ca7d2357777c7655cb37e33df6c76edbbd468d3621eefd5d585c3` |
| `red.log` | `90b209e8d54c5a9e97e4de7bc02ee6bd672024abc4224fe516c80744e8097866` |
| `green.log` | `0a8437e49b2d5e33ae708a20b4ed2320c44ed6335a7f9b155163a9b68f75a9f0` |
| `focused.log` | `a06e3dfda86aebdb5b86322e0a6b5656a0b6cae4cd250876162392f0f6ca5279` |
| `focused.xml` | `9ce05147f290c0f883fa8bbc7a8a930b578448fb05edf918f9f1853ced58266a` |
| `VERIFICATION.json` | `8e4bc80a8d875570b509ea7c26b00a49a658d2f9aaaff3242b33876cad60a04b` |

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests/cohort-integration-tmp \
  .venv/bin/python -m pytest -q \
  tests/test_plan_derived_cohort_requirements.py \
  tests/test_plan_source_facts.py tests/test_plan_source_fact_requirements.py \
  tests/test_plan_source_fact_bindings.py tests/test_plan_source_request_closure.py \
  tests/test_plan_customer_group_requirements.py tests/test_plan_fact_preflight.py \
  tests/test_plan_fact_pipeline.py tests/test_plan_executor_ua_proof.py \
  tests/test_plan_goal096_absence.py tests/test_plan_request_entity_evidence.py \
  --basetemp=/home/pineapple/.cache/zaic26-tests/cohort-integration-focused \
  --junitxml=research/goal096/runs/cohort-integration/focused.xml
```

Root explicitly reserved the complete suite and commit for coordination, so this agent did not run the full project suite or commit. No model/GPU/remote/network calls were made and no new public PA gain is claimed. This remains a bounded request grammar; it does not infer every possible cohort paraphrase or invent missing source attributes.
