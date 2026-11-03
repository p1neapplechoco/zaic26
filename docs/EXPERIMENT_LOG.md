# Experiment Log

Chronological record of every pipeline run, its score, what was diagnosed and what changed as a result.
Numbers marked *verified* were recomputed from saved artifacts; everything else is quoted from run output.

Metric reminder: `PA = (correct - wrong) / N`; abstain = 0. With `A` answered questions and public score `PA`,
`correct = (A + PA·N) / 2`, `wrong = A - correct`.

---

## Summary table

| # | Date | Setup | DEV PA (est.) | Public PA | Answered | Correct / Wrong | Precision |
|---|---|---|---|---|---|---|---|
| 0 | 2026-10-30 | placeholder baseline (all abstain) | 0 | 0.000 | 0 | 0 / 0 | – |
| 1 | 2026-11-01 | agent v1, raw data loader, no thinking | n/a (runs not exported) | **−0.160** | 388 | 114 / 274 | 29% |
| 2 | 2026-11-03 | agent + canonical data layer, no thinking, logistic gate | 0.368 | **0.069** | 557 | 313 / 244 | 56% |

Submission files: run 1 → `submissions/baseline/public_submission.jsonl`;
run 2 → `submissions/baseline_data_preparation/public_submission.jsonl` (+ `submission_info.json` with the gate weights).

---

## Run 1 — first agent submission (PA −0.160)

**Setup.** `notebooks/legacy/molab_agent_pipeline.py` on molab (RTX Pro 6000, 96 GB). Gemma 4 12B-it via vLLM 0.30,
thinking off, encoder normalizer from the Kaggle notebook (held out biz_111/115/120/123/127), raw-file data
layer (no canonicalization), rule gate tuned on 5 DEV businesses.

**Infra issues fixed on the way.** molab ignored the PEP 723 header → added an install cell; `vllm` binary not
on `PATH` → launch via `python -m vllm.entrypoints.cli.main`; FlashInfer sampler JIT fails on molab's CUDA 13
headers (`CUDA compiler and CUDA toolkit headers are incompatible`) → `VLLM_USE_FLASHINFER_SAMPLER=0`.

**Diagnosis (2026-11-02).** Run traces were never exported, so the audit recomputed references by hand for
4 public businesses (87 answers checked):

| business | correct / checked | dominant cause |
|---|---|---|
| dev_001 | 36 / 44 | amounts stored as text `"10,000.0000"` parsed ×10⁴ |
| dev_010 | 10 / 28 | duplicate lines inside an order counted twice (rulebook §8) |
| dev_009 | 1 / 15 | dates in mixed text formats → filters matched ~27% of rows |
| dev_005 | revenue wrong | continuation lines with blank order fields not filled down |

Survey of all public data: 55 date columns in 11/14 businesses mix ISO, `dd/mm/yyyy`, Excel serials,
`d thg m yyyy`, `dd/mm`; 195 numeric columns stored as text; subtotal rows (`Cộng ngày …`, `tổng 01/05`);
repeated header rows; space-padded codes; 4–12 spellings per order status; monthly files split into tables.
45 submitted answers were exactly `0` (empty filters on misparsed dates). Conclusion: **data layer, not reasoning**.

**Changes.** `src/agent/canonical.py` (non-destructive canonical columns, see guide), strict scorer
(rulebook §9 formats), learned abstain gate, data-quality gate features. Validated on train gold: one generic
SQL over canonical columns matches **172/181** monthly revenue / cancel-count / cancel-rate questions (*verified*).

---

## Run 2 — canonical data layer + full training notebook (PA 0.069)

**Setup.** `notebooks/molab_train_infer.py`, state mirrored to the private HF repo
`pineapplechoco/zaic26-molab-outputs` (pulled locally to `outputs/molab_runs/`).

Splits by business: DEV = biz_111, 115, 120, 123, 127 + 104, 105, 116, 117, 122 (1182 q);
CAL = 6 seeded-shuffle businesses (552 q); SFT = remaining 14 (1266 q).

Stages and outcomes:

| stage | result |
|---|---|
| encoder (trained on SFT+CAL only) | DEV synthetic: noisy-word acc 0.943, clean 0.999, sentence 0.915 |
| base model, DEV arms (default gate) | see ablation table |
| SFT collection | 841 correct / 400 wrong / 25 none → 878 examples used (29 too long) |
| LoRA (r16, 1 epoch, lr 1e-4) | **regressed** – 460/1182 DEV episodes failed to parse (bug, below) |
| gate selection (fit on CAL, scored on DEV) | best: base + logistic gate, DEV PA 0.368, coverage 71%, precision 76% |
| public | 557 answered → PA 0.069 |

