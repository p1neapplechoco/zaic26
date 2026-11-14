# V45 zero retrieved examples: full PUBLIC1000 experiment

The zero-example arm completed and passed independent local verification:
**PA 0.794: 865 correct, 71 wrong, 64 abstentions**, with no infrastructure failures.
The fresh two-example control is still running on the same prepared data and model service.

| Run | Questions | Correct | Wrong | Abstain | Local PA |
|---|---:|---:|---:|---:|---:|
| V45, zero retrieved examples | 1,000 | 865 | 71 | 64 | 0.794 |
| Fresh V45, two retrieved examples | pending | pending | pending | pending | pending |
| Historical V45, two retrieved examples | 1,000 | 948 | 17 | 35 | 0.931 |

The historical comparison includes environment and preparation differences. Wait for the
fresh control before attributing the observed historical gap to example removal.

All 1,965 saved zero-arm samples had empty retrieved-example audits and empty retrieved-example
prompt sections. Fixed DSL and tool-documentation examples remain. Frozen V45 source and model
weights are preserved; the configuration differs only in `n_examples: 2 → 0`.

Zero-arm inference took 4,105.728 seconds (68.4 minutes), with 2,293 logical model calls,
144 generation cutoffs and 2,554,106 completion tokens. The longest question took 1,402.44 seconds.
Shared source-only preparation took 244.142 seconds and model loading took 173.238 seconds.
The zero arm runs first and the control second with prefix caching, so timing also reflects run order.

The [submission](../../submissions/pipeline_v45_zero_5eea28f2/submission.jsonl) has SHA256
`ebe1cacb754374e484ccdefbad82bf7f14643f949b69c42dbd04bf6b69695883`.
It is also downloadable from the live notebook's V45 ablation panel.

[Independent verification](ZERO_VERIFICATION.json) · [experiment specification](EXPERIMENT.json).
The complete zero-arm checkpoint is retained on
[private Hugging Face](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/f6ddde48d0a3d46a0bf8c331ccb5e70626f9dc54/experiments/v45-no-examples/2026-11-14/source-25b505b93430/checkpoints/zero-1000-1-0.tar.gz).

These are local scores against the preserved successful owner submission, which lacks the
organizer's accepted alias sets. The separately reported public 0.941 has no bound artifact here.
One stochastic run per arm does not establish a reproducible gain or loss.
