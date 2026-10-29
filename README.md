# Zalo AI Challenge 2026: DataMate

> **Challenge:** DataMate – Talking To Your Data Through Agentic AI  
> **Host Portal:** [https://challenge.zalo.ai/portal/datamate](https://challenge.zalo.ai/portal/datamate)  
> **Metric:** Penalized Accuracy ($\text{PA} = \frac{1}{N}\sum s_i$, where correct $= +1$, abstain $= 0$, wrong $= -1$).

---

## 📁 Workspace Structure

```
zaic26/
├── data/
│   ├── train.zip / public_test.zip   # Official archive downloads
│   ├── train/                        # Extracted training split (30 businesses, 3,000 Q&As)
│   └── public_test/                  # Extracted public test split (14 businesses, 1,000 Qs)
├── docs/
│   ├── COMPETITION_OVERVIEW.md       # Complete A-to-Z overview (Rules, limits, timeline, prizes)
│   ├── PROBLEM_ANALYSIS.md           # Problem formulation, linguistic sub-problems & accounting rules
│   ├── EVALUATION_METRIC.md          # Scoring formula & per-type matching rules
│   ├── RULEBOOK_ANALYSIS.md          # General & sector-specific business rules
│   └── COLAB_KAGGLE_GUIDE.md         # Step-by-step cloud training guide (Colab & Kaggle GPUs)
├── notebooks/
│   └── colab_setup_and_finetune.ipynb# Ready-to-run Colab/Kaggle training notebook (T4/L4/A100)
├── src/
│   ├── __init__.py
│   ├── evaluator.py                  # Local evaluation metric implementation
│   ├── data_loader.py                # Business data and question loader
│   └── baseline.py                   # End-to-end baseline inference pipeline
├── scripts/
│   ├── evaluate.py                   # CLI tool to score submissions against answers.jsonl
│   └── eda.py                        # Dataset inspection & summary tool
├── tests/
│   └── test_evaluator.py             # Unit tests for official evaluation metric & normalizers
├── results/                          # Generated submission.jsonl and per-question logs
├── predict.sh                        # Official Rule 8 Docker container entrypoint
├── requirements.txt                  # Python dependencies
└── README.md
```

---

## ⚡ Quick Start

### 1. Run Dataset Inspection (EDA)
```bash
python3 scripts/eda.py
```

### 2. Run Baseline Pipeline on Public Test
```bash
python3 src/baseline.py \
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

### 4. Run Evaluator Unit Tests
```bash
python3 -m pytest tests/test_evaluator.py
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
