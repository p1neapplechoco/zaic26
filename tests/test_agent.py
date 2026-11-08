"""Offline end-to-end tests of the agent pipeline with a scripted LLM."""

import json

import pytest

from src.agent.answers import coerce_answer
from src.agent.data_layer import build_business_db, schema_profile
from src.agent.grounding import Grounder
from src.agent.loop import AgentConfig, parse_action
from src.agent.runner import (
    data_quality_features,
    DEFAULT_GATE,
    Pipeline,
    gate,
    read_jsonl,
    run_arm,
    summarize,
    scored,
    tune_gate,
)
from src.agent.sandbox import Sandbox


@pytest.fixture
def split(tmp_path):
    root = tmp_path / "split"
    biz = root / "data" / "biz_x"
    biz.mkdir(parents=True)
    (biz / "README.md").write_text("# biz_x\nMột file bán hàng.", encoding="utf-8")
    (biz / "ban_hang.csv").write_text(
        "Ngày,Mã đơn,Tên hàng,Số lượng,Thành tiền,Trạng thái\n"
        "01/03/2026,D1,Sting dâu 330ml,2,20000,Hoàn thành\n"
        "02/03/2026,D2,Cà phê sữa (M),1,29000,Huỷ\n"
        "03/03/2026,D3,Sting dâu 330ml,1,10000,Hoàn thành\n",
        encoding="utf-8",
    )
    (root / "calendar.csv").write_text(
        "date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2026-03-01,7,13,1,2026,false,\n",
        encoding="utf-8",
    )
    (root / "rulebook.md").write_text(
        "# Rulebook\nDoanh thu bỏ đơn huỷ.", encoding="utf-8"
    )
    db = build_business_db(biz, tmp_path / "cache", root / "calendar.csv")
    return root, {"biz_x": db}


class ScriptedLLM:
    def __init__(self, replies):
        self.replies = replies
        self.calls = 0

    def chat(self, messages, **kw):
        text = (
            self.replies[min(self.calls, len(self.replies) - 1)]
            if isinstance(self.replies, list)
            else self.replies(messages)
        )
        self.calls += 1
        return {
            "content": text,
            "raw_content": text,
            "reasoning": "",
            "finish_reason": "stop",
            "prompt_tokens": 1,
            "completion_tokens": 1,
            "latency_s": 0.0,
        }


def test_data_layer_types_and_profile(split):
    _, dbs = split
    sb = Sandbox(dbs["biz_x"])
    res = sb.run_sql(
        'SELECT typeof("Ngày"), typeof("Thành tiền") FROM ban_hang LIMIT 1'
    )
    assert res["ok"] and "TIMESTAMP" in res["output"] and "BIGINT" in res["output"]
    assert "Hoàn thành" in schema_profile(dbs["biz_x"])
    assert sb.run_sql("SELECT * FROM read_csv('/etc/passwd')")["ok"] is False
    py = sb.run_python(
        'print(int(sql("SELECT sum(\\"Thành tiền\\") s FROM ban_hang")["s"][0]))'
    )
    assert py["ok"] and py["output"].strip() == "59000"
    assert sb.run_python("raise ValueError('x')")["ok"] is False


