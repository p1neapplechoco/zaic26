# DataMate: Problem Formulation & Sub-Problems Breakdown

This document provides an exhaustive breakdown of the primary problem, operational domain, and individual technical sub-problems presented by the **Zalo AI Challenge 2026: DataMate** competition.

---

## 1. High-Level Problem Formulation

### 1.1 Core Task Definition
Given:
1. **A Data Package** for a Vietnamese small business containing one or more tabular files (`.csv`, `.xlsx`, `.sqlite`) and a free-text `README.md`.
2. **A Natural Language Question** phrased in everyday Vietnamese (often containing slang, teencode, regional dialects, or missing diacritics).
3. **An `as_of_date`** representing "today" for relative temporal anchoring.
4. **A Shared `rulebook.md`** defining accounting and business logic interpretations.
5. **A Solar–Lunar `calendar.csv`** mapping Vietnamese lunar holidays (Tết).

**Output**:
A single typed answer matching one of:
- A scalar/structured value: `number`, `percent`, `string`, `date`, `boolean`, `list`, or `table`.
- `unanswerable`: When the dataset lacks the necessary fields/records to compute the answer.
- `abstain`: When the system chooses to withhold an answer due to uncertainty.

### 1.2 Decision-Theoretic Formulation (Selective QA)
The competition evaluates systems via **Penalized Accuracy (PA)**:
$$\text{PA} = \frac{1}{N}\sum_{i=1}^N s_i, \quad s_i = \begin{cases} +1 & \text{if answer is correct} \\ 0 & \text{if answer is abstain (or missing)} \\ -1 & \text{if answer is wrong} \end{cases}$$

This asymmetric loss structure transforms the problem into **Selective Classification / Question Answering with Abstention**. Given an estimated probability of correctness $p = P(\text{correct} \mid \text{data}, \text{query})$:
$$\mathbb{E}[s] = p \cdot (+1) + (1 - p) \cdot (-1) = 2p - 1$$
- **When $p > 0.5$**: Expected score is positive $\implies$ emit prediction.
- **When $p \le 0.5$**: Expected score is non-positive $\implies$ emit `{"type": "abstain"}` (guaranteeing $0$ points rather than risking $-1$).

---

## 2. Linguistic & Text-Processing Sub-Problems

```mermaid
flowchart TD
    RAW["Raw Query in Everyday Vietnamese"] --> P1["Sub-Problem 1: Telex Artifact Reconstruction"]
    P1 --> P2["Sub-Problem 2: Dialect Normalization (Miền Trung / Nam)"]
    P2 --> P3["Sub-Problem 3: Slang & Teencode Canonicalization"]
    P3 --> P4["Sub-Problem 4: Accent Disambiguation & Entity Linking"]
    P4 --> P5["Sub-Problem 5: Strict Accented Output Generation"]
```

### 2.1 The Accent Asymmetry Problem
- **Input Noise**: In the training set of 3,000 questions, **25.8% (774 questions) are completely unaccented (*không dấu*)**, and many others have partial accents.
- **Output Constraint**: The official evaluation metric mandates **exact diacritic correctness** (*đủ dấu tiếng Việt*):
  > *"Both the answer and each accepted form of the reference are normalized, then compared for exact equality... Diacritics are NOT removed."*
  - Example: Answering `"Sting dầu 330ml"` instead of `"Sting dâu 330ml"` is marked **WRONG (-1)**.
- **Sub-Problem**: The agent cannot echo unaccented query terms; it must resolve unaccented tokens back to the store's canonical catalog strings with proper diacritics.

### 2.2 Regional Dialects (*Tiếng Miền Trung & Miền Nam*)
The dataset incorporates native regional vocabulary that breaks standard keyword matching:
- **Central Dialect (*Miền Trung: Nghệ An, Huế, Quảng Nam, Đà Nẵng*)**:
  - `mô` $\to$ *nào / đâu* (e.g., `hàng mô`, `thợ mô`, `dòng xe mô`).
  - `rứa` $\to$ *thế / vậy* (e.g., `nhiêu tiền rứa`, `mấy % đơn rứa`).
  - `ni` $\to$ *này* (e.g., `tháng ni`, `năm ni`, `hôm ni`).
  - `mần` $\to$ *làm* (e.g., `thợ Hà Loan Đạt mần được bao nhiêu lượt xe`).
  - `chi` $\to$ *gì* (e.g., `bán được là chi`).
