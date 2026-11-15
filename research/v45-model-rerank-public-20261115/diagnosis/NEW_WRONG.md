# New wrong cases: verified PUBLIC1000 comparison

Read-only post-exit diagnosis of all **8 C→W and 3 A→W** cases. Lexical: 943C/18W/39A, PA .925. Selector: 941C/24W/35A, PA .917. Both use original frozen58, cfg29 and R0/238. No code, source, model, pool or predictions were changed.

The findings describe accepted plans and source support. Example exposure is not causal proof: several selected pairs have the right structural tags while the planner still changes the measure or date. JSON contains exact plans, sample outcomes, record/call/event line pointers, selected rows and hashes. Example row indices are zero-based.

Raw files for the seven affected businesses match the immutable restoration receipt; each included record matches the verified analysis SHA256. Exact executor outputs below are from those journals. Independent raw checks are identified explicitly. Prepared databases were not copied.

## q_27b5996a5f4c · dev_003 · C→W

> 7 ngay qua tinh ca hom nay ban duoc may don?  
> As of 2025-10-09

**Observed:** The majority counts today instead of the requested seven days including today. Lexical `{"type":"number","answer":804}`; selector `{"type":"number","answer":107}`; reference `{"id":"q_27b5996a5f4c","type":"number","answer":804}`.

**Source and trace:** Validated SQL counts 804 distinct counted orders over 2025-10-03..09, versus 107 today. Independent intent leaves period unknown; frozen intent.py explicitly declines to bind rolling-day phrases. Raw pointers: `dev_003/BanHang_TongHop_2025.xlsx:BanHang`; `dev_003/README.md`.

**Examples:** Selector rows 94/5 both demonstrate today counts; lexical 132/74 demonstrate today/yesterday. Alignment is observational, not causal proof.

**Contract gap:** A supported executor window is not independently bound, so today passes without a temporal contradiction. Candidate next step: Bind explicit rolling-day scope or refuse a competing default while the temporal request is unresolved.

Evidence: lexical `runs/lexical/records.jsonl:354`; selector `runs/selector/records.jsonl:378`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_29efb04a938b · dev_006 · A→W

> Khach nu 5-2025 dong gop may phan tram tong doanh thu?  
> As of 2026-08-08

**Observed:** Female customers are replaced by the unrelated customer_group value lẻ. Lexical `null`; selector `{"type":"percent","answer":36.54}`; reference `{"id":"q_29efb04a938b","type":"unanswerable","reason":"Cột giới tính NamNu của danh mục khách hàng trống toàn bộ; không có dữ liệu doanh thu theo giới tính."}`.

**Source and trace:** Raw pos.sqlite has 320 customer rows and zero nonblank NamNu values. Customer groups are lẻ/sỉ/thân thiết. Deduplicated May lẻ revenue is 90,815,700 of 248,568,700, yielding the wrong 36.54%. Actual customer_gender certificate is unknown/opaque_or_free_text_columns, not absent. Raw pointers: `dev_006/pos.sqlite:khach_hang.NamNu,LoaiKhachHang`; `dev_006/pos.sqlite:don_hang+chi_tiet_don`; `dev_006/README.md`.

**Examples:** Both banks contain customer-group shares: lexical 105/68, selector 68/71. None supplies a gender-to-lẻ mapping.

**Contract gap:** Unknown required gender evidence does not prevent a proxy customer-group plan. Candidate next step: Require consumption of the independently requested attribute; preserve abstention when gender is not proved, rather than substitute a proxy.

Evidence: lexical `runs/lexical/records.jsonl:505`; selector `runs/selector/records.jsonl:506`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_3ac94b30991c · dev_014 · C→W

> Th4/2026 máy mới chiếm mấy % tiền bán máy?  
> As of 2026-09-30

**Observed:** New-phone revenue is divided by all merchandise revenue instead of phone-sale revenue. Lexical `{"type":"percent","answer":77.26}`; selector `{"type":"percent","answer":73.25}`; reference `{"id":"q_3ac94b30991c","type":"percent","answer":77.26}`.

**Source and trace:** The raw catalogue convention distinguishes máy mới, máy cũ and phụ kiện. Validated April numerator is 1,225,560,000. Phone-only denominator 1,586,185,000 gives 77.26%; whole-shop 1,673,024,500 gives 73.25%. Raw pointers: `dev_014/SoBanHang.xlsx:Ghi tắt,T4-2026`; `dev_014/README.md`.

