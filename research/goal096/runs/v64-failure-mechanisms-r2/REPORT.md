V64's 55 non-correct results comprise **33 `all_failed`, five `no_agreement`, and 17 wrong accepted answers**. This is a saved-trace diagnosis against the unchanged owner reference. It does not establish raw-source truth or a source-only causal effect.

| Complete PUBLIC run | Correct | Wrong | Abstain | PA | All failed | No agreement |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| V45 | 948 | 17 | 35 | 0.931 | 26 | 9 |
| V62 | 938 | 18 | 44 | 0.920 | 29 | 15 |
| V64 | 945 | 17 | 38 | 0.928 | 33 | 5 |

All three populations were independently regraded with the same unchanged scorer/evaluator/reference and original 1,000 IDs. V64 has fewer quorum abstentions than V62, but more complete failures. Compared with V45, it has the same wrong count and three more abstentions. Source and serving mode changed together, so these differences do not identify either effect.

The 33 complete failures have this exclusive taxonomy of **saved error evidence**. A mixed row has several observed families; the report does not choose an unproved single cause.

| Saved trace category | Cases |
| --- | ---: |
| Every attempt cut off; no parsed plan or accepted answer | 3 |
| Model unsupported without a saved validation error | 2 |
| Availability-UA rejected without original-question absence proof | 2 |
| Attribute absence not certified | 3 |
| Quantitative plan does not consume required attribute | 3 |
| Intent validation only | 2 |
| Scope validation only | 2 |
| Literal identity resolution only | 5 |
| Schema/tool contract only | 1 |
| Parse failure only | 1 |
| Unclassified saved error only | 1 |
| Mixed observed families | 8 |
| **Total** | **33** |

Across these 33 cases, overlapping evidence includes literal-resolution failures in eight, parse failures in ten, required-attribute findings in five, uncertified-attribute absence in five, intent conflicts in four and scope conflicts in three. Ten have any cutoff, but only three meet the strict cutoff-only definition. No saved engine `outside data range` signature was detected. Thirteen have owner-reference type unanswerable and 20 have answerable reference types; those labels do not independently certify absence from the raw sources.

The five quorum abstentions are all numeric-reference cases. Their saved samples contain six accepted answers; **four cases contain a correct saved answer and one contains none**. Four cases also have cutoffs, alongside validation/conversion/parsing failures. This supports inspecting lost-quorum mechanisms; it does not justify accepting a single sample indiscriminately.

The 17 wrong results are **16 model agreements and one direct source plan**. Among the 16 model cases, the first saved parsed plans are identical across samples in ten, differ in five, and are missing for at least one sample in one. Fifteen have all initial attempts finish normally; only one wrong case has any saved repair error. Sixteen final predictions share the reference's type and one differs. The single direct-source mismatch is the same case and prediction hash in V45/V62/V64; reference mismatch alone does not establish a tool bug. Semantic, arithmetic, grain and alias explanations remain unproved here.

The complete V64 metrics report 97 cutoffs in 2,140 recorded calls. Of those cutoffs, 47 occur in abstained cases, four in wrong cases and 46 in ultimately correct cases. More output tokens are therefore not an evidenced general remedy. Failure-triggered source inspection also cannot reach most already accepted wrong paths, because those paths have no triggering repair failure.

A bounded next DEV experiment can target existing **DEV** failure traces and supported declared-source formats, selected without PUBLIC case IDs or reference correctness. Freeze that cohort and compare `repair_context=true, inspection=false` with the same configuration plus inspection, using the same weights, serving mode, seeds and budgets. Measure applicable observations, lineage/refusal behavior, remaining validation failures, quorum and accepted-plan changes; correctness needs a separately authorized frozen assessment. Keep accepted-wrong and missing-absence-proof limitations separate. This is a mechanism test, not a reason for another unmotivated full PUBLIC run or a guard/quorum relaxation.

`MECHANISMS.json` retains all aggregate counts, overlapping evidence, outcome-transition counts, input pins and classifier limitations. One category remains unclassified rather than guessed. Original question/message fields were not decoded; no row question, answer, reference literal or case identifier is emitted. No production/grader edit, model/native/HF/network call or new raw-source audit occurred. This label-exposed report is separate from blind implementation work.
