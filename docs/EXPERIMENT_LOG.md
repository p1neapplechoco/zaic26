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
| 3 | 2026-11-04 | run 2 + full thinking (1 sample) + bare TYPE/VALUE parse fix, gate fit on full-thinking CAL | 0.595 | **0.184** | 920 | 552 / 368 | 60% |
| 4 | 2026-11-04 | run 2 data/prompt + LoRA v2 (fixed labels), thinking off, 2 samples, logistic gate | 0.493 | **0.084** | 680 | 382 / 298 | 56% |
| 5 | 2026-11-05 | run 3 + business metadata card (`full_thinking_meta`), 1 sample, logistic gate | 0.624 | **0.164** | 894 | 529 / 365 | 59% |
| 6 | 2026-11-07 | structured plan → SQL, 3 samples, agreement gate | 0.880 | **0.220** | 584 | ≈402 / 182 | ≈69% |
| Reference | 2026-11-10 | all 1,000 public answers manually audited and double-checked | n/a | **maximum (1.00000), owner reported** | 1,000 | not released | not measured |

Submission files: run 1 → `submissions/baseline/public_submission.jsonl`;
run 2 → `submissions/baseline_data_preparation/public_submission.jsonl` (+ `submission_info.json` with the gate weights);
run 3 → `submissions/baseline_data_preparation_full_thinking/`; run 4 → `submissions/baseline_data_preparation_lora/`;
run 5 → `submissions/baseline_data_preparation_full_thinking_metadata/`.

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

## Run 3 — full thinking (PA 0.184)

**Setup.** Same notebook and HF repo as run 2 (encoder, base runs reused). `SUBMIT_ARMS=base,full_thinking`;
full thinking runs 1 sample (2nd sample was worth +0.004 DEV PA). `parse_action` now accepts a bare
`TYPE:/VALUE:` reply (Gemma leaves the ACTION line in its reasoning; on old DEV traces this wasted 29% of turns and
was involved in 69/80 failures). Selected: base / full_thinking / logistic gate (threshold 0.3, CAL OOF PA 0.752);
DEV PA 0.595, coverage 93%, precision 82% (DEV records predate the parse fix).

**Result.** 920 answered → 552 correct / 368 wrong (precision 60%). Mean 354 s/question with 32 in flight on molab
(≈ 3.1 h / 1000 questions), 3.08 turns/episode (3.68 before the parse fix).

**Diagnosis (2026-11-04)** — *verified* from `agent/base/public_full_thinking.jsonl`:
- Reference check on the 91 auto-checkable revenue/order/cancel questions (6 businesses with a flat sales table):
  75 correct (run 2: 64); cancel counts 11/11 (run 2: 4/11). On these businesses public ≈ DEV precision.
- The gate is not the lever: only 26 public answers have p ∈ [0.3, 0.5); 550 have p > 0.9.
- Errors concentrate where order ids are not detected (R2) and in debt questions. Agreement between run 2 and run 3
  answers (a gold-free proxy) is 0.30–0.34 on dev_011, dev_013, dev_014 (sales ledgers without detected ids; dev_014
  holds the debt books) vs 0.6–0.8 elsewhere; debt category agreement 0.10. These businesses also take 600–870 s/q.

**LoRA v2** (labels fixed: one example per turn on the exact inference prompt; 2098 turn examples from 907
trajectories) trained in this session; its DEV run stopped at 550/1182 questions (biz_111–127), no CAL run.
Ungated PA on those 550, thinking off:

| model | PA | correct / wrong | LLM s/question (1 sample) |
|---|---|---|---|
| base thinking off | 0.345 | 369 / 179 | 31 |
| LoRA v1 (buggy labels) | 0.291 | 1128 missing-ACTION errors | – |
| **LoRA v2** | **0.531** | 419 / 127 | **11** |
| base full thinking | 0.609 | 424 / 89 | 267 |

---

## Run 4 — LoRA v2, thinking off (PA 0.084)

**Setup.** `notebooks/molab_lora_eval.py`: merged LoRA v2, DEV finished + CAL run, gates fitted on CAL, public with
the best LoRA gate (logistic, threshold 0.7). 2 samples, 64 workers.

**DEV (full 1182 questions)** — *verified* from `reports/lora_v2_eval.json`:

