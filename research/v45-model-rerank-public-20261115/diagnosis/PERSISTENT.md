# Persistent failures in the paired public run

Both arms fail on 41 of the same questions: 13 wrong in both and 28 abstentions
in both. This is a post-grade diagnosis of the historically observed public set,
using original frozen58 / CACHE8 / SEM36. It is not an evaluation of main V68.
The global selector regressed from .925 to .917 PA and is rejected. No recovery
or progress to .95 is claimed here.

[PERSISTENT.json](PERSISTENT.json) contains all 41 cases, exact record-line
pointers, sample outcomes, source-certificate reasons, and evidence confidence.
No source, model, example pool, configuration, or production alias was changed.
No model call was made.

## What the traces establish

- Nine cases contain at least one accepted sample that the original scorer marks
  correct. Six of these finish as abstentions; three finish wrong after voting.
  They demonstrate existing tool coverage, not a safe reason to lower quorum.
- Eleven manually edited plans also match the reference when executed directly
  with frozen58 against temporary reconstructed raw/semantic caches: two metric
  corrections, two period/scope corrections, and seven recorded item-label
  substitutions. These bypass the production intent/scope gates. They establish
  engine availability only; the seven substitutions do not certify query aliases.
  Temporary caches and the intermediate probe file were removed.
- Five wrong cases select the right customer identities or debt amounts but emit
  different name/phone forms. The raw files contain multiple genuine forms for
  each customer code. The reference's preferred display is not uniquely entailed
  by the source, so these are not five automatic adapter wins.
- Eleven references are unanswerable. This review does not independently certify
  their missing facts. Frozen certificates remain unknown or the request is not
  bound. The separate sales-cost prototype's native audit stayed unknown under
  its report-prefix coverage guard; it is not credited with fixing these cases.

## Mechanisms and case coverage

**Metric binding — 3 wrong.** `q_08f075b54698` asks for order count but both arms
choose revenue. `q_0a9819711554` asks for debt added/collected; a correct selector
sample loses to two revenue/collected samples. `q_b4171cc74531` asks for imports
minus sales, but both choose sales quantity. Manual `order_count` and supported
`import_qty diff.other qty` plans match. The operations exist; request binding fails.

**Customer display — 5 wrong.** `q_575157e63e1c`, `q_67412073e116`,
`q_693e2a329c10`, `q_b0bffe2031c5`, `q_b38db1ef2bcc`. Frozen
`semantic._cn` strips phone tails and `_mode` selects a display spelling.
The last case is a deterministic `source_plan`, so example selection cannot help.
For the debt table, the five identities and amounts agree with the reference;
the display strings differ. Dev008's two invoice files and dev007's raw CSV show
plain, accented/ASCII and several phone-bearing forms under the same code.
Preserve display provenance, but establish an authority before changing output policy.

**Repair adapters — 3 wrong, 1 abstention.** `q_32733a8ce625` and
`q_b6d750b9ba50` split model families. Raw `SoSuaXe.xlsx` records `Wave Alpha`,
`wave alpha`, `Alpha`, and `Wave α`; current identity rules cover formatting and
a restricted initialism only. Across the released workbook, `Alpha` and
`Wave Alpha` share 81 distinct plates; `Wave α` and `Wave Alpha` share 74.
No unrelated model occurs on the respective alias plate sets in this check.
This supports testing a guarded, source-witnessed identity rule; it is not a
validated normalization patch. `q_7de8d58e315c` counts only exact gear-oil job
aliases while raw clauses also contain `nhớt láp`, `láp`, and `nhớt hộp số`.
`q_c38425d8aec8` rejects the whole job phrase against `ruot xe`/`tube_patch`.
A shared verb/object contract must retain the rulebook's distinctions between
patching and replacement, engine and gear oil, and warranty visits.

**Unit/model cohort — 1 wrong, 2 abstentions.** `q_ce16270f4c20` has a correct
`base_unit=ly` sample, outvoted by unscoped quantity. `q_393d0d4ee0e2` has a
correct `base_unit=lon` sample in each arm. `q_4162fa76a222` has a correct
`model_line=iPhone 13` sample in each arm. Exact item selection, model-family
selection, base-unit cohort selection, and target-unit conversion are different
contracts. Repairs currently remove meaningful scope after a failed conversion.

**Stock metric — 1 wrong.** `q_4d20e306e0bc` has a correct grouped stock-zero
count in the lexical arm, but sales-count answers win. This case demonstrates
existing stock coverage, not a missing stock backend.

**Item resolution — 8 abstentions.** `q_3b20bc6d6427`, `q_5160c511711f`,
`q_56ffb6b638d7`, `q_5971d8343cc7`, `q_9ee4a6de0ca1`, `q_d27e2e7a44a6`,
`q_f963e5fc774c`, `q_f9c2f8a2a73e`. Raw catalogue/price rows contain the
corresponding recorded labels, but most requested regional synonyms are not
explicit source aliases. The selector already produces one correct recorded-name
sample for `q_5160c511711f`. The other seven match only after manual label
substitution. Three price-effect cases additionally reject simultaneous date and
target-price selectors; retaining one selector makes the manual plan executable.
Use source labels, SKU/brand/size and corroborating price-event evidence to test
bounded grounding. Do not insert the observed public synonym pairs into production.

**Cutoff/quorum — 3 abstentions.** `q_4c24acd737a8` and `q_6d42e3d7b79b` each
have one correct selector sample and otherwise cutoff attempts.
`q_78b9ca050ca1` has only cutoffs in both arms. `customer_pays` and overdue
instalment tools exist. The unnecessary `per_day` in one successful instalment
sample should not become a new semantic rule.

**Period/entity binding — 2 abstentions.** `q_014cdcc1da6e` and
`q_052834325528` have known month contracts but generated day plans. In the first,
the period token `8` is also grounded as a table identity. A month-and-shift plan
without that spurious table filter matches in a manual engine check. The second
matches with the bound month and existing percentage comparison. Propagate known
contracts and exclude period/count spans from entity evidence; do not weaken the
period guard.

**Hour output type — 1 abstention.** `q_203767dd52af` repeatedly requests a string
for a numeric hour key and fails coercion. The selector's numeric-output sample
is correct but alone. This is an output-grain contract failure.

**Absence-proof boundary — 11 abstentions.** `q_1bd68f25b288`,
`q_1d7f8fb3a5df`, `q_35b891c4eebe`, `q_408c2137f088`, `q_611bf24dd2f9`,
`q_6e929cf36203`, `q_7c6452fd1c4b`, `q_a897b21c864d`, `q_b5e65648c9dc`,
`q_e2e4e0639619`, `q_fa1084dc1d3f`. The actual obstacles include opaque/free-text
columns, mixed descriptions, date cells that may contain clocks, and missing
request/dependency binding. In `q_a897b21c864d`, counting every returned order
does not answer a requested return reason. In the qualitative ranking cases,
quantity or frequency is not a substitute for a rating. Keep unknown until a
complete source contract proves absence; reference labels alone are insufficient.

## Next bounded work

Prioritize typed measure/grain/unit/output contracts and source-witnessed repair
identity. These have concrete source or accepted-sample evidence and can be tested
with fictional sources plus unchanged controls. Bounded entity grounding is useful
but the manual synonym resolutions are not certified aliases. Treat display
authority and absence certificates as separate proof tasks. Budget experiments
should retain the original voting policy and report both cutoffs and cost.

These are hypotheses for future isolated experiments. The 41 cases overlap in
mechanisms, were inspected after grading, and provide no additive or prospective
accuracy estimate.
