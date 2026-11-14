# Stock source audit: q_3aae102f4eb2

## Decision

This is a stock representation gap in the frozen adapter. The original source contains lot receipts and linked sale allocations/returns from which a recorded-lot balance can be derived. Empty `stock_now` and `stock_ledger` tables do not establish that the shop lacks inventory information. Do not add a source-absence certificate for this case.

The reference **type only** was inspected after the completed worker and offline scoring gates: `list`. No requested stock quantity, package/remainder result, or numeric reference answer was inspected or computed for this audit. The conclusion comes from source structure and reconciliation.

## Source evidence

All nine original workbooks and the README were inspected read-only. There are no hidden sheets or workbook comment parts. Sales exports have their true field headers on row 3; an order-status filter row precedes those headers. The product catalogue has fields labelled `Tồn lớn nhất` and `Định mức tồn tối thiểu`, which describe inventory limits rather than a dated on-hand balance. Its note/description fields are empty. There is no explicit opening balance, stock snapshot, stock adjustment, or disposal field in these exports.

The README establishes these useful semantics:

- Each import detail row represents one lot; lot identifiers are unique.
- A sale may draw from multiple lots. Customer returns go back into the original lot.
- Receipt and lot-allocation quantities use the base unit. The conversion workbook supplies larger-unit factors.
- The supplied data runs through the question's as-of date. The question is at the end of the recorded data, rather than a historical cut through later undated returns.

The raw data passes these source-wide checks:

- 560 import headers have unique identities and non-null dates. All 4,051 receipt rows have unique lot identities, valid nonnegative quantities, and joins to their header and catalogue item.
- All 105,799 lot allocations join to an existing receipt lot and sales order. No allocation has a null required key/quantity, negative quantity, or return quantity larger than its allocated sale quantity.
- No allocation predates its receipt. No recorded lot has a negative receipt-minus-allocation-plus-return balance.
- Both receipts and sales span the same recorded date range. All 75 catalogue items have receipts.
- After the frozen generic text normalization, every one of 102,663 non-cancelled order-item sales pairs has exactly matching lot-allocation quantity in base units. There are no orphan pairs, quantity mismatches, unknown catalogue identities, or unknown unit conversions. The 1,000 cancelled sales lines have no lot allocations.
- The queried item has one catalogue identity, receipt coverage, and one positive integer larger-unit conversion consistent with its catalogue base unit. No business-specific alias was introduced.

The pair reconciliation uses gross allocated sale quantity, then handles the separately recorded returned quantity in the stock balance. It does not apply the revenue rule that discards an entire partially returned order.

## Why V45 abstains

`semantic.py:632` only populates stock from tables already carrying an explicit `stock` role. The receipt and lot-allocation representations populate the separate `lots` and `lot_sales` relations instead. Their prepared capabilities are available, with 4,051 and 105,799 valid rows. `stock_now` and `stock_ledger` are empty and `stock_unreadable=false`.

`compiler.py:168` rejects stock when the stock measure is absent from the profile. Its message that the shop does not record stock therefore describes the current adapter's coverage, not an independently checked raw-source absence. `source_facts.py` has no inventory fact, so the original-question guard in `pipeline.py:321` refuses to turn that executor exception into an accepted unanswerable response.

Existing `compiler_relations.py:196` already computes receipt quantity minus uncancelled sold quantity plus returns for expiry queries. It permits cumulative undated returns when the query date equals `data_end`; it rejects historical replay when later return timing is missing. `engine.py:115` already converts stock to whole larger units and base-unit remainder using a recorded conversion factor.

## Conservative next implementation

A generic stock-from-lots adapter is supported by the recorded representation. Reuse the existing lot balance arithmetic and identity bindings, with a certificate that records the source files, unique receipt lots, receipt dates, item identities, sale-allocation coverage, base quantities, return coverage and unit conversions. Keep the explicit stock-table path as the preferred authority when present; fail on conflict between representations.

Require a declared or independently validated inventory universe: either an opening balance plus complete subsequent movements, or a complete set of lot birth receipts plus complete movements through the requested date. The present joins and reconciliations are strong evidence for the recorded lot universe, but nonnegative balances alone cannot prove that an unrecorded opening lot or adjustment never existed. The certificate should state this coverage boundary rather than silently treating missing opening information as zero.

At end-of-data, cumulative returns can use the existing guarded semantics. At a historical date, require dated returns or keep the result unavailable. Include expired inventory unless a recorded disposal removes it: the expiry helper's positive/unexpired filtering must not be copied into physical stock calculation. Do not infer monetary inventory value when required cost fields are absent. Invalid keys, missing allocation coverage, ambiguous conversions, impossible quantities or conflicting representations must remain unavailable rather than become zero.

