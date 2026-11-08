# Task 3 — recorded attributes and dated debt

Implemented in the shared rework-v4 worktree, based on bbcc434. No public answers, individual HOLDOUT questions, weights, new dependencies, inference helpers, or business-ID heuristics were used.

## Public interfaces and integration contract

- `Semantic`, `Query`, `compile_value`, and `evaluate` call shapes are unchanged. `SEM_VERSION=19` invalidates older semantic caches.
- `write_tables(..., deliveries=None, item_attributes=None, order_terms=None)` appends optional frames. Existing positional arguments retain their order.
- New `SCHEMA['item_attributes']`: `ik VARCHAR`, nullable `rx BOOLEAN`, `ingredient/brand/size/model_line VARCHAR`, one row per canonical item. Catalogue and sold-line recorded values reconcile; incompatible populated values yield field-scoped errors rather than arbitrary precedence. Recorded device catalogue values win over permitted device-name derivation.
- New `SCHEMA['order_terms']`: `order_id VARCHAR`, `due_date DATE`, `debt_days INTEGER`, `source VARCHAR`. Explicit and derived dates must agree. Unknown due dates do not satisfy overdue/non-overdue filters.
- Extended `payments` retains existing `order_id,d,amount` and adds `payment_key,kind,source,source_row`. All compatible ordinary receipt sources are bound. Keys use physical source/sheet plus receipt code; duplicate keys with equal order/time/amount count once, conflicting keys fail debt queries. Unkeyed rows retain distinct source-row identity even with equal date/amount. Contract summaries and instalment repayments have separate roles and are excluded from ordinary receipt ingestion; Task4 reconciles their obligation/payment relations.
- `_build` now also returns `item_attributes`, `order_terms`, `attribute_fields`, `attribute_basis`, `size_basis`, `rx_complement`, and `source_errors`. Runtime optional-family errors use the existing `{source,family,roles,measures,fields,critical,error}` shape and do not mark unrelated sales as norm_fail. Missing declared terms are optional due-field errors; explicit contract summary roles distinguish auxiliary obligations from missing shared sales.
- `make_profile(..., attribute_fields=None, size_basis=None)` appends optional arguments. Profiles expose `attribute_values` (all exact legal recorded values), existing top values, `attribute_basis` (`catalogue`, `recorded`, `device_name`), `size_basis` (`catalogue`, `cafe_suffix`, or null), and `rx_complement`.
- `NameIndex` includes all named attributes and catalogue-only item labels. Attribute equality preserves Unicode/case/spacing normalization and punctuation: `A + B` remains distinct from `A B` and from `A`. Equivalent attribute spellings share one recorded representative for grouping. No approximate names or ingredient membership inference.

## Shared schema API (Task5/Task4)

- `ARG_PROPERTIES`: mutable dictionary `arg_name -> JSON Schema fragment`. Defines core arguments plus `age_buckets`; reserves `date,n,target_price,direction,occurrence,min_batches` for Task4 to enable and refine.
- `CORE_ARG_KEYS`: exact `frozenset({'status','base_unit','unit','sold_before','per_day','min_orders','agg'})`.
- `MEASURE_ARGS`: dictionary `measure -> frozenset(allowed argument names)`, with optional global arguments `sold_before,per_day` included. Runtime rejects unknown keys, wrong primitive types and invalid core enums/bounds. Reserved names are not enabled on measures yet.
- `validate(plan, enabled=None, comparisons=None, fields=None)`: optional field-rule guard recurses through list plans, `gt.other`, and share/pct_vs filter branches. It also guards `by:debt_age_bucket` as `debt_age`. Nullable `where` remains valid. `having` requires a recognized comparison, finite numeric value, and grouping.
- `FIELD_RULES` and `enabled_fields(rulebook_text, profile=None)` provide row-hash guards independently of measure availability. Guards cover rx, ingredient, size, brand/model_line and debt predicates; size/device-brand guards honor profile basis. Two narrowly reviewed public compatibility entries were added for `Mẹ và bé :: Số sữa, size bỉm` and `Cửa hàng điện thoại :: Dòng máy, hãng`. Public `unit_price` availability and all pre-existing measure guards remain unchanged.

## Semantics

Nullable rx parsing accepts native booleans, numeric 1/0 and documented TRUE/FALSE/1/0 strings; malformed truth values cause dependent field errors. The stored unknown flag remains null. The pharmacy non-prescription complement is authorized only when a declared, bound/readable rx catalogue exists without relevant source/parse errors; catalogue-less data cannot turn into all-false. Explicit blank catalogue size remains blank despite digits or suffixes in the item name. Legacy suffix matching is retained only in a source/profile mode with café evidence and no declared size column. IMEI-backed sold device identity permits phone brand/model derivation, retaining 4G and trimming at numeric GB capacity; accessories are excluded.

Debt state consistently uses `D=min(requested_end,as_of)`, including both payment replay and age. Age/due/overdue filters apply after positive outstanding balances and approved cancellation/COD/marketplace exclusions. `debt_age`, `due_date`, and `days_overdue` are scalar comparison fields on debt state measures only. `by:debt_age_bucket` requires `args.age_buckets`: 1–32 strictly increasing nonnegative integer edges starting at zero. Groups are half open, final group open: `[0,30)`, `[30,60)`, `[60,inf)`. A single edge `[0]` works. Direct compiler entry also validates edges before SQL construction.

## Observed RED → GREEN evidence

- Initial complete hand-derived fixture suite: **9 failed, 1 passed** for unsupported attributes/groups, wrong recorded size, missing attribute absence, debt age 60 versus requested cutoff age45, unsupported buckets, missing duplicate-receipt conflict and missing shared argument catalogue. Then **10 passed**.
- Added unsold-item zero fill, nullable where, malformed due-date scope and phone derivation: **4 failed, 11 passed**, then **15 passed**.
- Added field guard: ImportError for missing `enabled_fields`, then **21 rule/field tests passed**.
- Added numeric nullable rx, single-edge bucket and explicit contract/repayment roles: **4 failed, 3 passed**, then **24 passed**.
- Added missing-declared terms scope, bucket field-guard bypass and malformed having cases: **7 failed**, then **31 passed**.
- Added exact ingredient punctuation: observed ambiguous `A + B` versus `A B` failure, then fixed normalization.
- Added sale-line malformed rx: observed DuckDB bool conversion failure (which would affect revenue), then replaced it with a scoped field error.
- Final new focused file: `.venv/bin/python -m pytest -q tests/test_plan_attributes_debt.py --tb=short` → **34 passed, 15.67s**.
- Affected compiler/engine/schema/names/rules/source identity plus then-current new tests: **219 passed, 86.67s**, one multiprocessing fork DeprecationWarning.
- Earlier wider scoped run including semantic normalization tests: **271 passed, 125.85s**, two identical fork DeprecationWarnings. This already exercised real tiny-source builds and existing train semantic regressions; it was not repeated.
- `git diff --check` for owned files: clean.
- One existing DEV/train oracle run was started (`scripts/plan_oracle.py --out outputs/task3_dev_oracle.json`); final result will be appended when it completes. No full suite or repeated heavy train builds were run.

## Deliberate limits / next task

Task4 must integrate `semantic_relations` and unify contract principal/upfront/instalment repayment behavior with general debt; this task preserves those distinct roles without misclassifying their records as ordinary receipts. Existing import/stock filter/group whitelists remain unchanged; catalogue-only items resolve by their recorded labels/codes. All optional error gates must continue to run before typed source absence. Café mode uses recorded café-name evidence; catalogue size always wins. The newly reserved argument schemas are definitions, not claims that those capabilities are enabled.
