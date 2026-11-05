# Structured Plan-to-SQL Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the ReAct agent with a fixed pipeline: question → JSON plan (Gemma) → validate → compile to DuckDB SQL → execute → typed answer → 2-of-3 vote → answer or abstain.

**Architecture:** New package `src/plan/`. A semantic layer turns each business's cached DuckDB (from `src/agent/data_layer.py`) into two standard tables, `orders` and `lines`, in `<biz>.sem.duckdb`. The LLM writes only a plan in datamate's DSL v1. Code compiles each plan value to parameterized SQL over those tables. Python does comparison, ranking and rounding. `src/agent/` (ReAct) is left as the baseline.

**Tech Stack:** Python 3, DuckDB 2.0, pandas 3, pytest, vLLM OpenAI-compatible server via `src/agent/llm.py` `LLMClient`. Run everything with the repo venv: `.venv/bin/python`.

**Spec:** [docs/superpowers/specs/2026-11-05-structured-pipeline-design.md](../specs/2026-11-05-structured-pipeline-design.md)

**Reference repo (read, do not import):** `../zaic26-datamate` (branch `c6-pipeline`). Paths below written `dm:` are relative to it.

## Global Constraints

- The LLM never writes SQL or Python; there is no model-written-code fallback. Unsupported → `unsupported` → abstain.
- No logic keyed on question ids or business ids; no hard-coded answers; never train or tune on public-test questions.
- SQL safety: table and column names come only from the semantic layer; every value from a plan is a `?` parameter; connections are read-only (`connect_ro`-style config, `enable_external_access: False`); queries time out via `con.interrupt`.
- Every ranking has a full deterministic order: value, then key ascending (rulebook §9).
- Rounding happens once, in Python: round half up; money → integer đồng; percent → 2 dp.
- Names never fuzzy-matched: exact after `normalize_string`, else exact after accent folding; none or ambiguous → error.
- Records dated after `as_of_date` are ignored, except an order's cancel/return status, which applies even when recorded later.
- A period entirely outside the business's data range → `unanswerable`; partial overlap uses the covered part.
- At most 2 repair rounds per sample; samples seeded with `zlib.crc32(f"{qid}|{i}")`.
- Answer only if ≥ 2 of 3 samples agree (checked with `src/evaluator.py`), else abstain.
- Model: Gemma 4 (`google/gemma-4-12B-it`), text only; the model name is a setting.
- The pipeline reads the rulebook of the split it runs on; a measure is enabled only if every rulebook row it depends on matches the train hash or a reviewed compatible hash.
- Splits: datamate `dm:docs/splits.json` (DEV 20 businesses, HOLDOUT 10, HOLDOUT read in aggregate only). Encoder normalizer not used.
- Docker, model weights and GPU access are out of scope (owner).

## Review Focus

