# V5 generated submission

Fresh full DEV selected one complete configuration. Aggregate HOLDOUT compared that choice with the fresh source-fix control before public generation.

Frozen DEV choice: **control**. Approved public configuration: **control**.

User-reported leaderboard result: **V5 0.674**, versus **V4 0.661** — an absolute gain of **0.013**, or **1.3 percentage points**. The result measures the complete submitted pipeline; individual changes were not causally isolated. The score is tied to the generated file in [the leaderboard result receipt](../../submissions/rework_v5/leaderboard-result.json).

The compact-only and combined configurations lost 162 and 97 DEV net points respectively and were excluded. The generated file uses the V5 source/executor corrections with the standard planner. See [the detailed behavior diagnosis](diagnostic-notes.md).

| DEV arm | Correct | Wrong | Abstained | PA | Precision | Coverage |
|---|---:|---:|---:|---:|---:|---:|
| control | 1849 | 17 | 31 | 0.965735 | 0.990890 | 0.983658 |
| compact | 1698 | 28 | 171 | 0.880337 | 0.983778 | 0.909858 |
| combined | 1773 | 38 | 86 | 0.914602 | 0.979017 | 0.954665 |

DEV denominator: 1,897 questions across 20 businesses. Examples exclude each question's own business; DEV remains development evidence.

| HOLDOUT arm | Correct | Wrong | Abstained | PA | Precision | Coverage |
|---|---:|---:|---:|---:|---:|---:|
| control | 959 | 51 | 93 | 0.823209 | 0.949505 | 0.915684 |

HOLDOUT denominator: 1,103 questions across 10 businesses. Approved configuration versus fresh control: **+0 net points**. Adoption requires complete validation, precision ≥0.90, and selected net points at least the control; otherwise only the control may be used.

Historical v4 HOLDOUT: 955 correct / 56 wrong / 92 abstained, PA 0.815050 and precision 0.944609. Historical differences are descriptive and did not set the adoption threshold.

Generated **1000** public predictions: **904 answered / 96 abstained**. SHA256 confirms this is the exact final file validated on the pod; released ID order, public configuration and typed JSON formats were also checked during collection. The user subsequently reported the leaderboard result recorded above.

Compared with the saved V4 file, 51 JSON answers changed: 24 abstentions became answered and three answered questions became abstentions. These are output differences, without public correctness labels. [Verification receipt](../../submissions/rework_v5/verification.json) records the comparison, matching local/pod source hashes, pinned server settings, successful process exit and working notebook download panel.

Pod base commit (dirty checkout; exact source hashes in `source-freeze.json`): `1b84cd2fd45dc2ca54d2243a6bdaf8914d8008c7`. Exact source, protocol, model and tokenizer identities are retained in the collected artifacts.

Exact public run metadata and the ordered released IDs are preserved in `submissions/rework_v5/public-run-info.json`.

Submission: [`submissions/rework_v5/submission.jsonl`](../../submissions/rework_v5/submission.jsonl). SHA256: `c76b5423799dc3a9abcfc8f1826b04e2c9f35aa5c53637fea93825ff2377560e`.
