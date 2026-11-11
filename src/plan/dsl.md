# C query spec (DSL) v1 — frozen at freeze F (2026-10-29)

v1 = v0 (main session) + the changes found while building the executor on 207 development specs
(`tests/fixtures/exec_dev_specs.jsonl`, 1da4a4e); the implementation (`src/datamate/exec/`) is the
reference where this text is shorter.

For the C oracle (`docs/experiments/2026-10-29-c-oracle.md`). Designed from the train rulebook, the
DEV taxonomy (`runs/profile/taxonomy.json`: revenue 795, share 360, growth 222, customer 188, order
count 186, cancel/return 152, average 140, quantity 123, group 115, debt 72, import 59, price 53,
best seller 50, inventory 38, payment 20, profit 17, delivery 13, staff 13, expense 7, lots 3) and 45
random development DEV questions (seed 7; never the 100 oracle ids). Frozen at freeze F; changes after
that are exploratory.

## Shape
One JSON object per question, executed over `datamate.norm.canon.canonical(biz)` and the question's
`as_of_date`:
```json
{"type": "number|percent|date|string|list|table|boolean|unanswerable",
 "measure": "revenue", "args": {},
 "where": [{"field": "item", "op": "eq", "value": "Nghêu hấp sả"}],
 "period": {"kind": "month", "month": "2026-05"},
 "by": null, "pick": null, "compare": null}
```
- `{"type": "list", "items": [spec, …]}`: several independent answers in question order.
- `{"type": "unanswerable", "reason": "…"}`: written by the spec writer (info not recorded).
  The executor also returns unanswerable when the period lies entirely outside the business's data
  range (rulebook §7); partial overlap uses the covered part.
- Oracle only: `{"type": "unsupported", "reason": "…"}` = the DSL cannot express the question; not a
  DSL type, scored as abstain.
- `having {op, value}` (top level): keeps groups of a `by` whose value passes; `pick.output: count`
  then answers "bao nhiêu mặt hàng/khách …".
- `pick {output: share}` + `having` + `by` (top level): percent of the groups meeting `having` among all groups with a counted row in the period
  ("bao nhiêu % khách có từ N đơn": `order_count` by customer, `having gte N`); walk-in customers are not groups; `type: percent`, 2 dp.
- "Trung bình mỗi ngày thứ X của kỳ" (public §2): `args.per_day: true` + `where weekday = X` divides the value by the
  number of weekday-X days of the period (up to today, days without orders included); no `by`.
- "Khách sộp nhất" (public §3): `avg_order_value` + `by: customer` + `args.min_orders: 3` (groups with fewer orders dropped).
- Public §3 ranking rows with no new option: "Khách hay đổi ý nhất" = `status_count {status: cancelled}` by customer;
  "Mặt hàng được ưa chuộng nhất" = `order_count` by item (items present in most counted orders);
  "Ngày đắt khách nhất" = `order_count` by day. All `pick {k: 1, output: key}`.
- Measure args: `status_count {status}` · `qty {base_unit, sold_before}` (`sold_before: true` zero-fills
  `by: item` over items sold before the period, for "mặt hàng ế") · `stock_big` / `import_qty {unit}` (the unit asked for)
  · `avg_import_price {unit}` / `stock {base_unit}` (checked native-unit assertions; no conversion)
  · `debt_age {agg: max|min, age_buckets?}` / `debt_left {age_buckets?}` · `price_effect {date, n}` (no `period`).

Unsupported in this executor (write `unsupported`; never substitute another measure): `net_profit`, industry-specific measures without enabled templates, lot/expiry measures,
`delivery_batches` with `where` or `by`, and `trend`/`gt`/`pct_vs` together with `by`.
`pct_change`/`diff`/`share` support grouped values. Only enabled measures and comparisons may be used.

