# Independent final v5 review

Reviewed the production changes against base `1b84cd2fd45dc2ca54d2243a6bdaf8914d8008c7`, the approved design, new focused modules, connected callers, and tests. This review changed no implementation files. Findings below describe the reviewed candidate before owner follow-up fixes; the coordinator must reconcile their final disposition before freezing.

**Final disposition: all five findings independently verified resolved.** The historical findings and reproductions remain below for traceability. Final verification evidence is recorded at the end of this report. No blocking finding remains from this review.

All executable probes ran on molab through `marimo-pair/scripts/execute-code.sh`, after the dedicated `help(cm)` call. Candidate imports ran only in subprocess Python with working directory `/marimo/zaic26-v5`. No model inference, label inspection, or local tests were run.

## Must fix

1. **P1: Source absence proof ignores mixed column descriptions and undocumented recognized text columns** (`src/plan/source_facts.py:127`).

   The verifier checks raw column names and a single inferred semantic role, but does not inspect the README's per-column descriptions for contradictory facts. A real data-layer fixture with `Tên khách = "Mira, 12 Main St"` and description `tên khách và địa chỉ khách hàng, ghi chung` maps that column to `customer_name`. With an additional global line `Dữ liệu không ghi địa chỉ khách hàng.`, `verify_source_fact("Địa chỉ khách hàng?", "customer_address", ...)` returns `absent` and can authorize an incorrect unanswerable answer.

   Exact README fixture:

   ```markdown
   # Shop
   ## Cột trong `sales.csv`
   - **Mã đơn**: mã đơn
   - **Tên khách**: tên khách và địa chỉ khách hàng, ghi chung
   - **Thành tiền**: thành tiền sau giảm

   Dữ liệu không ghi địa chỉ khách hàng.
   ```

   CSV row: `{"Mã đơn": "A", "Tên khách": "Mira, 12 Main St", "Thành tiền": "10"}`. Build with the real `tiny_source` fixture. Molab subprocess exit 0, decision `absent`, reason `explicit_global_absence_with_complete_readable_inventory`.

   Missing-documentation variants are also unsafe: remove the customer-column declaration and rename the raw column to either `customer_name` or `Khách hàng`; both still return `absent`. The otherwise identical undeclared `Tên khách` variant returns `unknown` because its header does not resolve by name. Header recognition therefore bypasses the incomplete-contract safeguard.

   Minimal correction: inspect declared descriptions and reject mixed/contradictory fact documentation; preserve unknown for undocumented text columns even when their header maps to an established role. A direct fact-bearing field may return `present`; either `present` or `unknown` is safe for these counterexamples. Add both mixed-description and missing-description cases to source certificate tests.

2. **P2: Cancelled-order questions force the wrong measure** (`src/plan/intent.py:137`).

   `Số đơn hàng đã hủy hôm qua là bao nhiêu?` establishes `measure = order_count`. A valid plan using `status_count`, `args.status = cancelled`, and `period = yesterday` receives a measure contradiction. Ordinary order count uses counted orders and excludes cancelled orders, so replacing the correct measure can produce zero instead of the cancellation count. Molab subprocess confirmed this exact contradiction, exit 0.

   Leave the metric unknown when order-status modifiers require a different measure, or explicitly establish the correct status measure with a bounded rule. The same metric scan also needs conservative handling of per-order revenue phrases such as `Doanh thu trên mỗi đơn hàng tháng này là bao nhiêu?` before treating their metric as revenue. Add negative minimal pairs around status counts and averages.

3. **P2: Comparison contracts reject equivalent filter syntax and source names** (`src/plan/intent.py:354`).

   For `Doanh thu của nhân viên Mira so với nhân viên Nora tăng bao nhiêu phần trăm?`, the valid plan with numerator `Mira` and `compare.where = [{field: staff, op: eq, value: Nora}]` is rejected because the expected comparison filter omits `op`. The executor interprets omitted `op` as `eq`. A question spelling `MIRA` / `NORA` and a plan spelling candidate labels `Mira` / `Nora` also fails predicate and comparison checks although the name index resolves them identically. Both probes reproduced in molab, exit 0.

   Normalize omitted equality and independently bound name identities before comparing required filters. Preserve contradictions for reversed roles or different identities. Add equivalent explicit-equality and case/source-alias tests.

4. **P2: Relative-period boundaries become an exact scope** (`src/plan/intent.py`, original sole-period branch; owner fix in progress).

   `Tổng doanh thu từ tháng trước đến nay là bao nhiêu?` established `last_month`. The correct range `2026-10-01` through `2026-11-09` was rejected. This can force a wrong last-month answer or exhaust repairs. Molab subprocess confirmed the contradiction, exit 0.

   Leave period unknown when a relative phrase is an interval boundary. The implementation owner has already added a from/to boundary guard after this report; the coordinator should verify the regression test and final source fingerprint.

