# Zalo AI Challenge 2026: DataMate — Competition Overview (A to Z)

## 1. Executive Summary

- **Challenge:** DataMate – Talking To Your Data Through Agentic AI
- **Host:** Zalo AI Challenge 2026 (Portal: [https://challenge.zalo.ai/portal/datamate](https://challenge.zalo.ai/portal/datamate))
- **Core Mission:** Millions of Vietnamese small business owners (grocery stores, cafes, pharmacies, construction supply, vehicle repair, mother & baby, etc.) store their day-to-day operations in multi-sheet Excel files, CSVs, and SQLite databases without knowing SQL or query languages. The objective is to build an autonomous Agentic AI system that directly processes messy, multi-table, real-world data and accurately answers natural-language business questions in colloquial Vietnamese — or purposefully abstains when the data does not support an answer.

---

## 2. Timeline & Milestones

| Milestone | Date / Time (GMT+7) | Notes |
|---|---|---|
| **Registration & Public Round Start** | October 26, 2026 @ 10:00 | Release `train.zip` and `public_test.zip` |
| **Public Submission Window** | Oct 26 – Nov 16, 2026 (23:59) | Upload `submission.jsonl` (up to 5 submissions/day, quota resets daily) |
| **Final Solution (Docker) Submission** | **November 16, 2026 @ 23:59** | Submit complete Docker image via Google Drive link + SHA256 checksum (max 2 submissions, last evaluated) |
| **Private Test Release & Inference** | **Nov 20 (09:00) – Nov 23 (23:59)** | Organizers release private test set; teams run their frozen solution and upload `submission.jsonl` |
| **Verification & Re-run** | Nov 24 – Dec 1, 2026 | Organizers independently re-run Docker images on private test hardware |
| **Final Results Announcement** | **December 2, 2026** | Top 2 teams announced |

---

## 3. Prize Structure

- **Total Prize Pool:** **USD 12,000** (in cash plus in-kind gift packages)
- **Per Track Allocation (DataMate & LifeMate):**
  - **First Prize:** **USD 3,500**
  - **Second Prize:** **USD 2,500**
  - **Top 5 Per Track:** ZAIC official gift packages

---

## 4. Technical Rules & Constraints

### Rule 1: Eligibility
- Teams and members must comply with the general regulations of Zalo AI Challenge 2026 ([Regulations EN](https://dl-challenge.zalo.ai/zalo-ai-challenge-regulations-en.pdf) | [Regulations VI](https://dl-challenge.zalo.ai/zalo-ai-challenge-regulations-vi.pdf)).

### Rule 2: Model Constraints
- **Release Date Cutoff:** Any model whose weights were publicly released **before 1 October 2026** under an open/permissible license.
- **Fine-Tuning:** Allowed freely on public/synthetic/provided training data.
- **Parameter Limit:** Across **all models used at inference** (LLMs, SLMs, embedding models, rerankers, classifiers), the **total number of parameters must NOT exceed 15 Billion (15B)**. For Mixture-of-Experts (MoE) models, **all** parameters (active + inactive) count towards this 15B ceiling.
- **Quantization:** Any quantization format is allowed (e.g. INT4, INT8, AWQ, GPTQ, FP8, GGUF).
- **Declaration:** All models used must be explicitly declared in the solution README.

### Rule 3: No External Services & Strict Offline Inference
- Inference must run **100% offline** inside the Docker container.
- Zero calls to commercial LLM APIs (OpenAI, Anthropic, Gemini API, etc.).
- No downloads at runtime; networking will be disabled (`--network none`).

### Rule 4: Autonomous Agent (No Human in the Loop)
- Answers must be produced automatically without manual intervention.
- Hard-coding answers or branching logic keyed on question IDs or business IDs is strictly prohibited and leads to immediate disqualification.

### Rule 5: Code Execution Sandbox
- The agent is expected to generate and execute code (e.g., Python, Pandas, Polars, DuckDB, SQLite) inside the container.
- The input dataset directory (`/data`) will be mounted **read-only**. Any temporary files, generated scripts, or SQLite intermediate databases must be written elsewhere (e.g. `/tmp` or `/app/tmp`).

### Rule 6: Training Data Boundaries
- May use: provided training data, synthetic data, public datasets/models.
- **Forbidden:** using public or private test sets for training, pseudo-labeling test sets, or extracting ground truth from test sets.

### Rule 7: Target Execution Environment
- **Hardware:** Machine with **2 × NVIDIA RTX 5090 (32 GB VRAM each, 64 GB total)** and **512 GB RAM**.
- **Time Limit:** Entire private test set must complete within **6 hours** of wall-clock time (including model load time).
- **Driver / Frameworks:** Blackwell architecture GPUs require CUDA ≥ 12.8 and matching PyTorch/vLLM builds.

### Rule 8: Docker Packaging & Reproducibility
- **Docker Mounts & Entrypoint:**
  - Input: Mounted at `/data`
  - Output: Written to `/result/submission.jsonl`
  - Logs: Detailed per-question execution logs written to `/result/logs/` (must contain at least `question_id`, `answer`, `elapsed_time`, and execution trace / generated query).
  - Executable script: `/app/predict.sh`
- **Reproducibility Criterion:**
  $$\left| \text{PA}_{\text{uploaded}} - \text{PA}_{\text{re-run}} \right| \le 0.03$$
  If the difference exceeds 0.03, organizers examine `/result/logs/`. Unexplained discrepancies lead to disqualification.

---

## 5. Dataset Architecture

```
<split>/
├── data/<business_id>/
│   ├── *.csv | *.xlsx | *.sqlite        # One or more tabular data files
│   └── README.md                         # Business description and field notes
├── rulebook.md                           # Split-specific default business definitions
├── calendar.csv                          # Solar–lunar calendar (Tết, lunar holidays)
├── questions.jsonl                       # One question per line
└── answers.jsonl                         # Reference answers (Training split only)
```

- **Train Set:** 30 small businesses (`biz_101` to `biz_130`), 3,000 questions and ground truth answers.
- **Public Test Set:** 14 businesses (`dev_001` to `dev_014`), 1,000 questions.
- **Private Test Set:** To be released on Nov 20. Will include **new, unseen business types** to evaluate domain generalization.