| setup | best gate PA | coverage | precision | LLM s/sample |
|---|---|---|---|---|
| base, thinking off | 0.368 | 71% | 76% | 31 |
| **LoRA v2, thinking off** | 0.493 | 81% | 80% | 13 |
| base, full thinking | 0.595 | 93% | 82% | 263 |

(On the first 550 DEV questions LoRA v2 scored 0.531 ungated; the second half is harder.)

**Result.** 680 answered → 382 correct / 298 wrong (precision 56%). Public wall time **838 s** for 1000 questions
incl. 2 samples (full thinking: 11985 s) — 14× faster.

**Pre-submission check (2026-11-04).**
- Reference check on the 91 auto-checkable questions: 67 correct / 20 wrong submitted (run 3: 75 / 15); cancel
  counts 6/11 (run 3: 11/11) — the LoRA learned from thinking-off trajectories and partly kept the line-count habit.
- 458/649 answers agree with run 3 where both answered.
- **72 `unanswerable` answers** (7.2% of public) vs 1.3% predicted on DEV and ~1.2–1.4% gold rate in train; 55 in
  dev_013/014/011, several with reasons like "the query returned NULL … technical", only 11 shared with run 3. Likely
  mostly wrong; submitted as-is to measure the model alone. Abstaining on them was estimated at +0.03–0.04 (not verified).

**Takeaway.** Fine-tuning works (0.368 → 0.493 DEV at thinking-off cost), but on public the fast model loses to full
thinking by 0.10. Its trajectories came from thinking-off base runs on the current data layer, so it inherits their
errors; next candidates are SFT on full-thinking trajectories and the order-id / order-view data-layer work (R1/R2).

---

## Run 5 — full thinking + business metadata (PA 0.164)

**Setup.** `notebooks/molab_train_infer.py`, arm `full_thinking_meta` (`AgentConfig(thought_mode="full", metadata=True)`):
stage 1b builds one metadata card per business with full-thinking Gemma (`src/agent/metadata.py`, `max_tokens=12000`,
2 attempts), added to the system prompt. Selected: logistic gate, threshold 0.4, CAL OOF PA 0.764; DEV PA 0.624.

**Result.** 894 answered → 529 correct / 365 wrong (precision 59%); run 3 was 552 / 368 (60%).

**Diagnosis (2026-11-05)** — *verified*, `scripts/diagnostics/meta_compare.py` (output `outputs/diag/meta_compare.txt`):
- **The metadata was mostly never built.** 23/30 cards failed: both attempts hit the 12000-token limit inside the
  thinking block (`finish_reason=length`, empty content) → `error: no JSON object found`, card = `industry: other`.
  Built only for train biz_104, 125, 127 and public dev_002, 009, 010. Failed records are cached on
  disk, so rerunning the notebook does not retry them; the retry turn after a length cut-off is also useless.
- So run 5 ≈ run 3 with a near-empty card. Reference check on the 91 auto-checkable public questions: 74 / 17
  (run 3: 75 / 15). Public answers agree with run 3 on 57–100% per business (lowest dev_014/013/011, as before).
- The DEV gain (0.592 → 0.622 ungated) is confounded: run 3's DEV records predate the bare `TYPE:/VALUE:` parse fix.
  Of the 3 DEV/CAL businesses with a real card: biz_104 +0.067, biz_127 −0.026, biz_125 −0.050 (40 q).
- −0.020 on public (≈ 10 net answers) is within run-to-run noise for ~20% of answers changing.

**Takeaway.** The metadata approach is untested, not refuted. Needs: a larger budget or thinking off for the card
(the card content is short; the thinking is what overflows), no caching of failed builds, and a DEV rerun of
`full_thinking` with the parse fix as the paired baseline.

**Fix (2026-11-05).** `build_metadata` now tries thinking with 16000 tokens, then thinking off (8000); failed builds go
to `<biz>.failed.json` and are retried on the next run; the pipeline ignores failed cards. Stage 1b rebuilds every
missing/failed card each run; the fixed cards run as arm `full_thinking_meta2`; stage 5 adds ungated CAL PA (all CAL runs
post-date the parse fix).

**Decision (2026-11-05).** Metadata approach dropped; not rerun. The code stays, off by default (`SUBMIT_ARMS` default
is back to `base,full_thinking`).

---

## Open questions

- ~~Does the rulebook allow submitting a self-fine-tuned Gemma?~~ Yes: fine-tuning open-source models is allowed
  (confirmed 2026-11-04); training data must exclude the public/private test sets.
