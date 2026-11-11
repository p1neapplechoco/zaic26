# Frozen V38 bounded schema transfer probe

Limited positive evidence for these native CSV adapters and explicit canonical descriptions.

Synthetic CSV file/column renaming with explicit canonical Vietnamese README descriptions, same physical facts and hand-authored plans; no model or production evaluation.

Classification: **source-only native-adapter probe without LLM metadata fallback**. `prepare(..., llm=None)` deliberately disables metadata fallback; failures here must not be described as production preparation failures.

Fresh isolated subprocesses imported `/home/pineapple/Desktop/projects/zaic26/research/v38-goal/evaluations/20261111T0355/frozen-source` using the parent virtualenv interpreter. Each arm used a fresh temporary split and work cache, an explicit README, a synthetic calendar, and a rulebook. No production files were edited.

| Source schema | Money notation | Prepare | Execution checks |
|---|---|---|---|
| vietnamese_numeric | numeric VND | pass | 6/6 |
| vietnamese_shorthand | k shorthand, 1k = 1000 VND | pass | 6/6 |
| renamed_numeric | numeric VND | pass | 6/6 |
| renamed_shorthand | k shorthand, 1k = 1000 VND | pass | 6/6 |

Total: 4/4 preparation arms; 24/24 literal execution checks.

The six physical sales lines contain a repeated two-line order, one cancelled order, one future order, and one prior-month order. Independently summing eligible completed lines gives June revenue **96,000 VND**, **2 distinct orders**, **9 pieces**, **6 pieces of Táo Sao**, and all-time revenue **171,000 VND**. June 2 has **1 distinct order**, despite two lines. Numeric VND and k shorthand encode identical amounts.

Arbitrary identifiers (`ledger_qx.csv`, `c_alpha` through `c_theta`) retain explicit canonical role descriptions in README. The probe runs actual frozen `submit.prepare`, loads its generated semantic database, then calls actual `engine.evaluate`; it does not inject semantic tables or role mappings.

This addendum is separate from model evaluations. The hand-authored plans bypass natural-language interpretation; passing establishes a narrow adapter property only.

Limitations:

- No question-to-plan or paraphrase inference was measured.
- No unseen business, arbitrary README wording, spreadsheet/SQLite format, or LLM metadata recovery claim follows.
- Synthetic calendar lunar fields are placeholders; no lunar plan is exercised.
- No reference answers, production records, model, pod, or network were used.
