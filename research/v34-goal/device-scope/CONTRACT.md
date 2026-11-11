# Sold-device scope

Six of the 103 V26 public questions across the two phone businesses missed on sold-device scope, with three wrong answers and three abstentions. Independent raw calculations matched the reference on all six. The frozen V34 executor reproduced all six with handwritten plans using existing operations, and it matched 12 V26-correct controls. Recovering all six on the V26 snapshot would add nine signed points. Fresh planner behavior and V34 accuracy on these questions remain unmeasured. [V26 evaluation](../../v26-goal/full-public-v26/independent-score.json) · [V34 source package](../SOURCE_PACKAGE.json)

## Source proof

Both shops document sold IMEIs on device lines and blank IMEIs on accessories. The `Ghi tắt` sheet records full item names and group membership. Read the complete sale ledger, link continuation rows to the recorded parent order within each sheet, and use the parent date and eligibility status. Count each distinct sold IMEI occurrence within an eligible order. The raw audit covered 3,819 orders and 5,863 unique lines in dev_011, and 6,334 orders and 10,107 unique lines in dev_014. It checked the recorded group and the IMEI count against line quantity in all six residual cohorts and seven correct controls. [dev_011 source](../../../data/public_test/data/dev_011/README.md) · [dev_014 source](../../../data/public_test/data/dev_014/README.md) · [Phone rulebook](../../../data/public_test/rulebook.md)

The read-only executor replay used the frozen V34 source at freeze `422f03710aed…` and private copies of four hash-verified V26 SEM32 artifacts. Over all counted nonservice sales, every device-bearing `(order_id, ik)` reconciled to the sum of `qty_base`. Both directions of the device-to-sale join closed. Each group was homogeneous. Non-null model labels covered exactly the device population in these contexts.

| Source | Device-bearing order/item pairs | Sold IMEIs | Accessory order/item pairs |
| --- | ---: | ---: | ---: |
| dev_011 | 1,194 | 1,272 | 4,804 |
| dev_014 | 2,033 | 2,165 | 7,972 |

Raw workbook and README hashes matched the input freeze. Their bytes and file stamps stayed equal, and all four copied semantic artifacts kept their hashes. [Raw freeze](../raw-input-freeze.json) · [Prepared snapshot manifest](../../v26-goal/prepared-byte-backup/manifest.json)

## Existing operations

| Request | Plan scope | Raw and executor witnesses |
| --- | --- | --- |
| Sold quantity or model ranking | Use `qty` within the proven device population. An exact `model_line` can select a source-backed model across capacities. A top-k list ranks model quantities descending in the requested period. | Device totals 167 and 82, one model total 11, and a top three with quantities 13, 12 and 11. The next model has 8. |
| Brand share of sold devices | Use `qty` with a brand filter in the numerator and the same device population in both numerator and denominator. | 37 of 133 devices yields 27.82%. The full merchandise quantity was 654. |
| Mean sale amount per device | Use scalar `avg_unit_revenue` on reconciled device lines. | Recorded line revenue across 136 devices yields 11,025,908 VND. |

## Minimal implementation

1. Compute the device scope once when building the name index. Require healthy, uniquely bound sold-IMEI, sale-line and catalogue sources. Derive group identities from the actual catalogue and reconcile the complete counted sale population against the device relation. Withhold proof on missing roles, unresolved keys, null quantity or group, mixed groups, duplicate or invalid IMEIs, or unequal device and quantity totals. Validate group and model equivalence through the existing source resolvers.
2. Bind closed single-period requests in the deterministic intent contract. Enforce the requested measure, output shape, population and comparator. Keep established period and identity rules. Withhold the new proof for ambiguous wording, other clocks, multiple requests and competing literal names. Leave accessory sales, order counts, warranty, incoming trade-ins and revenue shares on their existing paths.
3. Accept proven equivalent plan shapes. The 12 correct controls cover two all-device totals, four exact model counts, one model ranking, one per-device average and four explicit used-device counts. Preserve exact used-device subsets and existing model-line filters. The saved quarter top-three plan omits a device filter. Its grouping excludes null model labels, so it stays valid when the source proof establishes that labelled model rows coincide with sold devices.

The first implementation can stay in the name index, deterministic intent checks and focused tests. It can reuse the existing schema, compiler, prepared relation and semantic epoch. Validate with fictional fixtures for mixed groups, missing or duplicated IMEIs, capacities, brand words in accessory names, different share denominators and an invented ranking comparator. Treat the six historical cases as diagnostic witnesses and evaluate fresh plans separately.
