# V45 zero retrieved examples: full PUBLIC1000 experiment

Both arms completed all 1,000 questions and passed independent local verification.
**Removing retrieved examples reduced local PA from 0.923 to 0.794, a loss of 0.129.**
Keep the two-example configuration in V45. Neither arm changes the selected release.

| Run | Questions | Correct | Wrong | Abstain | Local PA |
|---|---:|---:|---:|---:|---:|
| V45, zero retrieved examples | 1,000 | 865 | 71 | 64 | 0.794 |
| Fresh V45, two retrieved examples | 1,000 | 941 | 18 | 41 | 0.923 |
| Historical V45, two retrieved examples | 1,000 | 948 | 17 | 35 | 0.931 |

Local PA is `(correct − wrong) / 1,000`; abstentions contribute zero.
The primary comparison is between the two fresh arms. The historical comparison includes
environment and preparation differences and is descriptive.

Relative to the control, the zero arm turns 59 correct answers into wrong answers and 31
into abstentions. Improvements elsewhere offset part of that loss, leaving 129 fewer signed
points. There are 112 changed prediction objects. The full transition matrix, business/type
breakdowns and hashed failure details are in [the paired analysis](analysis/ANALYSIS.json).

All 1,965 saved zero-arm samples had empty retrieved-example audits and empty retrieved-example
prompt sections. All 1,908 control samples had two retrieved examples and nonempty example
sections. Fixed DSL and tool-documentation examples remain. Frozen V45 source and model weights
are preserved; the configuration differs only in `n_examples: 2 → 0`.
Both arms use exactly the same source-only prepared caches, cohort, seed rule, service and
hardware. Independent analysis checks the manifests and protected input hashes.

| Measurement | Zero examples | Two examples |
|---|---:|---:|
| Runner inference wall time, seconds | 4,105.728 | 3,243.299 |
| Logical model calls | 2,293 | 2,147 |
| Generation cutoffs | 144 | 101 |
| Prompt tokens | 28,302,235 | 26,924,630 |
| Completion tokens | 2,554,106 | 1,967,379 |
| Call errors / infrastructure failures | 0 / 0 | 0 / 0 |

The zero arm used 29.8% more completion tokens. Its longest question took 1,402.44 seconds.
Shared source-only preparation took 244.142 seconds and model loading took 173.238 seconds.
The zero arm runs first and the control second with prefix caching, so timing also reflects run
order. Both runners and the enclosing namespace exited with code zero; the owned model service
was cleaned up and the GPU returned to 0 MiB used.

The [zero-example submission](../../submissions/pipeline_v45_zero_5eea28f2/submission.jsonl) has SHA256
`ebe1cacb754374e484ccdefbad82bf7f14643f949b69c42dbd04bf6b69695883`.
The [matched control submission](../../submissions/pipeline_v45_control_51420ad6/submission.jsonl) has
SHA256 `bb27c1210c934b5bc542694ea7774000ca8d528fe850e36794efd9e093aa282c`.
Both are also downloadable from the live notebook's V45 ablation panel.

[Zero-arm verification](ZERO_VERIFICATION.json) · [paired verification](FINAL_VERIFICATION.json) ·
[experiment specification](EXPERIMENT.json) · [zero-arm diagnostic](ZERO_DIAGNOSTIC.md).
The diagnostic describes observed planning, agreement and recovery failures; it does not claim
that a proposed repair has been tested. No production fix, fine-tuning or leaderboard attempt
was performed in this experiment.

The complete zero-arm checkpoint is retained on
[private Hugging Face](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/f6ddde48d0a3d46a0bf8c331ccb5e70626f9dc54/experiments/v45-no-examples/2026-11-14/source-25b505b93430/checkpoints/zero-1000-1-0.tar.gz).
The complete control and successful enclosing process exit are retained in the
[final control checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/a2c733f6bf999b8ae83f40d588a27df9ea8307a0/experiments/v45-no-examples/2026-11-14/source-25b505b93430/checkpoints/control-1000-1-1.tar.gz).

These are local scores against the preserved successful owner submission, which lacks the
organizer's accepted alias sets. The separately reported public 0.941 has no bound artifact here.
One stochastic run per arm measures the observed difference, not its variability across repeats.