- Real throughput of full thinking on the target hardware (2 × RTX 5090, 32 GB each) vs molab's 96 GB card.
- `chưa giao` remains `unknown`. The exact status `Khách trả` now maps to returned; longer payment notes such as
  `Khách trả tiền mặt` do not.

## Run 6 — structured pipeline (public PA 0.220)

The uploaded `submissions/rework/submission.jsonl` matches the saved Hub submission object-for-object
(revision `c2b547cfa048e23a8db9b71d03679806e2dc658b`). DEV rescored from saved records: **1715 correct,
45 wrong, 137 abstained / 1897**, PA **0.880337**, precision **97.44%**. Reported HOLDOUT aggregate:
729 correct, 22 wrong / 1103, PA **0.640979**, precision **97.07%**.

Public has 584 answered and 416 abstained. Correct/wrong counts above are inferred assuming the reported
score is exactly 0.220, not from public gold.

Verified failure modes:
- **248 `norm_fail` questions**: all of dev_005, dev_006 and dev_012; no planning calls for these questions.
- **45 false date-range rejections** for dev_003: its 2025 sales file was omitted, although all 45 requested
  periods fall within the raw data coverage. 44 of these decisions were unanimous across three samples.
- Missing order status in dev_002: 73 completed + 1 cancelled order became 74; daily revenue 9,485,500 plus
  91,000 from a cancelled order became 9,576,500.
- Genuine interpretation errors also remain, including order-count slang interpreted as revenue.

Repairs: merge mixed single-/multi-sheet yearly exports; bind monthly README templates; resolve POS/export
column names and canonical metadata references; support row-per-repair-ticket ledgers; fail closed on competing
unmerged sales sources; invalidate stale source/semantic caches and saved predictions. These are execution/data
fixes, not model training. Public score after repairs has **not** been measured.

**Offline verification (2026-11-07).** All five suspect businesses (dev_002/003/005/006/012) now build with
passing semantic checks without LLM calls. dev_003 covers 2025-03-01 through 2026-08-21, including 34,402
orders in 2025. The two dev_002 cancellation examples return 73 and 9,485,500.
Replaying the first saved plan for each of the 45 false range rejections removes every spurious range error:
44 execute, while one still fails entity resolution (`đá xay` used as an item rather than a group).
This is not a public correctness score.

Replaying saved successful DEV sample plans and reapplying the agreement gate preserves all 1897 per-question
scores: **1715 correct / 45 wrong / 137 abstained**, PA **0.880337**. This replay detected and helped fix a
regression in merging yearly workbooks with different counts of monthly sheets. Data/semantic, runner,
metadata and engine tests pass, including the slow train-gold oracle's ≥97% accuracy requirement.
Fresh GPU inference and HOLDOUT have not been rerun; weights, example selection and sampling settings are unchanged.

## Run 7 — rework v2 (public PA 0.53300)

Owner-reported score on 2026-11-08. `submissions/rework_v2/submission.jsonl` contains 1000 rows:
751 answered / 249 abstained. If the reported score is exact, this implies **642 correct / 109 wrong**,
answered precision **85.49%**. There is no public gold or saved v2 planning trace in this workspace.
The IDE's `submission(1).jsonl` is absent locally; no separate score or comparison is assigned to it.

The [deep diagnostic](REWORK_V2_DIAGNOSTIC_2026-11-08.md) verifies the historical DEV records against
train answers: 1715 correct / 45 wrong / 137 abstained, PA 0.880337. Those are earlier saved predictions,
not a fresh v2 or v3 model run. Another participant's downloaded submission is never used as ground truth.

## Rework v3 — approved implementation, awaiting GPU evaluation

The owner approved the diagnostic fixes and requested additional tools for abstentions. Changes on
`fix/rework-v3` retain Gemma and the JSON-only deterministic executor. They repair mixed catalog/monthly
workbook coverage, source-scoped handwritten order numbering, catalog aliases/groups, return-note
classification, paid-ticket average denominator, filtered zero-fill and missing-cost behavior.

New bounded tools cover strict trends, filtered percentage differences, scalar greater-than, recorded
train-rule unit prices and delivery batches. Saved DEV evidence identifies 78 abstentions and 11 wrong
substitutions in the first four relevant intent families; no recovered-answer count has been measured.
See [tool contracts and remaining source views](REWORK_V3_ABSTENTION_TOOLS.md).

