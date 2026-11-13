# Historical V45 TRAIN DEV abstentions

The historical full TRAIN terminal contains 3,000 complete records. Its DEV partition has 1,897 cases: 1,822 correct, 12 wrong, 63 abstentions. This audit selects those 63 abstentions by DEV business and saved score before decoding inference bodies or matching references. It does not evaluate V62 or inspect PUBLIC/HOLDOUT inference content.

**47 references are typed unanswerable; 16 are answerable.** These are authorized official-reference categories, not fresh independent raw-source absence proofs. The 63 primary mechanism assignments sum exactly; overlapping cutoffs and repair changes are reported separately in COUNTS.json. Case IDs, trace hashes and body-free annotations are in MECHANISMS.json.

## The 47 unanswerable references

| Requested dependency | Cases | Saved evidence and limitation |
|---|---:|---|
| Temporal coverage | 13 | Engine resolves a disjoint period, returns Unanswerable, then the original-question absence gate rejects it. Saved profile ranges match the reported bounds. These are engine coverage-policy observations, not an independent completeness proof over raw dates. |
| Stock | 10 | Same rejection after “stock not recorded.” No stock role is advertised in these selected profiles. This does not prove absence from unclassified sources. |
| Customer identity | 7 | Six reach the rejected-UA path; one produces six length cutoffs without a plan. No customer ID/name role is advertised for these cases. |
| Debt primitives | 4 | Missing debt/totals UA rejected. No debt-amount/payment/total role is advertised; one has due-date/debt-age roles, which cannot supply a debt amount. |
| Imports | 3 | Import availability UA rejected; no import ID/date/amount roles advertised. |
| Lots/expiry | 3 | Lots availability UA rejected; no lot/expiry roles advertised and saved lots capability says absent. |
| Customer address | 2 | Existing fact family, but one request is unbound and the other remains unknown with opaque text. |
| Staff rating | 3 | Existing fact family; opaque or unbound proof, or planner unsupported. One repair tries a quantitative proxy. |
| Customer group | 1 | Existing family; no matching group role advertised, unknown due to opaque text. |
| Customer gender | 1 | Existing family; no gender role advertised. A group filter replaces gender, then scope protection rejects an invented group spelling. |

The dominant **39** traces are rejected engine-UA results: 13 temporal and 26 capability cases. The other eight are seven bounded-attribute cases and one cutoff-only case. All 63 profiles report zero source errors; that health signal is not a raw inventory completeness certificate. Prompt-visible measure names are the tool surface (`profile_for_surface`), so an advertised measure is not evidence that its required facts exist.

The current 16 FACTS concepts cover the seven address/rating/group/gender cases by taxonomy. They do not cover stock, customer identity, imports, lots, debt primitives, or temporal coverage. There are no requested cost/profit/hour cases in this selected set. A cost role appearing elsewhere in a profile says nothing about those absent requests.

## The 16 answerable references

