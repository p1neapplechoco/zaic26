# Fictional domain teachers

This corpus tests richer retrieval at the existing two-example setting. It adds source-derived plan demonstrations for three completely invented businesses; it does not establish an accuracy or training gain.

Run from the repository root:

```bash
.venv/bin/python -m research.goal096.teaching.build_teachers
.venv/bin/python -m pytest research/goal096/teaching/test_builder.py research/goal096/teaching/test_worlds.py research/goal096/teaching/test_phone.py research/goal096/teaching/test_exports.py -q --basetemp=local/goal096-teaching-tests/recheck
```

`phone.py` and `worlds.py` author CSV rows, README column definitions, questions, source scopes, plans and counterexamples. All dates are 2046 or later. Native generated CSV/SQLite/Parquet/calendar data stay under `local/goal096-teaching/`. The builder uses the real source preparation, policy/DSL validation, intent consistency checks and engine, with no model calls or fixture-status overrides. Its only existing data inputs are the approved public rulebook definitions and the unchanged 238-row example pool; it does not load public/holdout questions, target answers or source rows.

Each candidate must pass:

1. Independently authored output, ordered measure, period, predicate, argument and comparison constraints; required literal identities and ordered phrases; an exact hash of the reviewed question and constraints.
2. Native source bindings and all declared measure, field, capability and profile requirements.
3. Engine equality to a separate raw-row calculation using Decimal money/percentage arithmetic, distinct identity sets and source-identity witnesses.
4. Two distinct executable wrong-plan mutations, each producing a different result from the intended plan.
5. Source rebuilds for a relevant change and an irrelevant change, with the expected changed/unchanged result and raw-reference agreement.

Focused regressions also reverse every source table and verify the independent references, identity witnesses and perturbation dependencies. Accidentally matching mutants, duplicated mutant plans, changed requests, reversed clause plans and missing capabilities are rejected. Failed candidates remain quarantined in `certification.json`; they never enter the exports.

The request constraints are a curated certificate, not a general natural-language interpreter. They cover these authored scalar/percent/flat-list requests and explicitly enumerated slots. Unknown intent fields stay unknown; matching hashes do not prove arbitrary paraphrases. A new question or changed scope requires independent review and a new certificate.

Files:

- `examples.synthetic.jsonl`: exact four-key retrieval rows: `business_id`, `question`, `as_of_date`, `plan`.
- `examples.combined.jsonl`: the unchanged 238 base rows followed by certified synthetic rows, for the separate quick corpus experiment.
- `teachers.jsonl` and `validation.jsonl`: rich sidecars with fictional-source profiles, provenance, independently authored requirements and stable pair/source/profile/file hashes.
- `certification.json`: executable mutation and source-perturbation receipts, hashed execution results and raw identity witnesses. Numeric answers are not exported as teaching inputs or plan targets.
- `manifest.json`: explicit fictional-business allowlists, source-code and policy pins, export hashes, counts and limitations.

The validation worlds use different source identities, product/customer/staff names, values, years and wording; their concepts overlap the training worlds. Validation is a synthetic perturbation check, not a public/holdout generalization estimate.

Existing retrieval checks enabled measures, comparisons, fields and DSL surface. This work audits required source capabilities but adds no runtime capability filter. A benchmark loader must decide eligibility using the receiving source profile. For future SFT, project only `question`, `as_of_date`, `source_profile` to `plan`; certificate/reference metadata are not model inputs. The later formal DEV pilot must derive its own filtered base views, remove validation seeds from both corpus arms and quarantine the four legacy unanswerable/reason rows. The combined quick-experiment artifact deliberately preserves the current base pool.