**Examples:** Selector 61/106 are whole-shop item-group shares without denom_where; lexical 32/147 are item-revenue scalars. Closer output tags do not establish correctness.

**Contract gap:** Numerator identity is checked without requiring the question's restricted denominator. Candidate next step: Bind denominator population independently using a source-proved category/device partition.

Evidence: lexical `runs/lexical/records.jsonl:726`; selector `runs/selector/records.jsonl:716`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_48b77f4a1b30 · dev_006 · C→W

> 11/2025 khách Vương Chi Hà nợ thêm bnhiu tiền, trả bớt nợ được bnhiu?  
> As of 2026-08-08

**Observed:** Monthly debt-money totals are divided by 30 through unsolicited per_day=true. Lexical `{"type":"list","answer":[700,233]}`; selector `{"type":"list","answer":[23,8]}`; reference `{"id":"q_48b77f4a1b30","type":"list","answer":[700,233]}`.

**Source and trace:** Raw debt order ORD016571/KH0262 is noncancelled, dated 2025-11-10, total 700 with no same-day payment. Its recorded payment is 233 on 2025-11-19. Correct totals [700,233] become rounded daily rates [23,8]. Frozen engine.py divides by every matching calendar day; sold_before is extraneous here. Raw pointers: `dev_006/pos.sqlite:don_hang[MaHoaDon=ORD016571]`; `dev_006/pos.sqlite:thanh_toan[MaHoaDon=ORD016571]`; `dev_006/README.md`.

**Examples:** Selector 79/212 are paired payment-method revenue lists with empty args. They do not demonstrate per_day or sold_before.

**Contract gap:** Global argument admission is not the same as a positive total-versus-rate request contract. Candidate next step: Require independent rate evidence for per_day and narrow arguments to implemented measure/grain combinations.

Evidence: lexical `runs/lexical/records.jsonl:347`; selector `runs/selector/records.jsonl:365`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_4e280a1755de · dev_012 · A→W

> Lượt xe sửa điện tháng 8/25 bnhiu?  
> As of 2026-08-31

**Observed:** The accepted electrical_repair key counts only the literal sửa điện subset. Lexical `null`; selector `{"type":"number","answer":6}`; reference `{"id":"q_4e280a1755de","type":"number","answer":25}`.

**Source and trace:** Raw T8-2025 contains six non-warranty sửa điện rows, nineteen làm điện rows, and one excluded BH điện warranty row. Frozen _JOB_ALIASES maps sua dien but not lam dien. SQL filtering electrical_repair returns 6. The union 6+19 agrees with reference 25, but source-declared equivalence/completeness is absent. Raw pointers: `dev_012/SoSuaXe.xlsx:T8-2025`; `dev_012/README.md`.

**Examples:** Neither lexical 203/190 nor selector 109/147 is a repair-job taxonomy example.

**Contract gap:** An incomplete source vocabulary is treated as a complete category; lexical điện is rejected while selector sửa điện is admitted as a narrow key. Candidate next step: Require a source-declared complete category binding or remain unknown. Do not add public-derived synonyms to production.

**Qualification:** Literal raw-label counts are verified. Reference agreement and language plausibility do not independently authorize the làm điện/sửa điện taxonomy mapping.

Evidence: lexical `runs/lexical/records.jsonl:417`; selector `runs/selector/records.jsonl:364`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_6bf3b5bc42fc · dev_008 · C→W

> Th5 đếm giùm có mấy khách mua từ 9 đơn trở lên?  
> As of 2026-07-22

**Observed:** Repairs replace the unbound Th5 month request with until-as-of/all history. Lexical `{"type":"number","answer":62}`; selector `{"type":"number","answer":210}`; reference `{"id":"q_6bf3b5bc42fc","type":"number","answer":62}`.

**Source and trace:** Validated May-2026 query counts 62 customers with at least nine orders, versus 210 across history through 2026-07-22. Both independent intents leave period unknown. Selector initial plans all omit period; one repairs to May, two to until/all and form the wrong quorum. Raw pointers: `dev_008/ChiTietHoaDon_1.xlsx:Sheet1`; `dev_008/ChiTietHoaDon_2.xlsx:Sheet1`; `dev_008/README.md`.