## Measures (rulebook section)
Counted orders = not cancelled, not returned (§1); "all orders" = every status.
| measure | value | notes |
|---|---|---|
| revenue | Σ line `amount` of counted orders | service-fee lines included (§3) |
| order_count | # counted orders | |
| avg_order_value | revenue / order_count | round half up to đồng (§3) |
| avg_customer_pays | sum counted orders' payable totals / counted order count | extended only; after order discounts/trade-ins; whole-order filters/groups only, no item allocation, no args; missing totals or zero orders are errors; round half up to đồng |
| avg_unit_revenue | counted non-service line revenue / sold base quantity | extended only; no args; compatible base units per output group; unknown-unit multi-item scope needs exact selected order/item quantities matched by sold-device occurrences; missing/nonpositive quantities, missing revenue or zero sales are errors; round half up to đồng |
| cancel_rate | # cancelled / # all orders ×100 | 2 dp (§1) |
| status_count | # orders with `args.status` | cancelled / returned / shipping |
| customer_count | # distinct customers with a counted order | walk-in excluded; customer identity §3 |
| qty | Σ `qty_base` over counted-order lines | `args.base_unit`: only items whose base unit is that unit (§3); service fee is not an item |
| gross_profit | revenue − Σ qty × line `cost` | §5 |
| net_profit | gross_profit − Σ expenses of the month | §5 |
| unit_price | sale-line `unit_price` per base unit on day D, all statuses, before line discount | one exact item + day, type number, no args/group/compare; train-only §5 "Giá bán X ngày D" |
| import_total | Σ import totals by import date, cancelled imports excluded | §5 |
| avg_import_price | Σ import amount / Σ import qty (import unit) | §5 |
| import_qty | Σ import qty | converted to the unit asked (`args.unit`) |
| debt_left | Σ per-order unpaid order_total at end of day X, orders with debt > 0, not cancelled, not COD/marketplace | §4 |
| debt_added / debt_collected | §4 definitions | |
| debt_age | days from order date to X | §4 |
| stock / stock_big | stock at end of day X (base unit; `stock_big` → `[big, rest]`) | §5 |
| stock_value | Σ stock × catalog cost per base unit, stock > 0 | §5 |
| expiring_value | pharmacy, at D (period `until` D, default today): Σ remaining stock × the lot's own import price per base unit over in-stock lots whose expiry is in D .. D + `args.n` days; no per-lot price in the data → abstain | §6 Nhà thuốc |
| expiring_lots / expiring_items | # such lots / distinct item count (`number`) or item names (`list`, nearest expiry then code) | §6 Nhà thuốc |
| nearest_expiry | `type: date`, `where item`: earliest expiry among that item's in-stock lots not yet expired at D ("YYYY-MM-DD") | §6 Nhà thuốc |
| delivery_batches | # distinct (order, batch) with delivery date in period and through as-of, returned orders retained | type number, no filters/args/group/compare; §6 VLXD |
| price_effect | % change of qty in N days from D vs N days before D | §5 |
| active_days | staff: distinct days with any recorded order, including warranty tickets; filters staff/weekday, grouping staff/day/week/month only | §3 staff row |
| customer_purchase_days | distinct dates with a counted order per identified customer, excluding walk-ins; requires `by: customer` or one exact customer filter; filters customer/customer_group/weekday | §3 customer loyalty row |
| voucher_total / points_total / ship_total | Σ positive voucher / redeemed-points / shipping money of counted invoices, by invoice date | Mẹ và bé §6 (public); goods revenue unchanged |
| new_members | # member-list customers whose registration date is in the period, buyers or not | Mẹ và bé §6 |
| warranty_rate | repair shop: warranty tickets / paying tickets of the period ×100; phones: warranty visits received in the quarter / devices (IMEI lines) sold in it, counted orders ×100 (`where brand` / `model_line` allowed) | 2 dp; Sửa xe and Cửa hàng điện thoại §6 |
| plate_count / repeat_plates | repair: # distinct plates (warranty-only visits included) / # plates with ≥ 2 paying tickets (`by: plate` = tickets per plate) | Sửa xe §6 |
| commission | commission % of the mechanic × Σ `Tiền` of the tickets he did in the period (`by: staff` → table) | Sửa xe §6 |
| tradein_total / customer_pays | phones: Σ old-phone money / Σ what customers must pay (after discount and trade-in, debt included) of counted orders; trade-in is not taken off revenue | Cửa hàng điện thoại §6 |
| overdue_customers / instalments_due | phones: # customers with an instalment due strictly before the date and not paid up / unpaid instalment money due up to and including the date (`where customer`) | Trả góp §6; instalments count in debt_left / debt_collected |
| instalments_matured | count scheduled instalment entries due on or before D, including entries already paid; omitted period means as-of, or use until D; optional exact customer | Trả góp §6; number only, no args/grouping/pick/having/comparison |
| warrantied_devices | distinct sold IMEIs in the required sale period with a warranty receipt through as-of, including later receipts after that sale period; repeat visits count once | Bảo hành §6; number only, optional item/brand/model_line filters; no args/grouping/pick/having/comparison |
| warranty_events | warranty receipt visits in the period, including repeats and devices sold earlier; by model_line ranks recorded receipt labels | Bảo hành §6; only model_line grouping, missing selected labels fail |
| instalments_left / instalments_overdue | phones: all instalment money not yet paid at the date, periods not yet due included / unpaid money of instalments due strictly before the date (`where customer`) | Trả góp §6 |
| import_count | # non-cancelled import receipts; `by: supplier` → "Nhà cung cấp chính" (not import_total) | §5 (public row) |