- **Southern Dialect (*Miền Nam*)**:
  - `ly` (vs. *cốc*), `nhứt` (vs. *nhất*), `vô/zo` (vs. *vào*), `bữa nay/hôm rày` (vs. *hôm nay/dạo này*).
  - Sentence-final modal particles: `nè`, `hen`, `nghen`, `dzạ`.

### 2.3 Business Shorthand, Chat Slang & Teencode
Business owners type fast on Zalo, creating heavy abbreviation patterns:
- **Accounting Shorthand**: `dthu` (*doanh thu* - 16.1% of questions), `tm` (*tiền mặt*), `cod` (*giao hàng thu tiền*), `ck` (*chiết khấu*).
- **Interrogatives & Quantities**: `bn` / `bnhiu` / `nhiu` (*bao nhiêu* - 26.3% of questions), `dc` / `đc` (*được*), `sp` (*sản phẩm*), `nv` (*nhân viên*), `kh` (*khách hàng*).
- **Extreme Teencode**: `mik` (*mình*), `wán` (*quán*), `cko` (*cho*), `kủa` (*của*), `kòn` (*còn*), `kó` (*có*), `mí` (*mấy*), `ngừi` (*người*).

### 2.4 Raw Telex Typing Artifacts (IME Failures)
Fast typing without active or responsive input method engines leaves unconsumed keys:
- Tone keys at word endings: `ddieenj` $\to$ *điện*, `tawng` $\to$ *tăng*, `ddown` $\to$ *đơn*, `gias` $\to$ *giá*, `cuar` $\to$ *của*, `giamr` $\to$ *giảm*.
- Over 480 instances of raw Telex sequences exist in the dataset that standard tokenizers cannot parse without preprocessing.

### 2.5 Unicode Normalization Hazards (NFC vs. NFD)
- Excel exports from Vietnamese accounting software frequently mix **NFC (precomposed)** and **NFD (decomposed)** encodings.
- Identical-looking characters (e.g. `ề` as `\u1ec1` vs. `e\u0302\u0300`) cause direct string comparison failures if not normalized to Unicode NFC.

---

## 3. Domain & Accounting Sub-Problems (Rulebook Logic)

```mermaid
flowchart LR
    RB["Rulebook Constraints"] --> R1["Revenue Accounting (§1)"]
    RB --> R2["Relative Temporal Grounding (§2)"]
    RB --> R3["Ranking by Quantity, not Value (§3)"]
    RB --> R4["Debt & Aging Policy (§4)"]
    RB --> R5["Inventory & COGS Valuation (§5)"]
    RB --> R6["Industry-Specific Overrides (§6)"]
```

### 3.1 Strict Revenue Accounting (§1)
- **Eligibility**: Only orders that are **not cancelled** and **not returned**.
- **All-or-Nothing Return Rule**: If an order contains **any returned item (even partial)**, the **entire order** is disqualified from revenue.
- **Revenue Calculation**: Sum of line amounts **after line discounts**. Whole-order vouchers, VAT, and shipping fees must **NOT** be deducted or added.
- **Payment Categorization**: Based on payment method on the order date. COD is a separate method (not cash).

### 3.2 Dynamic Temporal Grounding & Calendar Mapping (§2)
- **`as_of_date` Anchoring**: All relative dates ("hôm nay", "tuần này", "tháng này") resolve relative to `as_of_date`.
- **Future Data Leakage**: Records occurring after `as_of_date` must be ignored (except order cancellation/return flags which reflect ground truth status).
- **"Tháng này"**: Day 1 of the month up to and including `as_of_date`. Comparison to prior month requires cutting off at the **exact same day number** in the previous month.
- **Tết Window**: Defined as **23 tháng Chạp (lunar year $Y-1$) to mùng 10 tháng Giêng (lunar year $Y$)**. Requires joining with `calendar.csv`.

