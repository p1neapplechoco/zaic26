# Abstention tools: evidence, implementation and next steps

2026-11-08. Baseline: rework v2, owner-reported public PA 0.53300, 751 answered / 249 abstained.
V2 planning traces and public gold are unavailable. Public question intents describe demand; they do not
establish the cause of an abstention or its correct answer. The
[main diagnostic](REWORK_V2_DIAGNOSTIC_2026-11-08.md) records the research and provenance.

## What the DEV evidence supports

The saved 1,897 DEV records contain four disjoint question families with missing tools:

| Requested operation | Questions | Abstained | Wrong | Correct |
|---|---:|---:|---:|---:|
| Strict trend across periods | 14 | 14 | 0 | 0 |
| Percentage difference between filtered groups | 19 | 19 | 0 | 0 |
| Recorded unit price on a date | 42 | 39 | 1 | 2 |
| Delivery batch count | 16 | 6 | 10 | 0 |
| Total | 91 | 78 | 11 | 2 |

The ten wrong delivery answers substituted order/status counts. The two apparently correct price answers
used revenue, which happened to equal unit price. New fixtures distinguish these operations using multiple
units, discounts, cancelled sales and several lines per delivery. These counts identify testable scope;
they are not a measured recovery result.

Token-limit errors occur in 157 historical DEV questions, including 100 abstentions. Item/group errors
occur in 37, including 27 abstentions. These overlap the table and must not be added to it. Of 45
price-effect questions, 42 were already correct using quantity and percentage-change plans; the explicit-date
case needs intent preservation rather than a new primitive.

## Implemented in this revision

- `trend`: boolean strict increase/decrease over 2–12 ordered, non-overlapping periods; compare unrounded
  values. Equality is false, missing coverage is an error or missing-data result.
- `pct_vs`: percentage difference between two filter sets; replace filters on specified fields and retain
  all others. Reject zero denominator and grouped comparisons.
- `gt`: strict boolean comparison of two validated scalar leaves with matching measure and arguments;
  quantity/stock comparisons also require matching item filters.
- `unit_price`: recorded sale-line price per base unit for exactly one item/day, before discount and across
  all sale statuses. Reject conflicting prices or unknown conversion factors. Enabled by the reviewed train
  rule only; the public rulebook removes that row, so this measure is disabled there.
- `delivery_batches`: dedicated `deliveries(order_id, batch_id, d)` view; deduplicate item rows at batch
  grain, count by delivery date through as-of, retain actual deliveries of later-returned orders. Conflicting
  dates make the source unreadable. Filters, grouping and order-cohort variants remain unsupported.

Schema validation, reviewed rule dependencies, prompt comparison lists and example filtering agree on
the supported operators. Repair-ticket averages/counts also depend on the reviewed industry ticket rule.
The prompt instructs planning and repair to preserve the original measure, entity role, units, period and
output shape. Schema checks enforce compatible output shapes; fresh inference must still test whether
the model selects the intended measure and filters.

## What remains among the 249 public abstentions

The structural inventory assigns one primary category per question; intent tags overlap these categories.

| Primary category | Questions | Next action |
|---|---:|---|
| dev_014 normalization boundary | 63 | Monthly-sheet/order/catalog fixes; fresh inference still needed |
| dev_004 raw files absent locally | 19 | Restore the official data bundle on the inference host |
| Existing measure interpretation/name/unit/output | 31 | Fresh DEV traces; improve contracts and examples |
| Debt state, payment or age | 26 | Age-bucket and phone instalment views, with dated payment replay |
| Trend or filtered percentage | 20 | New comparison tools; fresh inference |
| Drug attributes | 15 | Catalog `rx` / exact ingredient fields and joins |
| Phone catalog/model/trade-in | 15 | Explicit catalog attributes and invoice trade-in amounts |
| Subjective or absent source information | 12 | Keep abstention/missing-data distinction; inspect source evidence |
| Price effect | 10 | Explicit-date plan composition; price history for unstated dates |
| Brand/size catalog fields | 9 | Catalog attribute view and supported filter contract |
| Lots and expiry | 8 | Lot imports, expiry and physical movement replay |
| Repair commission/vehicle/tickets | 8 | Ticket, staff commission, plate/model views |
| Voucher/points/shipping | 7 | Invoice-level extras, filled once per invoice |
| Import minus sales | 4 | Typed, unit-compatible difference of two leaf measures |
| Net profit with expenses | 2 | Expense ledger and gross-profit prerequisites |

Fixing dev_014's ledger does not implement instalments, warranty or trade-in calculations. Three of four
abstained delivery intents ask for **orders with at least two batches**: that requires an explicit order-date
cohort operation, beyond the implemented delivery-date batch total. Some trend/percentage intents also
lie inside the source-blocked categories.

## Next extensions in order

1. Run fresh DEV with this revision and retain all traces. Compare tool availability, plan selection,
   execution errors and precision separately. Replaying an oracle only checks the executor.
2. Add a typed difference between compatible leaves and debt age buckets using DEV evidence. Keep
   filter semantics explicit; import and sales quantities must use the same unit.
3. Normalize price history `(item, effective_from, price_base)` so an unstated increase date is selected
   from recorded price changes. Do not infer a price change from first observed sales.
4. Add one industry view at a time: catalog attributes; repair tickets/commissions; invoice extras;
   phone instalments/trade-in; pharmacy lots. Distinguish physical stock movements from counted revenue.
   Missing lot import cost blocks valuation, but need not block lot counts.
5. Add delivery order cohorts as a separately documented mode: order date selects the cohort, while
   deliveries are counted through as-of. Do not overload the current period meaning.

All six pharmacy training businesses belong to HOLDOUT, and DEV lacks several public industries.
Build generic synthetic fixtures with hand-calculated answers; use untouched HOLDOUT for aggregate
confirmation only. Do not create examples, rules or thresholds from public/proxy answers.

Detailed local evidence and its reproducible count generator live under
`outputs/research/rework_v2-2026-11-08/diagnostics/abstention_tools*` (gitignored). No fresh end-to-end
recovery count or new public PA is claimed by this document.

## Final offline verification

The integrated semantic-version-15 tree passes **546 default tests** and the explicit slow oracle test.
The stored 307-plan DEV oracle produces **275 correct, zero wrong, zero execution errors, 32 skipped**:
26 plans encounter normalization failures in two businesses; six use the unsupported price-effect primitive.
Among 21 new-operation candidate plans, **19 execute correctly and two `pct_vs` plans are skipped** for
normalization failure. Synthetic fixtures separately test all new operations, including `gt`, ambiguous
aliases, reversed date ranges, common import units, delivery dates/statuses, and missing costs.

Fresh dev_012/dev_014 structural builds pass all checks. Notebook validation, shell syntax and diff checks
pass. Entrypoint stub mode writes 1000 valid abstentions; an unavailable model service exits 2 and writes
no submission. Independent review has no remaining blockers for the documented primary workflow.
Detailed local outputs are under `outputs/rework_v3/`. No GPU inference or new public scoring was performed.