1. **A period that runs past today** (`this_month`, `ytd`, `last_n_days`): the end must be clipped to `as_of_date`, and `this_month` vs `previous` compares the same number of days. → tests in Task 2 and Task 7.
2. **Invoice-only shops (no line table):** revenue and order counts must still work from the order goods total; item questions must not return 0. → test in Task 5 and Task 7.
3. **Two spellings of one name** (accents or case differ, or a customer name with a phone suffix): must resolve to the same key; two *different* customers sharing a name must be an error. → tests in Task 6.
4. **A malformed or cut-off LLM reply** (no ```json block, invalid JSON, `finish_reason == "length"`): must become a repair round with a message, never an exception that kills the question. → test in Task 10.
5. **vLLM unreachable or timing out mid-run:** the sample is marked `llm_error`, the question abstains, and rerunning resumes from the JSONL. → tests in Task 10 and Task 12.

---

## File Structure

| File | Responsibility |
|---|---|
| `src/plan/__init__.py` | empty |
| `src/plan/dsl.md` | copy of `dm:assets/dsl.md` (plan language reference shown to the LLM, cut to enabled measures) |
| `src/plan/splits.json` | copy of `dm:docs/splits.json` |
| `src/plan/schema.py` | DSL constants, `PlanError`, `validate` |
| `src/plan/periods.py` | period kinds → date ranges |
| `src/plan/readme.py` | parse business README into columns / conventions / data_end / unit conversions |
| `src/plan/roles.py` | role vocabulary + README/name dictionaries; `column_roles` |
| `src/plan/semantic.py` | build/load `<biz>.sem.duckdb` (`orders`, `lines`, `item_labels`, `cust_labels`), health checks, profile |
| `src/plan/names.py` | resolve plan names to data keys |
| `src/plan/compiler.py` | `(measure, args, where, range, by)` → `Query(sql, params)` |
| `src/plan/engine.py` | evaluate a whole plan: periods, compare, pick, having, rounding, answer type |
| `src/plan/rules.py` | rulebook rows, hashes, measure → rows, `enabled_measures` |
| `src/plan/rule_hashes.json` | frozen train hashes + reviewed compatible hashes |
| `src/plan/examples.py` + `src/plan/examples.jsonl` | example pool and retrieval |
| `src/plan/prompt.py` | messages for the LLM; `extract_plan` |
| `src/plan/pipeline.py` | `PlanConfig`, `PlanPipeline.solve` (samples + repair loop) |
| `src/plan/vote.py` | 2-of-3 agreement + guards |
| `src/plan/submit.py` | CLI entry: prepare → plan → decide; submission + logs |
| `src/plan/eval.py` | run DEV / HOLDOUT and summarize (used by notebook and scripts) |
| `scripts/plan_oracle.py` | oracle test: stored hand-written plans through semantic layer + compiler vs train gold |
| `scripts/build_plan_examples.py` | builds `src/plan/examples.jsonl` |
| `tests/fixtures/plan_oracle.jsonl` | 207 + 100 stored plans from datamate |
| `tests/test_plan_*.py` | unit tests per module |
| `predict.sh` | calls `python3 -m src.plan.submit` |

Shared test fixtures live in `tests/conftest.py`:
- `train_db(biz)` (Task 3), session-scoped factory: `prepare_split(Path("data/train"), Path("outputs/plan_cache/train"), [biz], workers=1)[biz]`; skips if `data/train` is missing.
- `tiny_sem` (Task 5): a `Semantic` for business `biz_tiny` over a hand-built `biz_tiny.sem.duckdb` with the Task 5 schema. `data_min` 2026-05-01, `data_end` 2026-06-30, customers not coded, items not coded. Rows (as_of used in tests: 2026-06-16):
  - order A, 2026-06-02 09:15, completed, customer "Anh Tuấn - 0901234567": lines "Cà phê sữa" 30000 (qty 2), "Bánh mì" 15000 (qty 1), "Phí phục vụ" 5000 (service)
  - order B, 2026-06-03 15:00, cancelled, customer "Lan - 0911111111": "Cà phê sữa" 40000
  - order C, 2026-05-20, returned, customer "Lan - 0922222222": "Bánh mì" 10000
  - order D, 2026-06-20, completed, walk-in: "Cà phê sữa" 99000 (after as_of)
  - order E, 2026-05-10, completed, walk-in: "Bánh mì" 25000
- `tiny_sem_broken` (Task 5): a tiny source DuckDB + README for `biz_bad` whose line amounts are all 0.

---

### Task 1: Entry point stub and plan language validator

**Files:**
- Create: `src/plan/__init__.py`, `src/plan/schema.py`, `src/plan/dsl.md` (copy `dm:assets/dsl.md`), `src/plan/splits.json` (copy `dm:docs/splits.json`), `src/plan/submit.py`
- Modify: `predict.sh`
- Test: `tests/test_plan_schema.py`, `tests/test_plan_submit.py`

**Interfaces:**
- Produces:
  - `schema.TYPES, MEASURES, FIELDS, OPS, BY, PERIOD_KEYS, COMPARE` (same sets as `dm:src/datamate/exec/spec.py`), `schema.MVP_MEASURES = {"revenue","order_count","avg_order_value","cancel_rate","status_count","customer_count","qty"}`, `schema.MVP_COMPARE = {"pct_change","diff","share"}`
  - `class PlanError(ValueError)`
  - `validate(plan: dict, enabled: set[str] | None = None) -> dict` — returns the plan; raises `PlanError` with a one-line message the LLM can act on. `{"type":"unsupported","reason":...}` and `{"type":"unanswerable","reason":...}` are valid. A measure not in `enabled` (when given) → `PlanError("measure X is not available for this shop")`. A compare kind outside `MVP_COMPARE` → `PlanError`.
  - `validate_period(p: dict) -> None`
  - `submit.main(argv: list[str] | None = None, llm=None) -> int` (`llm` injected by tests; otherwise `LLMClient(base_url, model)`); flags `--data-dir`, `--output`, `--log-dir`, `--work-dir` (default `/tmp/plan_work`), `--base-url` (default env `VLLM_BASE_URL` or `http://localhost:8000/v1`), `--model` (default env `MODEL_NAME` or `gemma`), `--workers` (default 16), `--stub`.

- [ ] **Step 1: Write failing tests**

```python
# tests/test_plan_schema.py
import pytest
from src.plan.schema import validate, PlanError

def test_valid_mvp_plan():
    p = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-03"}}
    assert validate(p) is p

def test_unsupported_and_unanswerable_are_valid():
    validate({"type": "unsupported", "reason": "x"})
    validate({"type": "unanswerable", "reason": "x"})

@pytest.mark.parametrize("plan,msg", [
    ({"type": "number", "measure": "nope"}, "unknown measure"),
    ({"type": "number", "measure": "revenue", "period": {"kind": "month"}}, "misses"),
    ({"type": "number", "measure": "revenue", "where": [{"field": "item", "op": "in", "value": "a"}]}, "list"),
    ({"type": "string", "measure": "revenue", "pick": {"k": 1}}, "pick needs by"),
    ({"type": "percent", "measure": "revenue", "compare": {"kind": "trend"}}, "compare"),
])
def test_invalid_plans(plan, msg):
    with pytest.raises(PlanError, match=msg):
        validate(plan)

def test_disabled_measure():
    with pytest.raises(PlanError, match="not available"):
        validate({"type": "number", "measure": "qty", "period": {"kind": "today"}}, enabled={"revenue"})
```

```python
# tests/test_plan_submit.py
import json
from src.plan import submit

def test_stub_writes_abstain_for_every_question(tmp_path):
    out, logs = tmp_path / "submission.jsonl", tmp_path / "logs"
    assert submit.main(["--data-dir", "data/public_test", "--output", str(out), "--log-dir", str(logs), "--stub"]) == 0
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    qids = [json.loads(l)["id"] for l in open("data/public_test/questions.jsonl")]
    assert [l["id"] for l in lines] == qids
    assert all(l == {"id": l["id"], "type": "abstain"} for l in lines)
    assert len(list(logs.glob("*.json"))) == len(qids)
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_schema.py tests/test_plan_submit.py -v` — Expected: FAIL (`ModuleNotFoundError: src.plan`).
- [ ] **Step 3: Implement** `schema.py` following `dm:src/datamate/exec/spec.py` (same checks, `SpecError` → `PlanError`, plus `unsupported`, `enabled`, `MVP_COMPARE`). Implement `submit.main` stub path only: read `questions.jsonl` from `--data-dir`, write `{"id", "type": "abstain"}` per question in input order, and write `<log-dir>/<id>.json` = `{"question_id", "answer": null, "elapsed_time": 0.0, "trace": {"stub": true}}`. Non-stub path raises `NotImplementedError` until Task 12.
- [ ] **Step 4: Change `predict.sh`** to run `python3 -m src.plan.submit --data-dir "${DATA_DIR}" --output "${RESULT_DIR}/submission.jsonl" --log-dir "${LOG_DIR}" ${PLAN_STUB:+--stub}`.
- [ ] **Step 5: Run** the tests again and `PLAN_STUB=1 DATA_DIR=data/public_test RESULT_DIR=/tmp/r bash predict.sh && wc -l /tmp/r/submission.jsonl` — Expected: PASS; line count = public question count.
- [ ] **Step 6: Commit** `git add src/plan tests/test_plan_schema.py tests/test_plan_submit.py predict.sh && git commit -m "feat(plan): plan validator and stub entry point"`

---

### Task 2: Periods

**Files:**
- Create: `src/plan/periods.py`
- Test: `tests/test_plan_periods.py`

**Interfaces:**
- Consumes: `schema.validate_period`, `schema.PlanError`
- Produces: `resolve(p: dict, as_of: date | str, cal: pd.DataFrame | None) -> tuple[date | None, date]`, `previous(p, as_of, cal) -> tuple[date, date]`, `last_year(p, as_of, cal) -> tuple[date, date]`, `load_calendar(path: str) -> pd.DataFrame` (cached). Semantics identical to `dm:src/datamate/exec/period.py`; errors are `PlanError`.

- [ ] **Step 1: Write failing tests** (as_of = `2026-06-16`, a Tuesday):

```python
from datetime import date as D
import pytest
from src.plan.periods import resolve, previous, last_year, load_calendar
A = "2026-06-16"

@pytest.mark.parametrize("p,exp", [
    ({"kind": "today"}, (D(2026,6,16), D(2026,6,16))),
    ({"kind": "this_week"}, (D(2026,6,15), D(2026,6,16))),
    ({"kind": "last_week"}, (D(2026,6,8), D(2026,6,14))),
    ({"kind": "this_month"}, (D(2026,6,1), D(2026,6,16))),
    ({"kind": "last_month"}, (D(2026,5,1), D(2026,5,31))),
    ({"kind": "last_n_days", "n": 7}, (D(2026,6,10), D(2026,6,16))),
    ({"kind": "month", "month": 9}, (D(2025,9,1), D(2025,9,30))),
    ({"kind": "month", "month": 3}, (D(2026,3,1), D(2026,3,31))),
    ({"kind": "quarter", "q": 3}, (D(2025,7,1), D(2025,9,30))),
    ({"kind": "all"}, (None, D(2026,6,16))),
])
def test_resolve(p, exp):
    assert resolve(p, A, None) == exp

def test_previous_this_month_same_days():
    assert previous({"kind": "this_month"}, A, None) == (D(2026,5,1), D(2026,5,16))

def test_previous_month_and_last_year():
    assert previous({"kind": "month", "month": "2026-03"}, A, None) == (D(2026,2,1), D(2026,2,28))
    assert last_year({"kind": "month", "month": "2024-02"}, A, None) == (D(2023,2,1), D(2023,2,28))

def test_tet_from_calendar():
    cal = load_calendar("data/train/calendar.csv")
    s, e = resolve({"kind": "tet", "year": 2026}, A, cal)
    assert 16 <= (e - s).days <= 17   # 23 Chạp .. mùng 10 Giêng
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_periods.py -v` — Expected: FAIL (import error).
- [ ] **Step 3: Implement** `periods.py` by reimplementing `dm:src/datamate/exec/period.py` (same functions and rules).
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): period resolution"` (add the two files).

