# Source binding and metadata completeness fixes

The source evidence was inspected without questions, answers, model calls, or network calls. Code contains no business IDs, question IDs, answer literals, or source filenames. The real business identifier appears only in this evidence report.

## Root cause

The production card binds both `measures.quantity` and `measures.base_quantity` to `banhang_chitiethoadon.SL cơ bản`. The previous `card_roles` loop first assigned `qty`, then removed it when the same physical column was assigned `qty_base`. Native `Slg` had no role. This produced all-null sales quantity even though sales-unit quantity and sales-unit cost were recorded separately.

A second source of incomplete semantic relations was the compact native export schema: customer `Hạng` was treated as item `brand`, receipt keys/dates were missing, and code-only medication, stock, conversion, price, lot, and expense schemas lacked the roles needed to build their relations.

## Change

- Resolve compact headers from coherent neighboring column roles and README conventions, without source/table-name cases. Explicit README bindings retain priority. Ambiguous short-header candidates remain unresolved.
- Complete metadata references for sales-item names, order discount/time/shipping, sale/catalog cost, receipts, and product attributes. Propagate only typed identity roles through declared code/name joins.
- Preserve native roles when a card conflicts. Reject conflicting or ambiguous proposals and retain the receipt in `profile.metadata_conflicts`. One physical quantity column never silently changes between sales-unit and base-unit meanings; a proven base unit still permits the existing conversion layer to compute equal quantities.
- Bump `SEM_VERSION` once, from 34 to 35. Metadata cache format is unchanged, so `src/agent/metadata.py` needs no edit.
- Keep list-price semantics unbound: `Giá niêm yết` alone does not prove the realized unit price/discount equation.

## Real source receipts

Source root: `data/train/data/biz_124`. Canonical raw-header receipts: `research/v38-goal/evaluations/20261111T0355/production-work-metadata/db/biz_124.profile.md`; physical identity and fingerprint receipts: adjacent `.meta.json`. Direct first-row reads also confirm distinct `Slg`, `SL cơ bản`, and `Giá vốn lúc bán`, receipt fields, and medication code/attributes. Handwritten workbooks have leading note rows; their ingested canonical header receipts are used below.

All 14 physical source/README files match the cached source SHA256 fingerprints. Native role resolution adds or corrects 43 bindings.

| Source | SHA256 |
|---|---|
| `BanHang_BanTheoLo.xlsx` | `244e26922fe1de962365c3190a76e46c3cc5b7af237fb584322b8a6e872b8511` |
| `BanHang_ChiTietHoaDon.xlsx` | `61bb039b98af6e8f1a3074407fa8f1987d011da691894c546f17b7ddb1f935dc` |
| `BanHang_DonViQuyDoi.xlsx` | `bcef6132640be1182c01a718c078f852622b4878e40d48e9e5b093a7904fe2bb` |
| `BanHang_HangHoa.xlsx` | `9ee2ad5ecc01e71761d76a4b8fff98410ad7f53364c6098eeaadfb2346e98528` |
| `BanHang_HoaDon.xlsx` | `2ddc870f7f35aa44c17cdc3002d163abd8766849e8126d500bc6cb186d901e96` |
| `BanHang_KhachHang.xlsx` | `39258b99627ac67ba51a25a78b7c9d276456957861ef9e21b154767ad8957ab9` |
| `BanHang_LichSuGia.xlsx` | `8c29d13a6cc34818d881d2aea65aab845e13f145bb18f923796b8ca7585512bd` |
| `BanHang_LoHang.xlsx` | `7c1605ae8819e1493416688277dd061264ad4411ac845564e7193a57913def14` |
| `BanHang_PhieuThu.xlsx` | `eb67cda450a44a6548ff4d40c4869eb05d7e9b0e3d7b16d59c2fd61080f21c15` |
| `BanHang_Thuoc.xlsx` | `3edb70c6febde7f22d0681210cd2be3ff30802015855b6d61e90033d13fae1bc` |
| `README.md` | `a84ebff9b52edcc0c5e68793e8e15cdf8852d63d6b116617b082febc4846aa54` |
| `SoTay_ChiPhi.xlsx` | `dba3ac82d944cd47e8f99496b9f42b049070321cfbd398019ab94bef0f90a3e0` |
| `SoTay_NhapHang.xlsx` | `49a2799b5b34c14cbf542ae00dd60311d0881bc9a54e333ccbabd8d2c27567f1` |
| `ton_kho.csv` | `d7c53abc1a471793dd65d33ac13bd9a7e8b8f37d41a5df6ddbf42b6eef28d357` |

