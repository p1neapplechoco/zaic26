# Evaluation Metric & Scoring System: Penalized Accuracy (PA)

## 1. Official Metric Formula

The leaderboard metric is **Penalized Accuracy (PA)** evaluated across all $N$ questions in a test set:

$$\text{PA} = \frac{1}{N}\sum_{i=1}^N s_i, \quad s_i = \begin{cases} +1 & \text{if answer } i \text{ is correct} \\ 0 & \text{if answer } i \text{ is abstain} \\ -1 & \text{if answer } i \text{ is wrong} \end{cases}$$

> **Core Philosophy:** *"Correct answers score (+1), wrong answers cost (-1), silence is free (0): build a system that is right when it speaks."*

### Strategic Decision Threshold
For any question with estimated probability of correctness $p$:
$$\mathbb{E}[s] = p \cdot (+1) + (1 - p) \cdot (-1) = 2p - 1$$
- If $p > 0.5$, the expected return is positive.
- If $p < 0.5$, predicting `{"type": "abstain"}` strictly outperforms a guess ($\mathbb{E} = 0 > 2p - 1$).
- Questions missing entirely from `submission.jsonl` are automatically evaluated as `abstain` (score = 0).

---

## 2. Per-Type Matching Specifications

An answer is **correct** if and only if its `type` equals the reference `type` **and** its value satisfies the type-specific matching rule below. There is **no partial credit**.

| Type | Answer Content | Example | Official Matching Rule |
|---|---|---|---|
| **`number`** | Numeric value (VND amounts, counts, quantities) | `48250000` | Exact match. Reference values are integers (VND amounts, counts, quantities) or rounded to 2 decimal places. |
| **`percent`** | Percentage value, in % | `-12.45` | Exact match after rounding to 2 decimal places; the algebraic sign (+ or -) must be correct. |
| **`string`** | Name of entity (product, customer, branch, weekday...) | `"Sting dâu 330ml"` | Both predicted answer and reference accepted forms are normalized, then compared for exact string equality.<br>**4-Step Normalization Algorithm:**<br>1. Unicode NFC normalization.<br>2. Lowercase conversion.<br>3. Replace every character that is NOT a letter, a digit, or whitespace with a space `' '`.<br>4. Strip leading/trailing whitespace and collapse consecutive whitespace runs into a single space.<br>*(Note: Vietnamese diacritics are preserved).* Reference matches against all known aliases/codes (e.g. `"sting dâu 330ml"`, `"sp0042"`). |
| **`date`** | Date in ISO format | `"2026-08-15"`, `"2025-09"` | Exact match. `YYYY-MM-DD`; questions specifically asking about a month expect `YYYY-MM` (e.g., `"2025-09"`). |
| **`boolean`** | Boolean flag | `true` or `false` | Exact match. |
| **`list`** | Ordered list of names or numbers | `["Cà phê sữa", "Bạc xỉu", "Trà đào"]` | **Strictly ordered**, matched position-by-position. The sequence order follows the question phrasing or the rulebook default. Elements are matched using either the `string` or `number` matching rule. |
| **`table`** | Tabular structure: column names and rows | `{"columns": ["khach_hang", "so_tien_no"], "rows": [["Chị Lan", 3200000], ["Anh Tú", 1500000]]}` | Columns are matched by normalized name; if column names do not match, matched by column index. **Rows are matched as a set (order-insensitive)**. Cell values in name columns follow the `string` rule; cell values in numeric columns follow the `number` rule. |
| **`unanswerable`** | Explicit indication that data is insufficient | `{"type": "unanswerable", "reason": "Dữ liệu không có giá vốn nên không tính được lợi nhuận"}` | Correct **if and only if** the reference is unanswerable. Any regular answer given to an unanswerable question counts as **wrong** (-1). The `reason` field is optional. |
| **`abstain`** | Agent declines to answer due to uncertainty | `{"type": "abstain"}` | Always scored as **0** regardless of the reference answer. |

---

## 3. Ranking Questions Protocol

When a question asks for a ranking (e.g., top-k, "bán chạy nhất", "mua nhiều nhất"):
1. **Ordering Criterion:** Use the criterion specified in the question; if omitted, use the rulebook default (e.g., "bán chạy" = sales quantity in base units, in descending order).
2. **Tie-Breaking Rule:** Elements with identical numeric values are broken by **item/customer code in ascending alphabetical order**.
3. **Data Filtering:** Only valid, completed orders count (exclude cancelled and returned orders per Section 1 of the rulebook).
4. **Boundary Ties Exclusion:** Questions where a tie occurs across the $k$-th rank boundary (or at rank 1 for superlative questions) are systematically excluded from test sets by organizers.
5. **Candidate Shortage:** If fewer than $k$ candidates exist in the entire dataset, the reference answer contains all available candidates.

---

## 4. Leaderboard Ranking & Tie-Breaking

1. **Primary Score:** Penalized Accuracy ($\text{PA}$).
2. **Tie Breaker 1:** Lower total inference time during the organizers' official container re-run.
3. **Tie Breaker 2:** Earlier submission timestamp on the platform.

## 5. Offline Public Reference

On 2026-11-10 the owner reported that the double-checked public submission achieved the maximum
score (PA **1.00000**). The exact submitted bytes are preserved in a
[versioned evaluation reference](../research/public-test-double-check/reference/answers.jsonl).
The [result receipt](../research/public-test-double-check/leaderboard-result.json) records the
report, SHA256 and audit paths. No official answer key or per-question leaderboard results were released.

Evaluate future predictions locally without using a leaderboard submission attempt:

```bash
.venv/bin/python scripts/evaluate_reference.py \
    --pred outputs/new_submission.jsonl \
    --reference research/public-test-double-check/reference/answers.jsonl \
    --out outputs/public-reference-comparison.json
```

The comparator reuses `src/evaluator.py` and reports
`PA_vs_reference = (matching - differing) / 1000` for this complete reference.
Missing predictions count as abstentions; duplicate or unknown IDs are rejected. This measures
agreement with the preserved submission, rather than a new official leaderboard score. The output
retains `reference_is_gold: false` because the organizer's answer key is unavailable. Submitted
answers do not contain official accepted alias/code sets, so inspect valid alternative names/codes
before treating a local difference as an error. Separately verify complete IDs and submission format
before uploading any future candidate.

The saved reference has 1,000 entries, 31 source-unanswerable answers and zero abstentions.
The maximum-score report does not establish the leaderboard's grading subset, private-test
performance or reproducibility of an automated pipeline. Keep the reference outside training,
model examples and production retrieval. See the [restore and checksum workflow](DEVELOPER_GUIDE.md#offline-public-reference-evaluation).

On 2026-11-14 the owner reported a new public score of **0.941**. The
[result receipt](releases/public-score-2026-11-14.json) preserves that report; the exact submitted
artifact and example count have not yet been identified. Keep this separate from V45's verified
local reference agreement of **0.931** (948 matching, 17 differing, 35 abstentions).
The owner suggested semantic grading, but the aggregate result alone does not establish the
organizer's implementation. Accepted aliases missing from our reference, other reference
differences or a different submitted artifact could also explain a discrepancy.