---

### Task 3: README parsing and column roles

**Files:**
- Create: `src/plan/readme.py`, `src/plan/roles.py`
- Modify: `tests/conftest.py` (add `train_db` fixture)
- Test: `tests/test_plan_roles.py`

**Interfaces:**
- Produces:
  - `readme.parse_readme(text: str) -> dict` with keys `files, columns[{file, sheet, column, description}], conventions[{title, text, items}], data_end: str | None, unit_conversions[{item, big_unit, factor, base_unit}], tables, intro` — same as `dm:src/datamate/norm/readme.py` (use `src.agent.canonical.parse_number` instead of `parse_money` for the factor).
  - `roles.ROLES`, `DESC_ROLES`, `DESC_PATTERNS`, `CONV_ROLES`, `NAME_ROLES`, `PLAIN_NAME_ROLES`, `ORDER_LEVEL` — dictionaries reimplemented from `dm:src/datamate/norm/roles.py` (data tables, keyed by `norm()`).
  - `roles.norm(s) -> str` — `src.evaluator.normalize_string`.
  - `roles.column_roles(readme: dict, tables: dict[str, list[str]], sources: dict[str, str]) -> dict[str, dict[str, str]]` — `{table: {column: role}}`. `tables` = DuckDB table → column names (non-underscore, non-canonical); `sources` = table → README file name it came from (first file for unioned families). Order: README description (`DESC_ROLES`, then `DESC_PATTERNS`) → conventions (`CONV_ROLES` via `CONV_PAIR`) → `NAME_ROLES[norm(col)]` → `PLAIN_NAME_ROLES[accent-folded, camel/snake split]`. Generic roles resolve by table kind: in a table with an item role, `name→item_name`, `date→ordered_at`, `discount→line_discount`, `status→status_raw`; otherwise `name→customer_name`, `date→ordered_at`, `discount→order_discount`, `status→status_raw`.
  - `roles.table_sources(meta: dict) -> dict[str, str]` — from `data_layer.load_meta(db)["tables"]` `source` (strip `"N files unioned (column _source): "` and take the first file).

- [ ] **Step 1: Write failing tests**

```python
from pathlib import Path
from src.agent.data_layer import load_meta, connect_ro
from src.plan.readme import parse_readme
from src.plan.roles import column_roles, table_sources

def test_parse_readme_biz102():
    r = parse_readme(Path("data/train/data/biz_102/README.md").read_text(encoding="utf-8"))
    assert r["data_end"] == "2026-06-16"
    assert {"file": "DonHang_ChiTiet.xlsx", "sheet": None, "column": "Mã đơn hàng", "description": "mã đơn"} in r["columns"]

def test_roles_biz102(train_db):
    db = train_db("biz_102")
    meta = load_meta(db)
    con = connect_ro(db)
    tables = {t["name"]: [c for (c, *_) in con.execute(f'DESCRIBE "{t["name"]}"').fetchall()
                          if not c.startswith("_") and "__" not in c] for t in meta["tables"] if t["name"] != "calendar"}
    r = parse_readme(Path("data/train/data/biz_102/README.md").read_text(encoding="utf-8"))
    roles = column_roles(r, tables, table_sources(meta))
    sales = next(t for t in roles if "Mã đơn hàng" in roles[t])
    assert roles[sales]["Mã đơn hàng"] == "order_id"
    assert roles[sales]["Ngày đặt hàng"] == "ordered_at"
    assert roles[sales]["Tổng tiền"] == "amount"
    assert roles[sales]["Trạng thái đơn hàng"] == "status_raw"
    assert roles[sales]["Tên sản phẩm"] == "item_name"
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_roles.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `readme.py`, `roles.py`, and the `train_db` fixture (session-scoped factory; cache dir `outputs/plan_cache/train`; `pytest.skip` when `data/train` is missing).
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Coverage check** — run a throwaway loop over the 20 DEV businesses (`src/plan/splits.json["dev"]`) printing, per business, whether a table with `order_id`/`ordered_at` and a table with an item role + (`qty` or `amount`) was found. Record misses in the commit message; they are what the LLM fallback in Task 5 must cover.
- [ ] **Step 6: Commit** `git commit -m "feat(plan): README parsing and column roles"`.

---

### Task 4: Rulebook gating

**Files:**
- Create: `src/plan/rules.py`, `src/plan/rule_hashes.json`
- Test: `tests/test_plan_rules.py`

**Interfaces:**
- Produces:
  - `parse_rulebook(text: str) -> dict` and `hashes(parsed) -> dict[str, str]` — same semantics as `dm:src/datamate/guard.py` (`section :: row` refs, `h12` of NFC-normalized whitespace-collapsed text).
  - `MEASURE_RULES: dict[str, list[str]]` — refs each MVP measure depends on; take the MVP measures' entries from `dm:src/datamate/guard.py` `RULES_USED` and always include `preamble` and the §2 time rows.
  - `freeze(train_rulebook: Path, out: Path) -> None` writes `{"train": {...}, "compatible": []}`.
  - `enabled_measures(rulebook_text: str) -> set[str]` — MVP measures whose refs all exist with a hash in `train` or `compatible`.
  - `changed_refs(rulebook_text: str) -> list[str]` — refs present in this rulebook whose hash is in neither list (for review).

- [ ] **Step 1: Write failing tests**

```python
from pathlib import Path
from src.plan.rules import enabled_measures, changed_refs
from src.plan.schema import MVP_MEASURES
TRAIN = Path("data/train/rulebook.md").read_text(encoding="utf-8")

def test_train_rulebook_enables_all_mvp():
    assert enabled_measures(TRAIN) == MVP_MEASURES

def test_edited_row_disables_dependents():
    edited = TRAIN.replace("đơn **không huỷ** và **không trả hàng**", "đơn **không huỷ**")
    assert "revenue" not in enabled_measures(edited)
    assert any("Đơn tính vào doanh thu" in r for r in changed_refs(edited))