## Filters (`where`, AND)
Fields: `item` (name, any spelling in the data, or code), `item_group`, `customer` (code or name),
`customer_group`, `walk_in`, `channel`, `payment_method` (cash/transfer/ewallet/cod/debt as written
on the order, §1), `staff`, `shift` (morning 06:00–13:59, afternoon 14:00–21:59 by order time, §2),
`weekday` (1 = Monday … 6 = Saturday, 7 = Chủ nhật, as `calendar.csv`; "thứ Hai" = 1), `size` (recorded catalogue value; café suffix mode only when the source/profile establishes a café and no size column is declared), `order_revenue` (order-level revenue,
for "đơn có doanh thu từ X trở lên"), `table`, `rx` (true = prescription drug, false = all other items; Nhà thuốc),
`ingredient` (active ingredient string, exact; a combination is its own class; Nhà thuốc),
`brand` / `size` (catalogue Hãng / Số, Size of Mẹ và bé; a blank size is no size; share of a size or brand = `compare share` with `denom_where` the product group), `brand` / `model_line` (phones: first word of the item name, iPhone = Apple / the name before the `…GB` part), `tradein` (true = the order has an old-phone trade-in),
`debt_age` (days since the order), `due_date` (YYYY-MM-DD) and `days_overdue` (D minus due date; negative before due, zero on the due date), all scalar comparisons on `debt_left` / `debt_age` only;
`job` (repair: a job as named; plain "nhớt" = engine oil, plain "ruột" = new tube, "sửa điện" excludes bulb and battery; warranty tickets never match), `model`, `plate`, `warranty` (true = warranty ticket). Ops: `eq`, `in`, `gt`, `gte`, `lt`, `lte`
(§2: "quá/hơn/trên/dưới N" exclude N; "từ N trở lên" includes N). Value matching for names: exact
after `normalize_text`, then any spelling present in the data; no match → error (the executor never
guesses a near name).

## Periods (`period`, resolved against `as_of_date`, §2)
`day {date}` · `range {from, to}` (inclusive) · `month {month: YYYY-MM}` (or `{month: M}` without
year → this year unless after today, else last year) · `quarter {year, q}` · `year {year}` ·
`today` · `yesterday` · `this_week` (Monday → today) · `last_week` (full Mon–Sun) · `this_month`
(1st → today) · `last_month` · `last_n_days {n}` (n days ending today) · `ytd` · `tet {year}`
(23 tháng Chạp → mùng 10 tháng Giêng via `calendar.csv`) · `all` (no restriction) ·
`until {date}` (stock/debt state at end
of that day). Records dated after today are ignored, except cancel/return status taken from the
order (rulebook preamble).

