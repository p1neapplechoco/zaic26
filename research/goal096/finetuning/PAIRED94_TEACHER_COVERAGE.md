# Teacher coverage of the six paired94 regressions

The supervised data does not cover the month-comparison family behind five
regressions. The sixth exposes a gap in combining a known count spelling with
a time expression observed only for revenue. These are observed coverage and
retrieval facts, not proof that either caused the adapter's decisions.

The native manifest `4801dd9eda4bfdf3744eaa2dfd83f199a897b49280296f9a22ffbba66268af32`
and all six listed dataset files were independently hash-verified. Counts are
**153 training targets, 93 loss-validation targets, 94 pipeline-validation cases**.
The terminal archive and extracted inventory were checked before this audit;
both arms have 94 completed cases. All six regressions belong to the reserved
`template_validation` partition. No public labels, model calls, training or
production/evaluator changes were used here.

| Target family | Train153 | Loss validation93 | Full validation94 |
| --- | ---: | ---: | ---: |
| `pct_change` with `this_month` versus `previous` | 0 | 13 | 13 |
| Explicit calendar month versus `previous` | 0 | 5 | 5 |
| Explicit month object as comparison denominator | 0 | 0 | 0 |
| Any `pct_change` | 2 | 18 | 18 |

The only training percentage-change targets are Tết comparisons:
`q_0fbd522a4f2f` uses `previous`; `q_f519b57113e1` uses an explicit prior Tết.
There are three other `this_month` training targets, covering transfer revenue,
cancellation rate and drink quantity. Thus the operator and relative-month
syntax exist, but their required composition has no supervised target.
All **153 training inputs contain generic `previous` documentation**; zero
supervised month comparisons must not be described as zero operator exposure.

Training contains **22 `order_count` targets**: 10 monthly, 5 quarterly, 4 today
and 3 year-to-date. There are **zero yesterday order-count targets**. All
**12 yesterday targets are revenue**. Both exact `hqua` training questions,
`q_b99a2910839c` and `q_7bc4d0438365`, also target yesterday revenue. Exact
`ddown` occurs once, in `q_2673cb45d798` (“hnay cửa hangf có nhiêu ddown”),
whose target is today's order count. Exact `cos` occurs zero times. These exact
token counts are reproducible observations, not an exhaustive typo taxonomy.

The actual selected demonstrations below were checked against the frozen
153-row retrieval pool. **Both arms and every sample of each regression use
the same two demonstration audits**. Selection therefore did not change between
arms. Five month-to-date regressions retrieve no month-comparison example;
three retrieve the Tết `previous` example and two retrieve no comparison at all.

| Regression ID | Selected training teacher IDs | Demonstrated operations |
| --- | --- | --- |
| `q_c6a0bb80b9f9` | `q_e88a5c5df7f1`, `q_61c8691e0eae` | Two year-to-date order counts |
| `q_d9dffcc652db` | `q_0fbd522a4f2f`, `q_e88a5c5df7f1` | Tết previous-period change; year-to-date order count |
| `q_33c1739f7daf` | `q_0fbd522a4f2f`, `q_f1d3c9b81e5f` | Tết previous-period change; monthly count above a revenue threshold |
| `q_4726d037f8a8` | `q_1ab03eb1b95b`, `q_e88a5c5df7f1` | Monthly revenue; year-to-date order count |
| `q_c7e48902ab25` | `q_0fbd522a4f2f`, `q_61c8691e0eae` | Tết previous-period change; year-to-date order count |
| `q_4f3e9153b2b0` | `q_b99a2910839c`, `q_076499936842` | Yesterday revenue; monthly revenue |

The typo request therefore receives two revenue demonstrations despite an
existing `ddown` order-count teacher in the pool. Lexical retrieval records no
known or matched intent dimensions for these selections. The adapter's saved
plans use the full previous calendar month for the five comparison cases and
revenue for the typo case; plans were read from `sample['plans']` without
dumping model reasoning.

All 153 supervised continuations are bare JSON plans, with no thought-channel
targets; inputs are system/user messages. This objective fits a teacher-forced
plan continuation, rather than directly rewarding executable PA, calibrated
abstention or preservation of independent sample diversity. That distinction
and the counts above explain what the pilot did and did not test. They do not
identify a unique cause or justify training on these reserved six cases.
Keep the 94-case holdout intact; any later generic prototype needs independent
fictional/source-derived or existing TRAIN specifications and fresh evaluation.