def test_public_changed_rows_listed():
    pub = Path("data/public_test/rulebook.md").read_text(encoding="utf-8")
    assert any("Đơn thuộc kỳ nào" in r for r in changed_refs(pub))
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_rules.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `rules.py`; run `freeze(Path("data/train/rulebook.md"), Path("src/plan/rule_hashes.json"))` once and commit the JSON.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): rulebook gating of measures"`.

Public-rulebook review (adding reviewed hashes to `compatible`) is in Task 13.

---

### Task 5: Semantic layer

**Files:**
- Create: `src/plan/semantic.py`
- Modify: `src/agent/metadata.py` — `build_metadata(..., hint: str = "")` appends `hint` to the prompt (and bypasses the cache when non-empty)
- Modify: `tests/conftest.py` (add `tiny_sem`)
- Test: `tests/test_plan_semantic.py`

**Interfaces:**
- Consumes: `data_layer.connect_ro, load_meta`; `canonical.map_status`; `readme.parse_readme`; `roles.column_roles, table_sources, ORDER_LEVEL`; `metadata.build_metadata`.
- Produces:
  - Tables in `<out_dir>/<biz>.sem.duckdb`:
    - `orders(order_id VARCHAR, d DATE, hour INTEGER NULL, status VARCHAR, counted BOOLEAN, walk_in BOOLEAN, ckey VARCHAR NULL, customer_group VARCHAR NULL, channel VARCHAR NULL, payment_method VARCHAR NULL, pmc VARCHAR NULL, staff VARCHAR NULL, tbl VARCHAR NULL, order_gross DOUBLE NULL)`
    - `lines(order_id VARCHAR, d DATE, hour INTEGER NULL, status VARCHAR, counted BOOLEAN, walk_in BOOLEAN, ckey VARCHAR NULL, customer_group, channel, pmc, staff, tbl, ik VARCHAR NULL, item_name VARCHAR NULL, i_group VARCHAR NULL, i_base_unit VARCHAR NULL, qty DOUBLE NULL, qty_base DOUBLE NULL, unit VARCHAR NULL, unit_price DOUBLE NULL, amount DOUBLE, service BOOLEAN)`
    - `item_labels(ik VARCHAR, label VARCHAR)`, `cust_labels(ckey VARCHAR, label VARCHAR)` — most frequent spelling per key.
  - `@dataclass class Semantic: biz: str; path: Path; status: str  # "ok" | "norm_fail"; roles: dict; checks: list[dict]; data_min: date | None; data_end: date | None; coded_items: bool; coded_customers: bool; has_customers: bool; no_items: bool; profile: dict`
  - `build_semantic(biz: str, db_path: Path, readme_text: str, out_dir: Path, llm=None, metadata_dir: Path | None = None) -> Semantic` — writes the DB and `<biz>.semantic.json`; reuses both when the source DB fingerprint (from `<biz>.meta.json`) and `SEM_VERSION = 1` are unchanged.
  - `load_semantic(out_dir: Path, biz: str) -> Semantic`
  - `Semantic.connect() -> duckdb.DuckDBPyConnection` (read-only).

