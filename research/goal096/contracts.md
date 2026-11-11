# Scalar quantity contract preservation

The scalar contract extension changes `src/plan/intent.py` and adds fictional tests in
`tests/test_plan_goal096_contracts.py`. Its subsequent compiler review and
quantity-completeness fixes are documented in [quantity-completeness.md](quantity-completeness.md).
It does not introduce question-ID routing,
answer lookups, shop-specific aliases, or numeric parameters taken from references.

## Root cause and bounded change

V43 already has a conservative source-backed quantity-cohort proof, but it accepts
only a leading total frame: “Cộng mọi mặt hàng tính theo UNIT, … bán … bao nhiêu
UNIT”. The equivalent reversed complete request, “Bán … bao nhiêu UNIT, tính tất
cả mặt hàng bán theo UNIT”, retains only a weak unit hint. Its output shape can
therefore drift to a table. A saved public residual exhibits that drift.

The added fullmatch recognizes this reversed frame. It reuses the existing source
unit domain and exact identity-overlap checks. Both occurrences must use the same
source-recorded unit. Every item must have one known base unit, and a recorded
alternate use of that unit by another base-unit cohort prevents a proof. Missing
sources, unknown base units, negative/compound/distributed requests and source
names that overlap the grammar remain unknown. The contract retains original
question character spans and the bound catalogue source identity.

`source_plan` now builds a scalar `qty` plan only when the deterministic contract
already proves a single unfiltered aggregate, known period, no grouping, numeric
scalar output, and the exclusive `base_unit` argument. This also closes the
previously established leading frame. It does not execute partial/model contracts
or infer a conversion factor.

## Verification

- Red: the original implementation produced 12 expected assertion failures and 5
  passing counterexamples in the initial 17-test file. Failures covered missing
  scalar output/direct plan and unsafe weak-unit hints for ambiguous reversed
  requests. The system `pytest` lacked `duckdb`; all actual verification used the
  repository `.venv/bin/python -m pytest`.
- Green: 20 final fictional tests pass, including arbitrary 2038 dates, source
  names, ambiguous units, incomplete requests, and independent missing-source
  cases. The real executor returns the hand-derived sum 2 + 5 = 7 for the two
  proven cohort frames while excluding the eleven-unit other cohort.
- Existing quantity-unit suite: 52 tests pass.
- Adjacent source-plan suites: 262 tests pass across phone financial, sold-device,
  debt snapshot count, counter channel, ordered payment pair and shift comparison.
- `git diff --check -- src/plan/intent.py` passes. No whole-repository pytest,
  network/pod calls or inference was run in this slice.

## Saved-plan replay

The replay compares intent code pinned to V43 commit `54e4299` with this candidate
on all 1,000 saved fresh-V38 public records. Prepared semantic JSON and DuckDB
files are checked against `full-public-v38/frozen-artifacts.before.json` before
loading. Both variants share the local NameIndex/executor runtime and use the
explicitly enabled shift policy. It measures contract/source-plan coverage and
rejection of saved plans; it does **not** measure fresh model accuracy.

All 28 selected prepared files match their frozen hashes. All 1,000
question/business/as-of/text identities match the public question inventory.

| Saved-public contract coverage | V43 | Candidate |
| --- | ---: | ---: |
| Questions with a deterministic source plan | 43 | 44 |
| Of the 66 saved V38 residual questions | 2 | 3 |

Only one question changes contract fields: `q_1f7113a48e4b` (dev_010). The five
changed fields are measure, unit, grouping, operation and output. Both saved final
table plans gain contradictions for grouping, operation and output. The candidate
source plan is scalar `qty`, `args.base_unit: goi`, period `yesterday`; it passes
intent and scope checks and executes with result type `number`. Its numeric
answer was not compared to a reference. The other 999 question contracts and
their source plans are unchanged in this replay.

The two existing V43-covered residuals are `q_5df03c21af61` (order-count shift
comparison) and `q_d08785ea5577` (average sold-device revenue). This is pre-existing
contract coverage, not evidence that either fresh V43 outcome is correct. The
replay does not establish any PA gain or a path to .96 by itself.

Reproducibility receipts:

- Runner: `/tmp/goal096_contract_replay.py`, SHA256
  `dbf4fdb38aa83f467e405aac12e02fc937bd8bb20c85af3848eff9cc3f7b0fbc`.
- Complete replay JSON (includes all 28 checked prepared hashes and all covered
  IDs): `/tmp/goal096_contract_replay.json`, SHA256
  `479afa11e3ed9537810be9291060efd7e5a00b6f7e147368065f4a98e0b4c65f`.
- Candidate `intent.py` SHA256:
  `31359c53cbec831769c9348153a815b2ecb75a05826257ff1baa3cc4e3208b6a`.
- Saved records SHA256:
  `e71899522be88427e893b04d7bf584dabcaa1e6aab41d5f7d6daedb05a056d43`.
- Independent-score class inventory SHA256:
  `1d876aebe59e833ad810b2cd56ff1c21eab0ce27d413e4a17ca6745c4048a7dc`.
- Public questions SHA256:
  `b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832`.

Remaining areas such as prescription predicates, explicit holiday comparisons,
and broader repair scope were inspected but not changed in this slice. No claim
is made about their fresh planner behavior.