## Grouping and ranking
- `by`: `day` | `week` | `month` | `item` | `item_group` | `customer` | `customer_group` | `staff` |
  `payment_method` | `channel` | `shift` | `table` | `supplier` | `order` | `model` | `plate` | `brand` | `model_line` | `ingredient` | `size` | `debt_age_bucket`. Values: shift `morning` /
  `afternoon`; `hour` = hour of order creation (answer = start hour: `type: number`, `pick {k: 1, output: key}`); payment method as a class (`cash`, `transfer`, `ewallet`, `cod`, `debt`) or the raw
  spelling. `where` also takes `supplier` and `status`. Items and customers use their code when the shop
  has codes (§3 customer identity).
- `pick {order: desc|asc, k: 1, output: key|value|table}`: ties → code ascending, no code → name
  (§9). `k = 1` + `output: key` answers "ngày/tháng/khách/mặt hàng nào …". `output: table` → columns
  `[key, measure]`. Lists without a measure ("liệt kê") → code ascending (§9).

## Comparison (`compare`)
- `{kind: pct_change, vs}` with `vs` = `previous` (previous period of the same length; `this_month` →
  same number of days of last month, clamped at its end, §2) | `same_period_last_year` | a period
  object: (cur − base) / base × 100, 2 dp.
- `{kind: diff, vs}`: cur − base, same unit (§1).
- `{kind: share, denom_where?}`: measure with `where` / the same measure and period with
  `denom_where` (default none: shop total incl. walk-in) × 100 (§1).
- `{kind: pct_vs, where}`: `where` replaces the base's filters on the same fields, e.g. afternoon vs
  morning: (A − B) / B × 100 with B = morning (§2). Type percent; scalar only; preserve filters on fields not replaced; zero B is an error.
- `{kind: trend, periods: [...], direction: increasing|decreasing}` → boolean (strictly monotonic);
  the spec has no `period`, `by`, `pick` or `having`; 2–12 chronological non-overlapping periods, equal adjacent values are false. Use unrounded values; missing coverage is not false.
- `{kind: gt, other: spec}` → boolean strict comparison of two scalar unrounded values. Other is a complete numeric leaf plan with the same measure and args, no compare/group/list. Quantity/stock/unit-price comparisons require the same filters. Both leaves must pass field and rule guards. For import_qty, trend/gt/pct_vs require an explicit common args.unit.

Output type and pick must agree: table requires by and table output; list accepts key/value output; count requires number; share requires percent. Scalar answers use k=1; request type list for k>1.

## Output formatting (§9)
Money → integer đồng (round half up); percent → 2 dp; dates `YYYY-MM-DD`, month answers `YYYY-MM`;
names exactly as in the data (most frequent spelling for the chosen code).

## Resolved in v1 (were open)
- Customer and item identity without codes: equality after removing accents, case and spaces, and a
  " - phone" suffix on names; two codes with one name → error, not a guess (§3).
- Stock at a past date: end-of-data stock − later imports + later counted sales (unit-tested only;
  dev specs used as-of dates at the data end).
- Invoice-only shops (no line table): revenue = Σ order gross ("Tiền hàng", 7/7 dev specs); item
  questions → unanswerable. Gross profit without any cost → unanswerable.
- Debt without a payments table: the ledger's debt column, only at or after the data end; else error.
- Mixed concepts beyond this list → `unsupported` (abstain) in the oracle; `unanswerable` only when
  the data does not record the information.

