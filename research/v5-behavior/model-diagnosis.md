# Original frozen v5 model diagnosis

The original combined candidate regressed on both predefined DEV cohorts. The main pattern is missing scope and output fields, with direct evidence that compact examples conflict with the native decoder's property order. No defaults were promoted and the predefined candidate was not replaced during this matrix.

This report covers the original frozen matrix, before the later prompt-order correction. Evidence is in `outputs/v5-behavior/{calibration,evaluation}/paired-report.json` and each arm's `records.jsonl`. Both reports confirm matching inputs/runtime and unchanged implementation between paired arms. Each phase contains 20 questions from five DEV businesses, using the frozen discovery-only example pool. Only the selected DEV references were inspected; no public or HOLDOUT labels were used. Analysis and grammar checks ran on molab in fresh subprocesses. The reviewer launched no model calls.

## Outcomes

| Phase | Arm | Correct | Wrong | Abstained | Changes against fresh control |
| --- | --- | ---: | ---: | ---: | --- |
| Calibration | source-control | 19 | 1 | 0 | — |
| Calibration | intent | 19 | 1 | 0 | None |
| Calibration | facts | 19 | 1 | 0 | None |
| Calibration | compact | 20 | 0 | 0 | 1 W→C |
| Calibration | structured | 19 | 1 | 0 | None |
| Calibration | combined | 7 | 11 | 2 | 10 C→W; 2 C→A |
| Evaluation | source-control | 17 | 1 | 2 | — |
| Evaluation | combined | 6 | 8 | 6 | 8 C→W; 3 C→A; 1 W→A |

Calibration combined lost 22 net points (`correct - wrong`); evaluation combined lost 18. No A→C or W→C recovery occurred in either combined cohort.

There is measurable rerun variation even with fixed seeds: all 40 calibration control-versus-intent initial calls had identical prompt hashes and seeds, but seven initial plan hashes differed. Their final sample answers were identical and no intent guard fired. The compact arm's single gain is an observed metric-choice change, not a reliable general accuracy estimate from one question.

## Every calibration outcome change

The sole standalone change was compact `q_8c6b3bb85449` (`biz_126`): the control's two `order_count by item` votes selected **Rau muống xào tỏi**. Compact's two `qty by item` votes selected the gold **Bia Tiger lon** for “sản phẩm bán được nhiều nhất” in August 2025. Neither side had errors, repairs, or cutoffs.

All other changed outcomes were in combined. The table records the relevant actual plan fields and errors; numbers show control → combined predictions.

| Question | Change | Actual mechanism |
| --- | --- | --- |
| `q_2e6869364adf` (`biz_107`) | C→W: 5,160,000 → 137,046,000 | `revenue` keeps November 2025 but drops `where item = Sữa tắm Lifebuoy 850g`; both votes return all-item revenue. |
| `q_c999f3c68769` (`biz_107`) | C→W: 18 → 244 | `qty`, `base_unit=kg`, March 2025; drops `where item = Nếp cái hoa vàng`. |
| `q_a35033f903d1` (`biz_107`) | C→W: 10 → 6,498 | `qty`, August 2025; drops both the named-item scope and unit argument. |
| `q_7091ad8af1ba` (`biz_108`) | C→W: 24,851,400 → 66,180,800 | `revenue last_week`; drops `where shift = morning`. |
| `q_c4fb66e1beaf` (`biz_108`) | C→W: percent 2.8 → number 2.8 | Correct `cancel_rate` value, wrong type. Two number votes beat one correct percent vote. |
| `q_7804abc7e4f4` (`biz_108`) | C→A: 102 → no agreement | All stock plans lose the item. One broad-stock vote gives 3,861; others fail `having needs by` or factor-one base-unit validation after `base_unit=chai` is applied across all items. No second valid vote. |
| `q_36e95d0049de` (`biz_109`) | C→W: 32,063,600 → 60,310,200 | `revenue last_week`; drops `where shift = afternoon`. |
| `q_4d8826848736` (`biz_109`) | C→W: 176 → 8 | Keeps `order_count by customer`, `having >= 3`, December 2025; omits `pick.output=count`, so returns the top customer's order value rather than the number of qualifying customers. |
| `q_657bc80121e8` (`biz_109`) | C→W: percent 8.99 → number 8.99 | Keeps correct `revenue`, `this_month`, `pct_change vs previous`; both votes select `type=number`. |
| `q_3919f65b83aa` (`biz_125`) | C→A: Bia Tiger Bạc lon → all failed | `qty by item`, `pick k=1/output=key`; drops January 2026 period in every completed repair. Eight valid period-contradiction findings and two cutoffs; all three sample slots fail. |
| `q_54c30a98b2f5` (`biz_126`) | C→W: 66 → 7,074 | `qty` keeps January 2026 but drops `where item = Gỏi khoai môn hải sản`. |
| `q_9b1420ec01b5` (`biz_126`) | C→W: 10,893,000 → 549,594,800 | `revenue` keeps December 2025 but drops `where item = Nghêu hấp sả`. |

