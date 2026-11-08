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
  `by: item` over items sold before the period, for "mặt hàng ế") · `stock_big` / `import_qty {unit}`
  (the big unit asked for) · `debt_age {agg: max}` · `price_effect {date, n}` (no `period`).

Unsupported in this executor (write `unsupported`; never substitute another measure): `net_profit`, industry-specific measures without enabled templates, lot/expiry measures, debt in age buckets,
`qty` converted to a bigger unit, `delivery_batches` with `where` or `by`, and `trend`/`gt`/`pct_vs` together with `by`.
`pct_change`/`diff`/`share` support grouped values. Only enabled measures and comparisons may be used.

## Measures (rulebook section)
Counted orders = not cancelled, not returned (§1); "all orders" = every status.
| measure | value | notes |
|---|---|---|
| revenue | Σ line `amount` of counted orders | service-fee lines included (§3) |
| order_count | # counted orders | |
| avg_order_value | revenue / order_count | round half up to đồng (§3) |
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
| expiring_lots / expiring_items | # such lots / the items (list, sorted) | §6 Nhà thuốc |
| nearest_expiry | `type: date`, `where item`: earliest expiry among that item's in-stock lots not yet expired at D ("YYYY-MM-DD") | §6 Nhà thuốc |
| delivery_batches | # distinct (order, batch) with delivery date in period and through as-of, returned orders retained | type number, no filters/args/group/compare; §6 VLXD |
| price_effect | % change of qty in N days from D vs N days before D | §5 |
| active_days | # distinct days with a counted order; `by: customer` → "Khách trung thành nhất" (walk-in excluded), `by: staff` → "Nhân viên, thợ chăm chỉ nhất" | §3 (public rows) |
| voucher_total / points_total / ship_total | Σ positive voucher / redeemed-points / shipping money of counted invoices, by invoice date | Mẹ và bé §6 (public); goods revenue unchanged |
| new_members | # member-list customers whose registration date is in the period, buyers or not | Mẹ và bé §6 |
| warranty_rate | repair shop: warranty tickets / paying tickets of the period ×100; phones: warranty visits received in the quarter / devices (IMEI lines) sold in it, counted orders ×100 (`where brand` / `model_line` allowed) | 2 dp; Sửa xe and Cửa hàng điện thoại §6 |
| plate_count / repeat_plates | repair: # distinct plates (warranty-only visits included) / # plates with ≥ 2 paying tickets (`by: plate` = tickets per plate) | Sửa xe §6 |
| commission | commission % of the mechanic × Σ `Tiền` of the tickets he did in the period (`by: staff` → table) | Sửa xe §6 |
| tradein_total / customer_pays | phones: Σ old-phone money / Σ what customers must pay (after discount and trade-in, debt included) of counted orders; trade-in is not taken off revenue | Cửa hàng điện thoại §6 |
| overdue_customers / instalments_due | phones: # customers with an instalment due strictly before the date and not paid up / unpaid instalment money due up to and including the date (`where customer`) | Trả góp §6; instalments count in debt_left / debt_collected |
| instalments_left / instalments_overdue | phones: all instalment money not yet paid at the date, periods not yet due included / unpaid money of instalments due strictly before the date (`where customer`) | Trả góp §6 |
| import_count | # non-cancelled import receipts; `by: supplier` → "Nhà cung cấp chính" (not import_total) | §5 (public row) |

## Filters (`where`, AND)
Fields: `item` (name, any spelling in the data, or code), `item_group`, `customer` (code or name),
`customer_group`, `walk_in`, `channel`, `payment_method` (cash/transfer/ewallet/cod/debt as written
on the order, §1), `staff`, `shift` (morning 06:00–13:59, afternoon 14:00–21:59 by order time, §2),
`weekday` (1 = Monday … 6 = Saturday, 7 = Chủ nhật, as `calendar.csv`; "thứ Hai" = 1), `size` (item name ends with `(M)`/`(L)`, case-insensitive, §6), `order_revenue` (order-level revenue,
for "đơn có doanh thu từ X trở lên"), `table`, `area`, `rx` (true = prescription drug, false = all other items; Nhà thuốc),
`ingredient` (active ingredient string, exact; a combination is its own class; Nhà thuốc),
`brand` / `size` (catalogue Hãng / Số, Size of Mẹ và bé; a blank size is no size; share of a size or brand = `compare share` with `denom_where` the product group), `brand` / `model_line` (phones: first word of the item name, iPhone = Apple / the name before the `…GB` part), `tradein` (true = the order has an old-phone trade-in),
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
  `payment_method` | `channel` | `shift` | `table` | `supplier` | `order` | `model` | `plate` | `brand` | `model_line`. Values: shift `morning` /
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
