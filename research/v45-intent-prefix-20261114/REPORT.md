# V45: declaring request semantics before a plan

The native 24-question synthetic pilot completed with **no newly correct answer**.
Declaring request semantics raised PA by one signed point because one wrong answer
became an abstention. The protocol is not promoted. The 0.95+ objective remains unmet.

| Arm | Correct | Wrong | Abstain | Local PA |
|---|---:|---:|---:|---:|
| Frozen V45, original two retrieved examples | 22 | 2 | 0 | 0.833333 |
| Same V45 plus declaration before the plan | 22 | 1 | 1 | 0.875000 |

These are **24 questions across three newly authored fictional businesses**, not
public-test results. All 22 baseline-correct answers stayed correct; the two wrong
day-count questions became one wrong answer and one abstention.

| Generation measurement | Baseline | Declaration |
|---|---:|---:|
| Logical model calls | 49 | 52 |
| Completion tokens | 42,855 | 74,280 |
| Prompt tokens | 490,330 | 528,524 |
| Token cutoffs | 0 | 1 |
| Non-cutoff envelope errors | 0 | 0 |
| Infrastructure failures | 0 | 0 |

The declaration arm used 73.3% more completion tokens. On the first model call,
18/24 declarations matched all six curated slots exactly. This is agreement with
explicit annotation conventions, not an independent semantic certificate.

## What was tested

