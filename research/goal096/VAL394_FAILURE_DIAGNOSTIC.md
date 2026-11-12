# BASE394 saved-trace diagnostic

All23 non-passing cases were reviewed:3 wrong and20 abstaining. The original394-case denominator and22 protected validation IDs remain unchanged. Two of the23 are protected; neither was excluded. No reference-answer body was opened, no new score/model/SQL run occurred, and no teacher, production rule or fix was created.

The3 wrong predictions are explained by visible plan/request conflicts:

| Case | Proven mechanism | Original record line |
|---|---|---:|
| q_110238617caa | Samples0/2 self-compare current month-to-date; they form the selected quorum |75|
| q_6b4754b099c6 | Samples0/2 recover from cutoff using the full previous month, rather than its matching prefix |257|
| q_bfacc66b0773 | Samples0/2 group/filter daily revenue but omit group-count output; one other sample explicitly counts |304|

Both wrong MTD cases have all-unknown saved deterministic contracts. The day-count case establishes only the month. Frozen20d `check_intent` skips unknown fields (`intent.py:1998`), so no conflicting known obligation was enforced. The temporal engine already supports matching prefixes through `previous`; an explicit selector object resolves its own range (`engine.py:284`, `periods.py:114`). Grouped numeric output defaults to a value unless `pick.output=count` (`engine.py:255`). This diagnoses missing established obligations, not a broken MTD calendar engine.

The20 abstentions divide into:

- 15 source-availability/date-boundary gate failures:6 customer identity,1 debt,3 stock,1 imports and4 periods before the executor-reported data range.
- 1 missing-lot-source failure combined with cutoffs.
- 1 qualitative request whose model-selected source fact was not established by the original question.
- 1 base-unit cohort expressed as target-unit conversion, rejected by the source-factor guard.
- 1 completion-limit exhaustion case: both attempted samples used all three budgets without a parsed plan.
- 1 MTD comparison disagreement: full previous month, matching prefix and self-base produced no quorum.

These are proven runtime routes. The READMEs support the missing-dependency reports, but this audit did not rescan every raw cell or recompute business answers. The availability gate requires an original-question absence certificate (`pipeline.py:323`); this subset has21 cases with none and2 with a *present* item-group certificate, and no absent certificate. The bounded fact vocabulary does not provide generic customer/stock/import/debt/period-coverage absence proofs (`source_facts.py:2`). Conservative non-answering is therefore distinct from a numerical model error.

All39 repaired samples retain the exact original question and as-of date in their saved final repair message, consistent with `pipeline.py:377`. No repair-prompt question replacement was proved. Seventeen of the run's22 cutoff attempts occur in these23 cases; most are secondary to another limit, so a larger completion budget cannot be assumed to resolve them.

`REPORT.json` gives per-case sample/error pointers into `runs/clean-dev-val394-tools/terminal-hf-download/actual/out/inference/records.jsonl`; `COUNTS.json` is the thin aggregate. The separate private projection contains selected runtime context, never reference answers. Model-choice causes and counterfactual answerability remain unknown. VAL wording was not supplied to implementation work.
