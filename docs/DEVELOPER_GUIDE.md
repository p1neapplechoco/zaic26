# Developer Guide

Everything needed to pick up this codebase: how it is laid out, how a question flows through the system,
how to run and evaluate it, what is known to be broken, and what to do next.
Results history lives in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md); competition rules in
[COMPETITION_OVERVIEW.md](COMPETITION_OVERVIEW.md), [EVALUATION_METRIC.md](EVALUATION_METRIC.md),
[RULEBOOK_ANALYSIS.md](RULEBOOK_ANALYSIS.md).

---

## 1. Status at a glance (2026-11-11)

- Current source is **V43**, an experimental implementation with **3,460 passing tests** and
  no fresh inference score. It executes complete source contracts directly, binds ordered
  payment comparisons, and preserves signed shift operands. Its source replay produced 43
  answers that matched the reference after execution.
  [V43 verification](../research/v43-goal/SOURCE_REPLAY.md)
- V38 reached **0.900 PA** on all 1,000 public questions against the saved owner reference.
  It produced 925 correct answers, 25 wrong answers and 50 abstentions, with zero infrastructure
  failures. The exact source passed **3,358 tests**. See the
  [evaluation and source release](../research/v38-goal/PUBLIC_EVALUATION.md). Its exact source
  is preserved in commit `a00e4d3` and the frozen archive.
- The matching TRAIN diagnostic scored **0.78125 PA** on the fixed 32-question development
  slice. Full TRAIN and the reserved business holdout have no fresh score for V38.
  [TRAIN evaluation](../research/v38-goal/TRAIN_EVALUATION.md)

- Latest public reference: the owner reported the double-checked submission achieved the maximum
  public score (PA **1.00000**). All 1,000 answers are preserved in a
  [versioned evaluation reference](../research/public-test-double-check/reference/answers.jsonl) and
  [result receipt](../research/public-test-double-check/leaderboard-result.json).
  This manually audited result is separate from automated pipeline scores.
- Current pipeline: `src/plan/`, driven by `notebooks/molab_plan.py`. Gemma produces JSON; deterministic
  templates execute it against normalized DuckDB views. No model-generated SQL/Python or learned gate.
- Historical v3 public score: **0.59200**; 820 attempted and 180 abstained out of 1000.
  This implies 706 correct / 114 wrong, precision 86.10%, from the reported PA; public gold is unavailable.
  V3 artifacts match the local submission byte-for-byte and are pinned at Hub revision `cfa153b84bbe`.
- V3 work repairs monthly source coverage, repeated order numbering, repair-ticket semantics,
  missing-cost handling, zero-fill and run identity; adds bounded comparison, delivery and train-price tools.
  Fresh DEV PA is **0.81339**, answered precision **98.49%**; all 118 `biz_128` questions lack current records.
  HOLDOUT aggregate PA is **0.59927**; target-hardware startup/timing remain pending.
- Historical v3 diagnostic: dotted monthly sheets affect 237 DEV questions; filename encoding loses group and
  delivery roles. Isolated replays restore execution; fresh inference after fixes is still required.
