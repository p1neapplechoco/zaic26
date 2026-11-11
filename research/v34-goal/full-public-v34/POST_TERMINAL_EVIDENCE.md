# V34 public evaluation diagnosis

The independently verified 1,000-question V34 run scored **0.891**, with 922 correct, 31 wrong, and 47 abstentions. V26 scored 0.875. V34 gained 16 signed points. It turned 13 wrong answers and 14 abstentions into correct answers, while six correct answers became wrong and ten became abstentions. The paired transitions and business and answer-type breakdowns are in the verified diagnostic. [Diagnostic JSON](POST_TERMINAL_DIAGNOSTIC.json) · [Terminal receipt](TERMINAL_RECEIPT.json)

Of the 78 remaining misses, 22 had a correct final sample available, including ten wrong selections and twelve abstentions. Another 27 had answers but no correct final sample. The remaining 29 had no answered sample, including 24 with a recorded rejection or cutoff. These observations describe the saved attempts. The 22 available samples do not establish a prospective selection rule. [Sample evidence](POST_TERMINAL_DIAGNOSTIC.json)

## V38 source-backed scope

| Source replay cohort | V34 target outcomes | Maximum signed gain on the same cases |
| --- | --- | ---: |
| Sold-device scope | 3 correct, 1 wrong, 2 abstained | +4 |
| Dated debtor count | 1 correct, 1 wrong, 3 abstained | +5 |
| Counter-sale revenue share | 2 correct, 1 abstained | +1 |
| Disjoint total | 6 correct, 2 wrong, 6 abstained | **+10** |

Eight of nine separately pinned controls stayed correct in V34. The remaining dated-debt control became wrong. Both V34 answered plans omitted the requested grouped count output. Its V38 source replay binds the original cutoff and preserves both V26 count plans. Including this additional wrong control gives a **+12 ceiling** over all 23 replay cases. The nine-point gap to 0.900 fits inside that ceiling. Each ceiling assumes all observed misses in scope become correct and every other result stays fixed. The actual V38 run can differ on any question. [Witness cases and transitions](POST_TERMINAL_DIAGNOSTIC.json)

## Remaining shift comparison gap

Thirteen V34 questions explicitly mention both morning and afternoon shifts. Nine were correct, with the requested measure and both ordered shift predicates in all 18 saved final plans. Of the four misses, two abstentions had one correct executable plan and an alternative that compared all orders against morning. One wrong answer used revenue for an abbreviated order-count request in both samples. The fourth abstention had the correct shift operands in both samples and repeatedly chose a day for a short date that the existing intent contract interpreted as a month. [Canonical plan evidence](POST_TERMINAL_DIAGNOSTIC.json) · [Rulebook](../../../data/public_test/rulebook.md)

An independent raw replay reconciled all counted orders to their recorded order hours for these four requests. It computed afternoon minus morning divided by morning, using line money or distinct orders as requested. All four signed percentages matched the reference embedded in the verified V34 score. Raw inputs were unchanged. [Raw source receipt](RAW_SHIFT_COMPARISONS.json)

| V34 case | Counted orders | Raw signed result | Failure evidence |
| --- | ---: | ---: | --- |
| `q_5d05956fc827` | 3,851 | −22.31% | Alternative numerator included all orders |
| `q_41922e7c51ec` | 819 | −51.33% | Alternative numerator included all orders |
| `q_5df03c21af61` | 1,953 | +46.28% | Both samples measured revenue |
| `q_052834325528` | 2,298 | +54.36% | Both samples used a day |

A narrow original-question guard can use the existing approved comparison policy, declared order clock, and exact afternoon and morning predicates. It can bind the requested measure and an independently established period in a closed affirmative request. It should withhold on ambiguous short dates, competing source identities, extra clauses, negation, reversed direction, or incomplete clock coverage. This has three direct V34 witnesses and a **+4 ceiling**. The fourth miss remains evidence for date-aware repair. Any fresh evaluation must measure actual gains and preservation of the nine existing correct cases.
