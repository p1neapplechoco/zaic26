# Zalo AI Challenge 2026: DataMate

> **Challenge:** DataMate – Talking To Your Data Through Agentic AI  
> **Host Portal:** [https://challenge.zalo.ai/portal/datamate](https://challenge.zalo.ai/portal/datamate)  
> **Metric:** Penalized Accuracy ($\text{PA} = \frac{1}{N}\sum s_i$, where correct $= +1$, abstain $= 0$, wrong $= -1$).

---

> **Start here:** [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) (architecture, workflows, known issues, roadmap)
> and [docs/EXPERIMENT_LOG.md](docs/EXPERIMENT_LOG.md) (every run, score and diagnosis).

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
│   ├── molab_train_infer.py          # Main marimo notebook: train + evaluate + infer, resumable via HF
│   ├── kaggle_finetune_encoder.ipynb # Encoder normalizer training
│   └── legacy/                       # Run-1 molab notebook, old Colab/encoder-analysis notebooks
├── src/
│   ├── evaluator.py                  # Official PA scorer (strict formats, aliases)
│   ├── normalizer/                   # vn_text, encoder_normalizer, fuzzy_normalizer (question normalization)
│   ├── legacy/                       # baseline.py (all-abstain, still used by predict.sh), data_loader.py
│   └── agent/                        # Agent pipeline: canonical data layer, sandbox, loop, gates, LoRA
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

### 2. Run Baseline Pipeline on Public Test
```bash
python3 -m src.legacy.baseline \
    --data-dir data/public_test \
    --output results/submission.jsonl \
    --log-dir results/logs
```

### 3. Evaluate Predictions
Score your predictions against ground-truth references:
```bash
python3 scripts/evaluate.py \
    --pred results/submission.jsonl \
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
