# Frozen V38 paired pilot

Historical-holdout perturbation pilot: 100 questions in 10 business clusters; 24 authored paraphrases. Percentile intervals are descriptive and unstable with few clusters. No arm selection, untouched-business claim, or fine-tuning conclusion follows from this pilot.

Study `edc42e236c5d2b665e59928f3c2ed446d17ddc1e3bd858e3c97cec519bde8a04`; 748 terminal cases. All failures retain denominators.

| Condition | n | C | W | A | PA | Calls | Prompt/completion tokens | Cutoffs | Call errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original/baseline | 100 | 92 | 1 | 7 | 0.9100 | 220 | 2193163/127524 | 2 | 0 |
| original/control_repeat | 100 | 90 | 3 | 7 | 0.8700 | 221 | 2208676/133094 | 1 | 0 |
| original/neither | 100 | 89 | 3 | 8 | 0.8600 | 227 | 2145849/208810 | 8 | 0 |
| original/no_examples | 100 | 91 | 2 | 7 | 0.8900 | 230 | 2250294/180885 | 4 | 0 |
| original/no_intent | 100 | 90 | 3 | 7 | 0.8700 | 221 | 2140909/160349 | 4 | 0 |
| paraphrase/baseline | 24 | 23 | 0 | 1 | 0.9583 | 52 | 513112/36960 | 1 | 0 |
| paraphrase/neither | 24 | 22 | 1 | 1 | 0.8750 | 61 | 562528/77365 | 6 | 0 |
| polite_prefix/baseline | 100 | 90 | 2 | 8 | 0.8800 | 226 | 2203084/155721 | 9 | 0 |
| polite_prefix/neither | 100 | 88 | 4 | 8 | 0.8400 | 227 | 2082393/197474 | 7 | 0 |

| Intervention | Reference on same IDs | n | Delta PA | Cluster percentile 95% CI |
|---|---|---:|---:|---|
| original/control_repeat | original/baseline | 100 | -0.0400 | [-0.1200, 0.0000] |
| original/neither | original/baseline | 100 | -0.0500 | [-0.1000, 0.0000] |
| original/no_examples | original/baseline | 100 | -0.0200 | [-0.0600, 0.0000] |
| original/no_intent | original/baseline | 100 | -0.0400 | [-0.0900, 0.0000] |
| paraphrase/baseline | original/baseline | 24 | 0.0000 | [0.0000, 0.0000] |
| paraphrase/neither | original/neither | 24 | -0.0417 | [-0.1250, 0.0000] |
| polite_prefix/baseline | original/baseline | 100 | -0.0300 | [-0.0900, 0.0000] |
| polite_prefix/neither | original/neither | 100 | -0.0200 | [-0.1100, 0.0700] |

Paraphrase comparisons use only the same 24 original IDs. Polite prefix measures wrapper sensitivity.
Bootstrap: 5000 draws, seed 20261111; businesses sampled equally and paired sums/counts pooled.
Per-business counts, transitions, statuses, missing telemetry and sensitivity contrasts are in result.json.

Excluded DEV businesses: biz_102, biz_103, biz_105, biz_106, biz_107, biz_108, biz_109, biz_110, biz_111, biz_112, biz_113, biz_114, biz_116, biz_117, biz_118, biz_125, biz_126, biz_127, biz_128, biz_130.

| Input | SHA256 |
|---|---|
| study | `0a8e315ccba90790d0dca70a910edbe848324d691520ca9817022de292daefe2` |
| journal | `a2d58b1e12f5815e3ed31f46faa0bf1ace79fb7e46674fdf6a74510721cd8d5f` |
| runner | `7fadc02cf758470e27da8ea136e77d0e392ad239bd781a8ba5d15e3144454756` |
| frozen_evaluator | `957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77` |
| splits | `db157a057b8c9438058cf22a7db83096116bebc87fc3db9f7997fa841e6fb110` |
| analysis | `777869aa9cf771469c9812ecbbf696c055bf07e0831b8f04557c7c2f1428a061` |
| reference | `0b5fe9d13edf5fae306bda9cafaf699c06b639846c8e1d9e41c39a86d1160b3d` |
