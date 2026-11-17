# Deep semantic diagnosis of V45 with no retrieved examples

This is an offline diagnosis of all **71 locally wrong selected answers**, using canonical recorded plans and SQL results, frozen V45 code, original sources where needed, and the earlier independently reconstructed original-source audit. It changes neither production nor the reference nor the saved evaluation. The correct/wrong labels remain those of the owner's frozen local reference; official accepted aliases are unavailable.

**The largest failure is semantic plan construction, especially output projection and metric choice.** Three mechanisms explain **45/71 wrong answers (63.4%)**: 19 missing qualifying-group count projections, 17 bestselling rankings using order count instead of quantity, and 9 comparisons against the wrong date interval. They also explain **44/57 historical-correct → zero-wrong transitions (77.2%)**. These are specific observable plan differences; a matched fresh control is still needed to attribute their incidence causally to removal of retrieved examples.

The classification below is disjoint: each question receives one primary mechanism. Some questions have secondary errors, described below. Across these 71, historical V45 was correct for 57, wrong for 11, and abstained for 3.

| Primary mechanism | Wrong | Historical correct → wrong | Historical wrong → wrong | Historical abstain → wrong |
|---|---:|---:|---:|---:|
| Qualifying-group count projected as group value | 19 | 18 | 0 | 1 |
| Bestselling ranked by orders instead of base quantity | 17 | 17 | 0 | 0 |
| Wrong comparison baseline interval | 9 | 9 | 0 | 0 |
| Other metric or aggregation substitution | 8 | 6 | 2 | 0 |
| Wrong numerator, denominator or row cohort | 4 | 4 | 0 | 0 |
| Repair job/model identity fragmentation | 3 | 0 | 2 | 1 |
| Customer label aliases in local evaluation | 5 | 0 | 5 | 0 |
| Requested unit cohort narrowed or omitted | 2 | 0 | 1 | 1 |
| Independent answers emitted as a grouped table | 2 | 1 | 1 | 0 |
| Other date parsing or period omission | 2 | 2 | 0 | 0 |

## 1. A missing output operator explains 19 errors exactly

Sixteen questions ask how many days reach a revenue threshold, two ask how many customers reach an order-count threshold, and one asks how many items appear in sufficiently many distinct orders. The plans recognize the measure, period, grouping and inclusive `having` threshold, but omit `pick.output:count`.

The frozen executor does exactly what the valid plan requests. In `src/plan/engine.py:259`, `_group_out` returns `len(v)` only when `pick.output` is `count`; otherwise a numeric grouped answer defaults to descending sort, `k=1`, and the group's value. The wrong answer is therefore **the largest qualifying daily revenue or order count**, rather than the number of qualifying days/customers/items. This is not an arithmetic error or a threshold-boundary error.

I checked all 19 directly against their recorded SQL group rows: filtering those values by the plan's threshold gives the reference count, and taking their maximum gives the selected wrong answer, **19/19**. For example, `q_2dc771b39303` asks for qualifying days: the reference is 12 but the selected maximum daily revenue is 21,338,000. `q_e18836a94216` asks for qualifying products: the reference is 12 but the selected maximum product order count is 226. `q_6066d5e1f466` similarly emits a customer's 12 orders instead of 92 qualifying customers.

All 19 stored deterministic intent contracts have both `output` and `grouping` marked `unknown`. Thus the syntactically valid projection error is not contradicted by a known output contract. Five questions contain an individually correct sample with `pick.output:count`, but the two agreeing wrong samples win. Eighteen of these questions were historically correct, with the missing count projection present in their historical selected plans.

Evidence: canonical trace IDs in the ledger; `deep-wrong-source-receipts.json` gives all 19 count-versus-maximum checks; frozen `engine.py:259`; independent per-question raw-source audits linked from the ledger.

## 2. Seventeen apparent entity/ranking failures are the wrong ranking metric

Thirteen wrong lists and four wrong single winners use `measure:order_count`, grouped by item. The published rulebook defines bestselling, sold most and equivalent phrases by **quantity converted to each product's base unit**, excluding cancelled/returned orders. The independent source audits use quantity, and the historical selected plans use `qty` in all 17 cases.

The selected entities are therefore plausible products calculated from the wrong ranking, not invented products or a failure to resolve their names. The period, top-k and key-output shape are correct. Only two of these questions contain a correct quantity-ranking sample; in the other 15 every completed answer sample is already wrong.

Examples: `q_30b4b858e958` contains both the correct quantity ranking and two wrong order-count rankings. `q_8103cddd9040` substitutes products common across more orders for the products with the largest sold quantities. `q_fbc812dde384` applies the same wrong metric to a single winner.

Three list errors contain exactly the right set of products but a different order: `q_54bbf080f0cd`, `q_b53e7cf12ac2`, and `q_f66f667088cb`. This still comes from ranking by orders instead of quantity; it is not an arbitrary final-list permutation. The remaining ten quantity-ranking lists also change membership.

