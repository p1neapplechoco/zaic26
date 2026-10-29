# DataMate Business Rulebook & Logic Reference

The competition requires agents to adhere to the split's `rulebook.md`. The default interpretations apply unless the question explicitly specifies otherwise.

---

## 1. Core Semantics & Relative Time (`as_of_date`)

- **"Hôm nay" (Today):** Defined by the `as_of_date` field in `questions.jsonl`.
- **Future Records:** Records timestamped after `as_of_date` are treated as not yet occurred.
- **Order Cancellation & Return Status:** Determined by the order's status flag, even if the cancellation/return document was dated after `as_of_date`.

---

## 2. Orders & Revenue Calculation (§1)

| Rule | Default Interpretation |
|---|---|
| **Eligible Orders** | An order is included in revenue if and only if it is **not cancelled** and **not returned**. If an order has **any returned item (even partial)**, the **entire order is excluded**. Orders in transit ("đang giao") are included. |
| **Revenue / "Bán được / Thu về bao nhiêu tiền"** | Means **doanh thu** (recognized gross revenue), NOT cash collected. |
| **Period Allocation** | Allocated by **order date (`ngay_dat`)**, not delivery date or settlement date. |
| **Order Revenue Amount** | Sum of line item amounts **after line-level discounts**. Do **NOT** deduct whole-order vouchers/discounts. Do **NOT** add VAT. Do **NOT** include shipping/delivery fees. |
| **Payment Method Revenue** | Based on the payment method stamped on the order. Debt orders do not count as cash/bank transfer. **COD orders** are a distinct category (do not count as cash). |
| **Customer Group Breakdown** | Walk-in / unregistered customers ("khách lẻ", "vãng lai") do **not** belong to any group. Total shop revenue includes walk-in orders. |
| **Order Cancellation Rate** | Percentage of cancelled orders among **all orders placed in that period** (across all statuses). Rounded to 2 decimals. |
| **Growth / Percentage Change** | Calculated relative to previous period: $\frac{\text{Current} - \text{Previous}}{\text{Previous}} \times 100$. Reductions yield negative numbers. |
| **Absolute Difference ("Chênh lệch, hơn/kém")** | $\text{Period}_{\text{target}} - \text{Period}_{\text{baseline}}$. Less yields negative. |

---

## 3. Temporal Expressions (§2)

| Expression | Meaning |
|---|---|
| **"Hôm nay", "Hôm qua", "Ngày X"** | Transaction flow (revenue, count): strictly on that day. Outstanding state ("còn nợ", "tồn kho"): cumulative state at end of that day. |
| **"Từ X đến Y"** | Inclusive of both $X$ and $Y$. |
| **"$N$ ngày gần nhất"** | $N$ consecutive calendar days ending on and including `as_of_date`. |
| **"Quá $N$", "Hơn $N$", "Dưới $N$"** | Strict inequalities (does **not** include $N$). "Từ $N$ trở lên" includes $N$. |
| **"Tuần"** | Starts **Monday** through **Sunday**. "Tuần này": from Monday of the week containing `as_of_date` up to and including `as_of_date`. "Tuần rồi": entire preceding Monday–Sunday week. |
| **"Tháng này"** | From day 1 of the month up to and including `as_of_date`. When comparing to previous month: take the **same number of days** (from day 1 to day $\min(\text{day}, \text{last\_day\_prev})$). |
| **"Từ đầu năm"** | From January 1st of current year up to and including `as_of_date`. |
| **Tết Season ("Mùa Tết, Tết năm Y")** | From solar date of **23 tháng Chạp** (lunar year $Y-1$) to end of solar date of **mùng 10 tháng Giêng** (lunar year $Y$). Cross-reference with `calendar.csv`. Pre-Tết comparison: exact same number of days preceding 23 tháng Chạp. |
| **Shifts ("Ca sáng", "Ca chiều")** | Morning shift: 06:00 – 13:59. Afternoon shift: 14:00 – 21:59. |

---

## 4. Rankings & Products (§3)

| Rule | Default Interpretation |
|---|---|
| **"Bán chạy", "Hot nhất"** | Ranked strictly by **sales quantity converted to basic units (`don_vi_co_ban`)**, NOT by revenue or line count. Cancelled and returned orders excluded. |
| **"Bán được bao nhiêu [đơn vị]"** | Sum quantity converted to basic unit for products whose **basic unit is that unit**. |
| **"Hàng lời nhất"** | Ranked by **total gross profit** ($\sum \text{quantity} \times (\text{selling price} - \text{COGS})$). |
| **Customer Identification** | If shop has customer IDs: each ID is a unique customer. Unregistered ("khách lẻ") are excluded from customer rankings. If no customer IDs: match by normalized customer name. |
| **Best Salesperson** | Ranked by **revenue**, not number of orders. |

---

## 5. Debt & Accounts Receivable (§4)

| Rule | Default Interpretation |
|---|---|
| **Debt Inclusion** | Non-cancelled orders. **Returned orders are still included if debt remains**. |
| **Order Debt as of Date X** | Unpaid balance of total order (including shipping fee, after whole-order discounts), accounting for payments made up to date X. |
| **COD / E-Commerce** | **NOT customer debt**, even if proceeds are pending settlement. Excluded from receivables and debt aging. |
| **Debt Age ("Tuổi nợ")** | Days elapsed since **order placement date** (not due date). Order placed today has age 0. |

---

## 6. Inventory, Purchasing, and Cost of Goods Sold (§5)

| Rule | Default Interpretation |
|---|---|
| **Cost of Goods Sold (COGS)** | Weighted average purchase cost by lot at time of sale (never FIFO or latest purchase price). |
| **Gross Profit (Lãi gộp)** | $\text{Revenue} - \text{COGS}$. In sales line items, use the recorded line cost. |
| **Net Profit (Lãi ròng)** | Monthly Gross Profit minus all expenses in the expense ledger for that month. |
| **Inventory Value** | Stock at end of today multiplied by the basic unit cost recorded in product catalog. |
| **Out of Stock at End of Day** | Purchased goods for sale where end-of-day inventory = 0. Restocked before midnight does not count as out of stock. |

---

## 7. Industry-Specific Rules (§6)

- **Coffee & Beverages:** Size M and L denoted by suffix `(M)` or `(L)` in product name (case-insensitive).
- **Pharmacies:**
  - Prescription status: flagged in drug catalog. Ratio calculated over revenue.
  - Expiring stock within $N$ days: inventory batches expiring between today and today $+ N$.
- **Building Materials:** Multiple deliveries per order; delivery count in month $X$ counts each individual delivery leg.
- **Phone Stores:**
  - Trade-ins: trade-in deduction is not deducted from revenue.
  - Installment purchases: treated as debt; installment payments are debt collections.
  - Warranty rate: repair claims received in quarter divided by devices sold in that quarter.
- **Vehicle Repair:**
  - Each service record line is one repair turn (`lượt xe`).
  - Mechanics ranked by number of repair turns.
  - "Nhớt" plain = engine oil; "Ruột" plain = inner tube replacement.
- **Mother & Baby:**
  - Voucher/point discounts and shipping fees return positive values.
  - Diaper sizes & milk numbers taken from respective catalog columns.

---

## 8. Unanswerable Determination (§7)

A question is **unanswerable** (`{"type": "unanswerable", "reason": "..."}`) when:
1. The provided files do not contain the required fields or tables to compute the answer.
2. The queried period lies **completely outside** the temporal range of the shop's data.
*(Note: An entity having 0 sales is a valid answer `0`, whereas missing data is `unanswerable`).*