Runtime changes fingerprint complete inputs for resume, check the served model, support packaged local
weights through the offline launcher, and require matching DEV precision ≥0.90 before notebook public
inference. Entity-masked examples and output contracts preserve intent. Three-sample runs stop after two
valid agreeing answers; otherwise the existing third sample resolves the vote.

Fresh structural builds repair dev_012 (6060 tickets) and dev_014 (6334 orders, 10107 lines, 59 canonical
items) with all semantic checks passing. Structural coverage and deterministic oracle results do not
measure model planning or public correctness. Fresh DEV/HOLDOUT inference, target-hardware packaging
and timing, and a new leaderboard score remain pending.

**Final offline verification (2026-11-08, semantic version 15).** Default suite: **546 passed**; explicit
slow oracle: **1 passed**. Stored DEV plans: **275 correct / 0 wrong / 0 execution errors / 32 skipped**
of 307. Skips comprise 26 normalization failures and six unsupported price-effect primitives. Of 21
new-operation candidates, 19 execute correctly and two filtered-percentage plans are skipped. Notebook,
shell and diff checks pass; model-free stub and unavailable-service smoke checks pass. Fresh structural
builds retain the counts above. Independent review has no remaining primary-workflow blockers.

## Run 8 — rework v3 (public PA 0.59200)

Owner-reported score on 2026-11-08, **+0.05900** versus v2. Pulled 1007 result files (249,405,107 bytes)
from `pineapplechoco/zaic26-molab-plan`, pinned revision
`cfa153b84bbe89965a6dafc85112d28eb7360e29`, into
`outputs/molab_plan/rework_v3/cfa153b84bbe/`. Each downloaded file's size and remote Git/LFS digest
were checked. The public submission byte-matches `submissions/rework_v3/submission.jsonl`:
SHA256 `a08744c8e8425868509cafccb041a10c2e7b769bf257e5e73bc9c02fb742c43a`.

Public: **820 attempted / 180 abstained**. The reported PA implies **706 correct / 114 wrong**, precision
**86.10%**; these are inferred totals, not public-gold scoring. Relative to v2, 80 abstentions become attempts,
11 attempts become abstentions, and 41 retained attempts change their JSON answer; 867 objects are unchanged.
The score/counts imply +64 correct and +5 wrong overall. Per-question correctness remains unknown.

Fresh DEV records reproduce the saved summary with the official scorer: **1567 correct / 24 wrong /
306 abstained of 1897**, PA **0.81338956**, coverage **83.87%**, answered precision **98.49%**.
The 306 abstentions comprise 188 recorded abstentions and **118 missing current records, all `biz_128`**.
The append-only log contains 5573 rows: 1897 unversioned, 1897 version `4:11`, and 1779 current version `6:15`.
Only current run `41115aacd5135d1272bfe0075f1f9ee1c93ebafa66c56e8fbff3f354a83e56d0` was scored.
Its manifest, question hashes, embedded references, signed saved scores and DEV validation agree.

HOLDOUT aggregate only: **688 correct / 27 wrong / 388 abstained of 1103**, PA **0.59927471**, answered
precision **96.22%**, with 118 missing records included as abstentions. Only its summary CSV was pulled;
individual HOLDOUT records were neither downloaded nor diagnosed.

Run settings: Gemma/model and tokenizer revision `43c9d014b231474fa7212dbb48a762566c2b255d`, thinking,
4096-token replies, two repairs, two examples, three samples with early agreement stopping, 32 workers.
The 1779 current DEV records use two samples for 1566 questions and three for 213; recorded completion
tokens total 3,689,688. All 43 implementation-file hashes and the example-pool hash match this checkout.
Source contents also match locally; five archive filenames differ in text encoding and were matched by hash.

All 1000 public logs are present: 820 `agree`, 149 `all_failed`, 31 `no_agreement`.
There are 447 token-cutoff error events across repair/sample traces; events are not unique questions.
Root-cause diagnosis follows below.
Provenance and aggregate checks are saved in `pull_manifest.json` and `analysis_summary.json` under the
pinned local artifact directory; score metadata is beside the local v3 submission.

### Rework v3 diagnostic — no new model run

