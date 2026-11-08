"""Business metadata: validation of LLM output, verification queries, entity links, prompt wiring."""

import json

import pytest

from src.agent.data_layer import build_business_db
from src.agent.loop import AgentConfig
from src.agent.metadata import EntityLinks, build_metadata, extract_json, render_link, value_overlaps
from src.agent.runner import Pipeline
from tests.test_agent import ScriptedLLM


@pytest.fixture
def ledger(tmp_path):
    root = tmp_path / "split"
    biz = root / "data" / "biz_l"
    biz.mkdir(parents=True)
    (biz / "README.md").write_text(
        "# biz_l\nSổ bán hàng điện thoại. Các dòng cùng **STT** là một đơn. Ghi chú ghi khách trả lại. "
        "Sheet ghi tắt cho tên đầy đủ và loại hàng.", encoding="utf-8")
    (biz / "so_ban_hang.csv").write_text(
        "Ngày,STT,Hàng,SL,Thành tiền,Ghi chú\n"
        "01/03/2026,1,Sạc 25W SS,1,250000,\n"
        "01/03/2026,1,IP15 128,1,18000000,\n"
        "02/03/2026,2,Sạc 25W SS,2,500000,khách trả lại\n"
        "03/03/2026,3,Cáp C,1,90000,\n", encoding="utf-8")
    (biz / "ghi_tat.csv").write_text(
        "Ghi tắt,Tên hàng,Loại\n"
        "Sạc 25W SS,Củ sạc nhanh 25W Samsung,phụ kiện\n"
        "IP15 128,iPhone 15 128GB,máy mới\n"
        "Cáp C,Cáp Type-C 1m,phụ kiện\n", encoding="utf-8")
    (root / "calendar.csv").write_text(
        "date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n2026-03-01,7,13,1,2026,false,\n",
        encoding="utf-8")
    (root / "rulebook.md").write_text("# Rulebook\nDoanh thu bỏ đơn huỷ, đơn trả.", encoding="utf-8")
    db = build_business_db(biz, tmp_path / "cache", root / "calendar.csv")
    return root, {"biz_l": db}


LLM_JSON = {
    "industry": "phone_shop",
    "data_until": "2026-03-31",
    "recorded": {"customer_codes": False, "time_of_day": False},
    "not_recorded": ["giá vốn"],
    "tables": [{"table": "so_ban_hang", "role": "sales_lines", "row_is": "một dòng hàng"},
               {"table": "ghi_tat", "role": "legend"}, {"table": "khong_co", "role": "other"}],
    "orders": {"lines": "so_ban_hang", "order_key": "so_ban_hang.STT", "row_is_order": False,
               "item": "so_ban_hang.Hàng", "order_level_columns": ["so_ban_hang.Ghi chú", "so_ban_hang.Không có"]},
    "status": {"source": "notes", "column": "so_ban_hang.Ghi chú", "values": {"khách trả lại": "returned", "huỷ": "cancelled", "x": "weird"},
               "default": "completed"},
    "measures": {"line_revenue": "so_ban_hang.Thành tiền", "quantity": "so_ban_hang.SL", "non_product_lines": []},
    "time": {"order_date": "so_ban_hang.Ngày"},
    "dimensions": {"product_name": "ghi_tat.Tên hàng"},
    "lookups": {"legends": [{"short": "ghi_tat.Ghi tắt", "full": "ghi_tat.Tên hàng", "category": "ghi_tat.Loại",
                             "used_in": "so_ban_hang.Hàng"}]},
}


def test_extract_json_tolerates_fences_and_text():
    obj, err = extract_json('Here:\n```json\n{"a": 1}\n```')
    assert obj == {"a": 1} and err is None
    assert extract_json("no json")[0] is None


def test_value_overlaps_finds_legend(ledger):
    _, dbs = ledger
    ov = value_overlaps(dbs["biz_l"])
    assert any(o["column"] == "so_ban_hang.Hàng" and o["lookup"] == "ghi_tat.Ghi tắt" and o["share"] == 1.0 for o in ov)