Use synthetic supported and failing fixtures before a new native measurement. Cover complete lots, cancelled orders, partial returns, historical undated returns, missing opening coverage, orphan or duplicate lots, incomplete allocation quantities, expired stock, multiple package levels and conflicting snapshots. This audit authorizes no production changes and establishes no quality gain or public score.

## Pins

Paths below identify read-only inputs; hashes are SHA256. Source quantities and reference values are not copied into this report.

- `local/v45-intent-prefix/train100/split/data/biz_122/DanhSachQuyDoi.xlsx`: `ac63597704ebba4d95a8dd94b6af4d4254c4e1a874a8fc40403a14056120a393`
- `local/v45-intent-prefix/train100/split/data/biz_122/DanhSachSanPham.xlsx`: `9a5b9a3cb59ed2ccfed349dfa989b293de38e500247e2baedb86c29b881c8681`
- `local/v45-intent-prefix/train100/split/data/biz_122/DanhSachThuoc.xlsx`: `23c41e1856b9b513f5b839daf9a08e8ad285368902a746be63b5ed184e587081`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonHang_ChiTiet_1.xlsx`: `457096ecdc360ac26a561387b304ad2c64f58925a693e5357c08f26664eac98e`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonHang_ChiTiet_2026.xlsx`: `cd4d1841c3c6d6ad8f442e37fa61c12c8c674d3cf689a5bfc9b90dc824fbd7e0`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonHang_Lo_1.xlsx`: `03ab4756d30856932f3f01593bfe857cabd208b93fbffc7899ceb4493f39efd3`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonHang_Lo_2.xlsx`: `5a92c7ec03f0fd7dd01dc951c91baa014333aeab9a05c39a5bd377cfae916d60`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonNhapHang.xlsx`: `c9642049218bc446f8d0483ca02864baa5ea9bdca3d0ceab9852263a5b2148a4`
- `local/v45-intent-prefix/train100/split/data/biz_122/DonNhapHang_ChiTiet.xlsx`: `a7b15ef5eb79e564e17bca2c47bdef47a7a018525a68cc0774e47787c30aab3e`
- `local/v45-intent-prefix/train100/split/data/biz_122/README.md`: `2ea579b13f08f31fcf21f6dca27ca35c4671bab764f4e435c593b3375e2abe51`
- `local/v45-intent-prefix/train100/split/rulebook.md`: `740267bccba29df70f745bc39968bbec5b3e62dada2c858c45314f3ec723d113`
- `research/v45-intent-prefix-20261114/runs/train100-v1/prepared/db/biz_122.duckdb`: `9a634876e47f4f5971821c67c924a8dc9a7d2de0b8b75a649600e1a770339f6d`
- `research/v45-intent-prefix-20261114/runs/train100-v1/prepared/sem/biz_122.sem.duckdb`: `c889547d5a39310caab621ce4dcf821d87c417500eb35685ad87d2469f0b8a25`
- `research/v45-intent-prefix-20261114/runs/train100-v1/prepared/sem/biz_122.semantic.json`: `766e3eaaf06cbcabf70388a72bbf9e67a30fc67de3d1b7af43d4b7042f868308`
- `research/v45-cutoff-larger-20261114/runs/native-pilot20-v1/runs/pilot/questions.jsonl`: `67f70f1ac9fb9718c45b12cde3ed79433fe3049df862d5d9a43be994a2e5d519`
- `research/v45-intent-prefix-20261114/runs/train100-v1/references.selected.jsonl`: `8fbf6ebd6b69efd47f77903a374f3f8b366663ec244159a50c8a799714d15d4b`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/semantic.py`: `fa18b2398614e5ce5347858431932cf1a684ad7b1564af589a72054920e42eb4`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/semantic_relations.py`: `ab959a5dec2980e6e6cf538761733971e2d5bdf92f522a76d6e9a0bbf98f927f`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/compiler.py`: `b9693d65f0f02ef9d36300b7442ef703069fcd426db87b48c9f12785f18f74f9`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/compiler_relations.py`: `262ef40801409dfe870e80848c378ece3994f3b9e330531c4c13f63870d55798`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/engine.py`: `fbd8bc1b26a9b1f66a7320e2aebedb5e4f41ffb32a1b54748005c4d8979f3ee3`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/source_facts.py`: `06d9ae24c55667113a4848b61f76c3527af035f992b0636e0da10ef5800a6d83`
- `/home/pineapple/Desktop/projects/zaic26/research/goal096/frozen-v45/src/plan/pipeline.py`: `f7f9c3191be598d9920094b21f201422dabb56140926886eba550abbe2e436af`
