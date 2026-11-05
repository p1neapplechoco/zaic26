# Structured text-to-SQL pipeline (replaces the ReAct agent)

Date: 2026-11-05. Deadline for the frozen Docker solution: 2026-11-16 23:59.

## Intent

Today zaic26 answers with a free-text ReAct loop (`src/agent/loop.py`). The model picks
`run_sql | run_python | profile_schema | final_answer` for up to 10 turns, and regexes parse its
output. Every question in this competition is one analytical lookup over a known business. Nothing
needs open-ended exploration, and ReAct's freedom costs accuracy: canonical columns get skipped,
parsing fails, and the logs are hard to audit. Best public PA is 0.184 (Run 3).

The new pipeline is a fixed sequence with one structured output per stage:

```
question → business context → JSON plan (LLM) → validate → compile to SQL (code) → execute (DuckDB)
        → result checks → typed answer → vote + guards → answer or abstain
```

with a small, capped loop only for repair. This follows the approach of the sibling repo
`../zaic26-datamate` (tag `c6`, public PA 0.760), reimplemented in zaic26 with **DuckDB SQL** where
datamate uses pandas.

## Decisions made by the owner

- The structured pipeline becomes the main path. ReAct stays in `src/agent/` only as a baseline to
  score against.
- **Option B:** reimplement inside zaic26 (new code, zaic26's data layer and model), using datamate as
  the reference. Do not copy datamate's modules wholesale. Do not work in the datamate repo.
- **The LLM never writes SQL.** It writes only the JSON plan. Code compiles the plan to SQL.
  There is no fallback that runs model-written SQL or Python. Evidence: datamate's code-writing fallback
  on the questions its plans could not handle got 15 right and 32 wrong (precision 0.32) and lowered PA
  (`../zaic26-datamate/docs/STATE.md`, `docs/experiments/2026-10-31-holdout/s_c.json`).
- Questions are independent. There are no multi-turn or follow-up conversations (the data has only
  `id, business_id, question, as_of_date`). "Follow-up queries" means extra queries for the same
  question: repair after an error, and optional read-only lookups.
- Anything the plan language cannot express ends as `unsupported` and the question is skipped. Coverage
  grows by adding compiler templates, never by free-form generation.

## Goals

1. Public PA clearly above 0.184 by 2026-11-12, then as close to datamate's 0.760 as time allows.
2. High precision. Scoring is +1 right, −1 wrong, 0 abstain, so skipping beats guessing.
3. Reproducible: same seeds give the same answers, and re-run PA stays within 0.03 (Rule 8).
4. Every question's log shows plan → SQL + params → rows → answer, readable stage by stage.
5. Runs under the competition rules: offline, ≤ 15B total parameters, 2 × RTX 5090, 6 h for the
   private set, `/data` read-only, output to `/result/submission.jsonl` and `/result/logs/`.

## Non-goals

- Multi-turn chat, clarification questions, natural-language explanations in the answer.
- Model-written SQL or Python as an answer path.
- Fine-tuning before the pipeline works end to end. A (question → plan) LoRA is a possible later
  step, gated on DEV.
- Changing the ReAct agent beyond what is needed to keep it runnable as a baseline.

## Anti-goals (failure even if it "works")

- A long, chatty loop: ReAct under another name.
- Fuzzy name guessing. A name that does not match the data exactly (after normalization) is an error,
  not a nearest match.
- Logic keyed on question ids or business ids, hard-coded answers, or training or tuning on public-test
  questions (competition Rules 4 and 6). Public LB is a check, not a tuning target.
- Results that change between runs because of unseeded sampling or nondeterministic SQL ordering.

## Constraints

- Competition rules: see [docs/COMPETITION_OVERVIEW.md](../../COMPETITION_OVERVIEW.md).
- **The private test decides the prize**, and it brings business types not seen in train. Public
  PA is a progress check. HOLDOUT (businesses never used for building or tuning) is the stand-in for
  private, and it gates milestones (see Testing).
- **Rulebooks differ per split.** The public rulebook edits rows that most measures use ("Đơn thuộc
  kỳ nào": orders returned after the period, even after today, stay out of that period's revenue;
  "Đến hết ngày X"; "Giao nhiều đợt"), deletes "Giá bán X ngày D", and adds rows and three
  industries (Mẹ và bé, Sửa xe, phone shops). The private rulebook may differ again. The pipeline
  always reads the rulebook of the split it runs on.
- Model: zaic26 serves `google/gemma-4-12B-it` through vLLM (`src/agent/llm.py`, molab notebooks).
  **Owner decision: Gemma 4 stays the model.** No model comparison is planned. Keep the model name a
  setting only so the serving path does not hard-code it.
- **Text only.** All inputs are text, so only Gemma's language model is used. The vision and audio
  encoders are not loaded, and the declared parameter count is the text model's, under 15B. How this
  is done in vLLM and how it is declared in the README is part of the owner's Docker work.
- **Docker packaging, weights in the image, and GPU / RTX 5090 access are handled by the owner
  later.** This work delivers `predict.sh` calling a runnable `src/plan/submit.py` that works offline
  with a local vLLM endpoint, plus timing and reproducibility numbers from whatever GPU runs are done.
- 11 days. Each stage below has a pass check before the next one starts (see Milestones).

## Architecture

New package `src/plan/`. Existing modules are reused where noted.

| Stage | Reuse | New |
|---|---|---|
| Load and clean data | `src/agent/data_layer.py` (cached DuckDB per business), `src/agent/canonical.py` (`__date`, `__num`, `_status`, `_row_kind`, `_dup`) | — |
| Business context | `metadata.py` (LLM JSON card of column roles, verified by queries), `grounding.py` `Grounder`, `src/normalizer/` | `semantic.py` |
| Plan | `llm.py` `LLMClient.chat(..., seed=)` | `schema.py`, `prompt.py`, `examples.py` |
| Validate | `Grounder` for names | `validate.py`, `periods.py` |
| SQL | — | `compiler.py` |
| Execute | `connect_ro`, the timeout pattern in `sandbox.py` | `execute.py` (parameters in, raw rows out) |
| Answer | `answers.py` `coerce_answer` | `answer.py` (rows → typed value, rounding) |
| Decide | `src/evaluator.py`, the resumable JSONL pattern in `runner.py` | `vote.py`, `guards.py` |
| Run | `runner.run_arm`, notebooks | `pipeline.py` (`solve`), `submit.py` (Docker entry) |

### 1. Semantic layer (`semantic.py`)

The planner and the compiler never see raw tables. They see **standard views** per business, created
in the cached DuckDB at build time, with rulebook filters already applied. Bump `CACHE_VERSION`.

**Column roles.** Each source column maps to a role from a fixed vocabulary, modelled on datamate's
`norm/roles.py`: `order_id, ordered_at, item_id, item_name, qty, qty_base, unit, unit_price, amount,
order_total, order_gross, status, customer_id, customer_name, staff, channel, payment_method, paid,
cost, …`. Resolution order:
1. **Rules:** accent-folded column names and README descriptions (datamate's `DESC_ROLES`,
   `NAME_ROLES`, `CONV_ROLES`). Includes the known gaps (`MaHoaDon`, `HĐ`, `so_hd` as order id).
2. **LLM:** zaic26's existing metadata card (`metadata.py`: JSON template, `table.column` refs validated,
   claims verified with queries) fills only roles the rules left open.

