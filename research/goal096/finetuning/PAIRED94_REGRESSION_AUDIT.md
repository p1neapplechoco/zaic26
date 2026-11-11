# Paired94 adapter: negative result and regression mechanisms

The adapter is unselected. The verified frozen-V48 pair loses **10 signed points**:
base **83 correct / 9 wrong / 2 abstain**, PA **0.787234**; adapter **79 / 15 / 0**,
PA **0.680851**. Four correct answers become wrong and two abstentions become
wrong; there are no improvements. The positive-gain gate for public evaluation
is not met. These are DEV88 plus fictional6 validation results, not public or
full TRAIN performance.

Both 94-case arms, journals, references, manifest identities, frozen question
contexts and actual request controls were independently rechecked from terminal
snapshot `e2f439c630ff46f38df5bc6b7be4e08d`. The archive SHA256 is
`aea3ffa6bd46cca364e57bf8bcf6dc6e90c3ca38a6dc441ef75cfc2f03993743`.
All **182 shared initial requests** match. The postterminal analyzer reconciles
the saved scores, transitions and usage. No model, GPU, network or training call
was made for this audit; no public-label file was opened.

| Frozen partition | N | Base C/W/A | Adapter C/W/A | Signed-point delta |
| --- | ---: | --- | --- | ---: |
| Business validation | 54 | 51/3/0 | 51/3/0 | 0 |
| Template validation | 34 | 27/5/2 | 23/11/0 | -10 |
| Fictional validation | 6 | 5/1/0 | 5/1/0 | 0 |

The losses occur in biz_103 (-3 points), biz_114 (-2), biz_117 (-3) and biz_130
(-2). The loss-quarantined example remains in the full94 denominator.

## What the six regressions actually do

Five requests ask for a month-to-date comparison with the equivalent prefix of
the previous month. Their certified target is `period:this_month` with
`compare.vs:"previous"`. The adapter instead supplies a concrete full previous
calendar month. The executor obeys that different plan. No repair is requested:
the saved contract knows revenue and percent, but its **period and comparison
are unknown**. Both adapter samples agree on the wrong answer.

| Proof ID | Base → adapter | Reference | Adapter | Actual denominator change |
| --- | --- | ---: | ---: | --- |
| q_c6a0bb80b9f9 | abstain → wrong | 23.78% | -31.19% | May 1–18 becomes May 1–31 |
| q_d9dffcc652db | correct → wrong | 4.52% | -18.87% | March 1–22 becomes March 1–31 |
| q_33c1739f7daf | correct → wrong | 13.87% | -79.66% | April 1–7 becomes April 1–30 |
| q_4726d037f8a8 | abstain → wrong | 14.40% | -11.98% | February 1–20 becomes February 1–28 |
| q_c7e48902ab25 | correct → wrong | -3.22% | -20.53% | October 1–26 becomes October 1–31 |

The plans and recorded SQL establish the mechanism directly. For
q_d9dffcc652db, both arms use current revenue **130,363,300** for April 1–22.
Base uses **124,729,400** for March 1–22; adapter uses **160,685,800** for March
1–31. The result changes from +4.52% to -18.87%. Each of the six saved native
reference hashes matches its independently certified target execution hash.

This is a larger existing weakness than five newly regressed rows: all **13**
`this_month + previous` targets in validation are wrong under the adapter.
Base had 3 correct, 8 wrong and 2 abstentions; adapter has 13 wrong. All26
adapter samples use a full previous-month object, including one `last_month`,
rather than the target's same-prefix comparison. Among all18 percentage-change
targets, base has 8C/8W/2A and adapter 5C/13W/0A.

The sixth regression, **q_4f3e9153b2b0**, is a typo-heavy request for yesterday's
order count. Its certified count is **26**. Base samples produce revenue once
and the count twice, so agreement selects26. Both adapter samples select
`measure:revenue`, returning **39,361,400**. Dates and SQL execution are correct
for that wrong measure. Its saved intent contract is entirely unknown, so no
measure contradiction is raised. `ddown` has a general Telex interpretation
(`dd` + `ow` + `n` → `đơn`); this observation is not authorization for a
validation-specific alias.

## Why token loss and pipeline PA disagree

Teacher-forced validation token NLL over93 examples falls from **1.262081** to
**0.066178**, yet free-generation PA falls. The actual generations become much
shorter: completion tokens **149,594 → 9,324** (-93.77%), recorded reasoning
tokens **140,480 → 1,678** (-98.81%), repairs **10 → 1**, and cutoffs **9 → 0**.
There are no missing usage fields or infrastructure retries in either journal.
The adapter produces two agreeing wrong plans on each regression; lower repair
and cutoff rates therefore describe cheaper completion, not improved meaning.
Reasoning tokens are included in completion tokens and are not added twice.

The training split has153 teachers but **zero month-to-date previous-prefix
comparison targets**. Its only two percentage-change targets concern Tết.
The held-out loss split contains13 month-to-date comparison targets. Training
does include22 order-count targets and an existing typo `ddown` count example,
but the regressed count request retrieves two revenue demonstrations instead.
All12 training targets for yesterday are revenue; the single `ddown` teacher is
a today order-count request. This exposes a time/measure composition gap rather
than an entirely unseen count spelling. The generic `previous` operator is
documented in all153 training inputs, so absent supervised month-to-date targets
must not be described as absent operator exposure. All six regressions use
identical two-example audits across arms. See
`PAIRED94_TEACHER_COVERAGE.md` and its source-pinned proofs for counts.

Token NLL conditions on correct target prefixes and averages token losses;
free generation chooses its own comparison/measure, after which one wrong field
changes the entire executable answer. The saved losses do not provide per-row
NLL, so this audit cannot attribute the aggregate decrease to a particular
token or claim that shorter reasoning caused the mistakes. The traces establish
the wrong plans, training coverage gap, weak contracts and lost abstentions.
They do not establish a universal failure of LoRA or isolate batching effects.

## Narrow next work

Keep this adapter and its evaluation frozen and unselected. Do not retune on the
94 validation labels. First prove a generic request-contract gap with fictional
CSV/calendar data or existing TRAIN specifications. A month-to-date comparison
contract should check **effective current and comparison bounds**, accepting
equivalent bounded ranges as well as `vs:"previous"`; it must distinguish a
requested full previous calendar month, clamp short/leap months, and withhold
ambiguous, negated or additional scope. It should validate model plans and
create no automatic answer. Investigate general Telex normalization separately
with identity/ambiguity controls instead of adding the observed typo as an alias.

Any later teacher expansion should be training-only and evaluated on a newly
untouched semantic holdout. The existing train/validation template split exposed
a real generalization failure; copying these six answers would conceal it.

Proofs live in `runs/paired94-regression-audit/`: `terminal-verification.json`,
`breakdown-frozen.json`, `mechanisms.json`, `mtd-slice.json` and the final pins.
The analyzer CLI was rerun with verified frozen V48 on `PYTHONPATH`; it exactly
matches the API breakdown. No production source, test or evaluator was changed.