## Parser side (not part of the DSL; synthesis #2)
The LLM parser emits a free reasoning draft, then this JSON (X14, DECO-G/DCCD), with few-shot
examples chosen by masked question template (X13, DAIL-SQL) and the business profile from
`canonical()["profile"]` in the prompt (X11). Tested in the parser probe (11-01 → 11-05), not here.


## Recorded catalogue and dated debt (rework v4)

`item_attributes` has exactly one row per canonical item key and nullable recorded
`rx`, `ingredient`, `brand`, `size`, `model_line`. Attribute filters select matching
sale lines; order counts use an item-existence filter, so two matching lines never
duplicate an order. Attribute grouping joins the fixed item relation once.
Names include catalogue-only and stock-only items. Equality normalizes Unicode,
case and spacing while preserving punctuation: `A + B` is one combination and is
different from `A` or `A B`. Explicit blank catalogue size remains absent even when
the product name contains digits or a parenthesized suffix. Café suffix behavior
requires profile `size_basis: cafe_suffix`; a declared catalogue size column wins.
Device-name brand/model derivation requires an IMEI-backed sold item: trim at an
actual numeric `GB` capacity marker, retain `4G`, and map iPhone to Apple.

`rx` accepts boolean filter values. Stored true, false and unknown remain distinct.
A declared, bound, readable prescription catalogue authorizes the pharmacy rule's
non-prescription complement, including blank flags and non-drug items outside the
medicine subset. This is exposed as `profile.rx_complement`; absent or malformed
catalogues never authorize the complement. Missing source dimensions produce
source-backed absence; malformed/conflicting dimensions fail dependent queries.
`enabled_fields(rulebook, profile)` guards the exact rules for new fields, including
comparison filters and debt-age bucket grouping, independently of measure guards.

Debt state uses `D = min(requested period end, as_of_date)`. Receipts through D and
orders dated through D determine positive outstanding balances; age and due-date
filters apply only to those balances. Age is D minus order date, never due-date age.
`order_terms` persists explicit due dates and credit days; credit days derive a due
date from order date, and conflicting explicit/derived dates fail due predicates.
Unknown due dates never satisfy either overdue or not-overdue comparisons.
Cancellation/COD/marketplace exclusions remain the debt-state rules; returned
orders can still owe. Collection events do not accept state-age/due predicates.

`order_count` with `due_date` or `days_overdue` filters counts recorded order terms,
including paid or settled orders. Its period selects order dates, through as-of;
`days_overdue` is as-of minus due date (negative for future dues, zero today).
Missing due dates do not match. Default cancelled/returned exclusions and explicit
status overrides keep their ordinary order-count behavior. A missing payment-method
column permits only the debt class, and only with explicit per-order credit evidence
in this due-term operation. Item filters select order identities without multiplying
the count; item and repair grouping remain unsupported. Debt-age guards are unchanged.

For explicit age groups use, for example:
```json
{"type":"table","measure":"debt_left","by":"debt_age_bucket",
 "args":{"age_buckets":[0,30,60,90]},"period":{"kind":"until","date":"2026-06-15"}}
```
Edges must be 1–32 nonnegative integers, strictly increasing and starting at zero.
Labels are `[0,30)`, `[30,60)`, `[60,90)`, `[90,inf)`; empty buckets are omitted.
A single edge `[0]` produces `[0,inf)`. All bounds are half open.

Every compatible ordinary receipt ledger is bound. Receipt identity is scoped to
physical source/sheet plus receipt code; duplicate copies count once, conflicting
copies fail dependent debt queries. Without a receipt code, source-row identity
preserves distinct equal-date/equal-amount receipts. Payments retain provenance.
Contract summaries and instalment repayments use distinct roles and are reserved
for the obligation builders, rather than treated as ordinary payment receipts.

Arguments come from the shared `ARG_PROPERTIES` / `MEASURE_ARGS` catalogue;
unknown per-measure arguments are rejected. Core arguments retain their established
meaning. `date`, `n`, `target_price`, `direction`, `occurrence`, and `min_batches`
enable only on the corresponding implemented measures listed below.
`having` requires a recognized comparison and a finite numeric value.