**Views (MVP):** `sales_lines` and `orders`. Rules carried over from datamate and zaic26's canonical
layer:
- data rows only (`_row_kind = 'data'`), duplicates dropped (`NOT _dup`);
- status mapped to completed / cancelled / returned / shipping; "counted" means not cancelled and not
  returned;
- walk-in customers: empty code, or names such as "khách lẻ", "lẻ", "kl";
- non-goods lines (voucher, points, shipping fee) kept out of item revenue, as order extras;
- `qty_base` through unit conversions (table or README text like "1 thùng = 4 bịch");
- order id filled down within an order; invoice-only shops use order gross as revenue.

Later views, in order of question frequency: imports, debt and payments, stock, then
industry-specific views (pharmacy lots, repair tickets, phone instalments, mother & baby extras).

**Health checks** (from datamate): dated orders exist; dates fall inside the calendar range;
revenue > 0; qty × unit_price ≈ amount on ≥ 97% of lines; per-order line sum ≈ order total on ≥ 99%
of orders where both exist. On failure, re-ask the LLM for roles with the failure message, at most 2
times. If checks still fail, mark the business `norm_fail` and skip all its questions.

Output per business: `<biz>.semantic.json` (roles, checks, view list) and a compact **profile**: the
measures and fields this business supports, data date range, and top values per field. The profile is
what the prompt shows.