The [deep diagnostic and next-run priorities](REWORK_V3_DIAGNOSTIC_2026-11-08.md) reproduce two data-path
defects. Monthly names such as `04.2025` are not unioned, affecting all 119 `biz_103` and 118 `biz_128`
DEV questions: **237 of 306 abstentions**. An isolated in-process recognition change restores healthy
semantic builds with 18,133 orders / 45,534 lines and 26,505 orders / 98,507 lines respectively.
Replaying historical successful sample plans yields **223 correct / 2 wrong / 12 abstained** across these
237 questions. This is frozen-plan counterfactual evidence, not a new DEV or public inference score.

The garbled GPU filenames also lose README role bindings despite identical file bytes. Replaying the
source-name change removes delivery roles and catalog groups; all six wrong DEV delivery plans produce
correct answers unchanged on the properly bound local cache. There are 32 item-group-related recorded
abstentions; this is affected scope, not a measured recovery count.

The reconstructed `biz_128` metadata input alone is 34,065 tokens versus the server's 32,768 limit.
The uncaught metadata request exception can remove the business, and DEV evaluation discards its failed
reason map. The saved preparation-time HTTP 400 is consistent with this path, but its response body is
unavailable. `biz_103` input is 24,219 tokens; vLLM clamps requested output to remaining context, so its
input-plus-output sum does not prove rejection. The precision-only gate misses lost preparation coverage.

Public abstentions classify structurally as **115 unexposed relation/operator requests, 50 existing
capability/planning/binding cases, and 15 information-boundary cases**; these counts do not predict gains.
The 447 cutoff events span 153 questions, including 391 events over 122 abstentions; repeated cutoffs
overlap capability gaps. All 24 wrong DEV answers and 188 recorded abstentions were reviewed.
First-valid selection loses 12 net DEV points; two-sample-only agreement loses five versus current voting.
Recommended order: source completeness/binding and visible failures, a source-only DEV rerun, then
separate cutoff/JSON/intent/retrieval experiments and small debt/catalogue/industry capability batches.
Reproducible audits and isolated replays pass; production code, raw inputs and submissions are unchanged.

## Rework v4 — approved implementation and offline verification (2026-11-08)

The owner approved the v3 diagnostic's source, validation, capability and planner work. V4 repairs dotted
monthly sheets and verified filename bindings, bounds metadata requests and persists their failures, and
records preparation/solve failures for every requested question. DEV validation now checks complete
business/question scope and count-derived metrics against the exact configuration and example pool.

The optional tool surface adds recorded catalogue dimensions, dated debt predicates/buckets, invoice
extras, repair/commission/vehicle/warranty relations, phone obligations/instalments/trade-ins/IMEIs,
lot expiry, price events, expense-backed monthly net profit, delivery order cohorts, compatible import
minus sales and multi-hop units. Optional source errors remain scoped. The rule guard still disables
public `unit_price`; `active_days` is restricted to staff/time, and `new_members`/`cash_in` remain unsupported.

Four explicit presets separate the core/source control from extended tools and planner strategies.
Short cutoff recovery, deterministic intent checks and tagged retrieval are opt-in. Structured decoding
and model-based intent extraction remain separate experimental overrides. Gemma4-12B, two-answer
agreement, seeds and repair limits are retained. Controls exclude new selector/argument surfaces and
auxiliary-debt calculations; shared source and ordinary-debt correctness fixes apply to all arms.

Independent reviews prompted fixes for optional-source isolation, metric consistency, receipt/lot
identity, nullable attributes, normalized entity-role ambiguity, recursive JSON leaves, experiment scope,
sample accounting and grouped/time-bound auxiliary queries. Synthetic tests cover these corrections.
The [v4 guide](REWORK_V4.md) records presets, preparation, business-separated comparisons and remaining
GPU checks. Final offline evidence is retained under `outputs/rework_v4/verification/`.

**Final offline verification (2026-11-08, source version 7 / semantic version 24, implementation `b01bf69`).**
The default suite passed **1,055 tests**, with one slow test excluded, in 850.89 s. The explicit slow DEV
oracle passed separately in 28.47 s using prepared semantic caches. Independent whole-branch review approved the final source tree.
Python 3.13 fork deprecation warnings remain visible in the test logs. CLI checks produced 1,000 valid
unique stub abstentions; an unavailable server exited 2 without creating a submission. Notebook, Python
and shell checks passed; the checked entry-point files stayed unchanged through the final source fixes.