`avg_import_price.args.unit` asserts the recorded native unit of every contributing
import row after date, cancellation, item/supplier and nonnull quantity/amount
filters. Unknown, blank or mismatching units fail; the result remains native import
amount divided by native import quantity. Mixed native units remain an error.
`stock.args.base_unit` asserts that every item in the selected current, ledger or
replayed stock relation has a recorded, consistent factor of 1 for that unit.
Missing or nonbase evidence fails. Neither assertion converts values or filters
away mismatching items. Empty selections retain the measure's existing no-value
or zero behavior. Stock availability is checked first. These compatibility
annotations are accepted on both core and extended surfaces; the frozen legacy
prompt did not advertise them. `qty.args.base_unit` remains an item filter, and
`args.debt_age` remains invalid (use a supported debt-age where predicate).


## Auxiliary relations and bounded operations (rework v4)

These operations require `extended_tools=True`. The constrained decoder reads the
live `ARG_PROPERTIES` / `MEASURE_ARGS` catalogue; the executor independently checks
source capabilities and the reviewed rule rows. Public `unit_price` remains disabled.
`cash_in` remains unsupported. Rule permission does not imply a
source exists: every auxiliary family reports `available`, `empty`, `absent`, or
`error`, with source columns, physical row identities and coverage. Absent required
facts produce typed unanswerable; malformed or unbound declared facts raise a scoped
execution error. They do not disable unrelated sales revenue.

- `new_members`: scalar member-catalog registration count in a required period,
  through as-of, including inactive members and nonbuyers. No purchase join,
  filters, args, grouping, pick, having or comparison. Incomplete dates, conflicting
  identities and unproven multiple catalog namespaces are errors, not zero or
  source absence. Empty explicit catalogs give zero. Normal preparation still
  requires the existing dated positive-sales checks for the shop.
- `delivered_qty`: extended scalar physical quantity with required `args.unit` and
  original-order-date period; optional one exact item equality. Physical delivery
  dates independently run through as-of, including later-returned orders. A
  complete dedicated base-quantity ledger, unique order/batch/item grain, parent
  FKs and declared item-specific conversions are required. Compatible multi-item
  totals are supported; an unconverted selected row is an error. No sold-quantity
  or batch-count proxy, return subtraction, grouping, having, pick or comparison.
- `voucher_total`, `points_total`, `ship_total`: positive magnitudes of their invoice
  adjustments, counted invoices by invoice date. Header/row duplicates reconcile;
  goods revenue remains the goods sum. Standard order filters and grouping apply.
- Repair `job` predicates are ANDed existence checks on non-warranty tickets.
  `by: job` supports `order_count` only. Ticket money is never split or multiplied
  by jobs. `commission` joins one recorded staff rate to each ticket's money;
  missing rates fail. `plate_count` includes warranty-only plates. `repeat_plates`
  counts plates with at least two paying tickets; `by: plate` returns those paying
  counts and supports table/list/pick. Other repeat-plate grouping is rejected.
  Repair `warranty_rate` is warranty tickets / paying tickets ×100, not a fraction
  of all tickets. `active_days` supports staff and time scopes only.
- `tradein_total` counts each incoming offset once. `customer_pays` sums the already
  net order payable once; it includes unpaid principal and never subtracts the
  trade-in again. Sold `devices` and incoming IMEI identities are separate.