### 3.3 Product Ranking & Identity Resolution (§3)
- **"Bán chạy" / "Hot"**: Ranked strictly by **sales quantity in basic units (`don_vi_co_ban`)**, NEVER by gross revenue or order count.
- **Tie-Breaking**: Boundary ties are broken by **product code ascending**.
- **Customer Disambiguation**:
  - Registered customers are identified by customer ID.
  - Unregistered walk-in customers (*khách lẻ / vãng lai*) are **excluded from customer rankings**, though included in overall store totals.

### 3.4 Debt & Aging Analytics (§4)
- **Debt Eligibility**: Orders that are not cancelled. **Returned orders still count if debt remains**.
- **Exclusions**: COD and e-commerce platform sales are **not customer debt**.
- **Debt Age (*Tuổi nợ*)**: Elapsed days since the **order placement date**, NOT payment due date (placed today = age 0).

### 3.5 Inventory, Purchasing & Valuation (§5)
- **COGS Valuation**: Weighted-average purchase cost by lot at time of sale (never FIFO or latest price).
- **Gross Profit (*Lãi gộp*)**: $\text{Revenue} - \text{COGS}$.
- **Net Profit (*Lãi ròng*)**: Gross Profit minus all expenses in the store's expense ledger.
- **"Hàng ế" (Dead Stock)**: Defined strictly as products the shop has previously sold that had **zero sales** in the queried period (distinct from items having 0 inventory).

### 3.6 Industry-Specific Logic Overrides (§6)
- **Coffee & Beverages**: Size M / L identified by suffix `(M)` or `(L)` in item name (case-insensitive).
- **Pharmacies**: Prescription status defined in drug catalog; expiration within $N$ days evaluated on batch remaining stock.
- **Building Materials**: Delivery installments tracked per leg, even for partially delivered orders.
- **Phone Stores**: Trade-in device value is not deducted from sales revenue; installment plans counted as debt.
- **Vehicle Repair**: Each line is one repair turn (*lượt xe*); mechanics ranked by number of repair turns; *nhớt* = engine oil (not gear oil); *ruột* = replacement tube (not patching).
- **Mother & Baby**: Diaper sizes and milk numbers parsed from specific catalog attributes.

---

## 4. Engineering & Computational Sub-Problems

### 4.1 Schema Heterogeneity & Data Multiplicity
- Businesses provide wildly disparate file structures:
  - Some have single flat CSVs (`biz_101`).
  - Some split sales into 18–23 monthly Excel workbooks (`dev_002`, `dev_005`).
  - Others use SQLite databases or Excel files with multiple related sheets (`DonHang_ChiTiet`, `DanhSachQuyDoi`, `BangGia`).
- Data sizes range from hundreds of rows to **~300,000 rows**.

### 4.2 Parameter Limit & Offline Container Execution
- **Parameter Ceiling**: Total inference parameters across all models $\le$ **15 Billion**.
- **Zero Network Access**: Must run completely offline (`--network none`) without external commercial LLM APIs.
- **Compute Target**: 2 × NVIDIA RTX 5090 (64GB total VRAM), max **6 hours** for private test inference.
- **Strict Reproducibility**: Run results must match the organizers' verification re-run within $|\Delta \text{PA}| \le 0.03$.

---

## 5. Architectural Solutions Matrix

| Sub-Problem | Recommended Architectural Component | Implementation Technique |
|---|---|---|
| **Dialects & Slang** (`mô, rứa, dthu, bnhiu`) | Canonicalization / Normalization Layer | Regex & dictionary-based canonicalizer + fine-tuned compact encoder (e.g. PhoBERT / BARTpho). |
| **Telex Typing Artifacts** (`ddieenj, tawng`) | Deterministic Telex Inverter | Rule-based Telex key state machine mapping raw sequences to proper accented vowels/consonants. |
| **Accent Asymmetry & Entity Linking** | Domain-Specific Dense Retriever | Fine-tuned dual-encoder (BGE-M3 or PhoBERT, ~100M–500M) matching queries to official catalog codes/names. |
| **Tabular Aggregation & Accounting Rules** | Text-to-Code Generator Sandbox | Local LLM ($\le$ 14B, e.g. Qwen2.5-Coder / Llama-3.1) generating Python / DuckDB scripts executed in-container. |
| **Penalized Accuracy Optimization** | Uncertainty / Abstention Gate | Calibrated confidence thresholding: trigger `{"type": "abstain"}` whenever execution fails or $P(\text{correct}) \le 0.5$. |