@pytest.mark.parametrize("changed_input", ["sales", "calendar"])
def test_source_cache_rebuilds_after_same_size_same_mtime_content_change(tmp_path, changed_input):
    import os

    from src.agent.data_layer import connect_ro, load_meta
    from src.plan.semantic import build_semantic
    from tests.conftest import _write_calendar

    biz = tmp_path / "shop"
    biz.mkdir()
    readme = "# Shop\n"
    (biz / "README.md").write_text(readme, encoding="utf-8")
    sales = biz / "Sales.csv"
    sales.write_text("Ngày,Tên hàng,SL,Giá,Thành tiền\n01/06/2026,Tea,1,100,100\n", encoding="utf-8")
    calendar = tmp_path / "calendar.csv"
    _write_calendar(calendar)
    db = build_business_db(biz, tmp_path / "cache", calendar)
    before = load_meta(db)["fingerprint"]
    sem = build_semantic("shop", db, readme, tmp_path / "semantic")
    assert sem.status == "ok", sem.checks
    with sem.connect() as con:
        assert con.execute("SELECT SUM(amount) FROM lines WHERE counted").fetchone()[0] == 100

    changed_path = sales if changed_input == "sales" else calendar
    stat = changed_path.stat()
    old = changed_path.read_bytes()
    new = old.replace(b",100,100", b",900,900") if changed_input == "sales" else old.replace(b"2026-06-01,1,", b"2026-06-01,2,")
    assert len(new) == len(old) and new != old
    changed_path.write_bytes(new)
    os.utime(changed_path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    db = build_business_db(biz, tmp_path / "cache", calendar)
    assert load_meta(db)["fingerprint"] != before
    if changed_input == "sales":
        sem = build_semantic("shop", db, readme, tmp_path / "semantic")
        with sem.connect() as con:
            assert con.execute("SELECT SUM(amount) FROM lines WHERE counted").fetchone()[0] == 900
    else:
        with connect_ro(db) as con:
            assert con.execute("SELECT weekday FROM calendar WHERE date = DATE '2026-06-01'").fetchone()[0] == 2


def test_source_cache_tracks_committed_sqlite_wal_changes(tmp_path):
    import sqlite3

    from src.agent.data_layer import connect_ro, load_meta
    from tests.conftest import _write_calendar

    biz = tmp_path / "shop"
    biz.mkdir()
    source = biz / "Sales.sqlite"
    calendar = tmp_path / "calendar.csv"
    _write_calendar(calendar)
    writer = sqlite3.connect(source)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE sales (Amount INTEGER)")
        writer.execute("INSERT INTO sales VALUES (100)")
        writer.commit()
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        writer.execute("UPDATE sales SET Amount = 200")
        writer.commit()
        db = build_business_db(biz, tmp_path / "cache", calendar)
        before = load_meta(db)["fingerprint"]
        with connect_ro(db) as con:
            assert con.execute("SELECT Amount FROM sales").fetchone()[0] == 200

        # A committed WAL update is readable even though the main database is unchanged.
        main_bytes = source.read_bytes()
        writer.execute("UPDATE sales SET Amount = 900")
        writer.commit()
        assert source.read_bytes() == main_bytes
        db = build_business_db(biz, tmp_path / "cache", calendar)
        assert load_meta(db)["fingerprint"] != before
        with connect_ro(db) as con:
            assert con.execute("SELECT Amount FROM sales").fetchone()[0] == 900
    finally:
        writer.close()


def test_yearly_sales_merge_when_only_one_workbook_has_catalog_sheets(tmp_path):
    import pandas as pd

    from src.agent.data_layer import connect_ro, load_meta
    from tests.conftest import _write_calendar

    biz = tmp_path / "shop"
    biz.mkdir()
    cols = ["Mã hóa đơn", "Ngày", "Tên hàng", "Thành tiền"]
    with pd.ExcelWriter(biz / "Sales_2025.xlsx") as writer:
        pd.DataFrame([["A", "2025-12-31", "Tea", 100]], columns=cols).to_excel(writer, sheet_name="Sales", index=False)
        pd.DataFrame([["Tea", 100]], columns=["Tên hàng", "Giá bán"]).to_excel(writer, sheet_name="Catalog", index=False)
    with pd.ExcelWriter(biz / "Sales_2026.xlsx") as writer:
        pd.DataFrame([["B", "2026-01-01", "Tea", 200]], columns=cols).to_excel(writer, sheet_name="Sales", index=False)
    _write_calendar(tmp_path / "calendar.csv")
    db = build_business_db(biz, tmp_path / "cache", tmp_path / "calendar.csv")
    sales = [t for t in load_meta(db)["tables"] if "Sales_" in t["source"] and "Catalog" not in (t["sheet"] or "")]
    assert len(sales) == 1
    with connect_ro(db) as con:
        assert con.execute(f'SELECT count(*), sum("Thành tiền") FROM "{sales[0]["name"]}"').fetchone() == (2, 300)


def test_yearly_workbooks_merge_different_counts_of_monthly_sheets(tmp_path):
    import pandas as pd

    from src.agent.data_layer import connect_ro, load_meta
    from tests.conftest import _write_calendar

    biz = tmp_path / "shop"
    biz.mkdir()
    for year, months in [(2025, 2), (2026, 3)]:
        with pd.ExcelWriter(biz / f"Ledger_{year}.xlsx") as writer:
            for month in range(1, months + 1):
                pd.DataFrame([{"Date": f"{year}-{month:02d}-01", "Amount": 100}]).to_excel(
                    writer, sheet_name=f"T{month}_{year}", index=False)
    _write_calendar(tmp_path / "calendar.csv")
    db = build_business_db(biz, tmp_path / "cache", tmp_path / "calendar.csv")
    tables = [t for t in load_meta(db)["tables"] if t["name"] != "calendar"]
    assert len(tables) == 1
    with connect_ro(db) as con:
        assert con.execute(f'SELECT count(*), sum("Amount") FROM "{tables[0]["name"]}"').fetchone() == (5, 500)


def test_mixed_workbook_unions_only_compatible_monthly_sheets(tmp_path):
    import pandas as pd

    from src.agent.data_layer import connect_ro, load_meta
    from tests.conftest import _write_calendar

    biz = tmp_path / "mixed_shop"
    biz.mkdir()
    with pd.ExcelWriter(biz / "Ledger.xlsx") as writer:
        pd.DataFrame([{"Tên hàng": "Tea", "Giá bán": 100}]).to_excel(writer, sheet_name="Catalog", index=False)
        for sheet, amount in [("T1-2026", 100), ("T2-2026", 200)]:
            pd.DataFrame([{"Ngày": "01/02/2026", "Tên hàng": "Tea", "Thành tiền": amount}]).to_excel(
                writer, sheet_name=sheet, index=False)
        pd.DataFrame([{"Ngày": "01/03/2026", "Tên hàng": "Tea", "Thành tiền": 900}]).to_excel(
            writer, sheet_name="Returns", index=False)
    _write_calendar(tmp_path / "calendar.csv")
    db = build_business_db(biz, tmp_path / "cache", tmp_path / "calendar.csv")
    tables = [t for t in load_meta(db)["tables"] if t["name"] != "calendar"]
    assert len(tables) == 3
    monthly = next(t for t in tables if "sheets unioned" in (t["sheet"] or ""))
    assert monthly["source"] == "Ledger.xlsx"
    with connect_ro(db) as con:
        assert con.execute(f'SELECT _sheet, "Thành tiền" FROM "{monthly["name"]}" ORDER BY _sheet').fetchall() == [
            ("T1-2026", 100), ("T2-2026", 200)]


def test_grounding_find_and_snap(split):
    _, dbs = split
    g = Grounder.from_db(dbs["biz_x"])
    found = g.find(["thang 3 sting dau ban bn"])
    assert found and found[0]["value"] == "Sting dâu 330ml"
    assert g.snap("sting dau 330ml")[0] == "Sting dâu 330ml"
    assert g.snap("Sting dâu 330ml")[1] is None


def test_parse_and_coerce():
    p = parse_action("THOUGHT: sum it.\nACTION: run_sql\n```sql\nSELECT 1\n```")
    assert (
        p["action"] == "run_sql"
        and p["code"] == "SELECT 1"
        and p["thought"] == "sum it."
    )
    f = parse_action("ACTION: final_answer\nTYPE: number\nVALUE: 30000")
    assert coerce_answer(f["type"], f["value"])[0] == {
        "type": "number",
        "answer": 30000,
    }
    bare = parse_action("THOUGHT: done.\nTYPE: number\nVALUE: 113")
    assert bare["action"] == "final_answer" and bare["value"] == "113" and bare["thought"] == "done."
    assert "error" in parse_action("113")
    assert coerce_answer("number", '"4.820.000"')[0] is None
    assert (
        coerce_answer("percent", "12.345")[0]["answer"] == 12.35
        or coerce_answer("percent", "12.345")[0]["answer"] == 12.34
    )
    assert coerce_answer("date", "2026-03-01 00:00:00")[0]["answer"] == "2026-03-01"
    assert coerce_answer("list", '["a"]')[0]["answer"] == ["a"]
    assert coerce_answer("boolean", "1")[0] is None


def test_runner_end_to_end_resumable(split, tmp_path):
    root, dbs = split
    replies = [
        'ACTION: run_sql\n```sql\nSELECT sum("Thành tiền") FROM ban_hang WHERE "Trạng thái" <> \'Huỷ\'\n```',
        "ACTION: final_answer\nTYPE: number\nVALUE: 30000",
    ]
    llm = ScriptedLLM(lambda msgs: replies[0] if len(msgs) == 2 else replies[1])
    pipe = Pipeline(root, dbs, llm, tmp_path / "prompts")
    qs = [
        {
            "id": "q1",
            "business_id": "biz_x",
            "question": "doanh thu thang 3",
            "as_of_date": "2026-03-05",
        },
        {
            "id": "q2",
            "business_id": "biz_x",
            "question": "sting dau ban dc bn",
            "as_of_date": "2026-03-05",
        },
    ]
    gold = {
        "q1": {"type": "number", "answer": 30000, "alias": []},
        "q2": {"type": "number", "answer": 3, "alias": []},
    }
    enc = {
        "q1": {"normalized": "doanh thu tháng 3", "min_conf": 0.99},
        "q2": {"normalized": None, "min_conf": 0.4},
    }
    out = tmp_path / "run.jsonl"
    recs = run_arm(
        pipe,
        "base",
        AgentConfig(),
        qs,
        enc,
        out,
        gold=gold,
        n_samples=2,
        workers=2,
        log=lambda s: None,
    )
    assert len(recs) == 2 and {r["correct"] for r in recs} == {1, -1}
    r1 = next(r for r in recs if r["id"] == "q1")
    assert r1["samples"][0]["messages"][0]["content_ref"].startswith("system_")
    assert r1["features"]["disagree"] is False
    df = scored(recs, DEFAULT_GATE)
    assert summarize(df)["PA"].iloc[0] == 0.0
    assert (
        gate(
            next(r for r in recs if r["id"] == "q2"), {**DEFAULT_GATE, "enc_conf": 0.5}
        )["type"]
        == "abstain"
    )
    assert tune_gate(recs)["in_sample_pa"] == 0.5
    calls = llm.calls
    run_arm(
        pipe,
        "base",
        AgentConfig(),
        qs,
        enc,
        out,
        gold=gold,
        workers=2,
        log=lambda s: None,
    )
    assert llm.calls == calls and len(read_jsonl(out)) == 2
    json.dumps(recs, default=str)


def test_data_quality_features():
    meta = {"tables": [{"name": "sales", "quality": {
        "columns": {"Ngày": {"kind": "date", "canonical": "Ngày__date", "coverage": 0.9}},
        "row_kinds": {"subtotal": 3}, "dup_rows": 2, "order_dates": {}}}]}
    step = lambda code: {"parsed": {"action": "run_sql", "code": code}}
    bad = data_quality_features(meta, {"steps": [step('SELECT sum(x) FROM sales WHERE "Ngày" LIKE \'%/03/2025\'')]})
    assert bad == {"raw_messy_used": ["Ngày"], "flags_ignored": ["sales"], "unreliable_used": []}
    good = data_quality_features(meta, {"steps": [step(
        'SELECT sum(x) FROM sales WHERE _row_kind = \'data\' AND NOT _dup AND month("Ngày__date") = 3')]})
    assert good == {"raw_messy_used": [], "flags_ignored": [], "unreliable_used": ["Ngày__date"]}


def test_exec_failure_is_bounded(split, tmp_path):
    root, dbs = split
    llm = ScriptedLLM(["ACTION: run_sql\n```sql\nSELECT nope FROM nothing\n```"])
    pipe = Pipeline(root, dbs, llm, tmp_path / "prompts")
    q = {
        "id": "q3",
        "business_id": "biz_x",
        "question": "x",
        "as_of_date": "2026-03-05",
    }
    rec = pipe.solve(q, AgentConfig(max_repairs=2), {}, 1, 0.7)
    assert (
        rec["status"] == "exec_failure" and rec["prediction"] is None and llm.calls == 3
    )


@pytest.mark.parametrize("sheets", [("04.2025", "05.2025"), ("2025.04", "2025.05"), ("T04.2025", "T05.2025")])
def test_dotted_months_keep_amounts_and_returns_separate(tmp_path, sheets):
    import pandas as pd
    from src.agent.data_layer import connect_ro, load_meta
    from tests.conftest import _write_calendar

    biz = tmp_path / "shop"
    biz.mkdir()
    with pd.ExcelWriter(biz / "Ledger.xlsx") as writer:
        for sheet, amount in [*zip(sheets, [123, 456]), ("Returns", 999)]:
            pd.DataFrame([{ "Amount": amount }]).to_excel(writer, sheet_name=sheet, index=False)
    _write_calendar(tmp_path / "calendar.csv")
    db = build_business_db(biz, tmp_path / "cache", tmp_path / "calendar.csv")
    tables = [t for t in load_meta(db)["tables"] if t["name"] != "calendar"]
    assert len(tables) == 2
    monthly = next(t for t in tables if "sheets unioned" in (t["sheet"] or ""))
    returns = next(t for t in tables if t["sheet"] == "Returns")
    with connect_ro(db) as con:
        assert con.execute(f'SELECT _sheet, "Amount" FROM "{monthly["name"]}" ORDER BY _sheet').fetchall() == list(zip(sheets, [123, 456]))
        assert con.execute(f'SELECT "Amount" FROM "{returns["name"]}"').fetchall() == [(999,)]