- Phone `warranty_events` counts receipt events in the period. `warranty_rate`
  divides those events by counted sold-device occurrences in the same period;
  repeated visits and devices sold before the period remain in the numerator.
  Exact item/brand/model-line filters apply independently to both sides.
  `warranty_events` additionally supports `by: model_line`, with ordinary
  list/table/pick behavior and ties by source label. Grouping uses recorded receipt
  labels, merging NFC/case/whitespace equivalents only; punctuation, digits and
  qualifiers remain distinct. A missing selected receipt label errors. Existing
  filters retain their sold-item attribute meaning; `warranty_rate` stays scalar.
  `warrantied_devices` instead selects counted sold devices by the required sale
  period and counts distinct sold IMEIs with any receipt through as-of. Receipt
  dates are not restricted to the sale period; repeated receipts count once.
  Number output only; no args/grouping/pick/having/comparison.
- `instalments_left` is all principal less receipts through D, including future
  instalments. `instalments_due` uses schedules due on or before D;
  `instalments_overdue` and `overdue_customers` use strictly earlier due dates.
  Receipts are deducted once from cumulative scheduled amounts (earliest due
  allocation), never joined to each schedule row. Upfront is separate. Explicit
  same-day instalment receipts are repayments; later/future receipts obey D.
  General debt includes recorded ordinary obligations and instalments. Ambiguous
  overlap between separate receipt books errors instead of counting twice.
  A bound readable empty ordinary receipt ledger supports zero-receipt replay.
  `instalments_matured` separately counts schedule entries due on or before D,
  whether paid or unpaid, and never reads the repayment ledger. Number only,
  optional exact customer filter, no args/grouping/pick/having/comparison. Omitted
  period means as-of; the only explicit period is until D, clipped to as-of.
  Sale existence and credit exclusions match debt, retaining returned credit.
  `profile.extended_debt` marks declared obligation/instalment dependencies so the
  source-only control excludes those debt measures when extended tools are off.
- `expiring_value`, `expiring_lots`, `expiring_items` require positive integer `args.n`;
  the horizon endpoint must be a representable calendar date. There is no 100-day cap.
  D is min(period end, as-of); omitted period means as-of. Qualifying lots have
  positive remaining base quantity and D <= expiry <= D+N. Physical allocations
  exclude cancelled orders, retain returned-order movement, and restore returns
  on their recorded date. Missing return timing cannot support historical replay.
  Missing lot cost blocks value only. `nearest_expiry` returns a date and accepts
  an item filter; no qualifying date is an execution failure, not a fabricated date.
- `net_profit` requires one calendar-month scalar without filters/grouping: counted
  sale-line gross profit minus every expense in that month. A readable empty
  expense ledger contributes zero; absent expenses are unanswerable; incomplete
  costs/expense amounts error. Month-only costs remain month facts.
- `price_change_date` requires `type: date`, one exact item, no period/group/compare.
  Optional `target_price` or `date` selects a recorded event. `direction` is
  increase (default), decrease or any change; `occurrence` is first (default) or
  last. The opening price is not an increase. `price_effect` requires percent,
  `args.n` and exactly one `date`/`target_price`, always selecting the first increase
  to a target. An explicit event date is supplied by the question and does not
  require price history; resolving a target price or an unstated date does. Compare base quantity [D,D+N-1] with [D-N,D-1]. Incomplete future
  windows and zero pre-event quantities fail; all event-day sales are included.
- `compare: {kind: diff, other: <numeric scalar leaf>}` supports exactly
  `import_qty` minus `qty`, each with the same explicit `args.unit` and same item
  scope. Both leaves retain independent periods and run normal guards. No `vs`
  alongside `other`, nesting, grouped operands or arbitrary arithmetic is allowed.
  Legacy `diff.vs` and `gt` retain their behavior. Multi-hop unit conversion follows
  declared ratios and rejects inconsistent cycles; it never guesses a conversion.
- `delivery_orders` requires `args.min_batches` and number or list output. Its
  period selects the order cohort; distinct delivered batches count through as-of.
  Returned orders remain eligible. Lists contain order keys, sorted ascending;
  an empty count/list is 0/[]. Legacy scalar `delivery_batches` remains unchanged.

Dates and strings preserve their types through execution and formatting. List
expiry results sort by each item's nearest qualifying expiry, then its code.