### 2. Plan language (`schema.py`)

Adopt **datamate's DSL v1** (`../zaic26-datamate/assets/dsl.md`) unchanged in shape, so its stored
plans work as test cases. Copy the document into zaic26 as `src/plan/dsl.md`. The validator follows
datamate's `exec/spec.py`.

```json
{"type": "percent", "measure": "revenue", "args": {},
 "where": [{"field": "item", "op": "eq", "value": "Nghêu hấp sả"}],
 "period": {"kind": "month", "month": "2026-03"},
 "by": null, "pick": null, "having": null,
 "compare": {"kind": "pct_change", "vs": "same_period_last_year"}}
```

- `{"type": "unanswerable", "reason": …}`: the data does not record the information.
- `{"type": "unsupported", "reason": …}`: the plan language cannot express the question, so skip it.
- `{"type": "list", "items": [plan, …]}`: several answers in question order.
- Period kinds, `by`, `pick`, `having`, `compare` kinds, fields and ops are as in `dsl.md`.

The schema exposes only measures the compiler implements **and** the business supports. A measure
without a template is not in the prompt.

**MVP measures** (the most frequent question categories in datamate's DEV taxonomy, `assets/dsl.md`:
revenue 795, share 360, growth 222, customer 188, order count 186, cancel/return 152, average 140,
quantity 123, group 115; categories overlap): `revenue,
order_count, avg_order_value, cancel_rate, status_count, customer_count, qty`, with `compare` kinds
`pct_change, diff, share`.

Next, by frequency: `gross_profit`, debt (`debt_left, debt_added, debt_collected, debt_age`), imports
(`import_total, import_qty, avg_import_price, import_count`), `stock*`, then the industry measures.

**Rules that exist only in some rulebooks** (public-only rows such as "Khách trung thành nhất" →
`active_days`, "Trung bình mỗi ngày thứ X" → `args.per_day`, "Giờ cao điểm", and `unit_price`, which
exists only in train) are built as primitives that are **enabled only when their rule text is in the
current split's rulebook**. This is datamate's 2026-10-30 approach and its `guard.enabled`. A disabled
measure is not in the prompt. These come after the MVP and have no train gold, so they are tested with
unit tests only.

### 3. Prompt (`prompt.py`, `examples.py`)

- **System:** the plan guide (DSL text cut to the enabled measures, one rulebook-based line per
  measure) plus rules. Use relative period kinds and never compute dates. Copy names exactly from the
  candidates. Includes a shorthand dictionary (`dthu`, `hqua`, `T3/2026`; reuse `vn_text.py`). Output
  contract: an optional short reasoning draft, then exactly one fenced `json` block.
- **User:** the business profile; name candidates from `Grounder.find` on raw and normalized
  question; 2 example plans from **other** businesses, chosen by similarity of the question with names
  and numbers masked; the question (raw and normalized) and `as_of_date`.
- **Example pool:** start from datamate's stored train plans (`tests/fixtures/exec_dev_specs.jsonl`,
  207 plans, and the 100 oracle plans in `docs/experiments/2026-10-29-c-oracle/specs.jsonl`). Grow
  it with plans produced on train businesses whose executed answer matches gold. Never use public-test
  questions.
- vLLM JSON-schema guided decoding is optional. Free generation plus strict parse plus validator
  feedback is the baseline, as in datamate.

### 4. Validation (`validate.py`, `periods.py`)