The supplied [paper](https://arxiv.org/abs/2503.00435v2) uses worked examples,
column/type declarations and executable Python, with faulty-program/error feedback.
Its [implementation](https://github.com/andrewevag/tabularqa/blob/19caaac7f77f7599fe4d4f77a9e996098ec96ff0/core/pipelines.py)
generates declarations and code in one main call. It does not fine-tune a model.
Appendix C shows runtime-successful semantic mistakes, so changing representation
alone is not evidence of a cure.

This study keeps V45's executor, source preparation, original R0-238 pool, two
retrieved examples, up to three samples with frozen early stopping, seeds,
a 4,096-token output cap with thinking enabled, and two repairs.
Treatment returns `request` followed by the original `plan` in one structured
response. The client passes the nested plan through the unchanged pipeline.
Declarations add no validation authority or production rule. Generation stays
interleaved across both arms on one owned model service and shared prepared data.

Actual JSON order is checked. It does not prove that internal reasoning occurred
in that order while thinking is enabled. The comparison measures the complete
schema/prompt protocol, including its overhead.

## Mechanism observed

Both remaining failures request a count of days whose revenue passes a threshold.
The declaration correctly says `grain=count_groups`, but the nested plan omits
`pick.output=count`. The existing executor consequently returns a qualifying day's
revenue. In the inclusive-threshold case, disagreement and an unsuccessful third
sample cause abstention; they do not establish improved counting ability.

`projection.py` is a separate, unpromoted research prototype: it can translate an
explicit model-selected group-count operation into the existing DSL projection.
Its source/executor tests are not a fresh model-quality measurement.

## Verification and recovery

- All 24 references come from independent authored raw-row calculations. Native
  V45 execution matches them, 24 executable wrong alternatives differ, and 48
  source perturbations match their independent references.
- Source is the exact 58-file frozen V45, CACHE8/SEM36; protected source, config,
  raw inputs and prepared artifacts stay unchanged through inference.
- Native model is the pinned Gemma 4 12B checkpoint at revision
  `43c9d014b231474fa7212dbb48a762566c2b255d`, BF16, TP1, on one RTX PRO 6000
  Blackwell Server Edition. All seven model assets are checked by hash before
  the original release adapter starts its owned loopback service.
- Native runtime: torch 2.14.0, vLLM 0.33.0, Transformers 5.20.2 and DuckDB 1.5.4.
  The worker has a private loopback-only namespace and no credential environment.
- Both 24-question records/audit sets are terminal and independently rescored
  only after the actual worker exits zero. Model loading takes 190.844 seconds;
  the paired runner takes 576.193 seconds. Total worker wall time is 782.073
  seconds. GPU memory returns to 0 MiB after cleanup.
- The first restore stopped on a dangling cache symlink. The failed attempt is
  preserved; the fixed installer resolves the cache source and is regression-tested.
- [Archive readback](HF_COMPLETE.json) verifies all 126 archive members and every
  prepared-file hash. Full raw records remain in the private
  [native checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/3ae0fa3e2b682baacfff1c6d3f746526a9dde983/experiments/v45-intent-prefix/2026-11-14/pilot01/checkpoint-complete.tar.gz).
  [Offline analysis](analysis/ANALYSIS.json) checks source/config, cohort, record
  identities, seeds, two-example audits, actual prompts/schemas, replies and usage.
- The final focused experiment suite passes: **112 tests**. Native inference and
  archive readback provide separate runtime evidence; unit tests do not establish
  model accuracy.

## Completed curriculum experiment: TRAIN100

The independently certified curriculum was tested through retrieval before another
fine-tuning run. R2 appends these 24 fictional demonstrations to the unchanged
238-row pool, with two retrieved examples in both arms. It is distinct from the
previous 18-example corpus experiment. Four legacy unanswerable R0 rows remain
unchanged and are disclosed.

TRAIN100 contains ten questions per original holdout business, selected by a
fixed ID hash without reading answers. Its businesses are disjoint from R0 and
the fictional teachers. These TRAIN questions have historical evaluation exposure;
this is not an untouched generalization test. Its preparation supplies no accuracy
evidence. No public question, reference or saved prediction becomes a teacher.

| Arm | Correct | Wrong | Abstain | Local PA |
|---|---:|---:|---:|---:|
| Original R0-238 pool | 95 | 2 | 3 | 0.930 |
| R2-262 pool | 95 | 2 | 3 | 0.930 |

**The two final submissions are byte-identical.** All 95 correct, two wrong and
three abstaining cases retain their classifications. The new rows are actually
retrieved 12 times across six questions; all six stay correct. This is limited
coverage of the curriculum, not evidence that every new demonstration is useless.

| Generation measurement | R0-238 | R2-262 |
|---|---:|---:|
| Logical model calls | 215 | 212 |
| Prompt tokens | 2,176,561 | 2,144,200 |
| Completion tokens | 134,990 | 122,973 |
| Token cutoffs | 4 | 5 |

Both arms use the baseline protocol and original V45 budgets. Only the retrieval
pool changes. The original 67,754-byte pool is an exact prefix of R2. Twenty-four
target plans, 24 differing alternatives and 48 perturbation checks are re-executed
against the frozen source before use. Certification does not establish that the
retriever will select the demonstrations for a real failure.

Native inference finishes with actual worker exit zero after 1,539.052 seconds.
Source, config, input and prepared-cache integrity gates pass. TRAIN references
remain outside the inference inputs and are decoded for grading only after the
complete checkpoint is downloaded and verified. The exact selected reference hash
is recorded in [the verification receipt](TRAIN100_VERIFICATION.json).
All 63 final archive members and all prepared-file hashes pass readback checks.
The [private checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/d4ac0396d4b12407e0adf959612fa239af1359c2/experiments/v45-intent-prefix/2026-11-14/train100-v1/checkpoints/100-100-1.tar.gz)
preserves raw calls, records, submissions, caches and terminal receipts. The
[independent analysis](train100-analysis/ANALYSIS.json) includes actual retrieval
coverage, telemetry, input hashes and paired transitions.

## Decision

Neither declaration-only prompting nor this expanded retrieval pool earns
promotion. No gradient training has run. The selected original V45 stays intact.
The next intervention should address the remaining failures of the actual
two-example baseline, including semantic drift through repairs and token cutoffs.
The [wrong-answer audit](BASELINE_WRONG_AUDIT.md) distinguishes planning and source
gaps from five known source-label scoring mismatches. This experiment makes no
new public-test or leaderboard score claim.

The 0.95+ objective remains unmet.