**Examples:** Selector 157/158 already have customer-count/threshold/month structure; lexical 77/169 also have grouped thresholds. Structurally suitable neighbors did not prevent date loss.

**Contract gap:** A period-required repair can invent a broader window when a positive month-only request remains unbound. Candidate next step: Resolve month-without-year scope under the rulebook or refuse defaulting to unrelated windows.

Evidence: lexical `runs/lexical/records.jsonl:670`; selector `runs/selector/records.jsonl:755`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_94acd8f437f4 · dev_006 · C→W

> T5/2026 sp nao lai gop nhieu nhat?  
> As of 2026-08-08

**Observed:** Gross-profit item ranking is replaced by sold quantity and then import quantity. Lexical `{"type":"string","answer":"Blackmores Bio C 1000mg hộp 31 viên"}`; selector `{"type":"string","answer":"Povidine 10% chai 90ml"}`; reference `{"id":"q_94acd8f437f4","type":"string","answer":"Blackmores Bio C 1000mg hộp 31 viên"}`.

**Source and trace:** Raw SQLite sales lines were deduplicated across all fields (72,411 to 71,061), with whole cancelled/returned orders excluded. May profit maximum is SP0080 Blackmores Bio C 1000mg hộp 31 viên at 8,693,565; sold-quantity maximum is SP0004 Tiffy Dey at 1,164 base units; import-quantity maximum is SP0019 Povidine at 133 recorded import units. Selector majority uses import_qty. Raw pointers: `dev_006/pos.sqlite:chi_tiet_don.GiaVonLucBan,SL,TriGia`; `dev_006/pos.sqlite:chi_tiet_nhap+phieu_nhap+san_pham`; `dev_006/README.md`.

**Examples:** Selector 140/201 are sold-quantity item rankings, not import rankings. The later import_qty switch is not literal example copying. Lexical 67/192 are daily revenue rankings yet its profit quorum is correct.

**Contract gap:** Intent binds the month but leaves gross-profit measure unknown, permitting unrelated rank measures. Candidate next step: Bind the requested ranking measure independently; sales profit, sold quantity and imported quantity are different contracts.

Evidence: lexical `runs/lexical/records.jsonl:554`; selector `runs/selector/records.jsonl:560`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_af0446a26a67 · dev_007 · C→W

> Th 11/25 bình quân mỗi đơn dthu bnhiu?  
> As of 2026-09-19

**Observed:** The month token 11 in Th 11/25 is also grounded as table 11 and becomes an extra filter. Lexical `{"type":"number","answer":529401}`; selector `{"type":"number","answer":567340}`; reference `{"id":"q_af0446a26a67","type":"number","answer":529401}`.

**Source and trace:** Both intents bind month=2025-11 and table 11 from span 3..5, inside period span 0..8. Raw CSV aggregation reproduces whole-shop 890,452,500 / 1,682 = 529,401 after rounding, versus table 11's 26,665,000 / 47 = 567,340. No table was requested. Raw pointers: `dev_007/chi_tiet_hoa_don.csv:Bàn,Ngày giao dịch,Thành tiền,Mã bill`; `dev_007/README.md`.

**Examples:** All examples are plain avg_order_value without table predicates: lexical 237/21; selector 114/215. Tags do not explain the false grounding.

**Contract gap:** Literal entity linking reuses a numeric token already consumed by a temporal span, and scope checking accepts that false grounding. Candidate next step: Resolve incompatible temporal/identifier span ownership before entity admission.

Evidence: lexical `runs/lexical/records.jsonl:876`; selector `runs/selector/records.jsonl:900`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_bfbe25641230 · dev_003 · A→W

> 06/2026 khach tra bot no mua chiu duoc bnhiu tien?  
> As of 2026-08-21

**Observed:** Credit-debt repayment is misread as returned-goods revenue; status repair preserves the wrong operation. Lexical `null`; selector `{"type":"number","answer":0}`; reference `{"id":"q_bfbe25641230","type":"number","answer":3100314}`.