Fresh semantic preparation at `1bccaaa` succeeded for **20/20 DEV businesses** and **13/13 existing public businesses**.
Requesting all 14 public businesses reports only missing `dev_004` as failed. The live all-source audit
found no source errors and no base-capability errors: across 182 family/business instances, 23 are
available, 6 empty and 153 absent. Five field-level errors remain scoped to lot costs, missing return
dates and unknown repair-warranty notes. Recorded duplicate-lot prices without a proven unit basis
remain a conservative value-query limitation, even when another representation has a converted cost.

The final audit also caught and fixed ingestion-owned compound file/sheet provenance, unused canonical
auxiliary dates and declared ordinal debt references. Those corrections reuse recorded facts and retain
event identities. Two quadratic adjustment passes were replaced with indexed processing. A paired
1,000-header reconciliation benchmark changed from 14.39 s to 0.007 s with identical output. A compact
capability-projection snapshot reduced one real no-example prompt from 2,544,488 to 16,158 characters; full row
provenance stays in the cache. These local stage measurements do not establish target-GPU throughput.

The initial full-population saved-plan replay exposed a compatibility gap: stricter argument validation
rejected 18 previously correct average-import-price questions carrying a native-unit annotation and one
stock question carrying a base-unit annotation. V3 had ignored those annotations. The final compiler
accepts them only with recorded unit proofs, retaining its calculations, filters, availability behavior
and original mixed-unit guard. Runtime, core JSON and extended JSON validation agree; unknown or
incompatible units remain errors. Semantic source files are unchanged from the audited version 24.

The final successful-only replay retained the exact historical run identity, full requested **N=1,897**
and all **3,771 actual saved sample slots**. Historical **1,567C / 24W / 306A** becomes
**1,573C / 18W / 306A**: PA **0.8133895625 → 0.8197153400**, precision
**0.9849151477 → 0.9886863608**, and **+12 net points**. Transitions are 1,567 C→C, six W→C,
18 W→W and 306 A→A; none of the previously correct answers regress. The 19 compatibility
regressions in the first replay are resolved. Preparation and execution report no failures. Of 3,771
slots, 3,217 execute and answer, 553 historically unsuccessful samples remain skipped and one
incompatible debt-argument plan fails validation. Historical voting reproduces exactly; failed-sample
recovery and invented third samples contribute nothing. The source implementation stayed unchanged
during replay.

The executed-question intersection has N=1,604 and PA 0.9619700748 → 0.9694513716; the full requested
population above is the headline comparison. The final actual candidate pool has 1,604 measured
questions, 1,585 with a correct candidate and 12 selector regrets. The 119 historical preparation-failure
questions without saved plans and 118 missing historical records stay abstentions. Diagnostic rows
make the replay file complete but do not turn those missing predictions into answers. Fresh inference
is required to test the source repairs, new tools and planner options on these questions.

Input identity has one disclosed caveat: five historical source paths use reversible mojibake filenames
where the current paths use Unicode; all five pairs have identical SHA256 content, and the other 88
source paths/hashes match. `sources_match_historical` remains false. The audit retains those mappings;
no source files were renamed or modified by this implementation. Replay summaries, details and
independent audits are preserved in `outputs/rework_v4/verification/`.

At this offline checkpoint, the best reported public PA was **0.59200 from v3**. No new end-to-end
inference, target-GPU throughput or full-schema server compatibility result was claimed. Historical-plan
replay is explicitly counterfactual. The local public bundle lacked `dev_004`; preparation reported that
boundary rather than manufacturing data. Historical submissions and raw source inputs were preserved.

## Rework v4 — completed GPU comparison and public PA 0.66100 (2026-11-09)

The owner reported **public PA 0.66100** for `submissions/rework_v4/submission.jsonl`, an absolute
gain of **0.06900** over v3's 0.59200. This file uses the **`tools` preset**, selected from four completed
DEV arms; the combined `v4` preset was not selected. Public gold is unavailable, so the leaderboard
score is recorded as owner reported and public correct/wrong counts are not presented as measured.

| Preset | Correct | Wrong | Abstained | DEV PA | Pinned HF revision |
|---|---:|---:|---:|---:|---|
| `source-only` | 1,835 | 18 | 44 | 0.95783 | `8550b9ba6c3e085fbc2ac487799e7761f4dd3c4a` |
| **`tools`** | **1,851** | **15** | **31** | **0.96784** | `f95d303e824ee5720e647fcb36e6fdf4d5ff4dda` |
| `planner` | 1,835 | 19 | 43 | 0.95730 | `74631e2cfbd657366e272e7fbc3005aaf4f3f3cc` |
| Combined `v4` | 1,836 | 19 | 42 | 0.95783 | `fe20c4be9db1c5de856ddd431b25854d5c0e1419` |