The ten C→W cases comprise seven lost item/shift scopes, two wrong numeric answer types, and one omitted qualifying-group count. These cases had no intent contradiction. The one guarded ranking failure correctly rejects a real missing period; it is not an invented contract conflict.

The persistent W→W case `q_8c6b3bb85449` changes mechanism in combined: it does choose the correct `qty` metric and product, but two votes wrap the single string in `{"type":"list","items":[...]}`. Their list answer beats one correct string answer. Compact's metric improvement therefore does not become a combined score gain.

## Every evaluation outcome change

| Question | Change | Actual mechanism |
| --- | --- | --- |
| `q_9c009ff08e32` (`biz_102`) | C→W: 7,533,000 → 282,293,200 | `revenue` keeps September 2025 but drops `where item = Dầu gội Clear 630g`. One initial repair says `pick needs by`; final votes remain unscoped. |
| `q_3316271b2061` (`biz_102`) | C→A: 30,000 → all failed | `unit_price` keeps November 1, 2025 but omits the item. All nine attempts fail `unit_price needs one item, one day, number output and no grouping/compare/args`. |
| `q_f72b8741ddf4` (`biz_105`) | C→W: percent 1.88 → number 1.88 | Correct `cancel_rate this_month` value with two wrong-type number votes. |
| `q_8ee3f3222d9f` (`biz_105`) | C→W: 541 → 1,237 | `order_count last_week`; drops `where shift = afternoon`. |
| `q_e736042784fe` (`biz_105`) | C→W: 204,125,100 → 379,300,800 | `revenue`, October 2025; drops `where shift = morning`. |
| `q_1c6516e88ed1` (`biz_106`) | C→A: correct top-five list → all failed | One sample repeatedly wraps the grouped list in `items`, producing a nested-list type error. Other samples drop November 2025 period, yielding eight period findings plus two cutoffs. |
| `q_0266c6b24cbf` (`biz_106`) | C→W: 92,897 → 11,316 | `avg_import_price`, May 2026; drops `where item = Bánh croissant`. Initial `pick.output=key` conflicts with number output; `unit=hộp` then fails across mixed items. Repairs remove those fields but never restore item scope. |
| `q_6500a9bd7c72` (`biz_118`) | C→A: correct top-five list → no agreement | One sample repairs a nested-list error and returns the correct July 2026 list. The other slots have three total cutoffs and three missing-period findings, leaving only one correct vote. |
| `q_ec5c0d7eed96` (`biz_118`) | W→A: 20 → abstention | Control counts all cancelled orders for a question asking cancellations specifically due to late delivery; DEV gold is unanswerable. Combined returns `unsupported` three times because cancellation-reason filtering is unavailable. This avoids a wrong count but does not produce a source-certified answer. |
| `q_d25f14d700e2` (`biz_118`) | C→W: percent 0.29 → number 0.29 | Correct `revenue`, `this_month`, `pct_change vs previous`, wrong answer type in both votes. |
| `q_87ac358eef48` (`biz_127`) | C→W: percent 1.87 → number 1.87 | Correct `cancel_rate` value. Two number votes defeat one correct percent vote. |
| `q_a77c5a478efe` (`biz_127`) | C→W: percent 23.1 → percent 100 | `revenue` share keeps June 2026 but drops `where item_group = lẩu`; all revenue divided by all revenue gives 100%. |