def test_build_metadata_validates_verifies_and_links(ledger, tmp_path):
    root, dbs = ledger
    llm = ScriptedLLM(["not json", "```json\n" + json.dumps(LLM_JSON, ensure_ascii=False) + "\n```"])
    out = tmp_path / "meta" / "biz_l.json"
    rec = build_metadata("biz_l", dbs["biz_l"], (root / "data/biz_l/README.md").read_text(), llm, out, log=lambda s: None)
    assert llm.calls == 2 and out.exists() and rec["error"] is None
    rejected = {r["value"] for r in rec["rejected_refs"]}
    assert {"khong_co", "so_ban_hang.Không có"} <= rejected
    assert rec["metadata"]["status"]["values"] == {"khách trả lại": "returned", "huỷ": "cancelled"}
    checks = {c["id"]: c for c in rec["checks"]}
    assert checks["orders.order_key"]["passed"] and "3 distinct orders" in checks["orders.order_key"]["result"]
    assert checks["status.values:khách trả lại"]["passed"] and not checks["status.values:huỷ"]["passed"]
    assert checks["lookups.legends[0]"]["passed"] and checks["time.order_date"]["passed"]
    link = next(e for e in rec["entities"] if e["name"] == "Củ sạc nhanh 25W Samsung")
    assert link["written_as"] == {"so_ban_hang.Hàng": "Sạc 25W SS"} and link["attrs"]["category"] == "phụ kiện"
    assert "Sạc 25W SS" in render_link(link)
    assert "order_key: so_ban_hang.STT" in rec["card"] and "⚠" in rec["card"]
    found = EntityLinks(rec["entities"]).annotate(["thang 3 cu sac nhanh 25w samsung ban duoc bao nhieu"], [])
    assert [e["name"] for e in found] == ["Củ sạc nhanh 25W Samsung"]
    assert build_metadata("biz_l", dbs["biz_l"], (root / "data/biz_l/README.md").read_text(), llm,
                          out, log=lambda s: None) == rec and llm.calls == 2


@pytest.mark.parametrize("change", ["readme", "source", "legacy"])
def test_metadata_cache_rejects_changed_inputs(ledger, tmp_path, change):
    root, dbs = ledger
    out = tmp_path / "meta" / "biz_l.json"
    llm = ScriptedLLM([json.dumps(LLM_JSON, ensure_ascii=False)])
    readme = (root / "data/biz_l/README.md").read_text()
    before = build_metadata("biz_l", dbs["biz_l"], readme, llm, out, log=lambda s: None)
    if change == "readme":
        readme += "\nAdditional source convention.\n"
    elif change == "source":
        sales = root / "data/biz_l/so_ban_hang.csv"
        sales.write_text(sales.read_text().replace("250000", "350000"))
        build_business_db(sales.parent, dbs["biz_l"].parent, root / "calendar.csv")
    else:
        before.pop("fingerprint", None)
        out.write_text(json.dumps(before, ensure_ascii=False))
    after = build_metadata("biz_l", dbs["biz_l"], readme, llm, out, log=lambda s: None)
    assert llm.calls == 2
    assert after.get("fingerprint") and after.get("fingerprint") != before.get("fingerprint")


def test_failed_build_is_not_cached_and_retried(ledger, tmp_path):
    root, dbs = ledger
    out = tmp_path / "meta" / "biz_l.json"
    out.parent.mkdir(parents=True)
    out.write_text(json.dumps({"error": "no JSON object found", "card": "industry: other", "entities": []}))
    bad = ScriptedLLM(["thinking ran out"])
    rec = build_metadata("biz_l", dbs["biz_l"], "", bad, out, log=lambda s: None)
    assert rec["error"] and bad.calls == 2 and not out.exists() and out.with_suffix(".failed.json").exists()
    assert Pipeline(root, dbs, bad, tmp_path / "prompts", metadata_dir=out.parent).business_metadata("biz_l") is None
    good = ScriptedLLM([json.dumps(LLM_JSON, ensure_ascii=False)])
    assert not build_metadata("biz_l", dbs["biz_l"], "", good, out, log=lambda s: None)["error"]
    assert good.calls == 1 and out.exists() and not out.with_suffix(".failed.json").exists()


def test_pipeline_uses_metadata_only_when_enabled(ledger, tmp_path):
    root, dbs = ledger
    build_metadata("biz_l", dbs["biz_l"], "", ScriptedLLM([json.dumps(LLM_JSON, ensure_ascii=False)]),
                   tmp_path / "meta" / "biz_l.json", log=lambda s: None)
    seen = []
    llm = ScriptedLLM(lambda msgs: seen.append([dict(m) for m in msgs]) or "ACTION: final_answer\nTYPE: number\nVALUE: 1")
    pipe = Pipeline(root, dbs, llm, tmp_path / "prompts", metadata_dir=tmp_path / "meta")
    q = {"id": "q", "business_id": "biz_l", "question": "cu sac nhanh 25w samsung ban duoc bao nhieu", "as_of_date": "2026-03-05"}
    plain = pipe.solve(q, AgentConfig(), {}, 1, 0.7)
    with_meta = pipe.solve(q, AgentConfig(metadata=True), {}, 1, 0.7)
    assert "## Business metadata" not in seen[0][0]["content"] and plain["links"] == []
    assert "## Business metadata" in seen[1][0]["content"] and "Sạc 25W SS" in seen[1][1]["content"]
    assert with_meta["links"] == ["Củ sạc nhanh 25W Samsung"]


