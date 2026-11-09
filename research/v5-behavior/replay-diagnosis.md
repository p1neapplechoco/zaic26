# DEV saved-plan replay: one lost historical vote

The pre-review all-plan replay changed **1,851 correct / 15 wrong / 31 abstained** to **1,850 correct / 15 wrong / 32 abstained** across 1,897 DEV questions. Exactly one scorer-visible output changed; historical vote reconstruction had zero mismatches.

The changed record is `q_a9d7d7a4e827`, `biz_130`: highest-revenue month during July–September 2025. Historical prediction and DEV gold are `{"type":"date","answer":"2025-07"}`.

The historical run saved exactly two successful samples and stopped after agreement. Neither sample had repairs or errors; no third sample or discarded failed plan exists.

- Sample 0 used `range.from = "2025-07"`, `range.to = "2025-09"`. The old executor silently interpreted this as July 1 through September 1. September's partial total was 49,125,500; July still won by coincidence. The current validator correctly rejects the incomplete dates with `PlanError: period from needs a valid ISO date`.
- Sample 1 used the valid range `2025-07-01` through `2025-09-30`. It still returns July 2025, with the same monthly totals in historical SQL and a fresh current-code replay:

| Month | Revenue |
| --- | ---: |
| July 2025 | 1,303,510,500 |
| August 2025 | 1,246,430,500 |
| September 2025 | 1,276,635,500 |

Removing the invalid vote leaves one valid answer, so the required two-answer agreement cannot be met. The resulting C-to-A transition is an intentional validation change, not a source-value regression. A molab subprocess replay of both plans on current code confirmed the rejection, unchanged valid answer, and `no_agreement` result with exit 0.

This is diagnosis of frozen historical plans, not new inference. Fresh inference can exercise normal bounded repairs for malformed dates. The pre-review run changed implementation fingerprints during execution and is not final adoption evidence; final counts must come from the separate frozen replay. Source fingerprints matched the historical inputs. No source changes were made for this diagnosis.

Evidence: pod `outputs/v5-behavior/pre-review/replay-all-plans.json` and `.details.jsonl`, historical DEV `research/latest-v4-diagnostic/historical_tools/dev.jsonl`. Only DEV labels were inspected.