5. **P2: Driver-plus-plate sources still become repair tickets** (`src/plan/semantic_relations.py:142`).

   The new delivery exclusion checks delivery dates and batches, but omits the approved driver case. Synthetic `_build` input with ordinary sales `O1` and a separate `truck_assignments` row `{order_id: O1, plate: 59A-12345, driver: Driver}` reports `repair_tickets.status = available` and emits a repair-ticket row for the truck. Molab subprocess confirmed this, exit 0.

   Include the driver role in the delivery-only guard when there is no explicit job or warranty role. Add a driver/plate-only fixture alongside the existing delivery-date/batch test. This was pre-existing behavior, but it remains an incomplete implementation of an explicit v5 requirement.

## Other checks and limits

- Traced staff normalization through orders, lines, rates, and name lookup; found no additional blocking issue beyond the cases already addressed by task reviews.
- Traced expiry endpoint validation, customer purchase-day counting, schema separation, source fact pipeline gating, and compact card generation; no additional concrete blocker found.
- Full default tests, complete saved-plan replay, public source rebuild, and fresh paired DEV inference remain owned by the coordinator. This review did not rerun those jobs.
- The current focused tests missed mixed source descriptions, recognized-but-undocumented text fields, status-modified order counts, equivalent comparison filter syntax, relative interval boundaries, and driver-only delivery metadata.

Original verdict: Fix the confirmed source-certificate P1 and reconcile the P2 findings before final freeze. Optional planner flags should remain disabled until the planned validation gates pass.

## Independent verification after owner fixes

The production corrections were re-read locally, then tested against the uploaded molab candidate with fresh subprocess imports. No production or test files were edited by this reviewer. The only durable reviewer change is this report.

Focused command, executed in a Python subprocess through marimo code mode:

```text
python -m pytest -q -p no:cacheprovider \
  tests/test_plan_source_facts.py \
  tests/test_plan_intent.py \
  tests/test_plan_staff_identity.py \
  tests/test_plan_fact_pipeline.py
```

Observed result: **exit 0; 120 passed in 9.51s**.

A separate independent assertion probe replayed the original counterexamples through the real data-layer fixture and production helpers. Observed result: **exit 0**.

| Finding or control | Final observed behavior |
| --- | --- |
| Original mixed `Tên khách` description and address content | `unknown` |
| Undocumented recognized `customer_name` | `unknown` |
| Undocumented recognized `Khách hàng` | `unknown` |
| Declared column with an empty description | `unknown` |
| Complete documented positive contracts for all seven supported facts | All seven return `absent` |
| Original last-month-to-now range | Period contract stays unknown; correct range accepted |
| Explicit `op: eq`, proper-case source labels | Correct comparison accepted |
| Uppercase question names, proper-case source labels | Correct comparison accepted |
| Reversed numerator and baseline identities | Still rejected |
| Original cancelled-order `status_count` plan | Accepted |
| Original driver-plus-plate assignment source | `repair_tickets` remains absent |

All seven positive bounded facts were checked individually: `customer_address`, `customer_gender`, `customer_group`, `payment_method`, `staff`, `staff_rating`, and `cancellation_reason`.

The molab and local files matched these SHA-256 identities at verification:

| File | SHA-256 |
| --- | --- |
| `src/plan/source_facts.py` | `77a594a81c384d559a6f8d4588829528dc087cdede100f2a4dc623f31a90d82b` |
| `src/plan/intent.py` | `5e45eaaed6e3365104477438e799d3af7d57e1b31c9fe61b34e9a62bd28ccf03` |
| `src/plan/semantic_relations.py` | `dc2714075b98dd15b14e2417e837b46733a00df8ecb89570062fc8be04709998` |
| `tests/test_plan_source_facts.py` | `8db48e0293f0a92bf18042e2494ed0271aeed7b310c82397ae4d7412feb6d064` |
| `tests/test_plan_intent.py` | `e0a0ac44fe0bd3244b4b551eedb8fd8b7892502ac70e22a8fc88ef4effcb2fa4` |
| `tests/test_plan_staff_identity.py` | `9fe0339e4886e4e4248a4c3abbf4ba75fb6790e485d35a741c4abd8dcc168285` |

Final verdict: **No blocking findings remain from this review.** This is a source/correctness review sign-off for the verified file identities, not a replacement for the coordinator's complete default suite, source rebuild, saved-plan replay, or planned inference gates. No optional flag defaults were promoted by this work.