Build rules (from the spec §1 and `dm:src/datamate/norm/canon.py`, `dm:src/datamate/exec/run.py` `Ctx._build_sales`):
- Read only `_row_kind = 'data'` (when the column exists) and `NOT _dup` (when it exists). For a role column `c`, use `c__order`, else `c__date` / `c__num`, else `c`.
- Lines table = has an item role and (`qty` or `amount`). Header table = has `order_id` + `ordered_at`, no item role. No header → orders = first non-null of each `ORDER_LEVEL` role per `order_id` from the lines. No lines but header with `order_gross` → invoice-only: one line per order, `amount = order_gross`, `ik = NULL`, `no_items = True`.
- `status`: `map_status(status_raw)`; missing column → `completed`; `counted = status NOT IN ('cancelled','returned')`.
- `walk_in`: shop with customer codes → empty code; else folded name in `{"khach le", "le", "kl", "khach vang lai"}`. `ckey`: code, else folded name with a trailing phone kept as digits (`dm:` `_ckey`); NULL for walk-ins.
- `ik`: item code, else folded item name. `service`: folded item name contains `"phi phuc vu"`.
- `qty_base`: role `qty_base`, else `qty × factor` from a unit-conversion table (`item_name|item_id`, `big_unit`, `factor`, `base_unit` roles) or README `unit_conversions`; `unit == base_unit` → factor 1; no factor → NULL.
- `pmc`: payment class as `dm:` `_pm`. `hour`: hour of `ordered_at` when any is non-zero, else NULL.
- `data_min` = min `d`; `data_end` = max(README `data_end`, max `d`).
- Health checks, each `{"name", "passed", "detail"}`: `dated_orders` (≥ 1 order with `d`); `dates_in_calendar` (all `d` within the `calendar` table's range); `revenue_positive` (sum of counted `amount` > 0); `line_math` (where qty, unit_price, amount all present: `abs(qty*unit_price - line_discount - amount) <= 1` on ≥ 97% of lines; skipped when fewer than 20 such lines); `order_sum` (where `order_gross` exists: per-order line sum within 1 đồng on ≥ 99% of orders).
- Fallback: when required roles (`order_id` or `ordered_at`, and `amount` or `order_gross`) are missing or a check fails, and a metadata card exists in `metadata_dir` or `llm` is given, map the card to roles (`orders.order_key→order_id`, `time.order_date→ordered_at`, `measures.line_revenue→amount`, `measures.quantity→qty`, `measures.base_quantity→qty_base`, `measures.unit→unit`, `dimensions.product_name→item_name`, `product_code→item_id`, `product_group→item_group`, `customer_code→customer_id`, `customer_name→customer_name`, `staff`, `channel`, `payment_method`, `status.column→status_raw`, `measures.order_payable→order_total`) and rebuild. With `llm`, ask again at most 2 times via `build_metadata(..., hint="Previous column mapping failed these checks: <failed checks>")`. Still failing → `status = "norm_fail"`.
- `profile`: `{"measures": [...enabled by data...], "fields": [...present...], "date_range": [data_min, data_end], "top_values": {field: [≤ 8 most frequent labels]}}`. A measure is "enabled by data" when its columns exist (e.g. `qty` needs `qty_base`, `customer_count` needs `has_customers`).

- [ ] **Step 1: Write failing tests**

```python
from src.plan.semantic import build_semantic, load_semantic
from pathlib import Path

def _readme(b): return Path(f"data/train/data/{b}/README.md").read_text(encoding="utf-8")

def test_biz102_builds_ok(train_db, tmp_path):
    sem = build_semantic("biz_102", train_db("biz_102"), _readme("biz_102"), tmp_path)
    assert sem.status == "ok", sem.checks
    con = sem.connect()
    n_orders, n_lines = con.execute("SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM lines)").fetchone()
    assert n_orders > 100 and n_lines >= n_orders
    assert con.execute("SELECT count(*) FROM orders GROUP BY order_id HAVING count(*) > 1").fetchall() == []
    assert set(r[0] for r in con.execute("SELECT DISTINCT status FROM orders").fetchall()) <= {"completed","cancelled","returned","shipping","unknown"}
    assert load_semantic(tmp_path, "biz_102").status == "ok"

def test_invoice_only_shop(train_db, tmp_path):
    sem = build_semantic("biz_110", train_db("biz_110"), _readme("biz_110"), tmp_path)
    assert sem.no_items and sem.status == "ok"
    assert sem.connect().execute("SELECT count(*) FROM lines WHERE ik IS NOT NULL").fetchone()[0] == 0

def test_failed_checks_mark_norm_fail(tiny_sem_broken, tmp_path):
    assert tiny_sem_broken.status == "norm_fail"
    assert any(not c["passed"] for c in tiny_sem_broken.checks)
```

(`tiny_sem_broken` builds `biz_bad` with no card and no llm, so `revenue_positive` fails.)

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_semantic.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `semantic.py` (pandas for the build, DuckDB `CREATE TABLE ... AS SELECT * FROM df` for the write), the `hint` parameter in `metadata.build_metadata`, and the `tiny_sem` / `tiny_sem_broken` fixtures.
- [ ] **Step 4: Run** the tests and the existing suite: `.venv/bin/python -m pytest -q` — Expected: all PASS.
- [ ] **Step 5: Health-check gate:** build all 20 DEV businesses and print `status` per business. Pass: ≥ 18 / 20 `ok` (spec milestone). Then build the 10 HOLDOUT businesses and print only the count of `ok`.
- [ ] **Step 6: Commit** `git commit -m "feat(plan): semantic layer with health checks"`.

---

### Task 6: Name resolution

**Files:**
- Create: `src/plan/names.py`
- Test: `tests/test_plan_names.py`

**Interfaces:**
- Consumes: `Semantic`
- Produces: `class NameIndex` with `NameIndex.from_semantic(sem: Semantic) -> NameIndex` and `resolve(field: str, value) -> list[str]` returning the data keys (`ik` for `item`, `ckey` for `customer`, raw values for `item_group/customer_group/channel/staff/table`), raising `PlanError` on no match or (for customers) several different keys for one name. Matching: exact after `normalize_string`; else exact after accent folding; `item` also matches item codes; `customer` strips a trailing phone (`dm:` `_cn`) before matching. `payment_method` resolves to the `pmc` class.

- [ ] **Step 1: Write failing tests** against `tiny_sem` (two different customers are named "Lan", with different phones):

```python
import pytest
from src.plan.names import NameIndex
from src.plan.schema import PlanError

def test_item_accent_insensitive(tiny_sem):
    ix = NameIndex.from_semantic(tiny_sem)
    assert ix.resolve("item", "ca phe sua") == ix.resolve("item", "Cà phê sữa") != []

def test_customer_phone_suffix(tiny_sem):
    ix = NameIndex.from_semantic(tiny_sem)
    assert ix.resolve("customer", "Anh Tuấn") == ix.resolve("customer", "Anh Tuấn - 0901234567")

def test_ambiguous_customer_is_error(tiny_sem):
    with pytest.raises(PlanError, match="ambiguous"):
        NameIndex.from_semantic(tiny_sem).resolve("customer", "Lan")

def test_unknown_name_is_error(tiny_sem):
    with pytest.raises(PlanError, match="not found"):
        NameIndex.from_semantic(tiny_sem).resolve("item", "Trà sữa")
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_names.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `names.py`.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): strict name resolution"`.

---

### Task 7: Compiler and engine (MVP measures)

**Files:**
- Create: `src/plan/compiler.py`, `src/plan/engine.py`
- Test: `tests/test_plan_compiler.py`, `tests/test_plan_engine.py`

**Interfaces:**
- Consumes: `Semantic`, `NameIndex`, `periods.resolve/previous/last_year`, `schema.validate`, `answers.coerce_answer`.
- Produces:
  - `@dataclass(frozen=True) class Query: sql: str; params: list`
  - `compile_value(measure: str, args: dict, where: list[dict], rng: tuple[date | None, date], by: str | None, sem: Semantic, names: NameIndex, as_of: date) -> Query` — returns one row `(v)` when `by` is None, else rows `(k, v)` with NULL keys dropped. Uses only `orders`/`lines` columns from Task 5.
  - `run(sem: Semantic, q: Query, timeout_s: int = 30) -> list[tuple]` (in `compiler.py`; read-only connection, `con.interrupt` timer).
  - `class ExecError(Exception)`, `class Unanswerable(ExecError)`
  - `round_half_up(x: float, nd: int = 0) -> int | float`
  - `evaluate(plan: dict, sem: Semantic, names: NameIndex, as_of: str, cal) -> dict` — returns `{"type", "answer"}` (or `{"type": "unanswerable", "reason"}`); raises `ExecError` / `PlanError` with a one-line message.

Measure SQL (all filtered by `d <= as_of`, `d BETWEEN start AND min(end, as_of)` when start is set, and the `where` conditions):

| measure | source | value |
|---|---|---|
| revenue | `lines` | `sum(amount) FILTER (WHERE counted)` |
| order_count | `orders` (or `lines` when `by` is item-level) | `count(DISTINCT order_id) FILTER (WHERE counted)`; a `where status` turns it into that status count |
| avg_order_value | revenue / order_count, divided in Python | |
| cancel_rate | `orders` | cancelled orders × 100 / all orders (every status) |
| status_count | `orders` | `count(DISTINCT order_id) FILTER (WHERE status = ?)`, `args.status` |
| customer_count | `orders` | `count(DISTINCT ckey) FILTER (WHERE counted AND ckey IS NOT NULL)` |
| qty | `lines` | `sum(qty_base) FILTER (WHERE counted AND NOT service)`; `args.base_unit` filters `i_base_unit`; any counted line with `qty` but NULL `qty_base` → `ExecError` |

Where fields: `item → ik IN (?)`, `customer → ckey IN (?)`, `item_group → i_group`, `customer_group`, `channel`, `staff`, `table → tbl`, `payment_method → pmc`, `walk_in`, `status`, `shift → hour BETWEEN 6 AND 13 | 14 AND 21`, `weekday → isodow(d) IN (?)`, `size → lower(trim(item_name)) LIKE '%(m)'`, `order_revenue → order-level sum(amount)` compared with op. Order-level measures with a line-level `where` filter `order_id IN (SELECT order_id FROM lines WHERE ...)`. A field the shop does not record → `Unanswerable` only for customers/items on shops without them (`has_customers`, `no_items`); otherwise `ExecError`.

By keys: `day → strftime(d,'%Y-%m-%d')`, `week → Monday of d`, `month → strftime(d,'%Y-%m')`, `item → ik` (excluding service lines), `item_group`, `customer → ckey`, `customer_group`, `staff`, `channel`, `payment_method → pmc`, `shift`, `hour → lpad(hour,2,'0')`, `order → order_id`, `table → tbl`. Labels via `item_labels` / `cust_labels` in Python.

Engine logic follows `dm:src/datamate/exec/run.py` `_value`, `_leaf`, `_group_out`, `_compare`, `_compare_by`, `_fmt_value`, `_top`, `span` (MVP measures and `pct_change`, `diff`, `share` only): period outside `[data_min, data_end]` → unanswerable; `pick` ties by key ascending; `having`; list-of-plans (`items`); a picked day/week/month with `type: string` becomes `date`; result passes `coerce_answer`. SQL sums and counts are `coalesce(..., 0)`.

Result checks (each an `ExecError`, which the repair loop sends back). A plain 0 without a named filter is a valid answer (e.g. no cancellations), so the spec's "0 when the period has data" check is applied as datamate does:
- division by zero (rate or average over no orders);
- `by` query with no rows;
- a named filter (`item`, `customer`, groups, `staff`, `channel`) giving 0 that is also 0 over all time → `"filter matches no sales in any period"`;
- `cancel_rate` outside 0–100, or negative `revenue` / `avg_order_value`.

- [ ] **Step 1: Write failing tests** on `tiny_sem` (as_of `2026-06-16`):

```python
from datetime import date
import pytest
from src.plan.engine import evaluate, ExecError
from src.plan.compiler import compile_value
from src.plan.names import NameIndex

def ev(sem, plan): return evaluate(plan, sem, NameIndex.from_semantic(sem), "2026-06-16", None)

def test_revenue_counts_only_counted_and_not_future(tiny_sem):
    assert ev(tiny_sem, {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}) == {"type": "number", "answer": 50000}

def test_cancel_rate_over_all_orders(tiny_sem):
    assert ev(tiny_sem, {"type": "percent", "measure": "cancel_rate", "period": {"kind": "this_month"}})["answer"] == 50.0

def test_pct_change_this_month_vs_previous(tiny_sem):
    r = ev(tiny_sem, {"type": "percent", "measure": "revenue", "period": {"kind": "this_month"}, "compare": {"kind": "pct_change", "vs": "previous"}})
    assert r == {"type": "percent", "answer": 100.0}   # 50000 vs 25000 (May 1–16)

def test_period_outside_data_is_unanswerable(tiny_sem):
    assert ev(tiny_sem, {"type": "number", "measure": "revenue", "period": {"kind": "year", "year": 2020}})["type"] == "unanswerable"

def test_values_are_parameters_not_sql_text(tiny_sem):
    t = date(2026, 6, 16)
    q = compile_value("revenue", {}, [{"field": "item", "op": "eq", "value": "Cà phê sữa"}], (None, t), None,
                      tiny_sem, NameIndex.from_semantic(tiny_sem), t)
    assert "Cà phê" not in q.sql and "ca phe" not in q.sql.lower()

def test_ranking_ties_by_key(tiny_sem):
    r = ev(tiny_sem, {"type": "list", "measure": "order_count", "by": "day", "period": {"kind": "all"}, "pick": {"k": 2, "output": "key"}})
    assert r["answer"] == ["2026-05-10", "2026-06-02"]   # one counted order each: tie broken by key

def test_rate_over_no_orders_is_error(tiny_sem):
    with pytest.raises(ExecError):
        ev(tiny_sem, {"type": "percent", "measure": "cancel_rate", "period": {"kind": "day", "date": "2026-06-10"}})
```

Add one invoice-only test using `train_db("biz_110")`: revenue for a month in its data is > 0, and `{"measure": "qty", "by": "item"}` returns `unanswerable`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_compiler.py tests/test_plan_engine.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `compiler.py` and `engine.py`.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): SQL compiler and engine for MVP measures"`.

