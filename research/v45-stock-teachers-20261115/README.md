# Fictional stock retrieval teachers

Four newly authored source bundles certify one base-unit `stock` plan and three direct `stock_big` leaves. They cover explicit and default package units, base-unit remainders, partial returns, expired inventory, cancelled sales, and a historical cutoff with dated returns. Their item names, dates, quantities and wording are invented from the tool contract.

Build into a fresh directory:

```bash
.venv/bin/python research/v45-stock-teachers-20261115/build_teachers.py --out research/v45-stock-teachers-20261115/certified
.venv/bin/python -m pytest -q research/v45-stock-teachers-20261115/test_builder.py
```

`certified/examples.jsonl` preserves the exact original 238-row byte prefix and appends four rows with only `business_id`, `question`, `as_of_date`, and `plan`. The receiving run keeps `n_examples=2`. Numeric results never enter those new retrieval rows.

`certification.json` binds fresh V2 source execution to separate integer raw-row calculations, source identities, reviewed request slots, two distinct executable wrong plans per teacher, and source perturbations. Three additional nested-list plans must be rejected. The historical case separately changes future receipts and returns while preserving its cutoff result. Source bundles and Gregorian calendars are retained; temporary source capsules and DuckDB caches are removed.

The only existing content inputs to the builder are the unchanged R0 pool, approved rulebook, frozen V45/V2 source code and source split-ID configuration. It does not read target questions, target raw shop files or target answer references, and makes no model, GPU, network or training calls.

Before model startup, use `build_teachers.verify(teacher_dir, source=verified_v2_source)`. This checks the entire artifact closure, original prefix, new pool hash, certificates and all 59 source files without depending on original local paths. The certificate establishes source/executor correctness; retrieval exposure and quality gains require a separate paired run.