| Primary mechanism | Cases | Actual saved trace and current V62 status |
|---|---:|---|
| Quantity conversion versus native-unit cohort | 4 | Plans request `qty.args.unit`; engine refuses unproven cross-item conversion and repair abstains. Three requests explicitly describe a unit cohort; one is implicit. Recorded unit/base-unit/quantity roles are advertised. V62 already has whole and partial source-bound `base_unit` proofs. Their activation on these contexts is **not measured here**; domain membership/ambiguity must still be proved. |
| Correct sample, insufficient quorum | 4 | Four correct samples survive execution but cannot obtain a second matching answer. Competitors differ in scalar/list shape, comparison base, shift operands, or item-versus-unit role; cutoffs contribute in three of the four cases. V62 already has bounded shift/MTD proofs; applicability is unmeasured. No evidence supports accepting a single answer indiscriminately. |
| Overclaimed deterministic contract | 2 | A numeric month fragment overrides a noisy quarter modifier and rejects six quarter plans. A plain revenue contract overrides a noisy per-order-average modifier; one repair changes average to total revenue and answers wrongly. This establishes semantic guard/repair drift, not the arithmetic correctness of rejected plans. V62's newly scoped count-noun decoder does not generally decode these modifiers. |
| Detected root count not repaired | 1 | Both samples repeatedly omit `pick.count`; the existing guard correctly rejects the output. V62 already strengthens calendar-day count ownership. Adding the same obligation again would not ensure planner compliance. |
| Existing tool composition missed | 1 | Both planners call the unsold-item count unsupported. DSL and rulebook already document `qty`, `sold_before`, grouping by item, zero-fill, having zero, and count. Tool support is established statically; no revised plan was executed. |
| Temporal schema mismatch | 1 | Repeated range endpoints contain year-month strings where ISO dates are required, with intervening cutoffs. Monthly ranking tool coverage exists; no source arithmetic gap is demonstrated. |
| Calendar-relative-window planning | 1 | Planner declares a relative holiday comparison unsupported. `periods.previous` exists, but its equal-length holiday window is not proved equivalent to the requested explicit window. Keep this a representation/planning gap until the exact period composition is checked. |
| Spurious entity filter | 1 | A noisy completion word is treated as an item/payment value; scalar delivery-batch tool rejects the invented filter. V61/V62 catalog identities are stronger, but activation on this spelling is unmeasured. |
| Historical debt replay limitation | 1 | Plans already use debt grouped by customer and positive-debt count. Engine refuses an earlier snapshot without payment history. No fresh raw-source audit establishes whether another source can reconstruct it; changing the count binder cannot solve that. |

All five `no_agreement` cases are answerable. Four have a correct saved minority; the fifth is the average-to-total false-guard case and has no correct saved answer. Across 131 samples, nine answer: four correct and five wrong. There are 29 cutoffs in 271 attempts, spread over 14 cases (six unanswerable-reference, eight answerable-reference); only five samples finish on a length cutoff.

Repair statistics describe observed behavior, not causal gains: 88 samples in 50 cases change a parsed request to unsupported, and 14 samples in 11 cases repeat an identical parsed plan. Concrete semantic drift includes changing average to revenue, dropping a shift numerator filter, and replacing a requested qualitative fact with a quantitative proxy. Mechanical plan-field changes are recorded separately so harmless repairs are not mislabeled drift.

## Recommended next generic mechanism

Prioritize a **structured, original-question-bound temporal coverage certificate**, as a design candidate only. It addresses the largest coherent new submechanism, the 13 range failures, without guessing what opaque notes contain. Engine `_span` should expose the resolved operand, selected relation/date role, bounds and source provenance as typed evidence; exception text must never authorize an answer. The pipeline must independently bind the original requested period, metric/role and comparative operand, verify complete relevant raw-source/date coverage, and refuse unknown, invented, future, partially covered or drifted operands. A wrong model plan outside coverage must still repair.

The saved contracts limit the opportunity: period is known in 12/13 cases, measure in 3/13, operation in 0/13, comparison in 0/13. Nine failures concern scalar/ranking root periods, two same-period shares, and two predecessor comparisons. Eleven root periods are disjoint; the two predecessor bases are not independently bound. No claim that all 13 are currently safe to certify follows from these counts. Semantic min/max alone is insufficient evidence of complete raw coverage.

For the answerable subset, the clearest separate safety issue is **modifier ownership before certifying a base measure or period**. Existing normalization may provide a candidate reading, but original source identities, orthography and complete modifier scope must still control whether the field is known. Withholding a false certificate is safer than forcing a new interpretation. Do not build a generic critic or add more aliases merely from these labels.

## Scope and provenance

VERIFICATION.json pins the historical terminal, scorer/reference/split, code and current V62 e1dc source files. Engine, periods and tool contracts are byte-identical to V45; the current pipeline still requires bounded original-question absence proof for engine-UA answers. This is a saved-trace diagnosis with zero model, network, native, database or raw arithmetic calls, and no production/test/prompt/teacher changes. No accuracy gain or raw-source answer correctness is claimed.

One unselected DEV biz_128 inference row was inadvertently JSON-decoded to inspect its field names before selection. Its content was neither inspected nor used; the deviation is explicitly recorded. All subsequent inference projections select only the 63 authorized IDs. HOLDOUT/PUBLIC bodies remain unused. Private trace/question projections stay ignored and are excluded from any Git curation.
