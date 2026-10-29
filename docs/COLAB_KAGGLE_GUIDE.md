# Colab & Kaggle Training and Inference Guide

This guide details how to leverage **Google Colab** and **Kaggle** cloud environments to train, fine-tune, and evaluate models for **DataMate**, circumventing local GPU memory limits (e.g. 4GB laptop GPUs) while staying strictly within competition rules.

---

## 1. Cloud Compute Comparison & Resource Planning

| Environment | Free GPU Hardware | VRAM | RAM | Disk | Best Used For |
|---|---|---|---|---|---|
| **Google Colab (Free)** | 1 × NVIDIA T4 | 15 GB | 12.7 GB | ~78 GB | PhoBERT training, QLoRA 7B fine-tuning, debugging |
| **Google Colab (Pro)** | 1 × NVIDIA A100 / L4 | 24–40 GB | 50+ GB | ~150 GB | Full 14B QLoRA fine-tuning, fast batched evaluation |
| **Kaggle Notebooks (Free)**| 2 × NVIDIA T4 (or P100) | 2 × 15 GB (30 GB) | 30 GB | 20 GB scratch | Multi-GPU inference, 14B model serving with vLLM |

### Memory Footprint Under 15B Limit
- **PhoBERT / BGE-M3 Encoder (135M–560M)**: ~1.5 GB VRAM during full fine-tuning (batch size 32).
- **Qwen2.5-7B-Coder (QLoRA 4-bit)**: ~6.5 GB VRAM during training $\implies$ fits effortlessly on a single Colab T4.
- **Qwen2.5-14B-Instruct (4-bit AWQ / QLoRA)**: ~12.5 GB VRAM $\implies$ fits on Colab T4 (tight) or Kaggle 2×T4 / Colab L4/A100.

---

## 2. Setting Up in Google Colab

### Step 1: Open or Create Notebook
Use the ready-made notebook in this repository:
[`notebooks/colab_setup_and_finetune.ipynb`](file:///home/pineapple/Desktop/projects/zaic26/notebooks/colab_setup_and_finetune.ipynb).

### Step 2: Clone Private Repository in Colab
Because the repository `p1neapplechoco/zaic26` is private, clone it using a GitHub Personal Access Token (PAT):

```python
import os
from getpass import getpass

# Enter your GitHub PAT securely (needs 'repo' read scope)
GITHUB_PAT = getpass("Enter GitHub Personal Access Token: ")
os.environ["GITHUB_PAT"] = GITHUB_PAT

!git clone https://p1neapplechoco:{GITHUB_PAT}@github.com/p1neapplechoco/zaic26.git
%cd zaic26
```

### Step 3: Install Optimized Libraries
For fast fine-tuning on T4/A100, install `unsloth` (5x faster, 70% less VRAM) or standard Hugging Face PEFT:

```bash
# Optimized QLoRA library for Llama/Qwen
!pip install --no-deps "unsloth[colab-new] @ git+https://github.com/unslothai/unsloth.git"
!pip install --no-deps trl peft accelerate bitsandbytes
!pip install -r requirements.txt
```

### Step 4: Mount Google Drive (For Persistent Checkpoints)
```python
from google.colab import drive
drive.mount('/content/drive')

CHECKPOINT_DIR = "/content/drive/MyDrive/zaic26_checkpoints"
os.makedirs(CHECKPOINT_DIR, exist_ok=True)
```

### Step 5: Direct Dataset Download (If Not Pre-Mounted)
The official competition links can be fetched directly into the environment:
```bash
!mkdir -p data
!wget -O data/train.zip "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip"
!wget -O data/public_test.zip "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip"
!unzip -q data/train.zip -d data/
!unzip -q data/public_test.zip -d data/
```

---

## 3. Setting Up in Kaggle

### Step 1: Create a Kaggle Notebook
1. Go to [kaggle.com/code](https://www.kaggle.com/code) $\to$ **New Notebook**.
2. In the right-hand panel under **Notebook options**:
   - **Accelerator**: Select **GPU T4 x2** (or GPU P100).
   - **Internet**: Toggle **On** (required for pip install & cloning).

### Step 2: Add GitHub Token via Kaggle Secrets
1. Go to **Add-ons** $\to$ **Secrets**.
2. Add a new secret with Label: `GH_TOKEN` and Value: your GitHub PAT.
3. Clone repository inside Kaggle:

```python
from kaggle_secrets import UserSecretsClient
import os

user_secrets = UserSecretsClient()
token = user_secrets.get_secret("GH_TOKEN")

!git clone https://p1neapplechoco:{token}@github.com/p1neapplechoco/zaic26.git /kaggle/working/zaic26
%cd /kaggle/working/zaic26
!pip install -r requirements.txt
```

### Step 3: Dual-GPU Serving on Kaggle (2 × T4)
With Kaggle's 2× T4 GPUs, you can shard a 14B model across both GPUs using `accelerate` or `device_map="auto"`:
```python
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

model_id = "Qwen/Qwen2.5-Coder-7B-Instruct"  # or 14B quantized
tokenizer = AutoTokenizer.from_pretrained(model_id)
model = AutoModelForCausalLM.from_pretrained(
    model_id,
    torch_dtype=torch.bfloat16,
    device_map="auto",  # Automatically splits layers across GPU 0 and GPU 1
)
```

---

## 4. End-to-End Training & Evaluation Workflow

```mermaid
flowchart LR
    A["Stage 1: Colab / Kaggle T4<br>Fine-tune PhoBERT (135M) for entity/dialect matching"] --> B["Stage 2: QLoRA Fine-Tune<br>Qwen2.5-7B/14B for Code Generation"]
    B --> C["Stage 3: Validation Run<br>python3 scripts/evaluate.py"]
    C --> D["Stage 4: Save LoRA & Checkpoints<br>to Google Drive / Kaggle Output"]
    D --> E["Stage 5: Export to Docker<br>for Official Submission (Nov 16)"]
```

### Evaluating Inside Colab/Kaggle:
After generating predictions to `results/submission.jsonl`, run the local competition evaluation:
```bash
!python3 scripts/evaluate.py \
    --pred results/submission.jsonl \
    --ref data/train/answers.jsonl
```
This gives immediate feedback on **Penalized Accuracy (PA)**, correct count, wrong count, and abstain count.

---

## 5. Exporting Checkpoints for the Final Docker Submission

Remember **Rule 3 (100% Offline Inference)**:
1. When training finishes, merge LoRA weights back into the base model (`model.merge_and_unload()`) or save the adapter weights.
2. Download the model weights folder from Google Drive / Kaggle Output.
3. Place weights inside the solution Docker image under `/weights` or `/model`.
4. In `predict.sh`, load directly from local files: `AutoModelForCausalLM.from_pretrained("/model", local_files_only=True)`.