| Canonical source | Column | Previous role | Corrected role |
|---|---|---|---|
| `banhang_bantheolo` | `SL quy ra lẻ` | `None` | `qty_base` |
| `banhang_bantheolo` | `SL trả (ĐVT cơ bản)` | `None` | `returned_qty` |
| `banhang_chitiethoadon` | `SL cơ bản` | `None` | `qty_base` |
| `banhang_chitiethoadon` | `Mã giao dịch` | `None` | `order_id` |
| `banhang_chitiethoadon` | `Chi tiết hàng` | `None` | `item_name` |
| `banhang_chitiethoadon` | `Slg` | `None` | `qty` |
| `banhang_chitiethoadon` | `TT dòng` | `None` | `line_no` |
| `banhang_chitiethoadon` | `Đ.vị` | `None` | `unit` |
| `banhang_donviquydoi` | `Đơn vị` | `None` | `big_unit` |
| `banhang_donviquydoi` | `Bằng` | `None` | `factor` |
| `banhang_donviquydoi` | `Mã sp` | `None` | `item_id` |
| `banhang_hanghoa` | `Giá vốn hiện tại` | `None` | `cost` |
| `banhang_hanghoa` | `Phân loại` | `None` | `item_group` |
| `banhang_hanghoa` | `Món` | `None` | `item_name` |
| `banhang_hanghoa` | `ma_sp` | `None` | `item_id` |
| `banhang_hanghoa` | `Đơn vị` | `None` | `base_unit` |
| `banhang_hoadon` | `Đã thu` | `None` | `paid` |
| `banhang_hoadon` | `Tên KH` | `None` | `customer_name` |
| `banhang_hoadon` | `Ngày bán` | `None` | `ordered_at` |
| `banhang_hoadon` | `Nguồn đơn` | `None` | `channel` |
| `banhang_hoadon` | `Còn nợ` | `None` | `debt_left` |
| `banhang_hoadon` | `Order ID` | `None` | `order_id` |
| `banhang_hoadon` | `CK` | `None` | `order_discount` |
| `banhang_khachhang` | `Hạng` | `brand` | `customer_group` |
| `banhang_khachhang` | `ten_kh` | `None` | `customer_name` |
| `banhang_khachhang` | `Customer ID` | `None` | `customer_id` |
| `banhang_lichsugia` | `Mã sản phẩm` | `None` | `item_id` |
| `banhang_lichsugia` | `Giá mới` | `None` | `new_price` |
| `banhang_lichsugia` | `Ngày áp dụng` | `None` | `price_from` |
| `banhang_lichsugia` | `Sản phẩm` | `None` | `item_name` |
| `banhang_lichsugia` | `Giá cũ` | `None` | `old_price` |
| `banhang_lohang` | `Mã món` | `None` | `item_id` |
| `banhang_lohang` | `SL nhập (ĐVT cơ bản)` | `None` | `qty_base` |
| `banhang_phieuthu` | `Mã bill` | `None` | `order_id` |
| `banhang_phieuthu` | `Phiếu thu` | `None` | `payment_id` |
| `banhang_phieuthu` | `Thời gian thu` | `None` | `paid_at` |
| `banhang_phieuthu` | `PTTT` | `None` | `payment_method` |
| `banhang_thuoc` | `Mã HH` | `None` | `item_id` |
| `sotay_chiphi` | `Ngày chi` | `None` | `expense_date` |
| `sotay_chiphi` | `Mục` | `None` | `expense_group` |
| `sotay_chiphi` | `So tien` | `None` | `expense_amount` |
| `ton_kho` | `ID SP` | `None` | `item_id` |
| `ton_kho` | `Đơn vị` | `None` | `base_unit` |

## Fictional regression evidence

`tests/test_plan_metadata_completeness.py` uses fictional Lumen tables, items, customers, order/receipt/lot IDs, dates, quantities, and money. Source fixtures run through the real data layer and semantic engine. Assertions require fully populated roles and relation values; checking only absence of errors is insufficient.

- Initial red run: **5 failed, 4 passed**. Failures reproduced missing native roles, missing dated orders, card-induced null quantity, and dropped payment/cost/attribute/conversion refs.
- Added ledger fixture red run: **1 failed, 10 passed**. It exposed missing lot-allocation quantities and expense bindings; standalone lot coverage is now tested separately because cross-file import identity remains conservative.
- Added opaque `orders.item` reference: **1 failed, 11 deselected**, then the missing template reference was included.
- Final focused fictional suite: **12 passed in 7.39s**.
- Metadata-cache validation and bounded normalization-fallback wiring smoke: **6 passed, 26 deselected in 5.75s**.
- Neighboring normalization suite: **194 passed in 102.45s**, command below. Subsequent changes only remove the optional list-price binding, protect explicit README conventions, and include the tested `orders.item` reference.
- `git diff --check` and `compileall` passed after the final source changes.

```sh
.venv/bin/python -m pytest -q tests/test_plan_metadata_completeness.py tests/test_plan_catalog_identities.py tests/test_plan_raw_units_imports.py tests/test_plan_attributes_debt.py tests/test_plan_auxiliary.py tests/test_plan_debt_money_precision.py
.venv/bin/python -m pytest -q tests/test_plan_metadata_completeness.py
.venv/bin/python -m pytest -q tests/test_metadata.py tests/test_plan_submit.py -k 'metadata_cache or build_metadata_validates or prepare_passes_llm or norm_fail_business or build_metadata_validates_verifies'
.venv/bin/python -m compileall -q src/plan/roles.py src/plan/semantic.py tests/test_plan_metadata_completeness.py
```

Engine witnesses include `qty=2`, `qty_base=12`, sale-unit `cost=50`, base-unit catalogue cost `7`, and gross profit `180 − 2 × 50 = 80`; native debt snapshot `paid=80`, `debt_left=100`, customer group `thân thiết`; one dated receipt for `80`; recorded `rx=true` and exact ingredient `Alpha + Beta`; stock `24`; import quantity/base quantity `3/18`, unit price `42`, amount `126`; received lot quantity `18` and cost per base unit `7`; allocation quantity/returned quantity `12/0`; price history `15`; expense `30` in the recorded category.

## Limits

No accuracy gain or new public/train score is asserted. The original cached production card remains unchanged. Real cross-file lot/import reconciliation remains governed by existing source-scope checks and may still report a dependency error; the fix does not weaken identity ambiguity checks. Quantity/finite-arithmetic compiler coverage is owned by the parent task. A broad metadata/submit smoke command was stopped after reaching source-evaluation tests; its incomplete output is not counted as a passing verification.