---

### Task 8: Oracle test

**Files:**
- Create: `tests/fixtures/plan_oracle.jsonl` (concatenate `dm:tests/fixtures/exec_dev_specs.jsonl` and `dm:docs/experiments/2026-10-29-c-oracle/specs.jsonl`, keeping `id, business_id, as_of_date, spec`; dedupe by `id`), `scripts/plan_oracle.py`
- Test: `tests/test_plan_oracle.py`

**Interfaces:**
- Consumes: `prepare_split`, `build_semantic`, `NameIndex`, `evaluate`, `src.evaluator.score_single_prediction`, `data/train/answers.jsonl`.
- Produces: `scripts/plan_oracle.py --out outputs/plan_oracle.json` printing per-measure and overall `{n, correct, wrong, error, skipped}`; a plan is `skipped` when any measure or compare kind is outside `MVP_MEASURES` / `MVP_COMPARE` or its business is `norm_fail`; `oracle_rows(path) -> list[dict]` reused by the test.

- [ ] **Step 1: Write the failing test** (marked `slow`, skipped without `data/train`):

```python
import pytest
from scripts.plan_oracle import oracle_rows, summarize_rows

@pytest.mark.slow
def test_oracle_mvp_accuracy():
    s = summarize_rows(oracle_rows("tests/fixtures/plan_oracle.jsonl"))
    attempted = s["correct"] + s["wrong"] + s["error"]
    assert attempted >= 100
    assert s["correct"] / attempted >= 0.97, s
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_oracle.py -v -m slow` — Expected: FAIL.
- [ ] **Step 3: Implement** `scripts/plan_oracle.py`; register the `slow` marker in `pytest.ini` or `pyproject` (add `[tool.pytest.ini_options] markers = ["slow"]` to a new `pytest.ini` if none exists).
- [ ] **Step 4: Iterate** on Task 5 / Task 7 code (not on the fixture) until the test passes. Each fix must address a class of error and keep `pytest -q` green. Log every wrong/error row's cause in the commit message.
- [ ] **Step 5: Commit** `git commit -m "test(plan): oracle test on stored train plans"`.

**Gate:** if this does not pass by Nov 9, cut `MVP_MEASURES` to the measures that pass and continue.

---

### Task 9: Example pool and prompt

**Files:**
- Create: `scripts/build_plan_examples.py`, `src/plan/examples.jsonl`, `src/plan/examples.py`, `src/plan/prompt.py`
- Test: `tests/test_plan_prompt.py`