Repos are `pineapplechoco/zaic26-molab-plan` for source-only and
`pineapplechoco/zaic26-molab-plan-v4-{tools,planner,v4}` for the other arms. The combined arm's repo
therefore ends in `-v4-v4`. Each arm has 1,897/1,897 questions and 20/20 prepared DEV businesses,
with no missing records or preparation/solve failures. Full identity/config gates pass: all 93 source
hashes, 50 implementation hashes and recorded model/example/runtime identities match across arms;
only treatment configuration changes. Installed serving versions were captured separately on the pod.

Tools gains 19 net DEV points over source-only. Planner alone loses one; combined v4 loses 19 versus
tools. The latter creates 23 previously correct regressions, of which 18 retain a correct actual
candidate, and raises selector regret from 14 to 24. Cutoff events change 83→86 and mean question
latency 55.13→54.81 seconds. These bundled comparisons do not isolate the effect of each planner
option or establish a business-held-out treatment effect.

Selection used full DEV PA, then precision and simpler preset, without per-question stitching. The
selected tools arm completed aggregate HOLDOUT confirmation: **N=1,103, 955 correct / 56 wrong /
92 abstained, PA 0.81505, precision 0.94461**, with all 10 businesses prepared and no infrastructure
failures. Only aggregate HOLDOUT summaries were inspected and uploaded; question records remain
local to the pod. The gap from DEV remains substantial, and no paired HOLDOUT control was run.

Public inference used a fresh official bundle containing all 14 business folders, including `dev_004`.
It completed 1,000 unique IDs without preparation/solve failures: **883 attempted / 117 abstained**,
compared with v3's 820 attempted / 180 abstained. Coverage rises 82.0%→88.3% and abstentions fall
by 63. Public gold and per-question correctness remain unavailable; the public score gain cannot be
attributed separately to source completeness, tools or other shared corrections.

Submission SHA256: `566afe1f64a59500a4dcd6f76284a66cc842ca0618751f06975a36041929315c`.
Downloaded records/manifests and submission bytes match pinned HF sizes and Git/LFS digests. The
independent final artifact audit passed 17 checks. All 1,000 public logs and resumable public records
are backed up in the private tools repo; HOLDOUT backups contain aggregates only. Four-arm paired
reports, identity evidence and final verification are backed up under `completed_study_review/` in
that repo. Historical submitted JSONL files remain unchanged.

## Molab experiment workflow (2026-11-09)

Future runs use the [versioned notebook and study runner](MOLAB_EXPERIMENTS.md), with a
`tools` DEV-only default, small fixed DEV cohorts, isolated named arms, explicit source
branch/commit selection and a reusable model server. Private HF checkpoints run during
inference and include recoverable source snapshots; exact identities restore DEV/public
progress on a fresh pod. Full DEV and optional aggregate HOLDOUT gates precede public work.

The selected regression suite passed 165 tests, notebook lifecycle/bootstrap checks passed
27 tests, and marimo graph/CLI checks passed. An actual Molab-to-private-HF upload and
fresh restore passed without inference. Independent review approved the workflow.
These changes preserve inference code and the submitted v4 bytes; they establish no new score.

## Public answer reference — reported maximum score (2026-11-10)

The owner reported **“ok it achieved the maximum score”** for
[`submissions/public_test_answers_double_checked/submission.jsonl`](../submissions/public_test_answers_double_checked/submission.jsonl).
This records the maximum public PA as **1.00000**, inferred from that report and the metric's maximum;
no numeric leaderboard receipt, submission ID, attempt number, grading subset or official per-question
answer key was supplied. It is a manually audited answer file, separate from the automated pipeline runs.

The first full source audit answered all 1,000 questions. The independent second pass checked every
answer again: **994 confirmed, six corrected, zero unresolved**. All six corrections remove duplicate
voucher, points-discount or shipping rows within an invoice in `dev_013`. The preserved
[audit summary](../research/public-test-double-check/verification.json),
[six changes](../research/public-test-double-check/changes.jsonl), and
[verification](../research/public-test-double-check/verification.json) retain the evidence.
The successful file contains 1,000 IDs in question order, 31 source-unanswerable entries and no abstentions.
The third pass was stopped after the maximum-score report; it was not completed and made no further changes.