Each failure gives a short error message, which is what the repair loop sends back.
1. JSON parses; the plan matches the schema.
2. It fits this business: the measure and every field exist in its profile; `where` names match the
   data exactly after normalization, then after accent folding (as datamate `_match`). No match or two
   matches is an error.
3. Periods are resolved in code from `as_of_date` and `calendar` (rules as in datamate
   `exec/period.py`: month without year, `this_month` vs previous same-length, quarters, `tet` via
   the lunar calendar). Records dated after `as_of_date` are ignored, **except** an order's
   cancel or return status, which applies even when recorded later (train preamble; public "Đơn thuộc
   kỳ nào"). A period entirely outside the data gives `unanswerable`; partial overlap uses the
   covered part.

### 5. Compile and execute (`compiler.py`, `execute.py`)

- `compile(plan, semantic) → (sql, params)` is deterministic, with one SQL template per measure and
  shared pieces for `where`, period, `by`, `pick` / `having`, and `compare`.
- **Safety:** table and column names come only from the semantic layer's role map, never from plan
  text. Every value from the plan is a `?` parameter. Connections are read-only, external access is off,
  and the timeout uses `con.interrupt`.
- **Determinism:** every ranking has a full `ORDER BY` (value, then code ascending, then name, as
  rulebook §9) so ties never depend on DuckDB's row order.
- SQL returns raw numbers. Rounding happens once in Python: round half up, money to whole đồng, percent
  to 2 dp. Then `coerce_answer`, then name snapping to the most frequent spelling for a code.
- **Result checks:** NULL or empty result; 0 when the period has data; rate outside 0–100; negative
  money. Each is an error for the loop.

### 6. Bounded loop (`pipeline.py`)

- **Repair:** after a validation, execution or result-check error, send the plan and the error back
  and ask for a corrected plan. At most **2** rounds per sample, then that sample is `failed`.
- **Lookups (only if DEV errors show name or period mistakes):** `lookup_values(field, text)`,
  `date_coverage()`, `peek(view, n)`. At most 3 calls per sample, read-only on the views, and none can
  return an answer.
- No other turns. A sample is a plan, up to 2 repairs, and at most 3 lookups.

### 7. Vote and guards (`vote.py`, `guards.py`)

- Samples with fixed seeds per (question, sample index), e.g. `crc32(qid|i)`. Sample 1 at temperature 0
  and samples 2–3 at the sampling temperature, or all sampled as in datamate. This is a setting tuned
  on DEV.
- **Answer only if at least 2 of 3 samples agree** (agreement checked with `src/evaluator.py` in both
  directions). Otherwise skip. Rescue samples 4–7 are a later option.
- **Guards (skip):** business `norm_fail` or partly rejected; a rulebook row the measure depends on
  has a hash that is neither the train version nor a **reviewed compatible version**. This follows
  datamate `guard.py` `COMPATIBLE`: a changed row is reviewed once, the compiler is updated if the
  meaning changed, and its new hash is added to the list. Also skip when the plan says `unanswerable`
  on a business that failed checks. Reviewing the public rulebook's edited rows is part of the
  Nov 10–12 milestone, so the public gate is not blocked by the guard.
- The logistic gate in `runner.py` is not used at first. Its features are still logged.

### 8. Integration and logs

- `src/plan/pipeline.py` exposes `solve(q, cfg, enc, n_samples, temperature2)` returning the same
  record shape as `runner.Pipeline.solve` (`id, prediction, status, features, samples, latency_s, …`).
  `run_arm`, `scored`, `summarize` and the molab notebooks then work with a new arm such as
  `plan_base`.
- `src/plan/submit.py` is the Docker entry with three stages: prepare (DuckDB plus semantic layer),
  plan (vLLM), decide. It writes resumable JSONL, `/result/submission.jsonl` and
  `/result/logs/<id>.json` (question id, answer, elapsed time, every plan, SQL, params, rows, error and
  vote).
- `predict.sh` calls `src/plan/submit.py`. **Day 1:** a stub that skips every question, so the Docker
  path is valid from the start. It currently runs `src.legacy.baseline`.

## Testing and evaluation

- **Unit tests** (`tests/test_plan_*.py`): periods, validator, compiler SQL per measure on small
  fixture databases, rounding, tie order.
- **Oracle test (most important, CPU only):** run datamate's 207 + 100 hand-written train plans through
  zaic26's semantic layer and compiler, then score against train gold. Datamate's executor gets
  100/100 on its oracle set. Target ≥ 97% correct on plans whose measures are implemented. Any miss
  is a semantic-layer or compiler bug, not the LLM.
- **Splits:** use datamate's `docs/splits.json` (DEV 20 businesses, HOLDOUT 10 businesses read in
  aggregate only), so its stored plans and numbers are comparable. Gate and sampling settings are tuned
  on DEV, never on public.