**DEV ablations (base model, default gate, 2 samples, 32 concurrent)** — *verified*:

| arm | PA | coverage | precision | s/question* |
|---|---|---|---|---|
| base (raw + normalized question, thinking off, grounding) | 0.283 | 99% | 64% | 59 |
| q_normalized (normalized question only) | 0.324 | 99% | 66% | 57 |
| q_raw (raw question only) | 0.240 | 99% | 62% | 60 |
| thought (one-line THOUGHT per step) | 0.420 | 100% | 71% | 90 |
| **full_thinking** | **0.592** | 93% | 82% | 514 |
| no_grounding | 0.286 | 99% | 65% | 62 |
| LoRA (buggy) | 0.231 | 61% | 69% | 24 |

\*wall time per question incl. 2 samples with 32 questions in flight; full thinking ≈ 2.5 h per 1000 questions at 1 sample.

Gate comparison on DEV (fit on CAL): base default 0.283 → hand rules 0.334 → logistic 0.368;
LoRA default 0.231 → hand 0.245 → logistic 0.274.

### Diagnosis of the DEV→public gap (2026-11-03)

Scripts: `scripts/diagnostics/pub2_*.py` (outputs were in `outputs/diag/`, caches in `outputs/diag_cache/`).

1. **Not a question-mix shift.** Category and answer-type distributions match DEV; DEV per-category precision
   predicts 77% on public vs the actual 56% (`pub2_mix.py`).
2. **Structural shift.** 9/13 public businesses have only line-level sales tables (no one-row-per-order table)
   vs 3/10 in DEV (`pub2_structure.py`); across all train businesses it is 13/30 (`pub2_train_structure.py`).
3. **Agent aggregation errors on line tables** (reference check on 91 auto-checkable public questions: agent
   right on 64; `pub2_ref.py`, `pub2_classify.py`):
   - counts lines instead of orders (`COUNT(*)` without `DISTINCT`): cancel counts inflated 1.7–3.7×;
     cancel-count questions 4/11 correct. Same habit on DEV (38% vs 34% of order-count episodes), masked there
     because one-row-per-order tables were usually available (`pub2_linecount.py`);
   - status filtered per line, or `_status = 'completed'` only (drops in-delivery orders that count as revenue);
   - question misreads such as "o đờ" (orders) treated as revenue.
4. **Canonicalization gap.** `canonical._id_column` only recognises space-separated id names, so CamelCase
   SQLite ids (`MaHoaDon`: public dev_006 – the largest business – and train biz_123) and abbreviations
   (`HĐ`: dev_013) were missed → no `_dup` / fill-down / order dates there (`pub2_ids.py`).
5. **Selection bug.** The notebook only compared base vs LoRA with thinking off; `full_thinking` (DEV 0.592)
   and `thought` (0.420) were never candidates for the submission.
6. **LoRA label bug.** Gemma 4's generation prompt with thinking off ends in an empty
   `<|channel>thought\n<channel|>` block that the rendered history lacks. `sft.tokenize_chat` used the
   generation-prompt length as the label start, so the first tokens of every assistant turn
   (`ACTION: run_`, `ACTION: final_`) were never trained, and training inputs differed from inference inputs.
   The model learned to emit `TYPE:`/`VALUE:` without `ACTION:` → parse failures.

### Artifacts

| path | content |
|---|---|
| `outputs/molab_runs/agent/base/dev/<arm>.jsonl` | per-question DEV records, every arm (traces, features, gold, correct) |
| `outputs/molab_runs/agent/base/{cal,sft_collect,public}.jsonl` | CAL, SFT-collection and public records |
| `outputs/molab_runs/agent/lora/{dev/base,cal}.jsonl` | LoRA model records |
| `outputs/molab_runs/prompts/system_<sha>.txt` | system prompts referenced by records |
| `outputs/molab_runs/reports/gates.json` | gate table, selected gate and weights |
| `outputs/molab_runs/lora/adapter/` | LoRA adapter (buggy run) |
| `outputs/molab_runs/encoder/` | encoder trained on SFT+CAL businesses |
| `outputs/molab_runs/sft/examples.jsonl` | SFT chats (correct trajectories) |

---

## Open questions

- Does the rulebook allow submitting a self-fine-tuned Gemma? (weights cutoff rule talks about released weights)
- Real throughput of full thinking on the target hardware (2 × RTX 5090, 32 GB each) vs molab's 96 GB card.
- `Khách trả`, `chưa giao` statuses are deliberately left `unknown`; confirm against train gold when a business uses them.
