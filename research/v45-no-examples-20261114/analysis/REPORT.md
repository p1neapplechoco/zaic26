# V45 zero retrieved examples: matched PUBLIC1000 analysis

Local owner-reference scores; denominator 1,000 in every run.

| Run | Correct | Wrong | Abstain | PA |
|---|---:|---:|---:|---:|
| zero | 865 | 71 | 64 | 0.794 |
| control | 941 | 18 | 41 | 0.923 |
| historical | 948 | 17 | 35 | 0.931 |

Transitions use the comparator → named run direction.

- zero_vs_control: signed delta -129; PA delta -0.129; transitions `{"A->A": 29, "A->C": 11, "A->W": 1, "C->A": 31, "C->C": 851, "C->W": 59, "W->A": 4, "W->C": 3, "W->W": 11}`.
- zero_vs_historical: signed delta -137; PA delta -0.137; transitions `{"A->A": 30, "A->C": 2, "A->W": 3, "C->A": 32, "C->C": 859, "C->W": 57, "W->A": 2, "W->C": 4, "W->W": 11}`.
- control_vs_historical: signed delta -8; PA delta -0.008; transitions `{"A->A": 29, "A->C": 4, "A->W": 2, "C->A": 11, "C->C": 934, "C->W": 3, "W->A": 1, "W->C": 3, "W->W": 13}`.

Business/type aggregates, wrong/abstain IDs and hashed answers, statuses, and logical-call/token/runtime summaries are in ANALYSIS.json. No question or answer literals are emitted.

- One stochastic run per arm; signed differences do not establish a reproducible gain.
- The zero arm runs first and the control second on one shared model service with prefix caching; wall-time differences also reflect warmup and run order.
- n_examples=0 removes retrieved R0-238 worked examples. Generic DSL/tool-card examples remain; the pool is still loaded and hashed.
- Historical V45 is descriptive: its serving hardware, software, preparation and batching may differ from the fresh matched arms.
- Scores use the preserved owner reference, without official accepted alias/code sets; valid alternatives can differ locally.
- The user-reported official 0.941 has no bound artifact/version here and is not attributed to any run.
- Saved terminal completeness is checked. Actual process exit, image identity, service ownership and live model7 verification remain external launch/closure evidence.
- Calls count saved logical generation attempts, not SDK wire retries; unknown token usage is reported separately. Wall time covers the saved invocation only.