- **No encoder normalizer at first.** zaic26's `outputs/encoder_normalizer` was trained on most of
  these DEV and HOLDOUT businesses, so its output would leak. The plan pipeline uses the raw question,
  rule-based text normalization (`vn_text.py`) and `Grounder`, as datamate does. The encoder can be
  retrained on a clean subset later if DEV errors show it is needed.
- **ReAct comparison:** ReAct's past numbers come from a different DEV. Compare on public PA (0.184),
  not by re-running ReAct on GPU.
- **HOLDOUT gate:** after each milestone from Nov 8 on, score HOLDOUT in aggregate. The health
  checks must pass on HOLDOUT businesses too. A fix that raises DEV but lowers HOLDOUT is reverted.
- **Reproducibility:** two full runs with the same seeds produce identical submissions on CPU-side
  stages. End-to-end PA differs by ≤ 0.03.

## Milestones

| Dates | Work | Pass before moving on |
|---|---|---|
| Nov 5–6 | `predict.sh` → `src/plan/submit.py` stub | Valid all-skip submission from `predict.sh` on public data |
| Nov 6–8 | Semantic layer (`sales_lines`, `orders`), periods, compiler, MVP measures | Oracle test ≥ 97% on MVP-measure plans; health checks pass on ≥ 18 / 20 DEV businesses |
| Nov 8–10 | Prompt, example pool, vote, `solve` + notebook arm | DEV precision ≥ 0.9; HOLDOUT aggregate scored |
| Nov 10–12 | Repair loop, guards (incl. review of public rulebook edits), next measures (debt, imports, gross profit) | Public PA > 0.184; HOLDOUT not lower than at Nov 10 |
| Nov 12–14 | Freeze code, timing on ~500 questions, repeat run (Docker image built by the owner) | Seconds per question reported; two runs within 0.03 |
| Nov 14–16 | Buffer: more measures and views by DEV error counts | — |

If the oracle test is not met by Nov 9, cut scope to the measures that pass and keep going. Do not
start prompt work on a compiler that is wrong.

## Calls made by the assistant (check these)

- New package `src/plan/` instead of extending `src/agent/loop.py`, with `solve` keeping the runner's
  record shape so notebooks and scoring are reused.
- Keep datamate's DSL v1 shape exactly, so its 307 stored plans are usable as tests and few-shot
  examples.
- Roles: datamate-style rules first, zaic26's `metadata.py` LLM card second.
- Use datamate's DEV / HOLDOUT split for the new pipeline.
- No guided decoding at first; strict parse plus validator feedback.
- Logistic gate off at first; agreement plus guards decide.
- Private generalization is the target, so HOLDOUT gates milestones alongside DEV.
- Rules from only some rulebooks are enabled per split; changed rows are allowed through a reviewed
  compatible list (datamate's approach). `active_days` and `unit_price` moved out of the MVP.
- The encoder normalizer is not used at first (leak into DEV and HOLDOUT).
- ReAct is compared by public PA only.

## Left to the builder

- Exact SQL template shapes, view column names beyond the roles listed, and file layout inside
  `src/plan/`.
- Prompt wording, the masking used for example retrieval, sampling temperatures and thinking on or off
  (tune on DEV).
- Whether lookups are needed at all (decide from DEV errors).
- Order of post-MVP measures (follow DEV error and frequency counts).
