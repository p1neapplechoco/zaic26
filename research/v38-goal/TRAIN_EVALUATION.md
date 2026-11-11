# V38 TRAIN diagnostic

V38 scored **0.78125 PA** on the same 32-question, failure-enriched TRAIN development slice. Independent scoring verified all 32 final records against the official TRAIN answers. Every question retained its V34 score. [Independent score](train-dev32-v38/independent-score.json)

| Run | Correct | Wrong | Abstained | PA |
| --- | ---: | ---: | ---: | ---: |
| V14 | 28 | 0 | 4 | 0.87500 |
| V26 | 27 | 0 | 5 | 0.84375 |
| V26 larger retry budget | 26 | 0 | 6 | 0.81250 |
| V34 | 26 | 1 | 5 | 0.78125 |
| V38 | 26 | 1 | 5 | 0.78125 |

V34 and V38 both answered the ordered COD and cash revenue request with a table for bank transfer and COD. The other 27 questions without an exact business, question, and date match in the example bank scored 23 correct, zero wrong, and four abstentions. Full TRAIN (3,000 questions) and the reserved 1,103-question business holdout remain unevaluated.

V38 used 67 calls and 67,265 completion tokens, including 63,398 reasoning tokens, in 295.74 seconds. It recorded zero cutoffs and infrastructure failures. The separate 1,000-question public evaluation completed with the same frozen source and planner settings and scored 0.900 PA. [Public evaluation](PUBLIC_EVALUATION.md)