Evidence: rulebook `data/public_test/rulebook.md:45`; selected-versus-historical plan shapes and independent quantity-ranking SQL audits in the ledger.

## 3. Nine percent errors use the wrong baseline, despite valid arithmetic

These plans identify revenue and the target period but substitute an as-of-relative month for the interval relative to the asked period:

- Three selected answers compare `this_month` with the identical `this_month`, forcing 0% (`q_07b7be37628b`, `q_837cd5892764`, `q_e096ce51b13d`).
- Three compare month-to-date with the entire preceding calendar month, rather than the same elapsed days (`q_22a7258b62bf`, `q_4633acb03075`, `q_690a98214478`).
- Two year-over-year questions use `last_month` relative to as-of instead of the corresponding month a year earlier (`q_2362d5a2c101`, `q_2ac539902fe6`). In the former, this accidentally selects the target April again and also forces 0%.
- One asks January versus its previous month but compares January with the as-of current September (`q_38f7a53691b3`).

Frozen `engine.py:285` resolves `vs:previous` relative to the target period, while a typed `vs` period resolves independently against as-of. `periods.py:107` explicitly makes previous `this_month` the same number of days in the preceding month. The emitted typed periods silently change this meaning. Independent source audits provide numerator and denominator totals and dates; five questions also have an individually correct sample. All nine were historically correct.

## 4. The remaining semantic and representation mistakes

**Other metric/aggregation substitutions, 8.** Two order-count requests become revenue (`q_08f075b54698`, `q_71ead7c337f8`); a qualifying-order count becomes distinct customers (`q_18b0cb2e9c4c`); wholesale revenue becomes quantity (`q_468d8ef6f198`); debt added becomes outstanding debt in the first ordered clause (`q_0a9819711554`); gross-profit ranking becomes order-count ranking (`q_94acd8f437f4`); average customer payable becomes average sales revenue (`q_e0ac213834f6`); and total debt is divided by calendar days via unsolicited `per_day:true` (`q_e2ad9e83d06a`). The last trace computes the correct debt before dividing it, so the loss occurs after aggregation. A caveat to historical score comparisons: `q_94acd8f437f4` was historically correct by answer but used revenue rather than gross profit; the two rankings happened to share a winner.

**Wrong cohort/share scope, 4.** `q_3cd196c4dc4d` interprets the month numeral as an additional table-number filter. `q_624351bf768f` reads a payment phrase as a returned-order status and excludes the counted sales. `q_3ac94b30991c` uses all goods, including accessories, as the denominator of a device-only share. `q_4b82c6814a0d` restricts the denominator to devices but drops the requested new-device numerator filter, producing a share above 100%.

**Requested unit cohort, 2.** `q_ce16270f4c20` asks for cups but sums every item's base quantity; source totals are 5,868 cups plus 230 pieces plus 518 portions = the predicted 6,616. `q_393d0d4ee0e2` asks for all can-unit sales but selects only two beer products, producing 30 instead of 81. Neither is a bad multiplication factor: one omits a unit cohort and the other invents a smaller product cohort.

**Independent-answer shape/order, 2.** `q_59b28582f30e` and `q_6172ede181a5` calculate all requested numeric values correctly but return a grouped table instead of a flat ordered list. Tables sort groups by value; independent list answers must follow the question's bucket/channel order. A correct-looking data table still has the wrong required answer type. The debt-bucket question has a correct list sample, but two agreeing tables win.

**Other periods, 2.** `q_5ac3fc3e264c` turns shorthand month/year into a single calendar day. `q_5f4f4f35f9fb` drops the requested month and averages all history through as-of.

**Repair-domain representation, 3.** These include inherited data/identity limitations, so they should not all be attributed to the zero-example setting. `q_7de8d58e315c` maps the named repair job to one exact job key (7 visits), leaving source shorthand variants as separate keys; the independent source audit counts 26 visits across them. `q_b6d750b9ba50` shortens a requested model to one recorded alias and counts 17 distinct plates instead of 50 across the equivalent variants. `q_32733a8ce625` additionally emits a top-10 list when one winning model is requested. Even taking its first row would remain wrong: the native model grouping fragments one model family's revenue into 8,658,500 + 6,491,000 + 3,002,500, below the apparent native winner only when kept separate; together they total the reference 18,152,000. The first two were historically wrong, and the third historically abstained. These three have high-confidence evidence of fragmentation; the source-shorthand interpretation comes from the original data and independent source audit, not an official released alias policy.

## 5. Five local mismatches preserve the source identity

`q_575157e63e1c`, `q_67412073e116`, `q_693e2a329c10`, `q_b0bffe2031c5`, and source-only `q_b38db1ef2bcc` select the correct customers. Their mismatches are source-observed accent or phone-suffix variants. I checked both the reference spelling and prediction spelling against source rows and found the same customer code for every corresponding name position. For dev_008, I verified the independent raw parse's original-source hashes before using those rows; dev_007 was checked directly from the raw CSV. The table case also has identical numeric amounts and ordering, and the scorer accepts its column names by position, so column-header language is not the failure.