**Interfaces:**
- Consumes: `schema`, `Semantic.profile`, `Grounder.find`, `src.normalizer.vn_text`, `dsl.md`.
- Produces:
  - `examples.jsonl` rows `{"business_id", "question", "as_of_date", "plan"}` built from `tests/fixtures/plan_oracle.jsonl` joined with `data/train/questions.jsonl`, DEV businesses only, plans restricted to MVP measures.
  - `mask(question: str) -> str` — accent-folded, lowercased, digits → `#`.
  - `ExamplePool.load(path: Path) -> ExamplePool`; `pick(question: str, business_id: str, k: int = 2, enabled: set[str] | None = None) -> list[dict]` — highest token-Jaccard of `mask()` among rows from **other** businesses whose measures are all enabled; ties by `question` ascending.
  - `build_messages(question: str, as_of: str, sem: Semantic, enabled: set[str], candidates: list[dict], examples: list[dict]) -> list[dict]` — system: DSL text cut to enabled measures (drop table rows of `dsl.md` for other measures), one-line rules (relative period kinds only, copy names exactly from candidates, shorthand dictionary: `dthu`=doanh thu, `hqua`=hôm qua, `T3/2026`=tháng 3/2026, `sl`=số lượng), output contract (optional short reasoning, then exactly one ```json block; `unsupported` / `unanswerable` forms). User: profile JSON, candidates, examples as (question → ```json plan```), the question and `as_of_date`.
  - `repair_message(error: str) -> dict` — user turn: "The plan failed: <error>. Return a corrected plan in one ```json block."
  - `extract_plan(text: str) -> dict` — last ```json fenced block, else last balanced `{...}`; `json.loads`; raises `PlanError("no JSON plan found")` / `PlanError("invalid JSON: ...")`.

- [ ] **Step 1: Write failing tests**

```python
import pytest
from src.plan.prompt import extract_plan, build_messages
from src.plan.examples import mask, ExamplePool
from src.plan.schema import PlanError

def test_extract_last_json_block():
    t = 'nghĩ...\n```json\n{"type":"number"}\n```\nrồi\n```json\n{"type":"percent"}\n```'
    assert extract_plan(t) == {"type": "percent"}

@pytest.mark.parametrize("t", ["no json here", '```json\n{"type": "number",\n```'])
def test_extract_errors(t):
    with pytest.raises(PlanError):
        extract_plan(t)

def test_mask():
    assert mask("Doanh thu tháng 3/2026?") == "doanh thu thang #/#?"

def test_pick_excludes_same_business():
    pool = ExamplePool.load("src/plan/examples.jsonl")
    ex = pool.pick("doanh thu tháng này", "biz_102", k=2)
    assert len(ex) == 2 and all(e["business_id"] != "biz_102" for e in ex)

def test_messages_hide_disabled_measures(tiny_sem):
    msgs = build_messages("bao nhiêu đơn hôm nay", "2026-06-16", tiny_sem, {"order_count"}, [], [])
    assert "order_count" in msgs[0]["content"] and "| qty |" not in msgs[0]["content"]
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_prompt.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement**, run `scripts/build_plan_examples.py`, commit `examples.jsonl`.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): prompt, plan extraction and example pool"`.

---

### Task 10: Pipeline with bounded repair loop

**Files:**
- Create: `src/plan/pipeline.py`
- Test: `tests/test_plan_pipeline.py`

**Interfaces:**
- Consumes: `LLMClient.chat(messages, temperature, max_tokens, thinking, seed) -> dict` (keys `content`, `finish_reason`, `latency_s`, `completion_tokens`); everything from Tasks 1–9.
- Produces:
  - `@dataclass class PlanConfig: n_samples: int = 3; temperature: float = 0.6; thinking: bool = True; max_tokens: int = 4096; max_repairs: int = 2; n_examples: int = 2`
  - `class PlanPipeline: __init__(self, split_dir: Path, db_paths: dict[str, Path], sem_dir: Path, llm, examples: ExamplePool, metadata_dir: Path | None = None)`; `semantic(biz) -> Semantic` (cached, thread-safe); `enabled(biz) -> set[str]` = `rules.enabled_measures(rulebook) ∩ sem.profile["measures"]`; `run_sample(q: dict, i: int, cfg: PlanConfig) -> dict`; `solve(q: dict, cfg: PlanConfig, enc: dict, n_samples: int, temperature2: float) -> dict`.
  - Sample record: `{"i", "seed", "status": "answered"|"unsupported"|"failed"|"llm_error", "answer": dict | None, "plans": [plan|None...], "errors": [str...], "sql": [{"sql","params","rows"}...], "messages", "llm_time_s", "completion_tokens"}`.
  - `solve` record keeps `runner.Pipeline.solve`'s shape: `id, business_id, as_of_date, question, question_normalized: None, category, encoder: {}, entities, links: [], prediction, status, features, samples, latency_s`. `features` = `{"exec_failure": prediction is None and no sample answered, "invalid": False, "empty_result": False, "disagree": not agreed, "enc_min_conf": 1.0, "zero_answer": ...}`. `prediction` comes from `vote.decide` (Task 11) — until Task 11 lands, use sample 0's answer.

Loop per sample (seed `zlib.crc32(f"{qid}|{i}".encode())`): build messages → chat → `extract_plan` → `validate(plan, enabled)` → `unsupported` stops the sample → `evaluate` → `coerce_answer`. Any `PlanError`/`ExecError`, or `finish_reason == "length"`, appends the assistant reply plus `repair_message(error)` and retries, at most `cfg.max_repairs` times, then `failed`. An exception from `llm.chat` → `llm_error`, no retry. Business `norm_fail` → no LLM call, sample `failed` with error `"norm_fail"`.

- [ ] **Step 1: Write failing tests** with a `FakeLLM` whose `chat` returns scripted replies and records `seed`:

```python
def test_repair_then_answer(pipe_tiny, FakeLLM):
    llm = FakeLLM(["no json", '```json\n{"type":"number","measure":"revenue","period":{"kind":"this_month"}}\n```'])
    s = pipe_tiny(llm).run_sample(Q, 0, PlanConfig(n_samples=1))
    assert s["status"] == "answered" and s["answer"] == {"type": "number", "answer": 50000}
    assert len(s["errors"]) == 1

def test_repairs_are_capped(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(["x"] * 10)).run_sample(Q, 0, PlanConfig(max_repairs=2))
    assert s["status"] == "failed" and len(s["errors"]) == 3

def test_truncated_reply_is_repaired(pipe_tiny, FakeLLM):
    llm = FakeLLM([("```json\n{\"type\":", "length"), GOOD_REPLY])
    assert pipe_tiny(llm).run_sample(Q, 0, PlanConfig())["status"] == "answered"

def test_llm_down_is_llm_error(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(raise_exc=ConnectionError("down"))).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "llm_error" and s["answer"] is None