- Rework v4 implements the approved source fixes, complete failure validation and optional tool/planner
  treatments. [V4 configuration and experiments](REWORK_V4.md) explains the default source-only control,
  preparation-only checks and discovery-only example pools. The selected `tools` arm scored
  **0.66100** publicly (owner reported), DEV PA **0.96784**, and aggregate HOLDOUT PA **0.81505**;
  see [the completed v4 experiment](EXPERIMENT_LOG.md#rework-v4--completed-gpu-comparison-and-public-pa-066100-2026-11-09).
- Read [the v3 diagnostic and priorities](REWORK_V3_DIAGNOSTIC_2026-11-08.md),
  [abstention tools and remaining views](REWORK_V3_ABSTENTION_TOOLS.md), and the
  [v4 implementation plan](superpowers/plans/2026-11-08-rework-v4.md).
- Sections describing the free-form agent, encoder, learned gates and LoRA below are historical workflows;
  they do not describe the current structured pipeline.

---

## 2. Setup

### Structured-plan reruns

[`notebooks/molab_plan.py`](../notebooks/molab_plan.py) runs the fixed plan-to-SQL pipeline. Its DEV/HOLDOUT
stages **only evaluate**: they do not train weights, modify the example pool, or fit a gate. Running them cannot
directly improve public predictions. Use DEV to detect regressions and HOLDOUT only for aggregate confirmation;
do not tune against individual HOLDOUT or public questions.

After ingestion changes, replay saved DEV plans against rebuilt data as an executor regression check.
This needs no model inference, but does not test how new business profiles change the model's plans.
A fresh DEV inference run checks end-to-end behavior. Public execution in the notebook requires the current
DEV identity and answered precision ≥0.90. `RUN_DEV=0` only reuses a matching validated run;
changed source, question, code, examples, model or sampling settings require another DEV run. HOLDOUT is
aggregate confirmation; do not inspect or publish its question-level traces.

Source and semantic caches have versioned fingerprints. Production records also carry a `run_id` and question
fingerprint. The adjacent `*.run.json` manifest hashes source contents, questions, rulebook/calendar, code,
examples, model service identity, local weight/tokenizer files when available, runtime and sampling settings.
Resume retains old records but regenerates incompatible questions. The primary notebook resolves weight and
tokenizer commit SHAs, passes them to vLLM, and includes both in the served alias. For an externally managed
remote service, pin and set `MODEL_REVISION` and `TOKENIZER_REVISION`; standard service metadata cannot
independently establish an undisclosed weight revision. The historical training notebook does not provide
the primary notebook's complete model-revision guarantees.
The model service is checked before data preparation so a missing service cannot silently become a completed
all-abstain run. `predict.sh` uses the structured launcher; `MODEL_PATH` enables owned offline vLLM startup.

Partitioned exports are merged by source-file family, sheet and schema, regardless of whether one workbook
also contains catalog sheets. Unmerged competing sales/header tables fail the semantic coverage check instead
of silently selecting one. Monthly README filename templates and common CamelCase/snake_case POS columns
are resolved before metadata fallback. Normalization failures print their health-check details.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # uv also works
.venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest -m slow tests/test_plan_oracle.py -q
```

- Always use `.venv/bin/python`; the system Python lacks pandas.
- Data: `data/train/` (30 businesses, 3000 Q&A with `answers.jsonl`) and `data/public_test/` (14 businesses,
  1000 questions; all 14 source directories are now restored). Public `answers.jsonl` is the saved
  successful submission, not an organizer-released answer key. Archive URLs are in `notebooks/molab_train_infer.py`.
- Local GPU is an RTX 3050 (4 GB): enough for the encoder and tiny-model tests, not for Gemma. Real runs happen
  on **molab** (RTX Pro 6000, 96 GB).
- Disk is ~90% full: avoid pulling full model weights locally. `outputs/` is gitignored and holds large artifacts.
- Use the active shell's quoting rules; the current development session uses **bash**.
  `/tmp` can be wiped on reboot, so keep scratch scripts under `outputs/` (gitignored) or `scripts/`.

### Offline public reference evaluation

From the repository root:

```bash
sha256sum -c research/public-test-double-check/reference/answers.sha256
.venv/bin/python scripts/evaluate_reference.py \
    --pred outputs/new_submission.jsonl \
    --reference research/public-test-double-check/reference/answers.jsonl \
    --out outputs/public-reference-comparison.json
```

The comparator reports matching, differing and abstained answers plus `PA_vs_reference`, rejects
duplicate/unknown IDs, and makes no network request. It does not certify submission coverage or
format: missing predictions count as abstentions. The reference contains all 1,000 question IDs in
dataset order, with 31 source-unanswerable entries and no abstentions. It lacks official accepted
alias/code sets, so inspect alternative valid names/codes among differences.

Official dataset files are supplied locally. The versioned evaluation reference and selected
submission files are included explicitly in Git. The checksum command verifies the committed copy.

Keep these public references outside training, model examples and production retrieval.
See [evaluation semantics](EVALUATION_METRIC.md#5-offline-public-reference) and the
[recorded result](../research/public-test-double-check/leaderboard-result.json).

---

## 3. Repository map

```
src/
  evaluator.py            official PA scorer (strict rulebook §9 formats, list/table aliases)
  normalizer/
    vn_text.py            Vietnamese text utils, synthetic noise, LabelSpace
    encoder_normalizer.py XLM-R token-classification normalizer (train / infer)
    fuzzy_normalizer.py   model-free normalizer + EntityMatcher + LogisticCalibrator
  legacy/
    baseline.py           historical all-abstain placeholder
    data_loader.py        loader used by baseline.py and scripts/eda.py
  plan/
    schema.py, dsl.md      bounded plan shape and capability contract
    semantic.py, roles.py normalized views and structural health checks
    compiler.py, engine.py fixed SQL templates and deterministic comparisons
    prompt.py, examples.py profiles and cross-business few-shot retrieval
    pipeline.py, vote.py   seeded planning/repair and two-of-three agreement
    submit.py, eval.py     inference, strict resume, evaluation and export
    run_identity.py        content fingerprints and DEV validation
    launch.py             optional offline local-weight vLLM lifecycle
  agent/
    canonical.py          non-destructive cleaning of messy tables (dates, numbers, rows, orders, status)
    data_layer.py         per-business DuckDB build (CSV/XLSX/SQLite + calendar), schema profile
    sandbox.py            read-only SQL (in-process) and Python (subprocess) execution with limits
    grounding.py          accent-insensitive entity matching against column values; answer snapping
    llm.py                OpenAI-compatible client for vLLM, thinking on/off, reasoning stripping
    loop.py               prompts, action parser, bounded agent episode
    answers.py            coerce model output into one valid answer format per type
    question_encoder.py   load encoder (local or HF), normalize questions, confidence features
    runner.py             Pipeline, resumable run_arm, abstain gates (rules + logistic), metrics, submission
    sft.py                trajectories -> LoRA SFT (resumable) -> merged weights for vLLM
notebooks/
  molab_plan.py           CURRENT: structured plans, DEV validation, aggregate HOLDOUT, public
  molab_train_infer.py    historical agent training + evaluation + inference
  molab_lora_eval.py      evaluate a trained LoRA (DEV, CAL, gates, public) from the same HF repo (marimo)
  kaggle_finetune_encoder.ipynb   encoder training (Kaggle)
  legacy/                 molab_agent_pipeline.py (run 1), test_encoder_normalizer.ipynb, colab_setup_and_finetune.ipynb
scripts/
  evaluate.py             score a submission against answers.jsonl
  eda.py, build_fuzzy_normalizer.py
  diagnostics/pub2_*.py   run-2 public diagnosis (see EXPERIMENT_LOG)
tests/                    unit + offline end-to-end tests (scripted LLM, tiny LoRA)
submissions/<name>/       submitted public files (+ submission_info.json for run 2)
outputs/ (gitignored)     molab_runs/ (pulled HF mirror), diag/, diag_cache/, encoder artifacts
```

---

## 4. Ground rules (do not break these)

1. **Split by business, never by question.** Test businesses are unseen; question-level splits overstate scores.
2. **Never train or tune on public/private test data.** The saved public answers are a manually audited,
   successful submission. Use them for one-off offline checks and diagnosis, not training, model examples,
   production retrieval or threshold tuning.
3. **Raw data is never overwritten.** Cleaning adds columns (`<col>__date`, `_status`, ...) and flags rows; the
   only in-place edits are rulebook §8 fill-down (flagged `_filled`) and whitespace trimming.
4. **Format strictness matters.** A number sent as a string, or `1` for `true`, is wrong (rulebook §9). Use
   `src/evaluator.py` for all local scoring.
5. **Determinism.** The organizers re-run the container and require |ΔPA| ≤ 0.03. Current structured samples
   use seeds `crc32(question_id|sample_index)` with configured temperature (default 0.6). Two agreeing valid
   answers stop a three-sample run; disagreement uses the third sample and the existing agreement rule.
6. **Limits.** ≤ 15B total parameters across all models at inference, weights released before 2026-10-01,
   offline (`--network none`), 6 h wall clock on 2 × RTX 5090 (32 GB each).

---

## 5. How a question is answered

The current path is `data_layer/canonical → semantic views + name index → profile/examples → Gemma JSON
→ schema/rule validation → fixed SQL/comparisons → typed answer → agreement`. The prompt separates
rule-enabled capabilities from fields actually recorded by the business. Repair preserves the requested
measure, entity role, unit, period and answer shape. Missing implementations abstain; missing recorded
information may yield a validated `unanswerable` answer. The following diagram and episode description
document the historical free-form agent only.

```mermaid
flowchart LR
    Q[question + as_of_date] --> E[question_encoder\nnormalize + confidence]
    Q --> G[grounding\nentity matches]
    D[(business files)] --> C[data_layer + canonical\nDuckDB, cleaned columns, profile]
    E --> P[loop: system + user prompt]
    G --> P
    C --> P
    P --> L{{LLM via vLLM}}
    L -->|ACTION run_sql / run_python / profile_schema| S[sandbox] --> L
    L -->|ACTION final_answer| A[answers.coerce_answer] --> R[runner: 2 samples,\nfeatures, snapping]
    R --> GATE[abstain gate] --> OUT[submission.jsonl]
```

1. **Data layer** (once per business, cached on disk): every CSV, every XLSX sheet and every SQLite table becomes
   a DuckDB table; split monthly files with the same layout are unioned (`_source`); `calendar` holds the lunar
   calendar. `canonical.canonicalize` annotates each table and writes a report into `<biz>.meta.json`;
   `schema_profile` renders tables, column stats, sample rows and **cleaning notes** for the prompt.
2. **Prompt** (`loop.system_prompt`): protocol + answer formats + working rules + full rulebook + business README
   + profile (~15k tokens; vLLM runs with `max_model_len 65536`). The user prompt adds `as_of_date`, resolved
   relative periods (today, this week, ...), raw and/or normalized question, and entity matches.
3. **Episode** (`loop.run_episode`): one action per reply in a fixed text format:
   ```
   [THOUGHT: one sentence]          # only in the `thought` arm
   ACTION: run_sql | run_python | profile_schema | final_answer
   ```sql
   SELECT ...
   ```
   ACTION: final_answer
   TYPE: number
   VALUE: 4820000
   ```
   Defaults: 10 turns, 3 consecutive repairs, 1024 tokens (6144 with full thinking). Observations are truncated
   (50 rows, 4000 chars). Every message is kept verbatim in the record; the system prompt is stored once under
   `prompts/system_<sha>.txt` and referenced by hash.
4. **Answer typing** (`answers.coerce_answer`): numbers to int/2-decimals, `YYYY-MM-DD`/`YYYY-MM` dates,
   JSON booleans, non-empty lists/tables; invalid output triggers a repair turn.
5. **Samples**: `n_samples=2` (greedy + temperature 0.7); disagreement is a gate feature. String answers are
   snapped to the exact catalog spelling when they differ only by accents/case.
6. **Gate** (`runner.gate`): either hand rules (`DEFAULT_GATE`, `tune_gate` grid) or a logistic calibrator
   (`fit_calibrator`) over ~30 features: disagreement, encoder confidence, zero answer, raw-messy-column use,
   ignored row flags, tool errors, turns, tokens, answer type, question category. Exec failures always abstain.

---

## 6. Module reference

### `src/agent/canonical.py`
- `canonicalize(df, source) -> (df, report)` adds, only when evidence supports it:
  `<col>__date` (ISO, d/m/y, d/m + year from sheet/file name, `d thg m yyyy`, Excel serial only for date-named
  columns), `<col>__num` / `<col>__unit` (`10,000.0000`, `40.000đ`, `20tr239`, `500k`, `2 viên`),
  `<datecol>__order` (first-line date when an order's lines disagree), `_row_kind` (data/subtotal/note/header),
  `_dup` (exact repeat of a line of the same order), `_filled` (fill-down of blank order fields), `_status`
  (completed/cancelled/returned/shipping/unknown).
- Thresholds: a canonical column needs ≥ 80% parse coverage (`MIN_COVERAGE`); < 98% is reported UNRELIABLE.
- Status keywords live in `STATUS_RULES` (order matters: returned before cancelled before shipping before
  completed). `Không giao được` = cancelled (confirmed on train gold); `Khách trả`, `chưa giao` stay unknown.
- **Known gap:** `_id_column` requires a space-separated name hint (`ma don`, `ma hoa don`, `bill`, ...), so
  `MaHoaDon` and `HĐ` are missed (see roadmap R2).
- Tests: `tests/test_canonical.py` (synthetic tables only).

### `src/agent/data_layer.py`
- `prepare_split(split_dir, cache_dir, business_ids=None, workers=4)` builds `<biz>.duckdb`, `.meta.json`,
  `.profile.md`. Rebuilds automatically when files or `CACHE_VERSION` change — **bump `CACHE_VERSION` whenever
  loading or canonicalization logic changes**.
- `connect_ro` opens read-only with external access disabled; every connection must use `READ_CONFIG`.

### `src/agent/sandbox.py`
SQL runs in-process (interrupt on timeout, 30 s); Python runs in an isolated subprocess (`-I`, rlimit 3 GB,
CPU timeout) with `sql()`, `con`, `pd`, `np` predefined. Both are read-only.

### `src/agent/llm.py`
`LLMClient.chat(..., thinking=bool)` sends `chat_template_kwargs.enable_thinking`; with thinking it also sends
`skip_special_tokens=False` so vLLM's `gemma4` reasoning parser can split reasoning from content.

### `src/agent/runner.py`
- `Pipeline(split_dir, db_paths, llm, prompt_dir).solve(q, cfg, enc, n_samples, temperature2)` → record.
- `run_arm(pipe, name, cfg, questions, enc, out_path, gold=..., on_progress=...)` is **resumable**: skips IDs
  already in `out_path`, tolerates a truncated last line.
- Metrics: `scored(records, rules)` → per-question frame; `summarize(df, by=...)` → PA / coverage / precision.
- Gates: `DEFAULT_GATE`, `gate_grid`, `tune_gate` (in-sample + leave-one-business-out PA), `calib_features`,
  `fit_calibrator` (threshold picked on leave-one-business-out predictions).
- `question_category` is a keyword heuristic (the data has no question-type field).

### `src/agent/sft.py`
- `sft_examples(records, prompt_dir)` keeps samples whose answer matches gold, restores the system prompt.
- `train_lora(model_id, examples, out_dir, ...)` – LoRA on attention/MLP projections, loss on assistant tokens
  only, resumable from `out_dir/checkpoint` with an `on_checkpoint` hook (used for Hub sync).
- `merge_lora` – merged bf16 weights + base tokenizer/processor files for vLLM.
- `tokenize_turns` makes one example per assistant turn: the exact inference prompt
  (`apply_chat_template(messages[:i], add_generation_prompt=True)`, Gemma 4's empty thought block included) followed
  by the reply + end-of-turn token, which are the only trained tokens. v1 (`runs/lora/`) was trained with labels
  offset by that block; the notebook now writes `lora_v2`.

### Other
- `metadata.py` – structured business metadata. `build_metadata(biz, db, readme, llm, out_path)` asks Gemma (full
  thinking) to fill a fixed JSON template (industry, what is recorded, table roles, order key, status source and
  values, measures, time, dimensions, legends/aliases/unit tables, joins) from the README, the profile and computed
  value overlaps; `validate` drops every `table.column` that does not exist; `verify` checks each claim with a query
  (key groups lines, status values occur, measures numeric, legend covers the sales column, joins match, duplicate
  lines); `entity_links` maps names to how they are written in the sales table (+ category, aliases, units).
  `AgentConfig(metadata=True)` adds the card to the system prompt and matched links to the user prompt; with it off
  the prompts are unchanged.
- `question_encoder.load_encoder(model_dir, hf_repo)` → `EncoderNormalizer`; `encode_questions` caches results.
- `grounding.Grounder.from_db` indexes low-cardinality text columns; `find` needs ≥ 75% coverage of the name's
  non-numeric tokens; `snap` fixes accents only when exactly one catalog value matches.

---

## 7. Run records (JSONL, one per question)

Key fields of each record written by `run_arm`:

```
id, business_id, as_of_date, question, question_normalized, category,
encoder {normalized, min_conf, n_changed, ms}, entities [...],
prediction {type, answer|reason}, status (answered | exec_failure | invalid_answer | max_turns | llm_error),
features {exec_failure, invalid, empty_result, disagree, enc_min_conf, zero_answer,
          raw_messy_used, flags_ignored, unreliable_used},
samples [ {answer, status, n_turns, llm_time_s, completion_tokens, temperature,
           messages [system content_ref + verbatim turns], steps [reply, parsed action, observation], snaps} ],
latency_s, arm, config, gold (train only), correct (+1 / -1 / 0, ungated)
```

Reload with `runner.read_jsonl`, re-score any gate offline with `scored(records, rules)` — no model calls needed
to evaluate new gate rules.

---

## 8. Workflows

### Main experiment run (molab)
`notebooks/molab_train_infer.py` runs top to bottom with no interaction:

| stage | businesses | output (under `runs/`, mirrored to HF) |
|---|---|---|
| 1 encoder training | SFT + CAL | `encoder/` |
| 1b business metadata (only when an arm uses it) | DEV / CAL / public | `metadata/<split>/<biz>.json` |
| 2 base model: DEV arms, CAL, SFT collection | DEV / CAL / SFT | `agent/base/...` |
| 3 LoRA training + merge | SFT trajectories | `lora/adapter`, merged weights in `local/` |
| 4 LoRA model on CAL and DEV | CAL / DEV | `agent/lora/...` |
| 5 gates fit on CAL, compared on DEV | | `reports/gates.json` |
| 6 public inference with the best (model, gate) | public | `results/public_submission.jsonl` |

- Paste `GH_TOKEN` (repo read) and `HF_TOKEN` (**write**) into the setup cell, or set them as env vars.
  Never commit them.
- Progress is mirrored to the private repo `pineapplechoco/zaic26-molab-outputs` every ~5 min and after each
  stage; rerunning after a timeout restores it and skips finished stages (`runs/stages.json`). To redo a stage,
  delete its key from `stages.json` (and its output files) in the HF repo.
- Env knobs: `ARMS`, `SUBMIT_ARMS` (submission candidates, default `base,full_thinking`; full thinking runs 1 sample;
  `meta` / `full_thinking_meta` add the business metadata), `DEV_LIMIT`, `SFT_LIMIT` (questions per business for quick runs), `WORKERS`,
  `RUN_PUBLIC`, `SKIP_LORA`, `OUTPUT_REPO`, `DEV_BIZ`, `CAL_BIZ`, `MODEL_ID`.
- vLLM is started by the notebook with `VLLM_USE_FLASHINFER_SAMPLER=0` (FlashInfer JIT fails on molab).

### LoRA evaluation (molab)
`notebooks/molab_lora_eval.py` restores only the adapter, cached normalizations and DEV/CAL records, merges
the adapter, finishes the DEV run, runs CAL (stage `<LORA_NAME>_runs`, shared with the main notebook), compares
gates against base and full thinking, then answers public with the best LoRA gate →
`results/<LORA_NAME>/public_submission.jsonl` (+ wall time in `submission_info.json`). Env: `LORA_NAME`
(default `lora_v2`), `WORKERS` (default 64), `RUN_PUBLIC`.

### Pull results locally
```bash
.venv/bin/python -c "from huggingface_hub import snapshot_download as s; s('pineapplechoco/zaic26-molab-outputs', local_dir='outputs/molab_runs', ignore_patterns=['lora/checkpoint/*'])"
```

### Local dry run without a GPU model
Start a fake OpenAI-compatible server (see `tests/test_agent.py::ScriptedLLM` for the reply pattern) on port
8000; the notebook reuses any healthy server on that port. Use `DEV_LIMIT=3 RUN_PUBLIC=0`.

### Diagnose a submission
1. Count: `correct = (answered + PA·1000) / 2`.
2. `scripts/diagnostics/pub2_overview.py` (DEV vs public flags, coverage by business, gate calibration),
   `pub2_mix.py` (question-mix vs within-category degradation), `pub2_ref.py` (reference answers for common
   families from canonical columns), `pub2_classify.py` (miss causes from SQL), `pub2_structure.py` /
   `pub2_train_structure.py` (line-only businesses), `pub2_ids.py` (order-id detection).
   They read `outputs/molab_runs/` and `submissions/baseline_data_preparation/`; adjust paths for new runs.

---

## 9. Known issues and gotchas

| issue | impact | where |
|---|---|---|
| agent counts lines instead of orders, filters status per line | cancel counts ×1.7–3.7, revenue misses | prompt / data layer (R1) |
| `_id_column` misses `MaHoaDon`, `HĐ` | no `_dup`/fill/order dates for those tables | `canonical.py` (R2) |
| DEV has 3/10 line-only businesses vs 9/13 public | DEV precision 76% vs public 56% | split choice (R3) |
| selection ignored thinking modes | fixed: stage 5 selects over `SUBMIT_ARMS`; runtime projection still open | notebook stage 5 (R4) |
| LoRA label offset (empty thought block) | fixed in `sft.tokenize_turns`; v1 adapter still buggy, retrain as `lora_v2` | `sft.py` (R5) |
| `predict.sh` runs the all-abstain baseline | no valid offline submission package yet | (R6) |
| `question_category` is keywords only | breakdown categories are approximate | `runner.py` |
| encoder trained on businesses that may become DEV | normalized-question ablation optimistic | retrain on new split |
| molab ignores PEP 723 header; vLLM CLI not on PATH | handled by install cell and `python -m vllm...` | notebooks |

---

## 10. Roadmap

Priority order; each item lists the acceptance check.

**R1. Order-level views.** In the data layer, build per business an `orders` view (one row per order: id, order
date, canonical status, revenue = sum of non-dup data lines, plus order-level fields) and an `order_lines` view,
when an order id + date + amount can be identified (README role descriptions help: "mã đơn", "ngày bán",
"thành tiền sau giảm", "trạng thái đơn"). Point the working rules at them ("count orders on `orders`").
*Check:* generic SQL on the views reproduces train gold for revenue / order counts / cancel counts / cancel rate
on all line-only train businesses (target ≥ 95%, like the 172/181 canonical check).

**R2. Order-id detection.** Accept CamelCase/ASCII names (`MaHoaDon`, `SoCT`), abbreviations (`HĐ`, `Mã HĐ`),
and README role hints; fall back to value evidence (code pattern + repeats). Bump `CACHE_VERSION`.
*Check:* order id found for every train business with sales data (re-run `pub2_train_structure.py`, `pub2_ids.py`).

**R3. Representative splits.** Rebuild DEV/CAL so ~2/3 are line-only businesses (13 line-only candidates in
train: biz_101, 102, 103, 104, 105, 107, 112, 113, 114, 125, 126, 130 — re-check after R2). Retrain the encoder
on the new non-DEV businesses.
*Check:* DEV structure mix close to public (9/13 line-only); report PA by structure type.

**R4. Joint selection over thinking modes.** Run CAL for `thought` and `full_thinking` too; select over
(model × thinking mode × gate) fit on CAL, scored on DEV; record seconds/question and project the 6 h budget
on 2 × RTX 5090 (consider `n_samples=1` for full thinking, tensor-parallel 2 or one server per GPU).
*Check:* selected config's projected private runtime < 5 h with margin.

**R5. Fix LoRA data.** Build one example per assistant turn: prefix = `apply_chat_template(messages[:i],
add_generation_prompt=True)` (exactly what inference sees, empty thought block included), target = that turn's
content + end-of-turn token. Add a test using the real Gemma 4 tokenizer (cached locally). Retrain only after
R1–R4 so trajectories reflect the improved data layer.
*Check:* LoRA DEV parse failures ≈ base; PA ≥ base under the same gate.

**R6. Offline submission package.** Replace `src/legacy/baseline.py` in `predict.sh` with an offline runner: bundle
Gemma (or merged weights) + encoder in the image, start vLLM locally (no network, no HF downloads, `HF_HUB_OFFLINE=1`),
build DuckDB caches from `/data`, run the selected config + gate weights from `reports/gates.json`, write
`/result/submission.jsonl` and per-question logs to `/result/logs/`. Verify reproducibility by running twice.
*Check:* `docker run --network none` on public data reproduces the notebook's public file within 0.03 PA.

**R7. Smaller wins.** Answer-format rules (money rounded to đồng, "ngày nào" → `date`, "tháng nào" →
`YYYY-MM`); slang lexicon in the prompt ("o đờ" = order); revisit the logistic gate features once R1–R4 change
the error profile; promote `scripts/diagnostics` to path-configurable tools.