Published rulebook §9 accepts observed source spellings/codes. The local reference contains no accepted alias sets, so these five are **source-equivalent label mismatches under that rule**, while official grading acceptance remains unverified. All five were already wrong in historical V45. They remain counted as wrong in the saved score and are excluded from claims about newly failed semantics.

## List errors are mostly metric errors, not missing list elements

The 18 wrong reference-list questions break down as follows: **13 wrong quantity-ranking metrics**, **2 source label aliases**, **2 table-versus-list shapes**, and **1 debt-added-versus-balance metric**. All 16 actual list outputs have the reference length. Three of the 13 ranking lists are order-only differences caused by the ranking metric; ten change product membership. The two table outputs contain the correct values. There is no evidence here that truncating a list or forgetting its requested length is the main list problem.

## Evidence and limitations

`deep-wrong-classification.json` is the compact per-ID ledger with confidence, primary/secondary cause, selected plan shapes, historical score, and exact canonical trace/source-audit line references. `deep-wrong-source-receipts.json` stores the fresh offline group-projection checks and customer-code identity witnesses. Original canonical artifacts remain the source of truth.

All 71 cases have an independent source-audit link. Seventy selected wrong answers finish as `agree`; one is a source-only label mismatch. Eighteen contain an individually correct sample, which identifies specific semantic alternatives lost by majority selection; it does not prove an unrecorded verifier could identify the right one without additional reasoning. Most wrong plans are valid DSL whose execution matches the emitted request, so repair-error counts are not an adequate account of these selected wrong answers.

No fresh model/control runs, production changes, score corrections, or official performance claims were made. This report diagnoses selected wrong answers; it does not diagnose the 64 abstentions or establish the causal effect of retrieved examples. Primary-category counts intentionally do not double count secondary shape/model issues. Source audits and read-only older prepared data are used as corroboration where stated; the exact zero-run selected SQL is used wherever execution behavior is claimed.

## Per-category question IDs

- **Qualifying-group count projected as group value (19):** `q_2dc771b39303`, `q_373a4857ee55`, `q_4809f845893d`, `q_4f77d67fdf9c`, `q_5415c46d8a2e`, `q_6066d5e1f466`, `q_69cc1e2a87ca`, `q_6fe399991adb`, `q_715e9ea420ef`, `q_73aa64c2c7cf`, `q_8046cdbac1d4`, `q_827cb0083082`, `q_908d0d681cd8`, `q_a010ef0a217f`, `q_c1976ad22afb`, `q_c9c0246005b6`, `q_e18836a94216`, `q_e93bd9fb7c9a`, `q_f5fae09ccd1e`.

- **Bestselling ranked by orders instead of base quantity (17):** `q_01ba91ff94c6`, `q_0b78b53675c1`, `q_262952036572`, `q_30b4b858e958`, `q_54bbf080f0cd`, `q_5598af728eea`, `q_5b4680c1ccf2`, `q_62ec9b7dc79b`, `q_6f1b365ba206`, `q_8103cddd9040`, `q_86198c3c128b`, `q_8ef70e6d70f8`, `q_b53e7cf12ac2`, `q_d4ef0c5d0bb2`, `q_e47610290a38`, `q_f66f667088cb`, `q_fbc812dde384`.

- **Wrong comparison baseline interval (9):** `q_07b7be37628b`, `q_22a7258b62bf`, `q_2362d5a2c101`, `q_2ac539902fe6`, `q_38f7a53691b3`, `q_4633acb03075`, `q_690a98214478`, `q_837cd5892764`, `q_e096ce51b13d`.

- **Other metric or aggregation substitution (8):** `q_08f075b54698`, `q_0a9819711554`, `q_18b0cb2e9c4c`, `q_468d8ef6f198`, `q_71ead7c337f8`, `q_94acd8f437f4`, `q_e0ac213834f6`, `q_e2ad9e83d06a`.

- **Wrong numerator, denominator or row cohort (4):** `q_3ac94b30991c`, `q_3cd196c4dc4d`, `q_4b82c6814a0d`, `q_624351bf768f`.

- **Repair job/model identity fragmentation (3):** `q_32733a8ce625`, `q_7de8d58e315c`, `q_b6d750b9ba50`.

- **Customer label aliases in local evaluation (5):** `q_575157e63e1c`, `q_67412073e116`, `q_693e2a329c10`, `q_b0bffe2031c5`, `q_b38db1ef2bcc`.

- **Requested unit cohort narrowed or omitted (2):** `q_393d0d4ee0e2`, `q_ce16270f4c20`.

- **Independent answers emitted as a grouped table (2):** `q_59b28582f30e`, `q_6172ede181a5`.

- **Other date parsing or period omission (2):** `q_5ac3fc3e264c`, `q_5f4f4f35f9fb`.