**Source and trace:** The README defines each payment event, and rulebook debt collection uses payments after purchase day. A validated debt_collected plan returns 3,100,314 in both arms. Selector majority changes Khách trả to returned while retaining revenue; counted excludes returned orders, producing 0. Raw pointers: `dev_003/BanHang_PhieuThu.xlsx`; `dev_003/BanHang_TongHop_2025.xlsx:BanHang`; `dev_003/BanHang_TongHop_2026.xlsx:BanHang`; `dev_003/README.md`.

**Examples:** Both banks are unrelated revenue scalars: lexical 32/76; selector 109/51. Lexical produces three different answers and abstains; selector produces a wrong zero quorum.

**Contract gap:** Only period is bound. Enum repair does not establish whether the operation is debt collection or merchandise return. Candidate next step: Bind the requested debt-flow operation before accepting or repairing a monetary measure.

Evidence: lexical `runs/lexical/records.jsonl:738`; selector `runs/selector/records.jsonl:739`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_d76d6563e547 · dev_006 · C→W

> 11/25 tiem lai gop bao nhieu z?  
> As of 2026-08-08

**Observed:** Gross profit is replaced by revenue in the selector majority. Lexical `{"type":"number","answer":75697557}`; selector `{"type":"number","answer":275770400}`; reference `{"id":"q_d76d6563e547","type":"number","answer":75697557}`.

**Source and trace:** Independent deduplicated raw SQLite calculation gives 4,301 eligible November lines, revenue 275,770,400 and gross profit 75,697,557 using recorded sale-unit costs. One selector sample computes correct profit; two compute revenue. Only period is bound in intent. Raw pointers: `dev_006/pos.sqlite:chi_tiet_don.GiaVonLucBan,SL,TriGia`; `dev_006/pos.sqlite:don_hang`; `dev_006/README.md`.

**Examples:** Both banks have identical revenue/month/scalar tags: lexical 199/27; selector 1/24. Tag metrics alone cannot explain the regression.

**Contract gap:** The positive gross-profit request lacks an independent measure contract even though line cost is recorded. Candidate next step: Bind supported requested gross profit, rather than accept a different monetary metric.

Evidence: lexical `runs/lexical/records.jsonl:55`; selector `runs/selector/records.jsonl:56`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## q_f5fae09ccd1e · dev_001 · C→W

> Tháng 8/2025 có mấy bữa tiệm bán được từ 10 củ trở lên?  
> As of 2026-07-08

**Observed:** Count of days meeting a revenue threshold becomes count of individual orders meeting it. Lexical `{"type":"number","answer":7}`; selector `{"type":"number","answer":0}`; reference `{"answer":7,"id":"q_f5fae09ccd1e","type":"number"}`.

**Source and trace:** Validated daily SQL has seven August-2025 dates with revenue >=10,000,000; individual-order threshold SQL returns 0. Selector sample 0 attempts grouped day revenue with unsupported per_day+by and two cutoffs. Its two accepted later samples use order grain. Raw pointers: `dev_001/So_chi_tiet_ban_hang.xlsx:Sheet1`; `dev_001/README.md`.

**Examples:** Lexical row 26 is a daily revenue threshold count; selector 235/49 are individual-order revenue threshold counts. This aligns with the wrong plan but is not a causal ablation.

**Contract gap:** The colloquial count-of-days request does not bind output grain; a different threshold grain passes after repair. Candidate next step: Bind group grain and threshold target separately from base metric and preserve both through repair.

Evidence: lexical `runs/lexical/records.jsonl:131`; selector `runs/selector/records.jsonl:213`. Sample SQL, attempts, intent and example audits are in the same records; planner/selector journal line lists are in JSON.

## Bounded next step

The strongest recurring evidence favors independent request contracts for required attributes, measures, total versus rate, and grouping grain; time scope must survive repairs and numeric date tokens must not become entity filters. Restricted share denominators need their own population binding. These are candidates for source-only fictional regression design, not a justification for new public-derived aliases, another full-bank retrieval run or SFT by assumption.

The electrical-job case remains partly unproved: 6 literal sửa điện plus 19 làm điện rows matches the reference, but the README does not declare that category equivalence or completeness. A conservative unknown remains preferable to inventing that mapping. The dev_007 target-month raw calculation matches both journal aggregates, without claiming global raw-date parsing completeness.

All 11 accepted-error mechanisms are source/trace-supported; the causal contribution of the changed examples is unknown without a controlled intervention. No intervention was run.