The successful bytes are preserved in the
[versioned evaluation reference](../research/public-test-double-check/reference/answers.jsonl).
SHA256: `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`.
The [machine-readable result](../research/public-test-double-check/leaderboard-result.json) connects these
copies to the original submission and audit. Historical submissions remain unchanged; the older V6
candidate with hash `50fb4f11…` is superseded and does not inherit the later score.

For future predictions, use the [offline reference workflow](DEVELOPER_GUIDE.md#offline-public-reference-evaluation)
with `scripts/evaluate_reference.py --reference research/public-test-double-check/reference/answers.jsonl`.
This consumes no leaderboard submission attempt. `PA_vs_reference` is local agreement with the saved
successful submission; official accepted alias/code sets are unavailable, so review valid alternative
names/codes among differences. Keep the reference outside training, model examples and production retrieval.

## V38 — verified public reference PA 0.900 (2026-11-11)

Fresh inference completed all 1,000 public questions with **925 correct, 25 wrong and 50
abstentions**, giving **PA 0.900** against the owner-provided reference. Independent scoring
reproduced the Molab result, verified every selected journal row against the exported submission,
and confirmed unchanged inputs and zero infrastructure failures. The exact source passed
**3,358 tests**, with one slow test deselected.

The source changes bind sold devices to their reconciled population, count distinct debtors at the
requested cutoff, and resolve counter-sales shares through recorded channels. V38 gained nine net
points over V34's 0.891. The fixed 32-question TRAIN slice scored **0.78125**, with 26 correct,
one wrong and five abstentions. Full TRAIN and the reserved holdout have no fresh V38 score.

The selected [submission](../submissions/pipeline_v38_d3b143c5/submission.jsonl),
[verification](../submissions/pipeline_v38_d3b143c5/verification.json),
[public report](../research/v38-goal/PUBLIC_EVALUATION.md), and
[TRAIN log](../research/v38-goal/TRAIN_EVALUATION.md) preserve the result. This is a repository
evaluation against the successful reference. No new leaderboard upload was made.

## V43 — tested source execution experiment (2026-11-11)

V43 executes complete source-backed requests directly through the normal validator and
query engine, with model planning as the fallback. It adds signed morning/afternoon
comparisons, preserves ordered payment methods, handles nullable source metadata, and
distinguishes wallet payment from a return cause.

The complete source passed **3,460 tests**, with one slow test deselected. A source replay
screened all 1,000 public questions and generated **43** deterministic answers. All 43
matched the reference after execution, preserving the preceding revision's 42 answers.
This corresponds to 17 additional net points on those cases compared with V34. V43 has
no fresh TRAIN or full-public inference score. V38's measured 0.900 submission remains
the selected benchmark result. [Source replay](../research/v43-goal/SOURCE_REPLAY.md)

## V45 example selection — full paired regression (2026-11-15)

Selected V45 remains **0.931 public PA** (948C/17W/35A), with recorded full
TRAIN PA 0.954. The new full paired run uses original source58, R0-238,
configuration29 and the same pinned Gemma weights for both arms. Only example
selection changes. The concurrent lexical control scores **943C/18W/39A,
PA 0.925**; the model selector scores **941C/24W/35A, PA 0.917**. The selector
is rejected. Earlier retrieval-tag improvements did not predict answer gains.
These are local-reference scores; no new official submission was made.

Both 1,000-question arms and the owned service finish successfully. All 123
terminal archive members, source/input identities and actual call traces are
verified before reference grading. The selector adds 916 auxiliary generations
and about 40.9% prompt tokens. The three source-audit matrices cover all 72
cases outside C→C; manual plans and display variants are qualified separately.
See the [report](../research/v45-model-rerank-public-20261115/REPORT.md),
[metrics](../research/v45-model-rerank-public-20261115/SUMMARY.json), and
[archive receipt](../research/v45-model-rerank-public-20261115/HF_COMPLETE.json).

The separate TRAIN20 stock-example pilot scores **19C/0W/1A, PA 0.950 in both
arms** and establishes no teacher gain. The conservative sales-cost proof checks
100 TRAIN questions with zero model/network calls; its sole matching request
remains unknown because raw report-prefix coverage is unproved. Neither changes
the selected release. The objective of public PA 0.95+ remains unmet.