The eight C→W cases comprise five scope omissions and three wrong answer types. Two pre-existing abstentions remain A→A. Evaluation combined has seven cutoffs on three questions, compared with control's four cutoffs on two questions. The combined arm records 12 intent contradictions on three questions; the changed top-five cases account for 11 findings. These checks reject missing periods rather than causing false semantic conflicts.

## Source-fact behavior

Calibration records zero fact requests in every arm. Evaluation combined makes one request on unchanged-abstention `q_3ad4ff264376`: “check giùm khách hay khen nhân viên nào nhất”. The request `{"type":"unanswerable","fact":"staff_rating"}` is rejected as `unbound` because that ranking question does not match the bounded standalone attribute-request contract. Repair returns `unsupported`; the other two samples also return `unsupported`.

There are **zero accepted absence certificates and zero source-fact answer recoveries**. The cancellation-reason W→A case is an unsupported-plan abstention, not evidence that source-fact certification recovered it.

## Property-order mechanism: proven constraint, bounded causal claim

The installed xgrammar version is 0.2.8 and vLLM is 0.33.0. `compile_json_schema` defaults to `any_order=False`; this enforces schema-declared property order, including nested objects. Its alternative any-order mode does not preserve required-key presence or uniqueness. See [xgrammar v0.2.8 compiler, lines 131–176](https://raw.githubusercontent.com/mlc-ai/xgrammar/v0.2.8/python/xgrammar/compiler.py). The [vLLM v0.33.0 backend](https://github.com/vllm-project/vllm/blob/v0.33.0/vllm/v1/structured_output/backend_xgrammar.py#L146-L150) calls that compiler without overriding `any_order`.

The original decoder declares leaf properties in this order:

```text
type, measure, args, where, period, by, pick, having, compare
```

The original compact renderer uses `sort_keys=True` recursively. Its examples place `period` before `where`, `by` before `period`, `having` before `pick`, and usually `type` last. The compact-plus-structured model is forced to commit in a different order from the examples. After emitting `period`, it cannot add `where`; after `having`, it cannot add `pick`; after `by`, it cannot restore `period` later in that object.

Pure CPU grammar membership tests on the actual generated decoder schemas, with no model calls, confirmed:

| Equivalent JSON serialization | Native grammar result |
| --- | --- |
| `type, measure, where, period` | Accepted |
| `type, measure, period, where` | Rejected |
| Fully alphabetically sorted leaf | Rejected |
| `pick` before `having` | Accepted |
| `pick` after `having` | Rejected |
| `period` before `by` | Accepted |
| `period` after `by` | Rejected |

The where-order result is identical with source-fact requests disabled and enabled. All 20 calibration control plans satisfy the combined semantic JSON Schema. Thus the fact-request root union does not logically forbid the correct scoped plans, and the native ordering restriction exists independently of that union.

Observed generated plans fit this mechanism: calibration combined has 54 non-null plan objects and evaluation combined has 70; **none contains `where`**. Control and structured-only calibration each have 16 nonempty scoped plans, while compact-only has 18. Missing periods, omitted `pick.output=count`, and early wrong `type` commitments are also compatible with the ordering mismatch. Repair messages persist final JSON, not model reasoning, so the saved artifacts do not show the model's intended next masked key.

The order incompatibility and systematic omissions are established. The share of lost accuracy causally recoverable by aligned serialization remains a separate experiment. A follow-up should align prompt examples and decoding order, retain runtime checks, and use new paired controls. It must preserve these original results and identify reused diagnostic cohorts as diagnostic rather than untouched evaluation evidence. No source or default changes were made during this original-matrix analysis.
