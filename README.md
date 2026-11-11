# Zalo AI Challenge 2026: DataMate

> **Challenge:** DataMate – Talking To Your Data Through Agentic AI  
> **Host Portal:** [https://challenge.zalo.ai/portal/datamate](https://challenge.zalo.ai/portal/datamate)  
> **Metric:** Penalized Accuracy ($\text{PA} = \frac{1}{N}\sum s_i$, where correct $= +1$, abstain $= 0$, wrong $= -1$).

---

> **Start here:** [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) (architecture, workflows, known issues, roadmap)
> and [docs/EXPERIMENT_LOG.md](docs/EXPERIMENT_LOG.md) (every run, score and diagnosis).

**Latest automated result (2026-11-11): V38 scored 0.900 PA** across all 1,000 public
questions against the owner-provided reference, with 925 correct answers, 25 wrong
answers and 50 abstentions. The exact source passed 3,358 tests. The
[submission](submissions/pipeline_v38_d3b143c5/submission.jsonl),
[verified evaluation](research/v38-goal/PUBLIC_EVALUATION.md) and
[research index](research/README.md) are versioned together.

The current checkout includes the V43 experimental implementation, which passed **3,460
tests** and has no fresh inference score. It adds direct execution of complete source
contracts, ordered payment comparisons and signed shift comparisons. The evaluated V38
implementation is preserved in commit `a00e4d3` and its frozen source archive.
[V43 source replay and verification](research/v43-goal/SOURCE_REPLAY.md)

**Latest public reference (2026-11-10):** the owner reported that the fully audited,
double-checked submission achieved the maximum public score (PA **1.00000**).
Its 1,000 answers are saved as a
[versioned evaluation reference](research/public-test-double-check/reference/answers.jsonl)
and [result receipt](research/public-test-double-check/leaderboard-result.json).
Use this reference for offline evaluation without spending another leaderboard submission attempt.
This is a manually audited submission result; automated pipeline results follow.

Current approach: **Gemma → validated JSON plan → fixed DuckDB templates → typed answer → agreement**.
Historical rework v4 scored **0.66100** on the public leaderboard (owner reported), up from v3's **0.59200**
and v2's **0.53300**. The selected v4 submission uses the **`tools` preset**: DEV PA **0.96784**,
aggregate HOLDOUT PA **0.81505**, and 117 public abstentions out of 1,000 questions.
The downloaded run matches the local v4 submission byte-for-byte. See the
[v3 diagnostic and performance priorities](docs/REWORK_V3_DIAGNOSTIC_2026-11-08.md) and
[abstention tool plan](docs/REWORK_V3_ABSTENTION_TOOLS.md).
Rework v4 implements the approved source, validation, tool and planner changes. The
[four-preset comparison and rerun guide](docs/REWORK_V4.md) retains `source-only` as the experimental
control; the planner and combined `v4` presets did not beat `tools` on DEV.
Use the [Molab experiment workflow](docs/MOLAB_EXPERIMENTS.md) for future GPU tests:
small DEV cohorts, named comparison arms, private HF checkpoints and fresh-pod resume.

## 📁 Workspace Structure

```
zaic26/
├── data/                             # train/ (30 businesses, 3,000 Q&As) and public_test/ (14 businesses, 1,000 Qs)
├── docs/
│   ├── DEVELOPER_GUIDE.md            # Codebase guide, workflows, gotchas, roadmap
│   ├── EXPERIMENT_LOG.md             # Run history, scores, diagnoses, artifacts
│   ├── COMPETITION_OVERVIEW.md       # Rules, limits, timeline, prizes
│   ├── PROBLEM_ANALYSIS.md           # Problem formulation and sub-problems
│   ├── EVALUATION_METRIC.md          # Scoring formula & per-type matching rules
│   ├── RULEBOOK_ANALYSIS.md          # Business rules
│   └── COLAB_KAGGLE_GUIDE.md         # Cloud training guide
├── notebooks/
│   ├── molab_plan.py                 # Current structured-plan DEV / HOLDOUT / public workflow
│   ├── molab_train_infer.py          # Legacy agent training and inference
│   ├── kaggle_finetune_encoder.ipynb # Encoder normalizer training
│   └── legacy/                       # Run-1 molab notebook, old Colab/encoder-analysis notebooks
├── src/
│   ├── evaluator.py                  # Official PA scorer (strict formats, aliases)
│   ├── normalizer/                   # vn_text, encoder_normalizer, fuzzy_normalizer (question normalization)
│   ├── legacy/                       # Historical baseline and loader
│   ├── plan/                         # Current DSL, compiler, semantic views, voting and run identity
│   └── agent/                        # Shared ingestion/client and historical agent/LoRA pipeline
├── scripts/                          # evaluate.py, eda.py, diagnostics/
├── tests/                            # Unit + offline end-to-end tests
├── submissions/                      # Submitted public files per run
├── predict.sh                        # Official Rule 8 Docker entrypoint
└── requirements.txt
```

---

## ⚡ Quick Start

### 1. Run Dataset Inspection (EDA)
```bash
python3 scripts/eda.py
```

### 2. Run the Current Pipeline

Use `notebooks/molab_plan.py` on the GPU host. Run DEV first; public execution requires a matching
DEV run identity and answered precision of at least 0.90. Keep HOLDOUT for aggregate confirmation.
Validation also requires complete preparation and question records without infrastructure failures.
`PLAN_PRESET=source-only` is the default; use `tools`, `planner` or `v4` for separate comparisons.

For an already-running local Gemma service:

```bash
DATA_DIR=data/public_test RESULT_DIR=results bash predict.sh
```

Set `MODEL_NAME` to the service's alias if it differs from `gemma`.
To start vLLM from packaged local weights, also set `MODEL_PATH=/path/to/weights`.
The launcher uses offline mode and waits for the served model before inference. Model-free packaging smoke check:

```bash
PLAN_STUB=1 DATA_DIR=data/public_test RESULT_DIR=outputs/stub bash predict.sh
```

V38's planner overrides are recorded in
[`candidate-config.json`](research/v38-goal/candidate-config.json). With the pinned Gemma
service running and the V38 source checked out, use the normal CLI entry point with those overrides:

```bash
.venv/bin/python -m src.plan.submit \
    --data-dir data/public_test \
    --output outputs/v38/submission.jsonl \
    --log-dir outputs/v38/logs \
    --work-dir outputs/v38/work \
    --model gemma-43c9d014b231-43c9d014b231 \
    --workers 32 \
    --config-json "$(cat research/v38-goal/candidate-config.json)"
```

### 3. Evaluate Predictions Offline

Reproduce the saved V38 evaluation with the official public question file available locally:

```bash
.venv/bin/python scripts/score_public.py \
    --pred submissions/pipeline_v38_d3b143c5/submission.jsonl \
    --reference submissions/public_test_answers_double_checked/submission.jsonl \
    --questions data/public_test/questions.jsonl \
    --out outputs/v38-reference-score.json
```

Compare public predictions with the saved successful answers, without a leaderboard upload:

```bash
.venv/bin/python scripts/evaluate_reference.py \
    --pred outputs/new_submission.jsonl \
    --reference research/public-test-double-check/reference/answers.jsonl \
    --out outputs/public-reference-comparison.json
```

`PA_vs_reference` measures agreement with the saved submission. The official answer key and
accepted alias sets are unavailable; inspect valid alternative names/codes before calling a
difference an error. See [reference evaluation details](docs/EVALUATION_METRIC.md#5-offline-public-reference).

For train predictions, use matching train question IDs and official train references:

```bash
python3 scripts/evaluate.py \
    --pred outputs/train_submission.jsonl \
    --ref data/train/answers.jsonl
```

### 4. Run the Test Suite
```bash
.venv/bin/python -m pytest tests -q
```

---

## 🎯 Key Competition Constraints (A to Z)

| Constraint | Requirement |
|---|---|
| **Max Model Parameters** | Total across all models at inference $\le$ **15 Billion (15B)** (counting all MoE parameters). |
| **Model Weights Cutoff** | Released before **1 October 2026** under open/permissible license. |
| **Internet Access** | **Strictly Offline** (`--network none`). No external API calls permitted. |
| **Target Hardware** | $2 \times$ NVIDIA RTX 5090 (32GB VRAM each, 64GB total), 512GB RAM. |
| **Inference Time Limit** | Max **6 hours** wall-clock time for the private test set. |
| **Evaluation Formula** | $\text{PA} = \frac{1}{N}(\text{Correct} - \text{Wrong})$. Abstain gives $0$. Expected value $> 0 \iff P(\text{correct}) > 50\%$. |
| **Reproducibility** | $|\text{PA}_{\text{uploaded}} - \text{PA}_{\text{re-run}}| \le 0.03$. Organizers re-run the submitted Docker container. |
| **Submission Deadline** | Solution Docker package: **November 16, 2026 @ 23:59 GMT+7**. |