@pytest.mark.parametrize("recover", [True, False])
def test_metadata_http_exception_is_serialized_and_fallback_is_bounded(ledger, tmp_path, recover, model_http):
    from src.agent.llm import LLMClient

    calls = []
    def boundary(path, body):
        if path == "/tokenize":
            return 200, {"count": 24219, "max_model_len": 32768, "tokens": []}
        calls.append(body)
        if len(calls) == 1 or not recover:
            return 400, {"error": {"message": "request rejected"}}
        return 200, {"id": "r", "object": "chat.completion", "created": 1, "model": "gemma",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 24219, "completion_tokens": 1, "total_tokens": 24220}}
    llm = LLMClient(model_http(boundary), "gemma")
    out = tmp_path / "meta.json"
    rec = build_metadata("shop", ledger[1]["biz_l"], "", llm, out, log=lambda s: None)
    assert len(calls) == 2
    assert [c["max_tokens"] for c in calls] == [8549, 8000]
    assert rec["replies"][0]["error"]
    persisted = out if recover else out.with_suffix(".failed.json")
    assert json.loads(persisted.read_text())["replies"][0]["error"]
    assert bool(rec["error"]) is not recover


def test_over_context_metadata_never_sends_invalid_chat(ledger, tmp_path, model_http):
    from src.agent.llm import LLMClient

    counted, chats = [], []
    def boundary(path, body):
        if path == "/tokenize":
            counted.append(body)
            return 200, {"count": 34065, "max_model_len": 32768, "tokens": []}
        chats.append(body)
        return 400, {"error": {"message": "over-context input reached chat"}}
    llm = LLMClient(model_http(boundary), "gemma")
    out = tmp_path / "meta.json"
    rec = build_metadata("shop", ledger[1]["biz_l"], "", llm, out, log=lambda s: None)
    assert not chats and len(counted) >= 2
    assert rec["error"] and out.with_suffix(".failed.json").exists()
    assert all(c["chat_template_kwargs"]["enable_thinking"] in (True, False) for c in counted)


@pytest.fixture
def model_http():
    """Only replace the external model HTTP service; use the real SDK and client."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    servers = []
    def start(boundary):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status, result = boundary(self.path, body)
                data = json.dumps(result).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return f"http://127.0.0.1:{server.server_port}/v1"
    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join()


def test_metadata_compacts_repeated_schema_and_preserves_references(ledger, tmp_path, model_http):
    from src.agent.llm import LLMClient

    root, dbs = ledger
    source = root / "data/biz_l/so_ban_hang.csv"
    (source.parent / "archive.csv").write_text(source.read_text())
    db = build_business_db(source.parent, dbs["biz_l"].parent, root / "calendar.csv")
    counted, chats = [], []
    def boundary(path, body):
        prompt = body["messages"][0]["content"]
        if path == "/tokenize":
            counted.append(prompt)
            count = 34065 if "sample rows:" in prompt else 24219
            return 200, {"count": count, "max_model_len": 32768, "tokens": []}
        chats.append(body)
        return 200, {"id": "r", "object": "chat.completion", "created": 1, "model": "gemma",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 24219, "completion_tokens": 1, "total_tokens": 24220}}
    llm = LLMClient(model_http(boundary), "gemma")
    rec = build_metadata("shop", db, "", llm, tmp_path / "meta.json", log=lambda s: None)
    assert rec["error"] is None and len(counted) == 2 and len(chats) == 1
    compact = chats[0]["messages"][0]["content"]
    assert len(compact) < len(counted[0])
    for table in ("so_ban_hang", "archive"):
        for column in ("Ngày", "STT", "Hàng", "SL", "Thành tiền", "Ghi chú"):
            assert f"{table}.{column}" in compact
    for column in ("Ghi tắt", "Tên hàng", "Loại"):
        assert f"ghi_tat.{column}" in compact
    for column in ("date", "weekday", "lunar_day", "lunar_month", "lunar_year", "lunar_leap", "holiday"):
        assert f"calendar.{column}" in compact
    assert chats[0]["max_tokens"] == 8549