def test_seeds_fixed_per_question_and_sample(pipe_tiny, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    pipe_tiny(llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert llm.seeds == [zlib.crc32(f"{Q['id']}|{i}".encode()) for i in range(3)]
```

(`pipe_tiny(llm)`: `PlanPipeline(Path("data/train"), {}, <dir holding tiny_sem>, llm, ExamplePool.load("src/plan/examples.jsonl"))`, so the train rulebook applies; `Q = {"id": "q_t", "business_id": "biz_tiny", "question": "doanh thu tháng này", "as_of_date": "2026-06-16"}`; `GOOD_REPLY` = the second reply of the first test; `FakeLLM(replies)` items are a string or `(content, finish_reason)`.)

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_pipeline.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `pipeline.py` and the fakes in `tests/conftest.py`.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): pipeline with bounded repair loop"`.

---

### Task 11: Vote and guards

**Files:**
- Create: `src/plan/vote.py`
- Modify: `src/plan/pipeline.py` (`solve` uses `decide`)
- Test: `tests/test_plan_vote.py`

**Interfaces:**
- Consumes: `src.evaluator.score_single_prediction`
- Produces: `decide(samples: list[dict], sem_status: str) -> tuple[dict | None, str]` — `(prediction, reason)`. `reason` ∈ `"agree"`, `"no_agreement"`, `"norm_fail"`, `"all_failed"`. Two answers agree when `score_single_prediction(a, {**b, "alias": []}) == 1` **and** the reverse also holds. The prediction is the first answer of the largest agreeing group of size ≥ 2. `unanswerable` from a `norm_fail` business never counts.

- [ ] **Step 1: Write failing tests**

```python
from src.plan.vote import decide
A = {"type": "number", "answer": 100}; B = {"type": "number", "answer": 200}
def S(a, st="answered"): return {"status": st, "answer": a}

def test_two_of_three():
    assert decide([S(A), S(B), S(A)], "ok") == (A, "agree")

def test_no_agreement():
    assert decide([S(A), S(B), S(None, "failed")], "ok") == (None, "no_agreement")

def test_norm_fail_abstains():
    assert decide([S(A), S(A), S(A)], "norm_fail") == (None, "norm_fail")
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_vote.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `vote.py`; wire into `solve` (`features["disagree"] = reason == "no_agreement"`, `status` = reason).
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q` — Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(plan): 2-of-3 vote and guards"`.

---

### Task 12: Full submit, logs, evaluation entry, notebook arm

**Files:**
- Modify: `src/plan/submit.py` (non-stub path), `notebooks/molab_train_infer.py` (one cell)
- Create: `src/plan/eval.py`
- Test: `tests/test_plan_submit.py` (extend)

**Interfaces:**
- Consumes: `prepare_split`, `build_semantic`, `PlanPipeline`, `LLMClient(base_url, model)`, `runner.read_jsonl`, `runner.scored`, `runner.summarize`, `runner.DEFAULT_GATE`.
- Produces:
  - `submit.main` non-stub: prepare (`prepare_split(data_dir, work/db)`, `build_semantic` per business into `work/sem`, `metadata_dir=None`), plan (thread pool of `--workers`, resumable `work/records.jsonl`: skip ids already present), decide (submission line `{"id", **prediction}` or `{"id", "type": "abstain"}`, in question order). Per-question log `<log-dir>/<id>.json` = `{"question_id", "answer", "elapsed_time", "status", "trace": record["samples"]}` (every plan, SQL, params, rows, error).
  - `eval.run_split(split_dir: Path, business_ids: list[str], base_url: str, model: str, out_path: Path, cfg: PlanConfig, work_dir: Path) -> pd.DataFrame` — runs `solve` for those businesses' questions (resumable), attaches `gold`/`correct`, returns `summarize(scored(records, DEFAULT_GATE))`.
  - Notebook: a cell, guarded by `RUN_PLAN=1`, calling `run_split` for `splits.json["dev"]` then `["holdout"]` (HOLDOUT printed as aggregate only) against the notebook's running vLLM server.

- [ ] **Step 1: Write failing tests** (FakeLLM injected via `submit.main(..., llm=fake)` keyword for tests):

```python
def test_end_to_end_with_fake_llm(tmp_path, FakeLLM):
    out = tmp_path / "s.jsonl"
    submit.main(["--data-dir", "data/public_test", "--output", str(out), "--log-dir", str(tmp_path / "logs"),
                 "--work-dir", str(tmp_path / "w"), "--limit", "5"], llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(lines) == len(open("data/public_test/questions.jsonl").readlines())
    log = json.loads(next((tmp_path / "logs").glob("*.json")).read_text())
    assert {"question_id", "answer", "elapsed_time", "trace"} <= log.keys()

def test_resume_skips_done(tmp_path, FakeLLM):
    args = ["--data-dir", "data/public_test", "--output", str(tmp_path / "s.jsonl"), "--log-dir", str(tmp_path / "logs"),
            "--work-dir", str(tmp_path / "w"), "--limit", "5"]
    submit.main(args, llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    llm2 = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(args, llm=llm2)
    assert llm2.calls == 0
```

(`--limit N`: only the first N questions are planned, the rest abstain; for tests and smoke runs.)

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_plan_submit.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** submit, eval and the notebook cell.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest -q` — Expected: all PASS.
- [ ] **Step 5: GPU run (owner's molab session):** `RUN_PLAN=1` DEV + HOLDOUT. Gate: DEV precision ≥ 0.9; record DEV PA and HOLDOUT aggregate PA in `docs/EXPERIMENT_LOG.md` as "Run 6 — structured pipeline".
- [ ] **Step 6: Commit** `git commit -m "feat(plan): full submit path, logs and evaluation entry"`.

---

### Task 13: Public-rulebook review and next measure groups

**Files:**
- Modify: `src/plan/rule_hashes.json` (`compatible`), `src/plan/schema.py` (`MVP_MEASURES` → `ENABLED_MEASURES`), `src/plan/semantic.py`, `src/plan/compiler.py`, `src/plan/engine.py`, `src/plan/rules.py` (`MEASURE_RULES`)
- Test: `tests/test_plan_rules.py`, `tests/test_plan_engine.py`, oracle test

**Interfaces:**
- Produces: `compatible` entries `{"ref", "hash", "reason"}`; new measures added to `ENABLED_MEASURES` only after their oracle rows pass.

- [ ] **Step 1: Review** each ref from `changed_refs(public rulebook)` that an enabled measure depends on. If the compiler already matches the new meaning (e.g. "Đơn thuộc kỳ nào": status comes from the order regardless of when it was recorded), add its hash to `compatible` with a one-line reason; otherwise leave it out (dependent measures stay disabled on public).
- [ ] **Step 2: Test:** `enabled_measures(public rulebook)` contains `revenue` and `order_count`.
- [ ] **Step 3: Public submission** (owner submits): Gate public PA > 0.184; HOLDOUT not lower than at Task 12.
- [ ] **Step 4: Measure groups,** one commit each, in this order: `gross_profit` → debt (`debt_left, debt_added, debt_collected, debt_age`) → imports (`import_total, import_qty, avg_import_price, import_count`) → stock. For each: add the semantic table(s) it needs (roles already in `roles.py`), the SQL template(s) following the matching `dm:` `m_*` function, its `MEASURE_RULES` refs from `dm:` `RULES_USED`, unit tests on `tiny_sem` extensions, then enable it only when its oracle rows reach ≥ 97%.
- [ ] **Step 5: Run** `.venv/bin/python -m pytest -q` and the oracle — Expected: all PASS.

---

## Deferred (not in this plan)

- Read-only lookup tools (`lookup_values`, `date_coverage`, `peek`): add only if Task 12 DEV errors show name or period mistakes.
- Rescue samples 4–7, guided JSON decoding, a (question → plan) LoRA, retraining the encoder on a clean subset.
- Docker image, weights, RTX 5090 timing (owner).
