import json

import pytest

from src.plan.examples import ExamplePool, mask
from src.plan.prompt import build_messages, extract_plan, repair_message
from src.plan.schema import MVP_COMPARE, ENABLED_MEASURES, PlanError, validate


def test_extract_last_json_block():
    t = 'nghĩ...\n```json\n{"type":"number"}\n```\nrồi\n```json\n{"type":"percent"}\n```'
    assert extract_plan(t) == {"type": "percent"}


@pytest.mark.parametrize("t", ["no json here", '```json\n{"type": "number",\n```'])
def test_extract_errors(t):
    with pytest.raises(PlanError):
        extract_plan(t)


def test_extract_error_messages():
    with pytest.raises(PlanError, match="no JSON plan found"):
        extract_plan("hello")
    with pytest.raises(PlanError, match="invalid JSON"):
        extract_plan('```json\n{"type": "number",\n```')


def test_extract_bare_balanced_object():
    assert extract_plan('ok {"a": 1} then {"type": "x", "b": {"c": "}"}} end') == {"type": "x", "b": {"c": "}"}}


def test_extract_brace_after_escaped_quote():
    t = 'x {"type":"unsupported","reason":"a \\" } b"} y'
    assert extract_plan(t) == {"type": "unsupported", "reason": 'a " } b'}


def test_extract_escaped_backslash_before_quote():
    t = 'x {"a":"p\\\\","b":"}"} y'
    assert extract_plan(t) == {"a": "p\\", "b": "}"}


def test_extract_non_object():
    with pytest.raises(PlanError):
        extract_plan("```json\n[1, 2]\n```")


def test_mask():
    assert mask("Doanh thu tháng 3/2026?") == "doanh thu thang #/#?"


def test_pick_excludes_same_business():
    pool = ExamplePool.load("src/plan/examples.jsonl")
    ex = pool.pick("doanh thu tháng này", "biz_102", k=2)
    assert len(ex) == 2 and all(e["business_id"] != "biz_102" for e in ex)


def test_pick_is_deterministic_and_filters_enabled():
    pool = ExamplePool.load("src/plan/examples.jsonl")
    q = "doanh thu tháng 3/2026 là bao nhiêu"
    assert pool.pick(q, "biz_102", k=3) == pool.pick(q, "biz_102", k=3)
    only = pool.pick(q, "biz_102", k=5, enabled={"order_count"})
    assert only and all('"measure": "order_count"' in json.dumps(e["plan"], ensure_ascii=False) for e in only)


def test_examples_file_is_mvp_only():
    pool = ExamplePool.load("src/plan/examples.jsonl")
    assert pool.rows
    for r in pool.rows:
        validate(r["plan"], ENABLED_MEASURES)
        assert set(r) == {"business_id", "question", "as_of_date", "plan"}
        for p in r["plan"].get("items", [r["plan"]]):
            if p.get("compare"):
                assert p["compare"]["kind"] in MVP_COMPARE


def test_pick_ranks_by_similarity_then_question():
    def row(q, b="b1"):
        return {"business_id": b, "question": q, "as_of_date": "2026-01-01",
                "plan": {"type": "number", "measure": "revenue"}}
    pool = ExamplePool([row("zeta doanh thu"), row("alpha doanh thu"), row("doanh thu thang 3"),
                        row("doanh thu thang 3 hom nay", "b0")])
    got = [e["question"] for e in pool.pick("doanh thu thang 3", "b0", k=3)]
    assert got == ["doanh thu thang 3", "alpha doanh thu", "zeta doanh thu"]


def test_messages_hide_disabled_measures(tiny_sem):
    msgs = build_messages("bao nhiêu đơn hôm nay", "2026-06-16", tiny_sem, {"order_count"}, [], [])
    assert "order_count" in msgs[0]["content"] and "| qty |" not in msgs[0]["content"]
    assert "| revenue |" not in msgs[0]["content"]
    assert "unsupported" in msgs[0]["content"] and "Parser side" not in msgs[0]["content"]


@pytest.mark.parametrize("enabled", [{"order_count"}, set(ENABLED_MEASURES)])
def test_system_prompt_has_no_writer_notes(tiny_sem, enabled):
    system = build_messages("q", "2026-06-16", tiny_sem, enabled, [], [])[0]["content"]
    for w in ("freeze", "src/datamate", "tests/fixtures", "spec writer", "the writer", "oracle"):
        assert w not in system.lower()
    assert "`unsupported`" in system and "`unanswerable`" in system


def test_profile_lists_rulebook_enabled_measures(tiny_sem):
    u = build_messages("q", "2026-06-16", tiny_sem, {"revenue", "debt_left"}, [], [])[1]["content"]
    profile = json.loads(u.split("## Business profile\n", 1)[1].split("\n\n", 1)[0])
    assert profile["measures"] == ["debt_left", "revenue"]


def test_system_prompt_never_asks_for_unanswerable(tiny_sem):
    system = build_messages("q", "2026-06-16", tiny_sem, set(ENABLED_MEASURES), [], [])[0]["content"]
    assert "boolean|unanswerable" not in system and '{"type": "unanswerable"' not in system
    assert '{"type":"unanswerable"' not in system and "still write the measure plan" in system


def test_pick_skips_unanswerable_examples():
    pool = ExamplePool.load("src/plan/examples.jsonl")
    assert any(r["plan"]["type"] == "unanswerable" for r in pool.rows)
    got = pool.pick("nhân viên nào có tay nghề cao nhất tiệm", "biz_000", k=len(pool.rows))
    assert got and all(e["plan"]["type"] != "unanswerable" for e in got)


def test_messages_user_content(tiny_sem):
    cands = [{"value": "Cà phê sữa", "score": 1.0, "where": ["item"]}]
    ex = [{"business_id": "biz_x", "question": "doanh thu hôm qua", "as_of_date": "2026-01-02",
           "plan": {"type": "number", "measure": "revenue", "args": {}, "period": {"kind": "yesterday"}}}]
    msgs = build_messages("dthu hqua", "2026-06-16", tiny_sem, {"revenue"}, cands, ex)
    assert [m["role"] for m in msgs] == ["system", "user"]
    u = msgs[1]["content"]
    assert "Cà phê sữa" in u and "doanh thu hôm qua" in u and "```json" in u and "dthu hqua" in u and "2026-06-16" in u
    assert msgs == build_messages("dthu hqua", "2026-06-16", tiny_sem, {"revenue"}, cands, ex)


def test_repair_message():
    m = repair_message("unknown measure 'x'")
    assert m["role"] == "user"
    assert m["content"] == "The plan failed: unknown measure 'x'. Return a corrected plan in one ```json block."


def test_structured_prompt_and_parser_require_bare_whole_object(tiny_sem):
    msgs=build_messages("X", "2026-01-01", tiny_sem, {"revenue"}, [], [], structured_output=True)
    assert "one bare JSON object" in msgs[0]["content"]
    assert "finish with exactly one ```json" not in msgs[0]["content"]
    assert "```json" not in repair_message("invalid",structured_output=True)["content"]
    assert extract_plan('{"type":"unsupported"}',structured_output=True)=={"type":"unsupported"}
    with pytest.raises(PlanError):
        extract_plan('extra {"type":"unsupported"}',structured_output=True)


def test_prompt_limits_recorded_fields_to_selected_surface(tiny_sem):
    from copy import copy
    sem=copy(tiny_sem)
    sem.profile={**tiny_sem.profile,"fields":["staff","debt_age"]}
    msgs=build_messages("X","2026-01-01",sem,{"revenue"},[],[],fields={"staff"})
    profile=json.loads(msgs[1]["content"].split("## Business profile\n",1)[1].split("\n\n",1)[0])
    assert profile["fields"]==["staff"]


def test_source_only_prompt_freezes_legacy_dsl_while_extended_reads_live_docs(tiny_sem):
    import hashlib
    from src.plan.prompt import dsl_text
    from src.plan.json_schema import CORE_MEASURES
    # Core DSL text is a frozen control artifact, not a view of extended grammar.
    core=dsl_text(set(CORE_MEASURES))
    assert "age_buckets" not in core and "debt_age_bucket" not in core
    assert hashlib.sha256(core.encode()).hexdigest()=="5f2284484fc51940f5d4624180e2dda3f16d54c46a2bc74f4ff3f5860bc09764"
    extended=dsl_text(set(CORE_MEASURES),extended_tools=True)
    assert "age_buckets" in extended and "debt_age_bucket" in extended
    default=build_messages("X","2026-01-01",tiny_sem,set(CORE_MEASURES),[],[])[0]["content"]
    enabled=build_messages("X","2026-01-01",tiny_sem,set(CORE_MEASURES),[],[],extended_tools=True)[0]["content"]
    assert "age_buckets" not in default and "age_buckets" in enabled


def test_source_only_profile_hides_new_executable_attributes(tiny_sem):
    from copy import copy
    sem=copy(tiny_sem)
    sem.profile={**tiny_sem.profile,"fields":["staff","brand","rx","size"],"size_basis":"catalogue",
        "top_values":{"staff":["A"],"brand":["North"],"rx":[True],"size":["S"]},
        "attribute_values":{"brand":["North"],"rx":[True],"size":["S"]},
        "attribute_basis":{"brand":"catalogue","size":"catalogue"},
        "capabilities":{"repair_tickets":{"status":"available"}},"rx_complement":True}
    def profile(extended):
        content=build_messages("X","2026-06-16",sem,{"revenue"},[],[],extended_tools=extended)[1]["content"]
        return json.loads(content.split("## Business profile\n",1)[1].split("\n\n",1)[0])
    core,extended=profile(False),profile(True)
    assert core["fields"]==["staff"] and core["top_values"]=={"staff":["A"]}
    assert not core.get("attribute_values") and not core.get("attribute_basis") and not core.get("capabilities")
    assert "size_basis" not in core and "rx_complement" not in core
    assert extended["fields"]==["staff","brand","rx","size"] and extended["attribute_values"]["brand"]==["North"]
    sem.profile={**sem.profile,"size_basis":"cafe_suffix"}
    assert profile(False)["fields"]==["staff","size"]


@pytest.fixture
def capability_stress_sem(tiny_sem):
    from copy import copy
    sem=copy(tiny_sem)
    row_keys=[f"{i:064x}" for i in range(100_000)]
    sem.profile={**tiny_sem.profile,"capabilities":{
        "invoice_extras":{"status":"available","reason":None,"rows":100_000,"valid_rows":90_000,"null_rows":10_000,
            "date_range":["2026-01-01","2026-06-30"],
            "row_details":{"keys":row_keys},
            "sources":[{"table":"sales","source_id":"source-a","source_ids":["source-a","source-b"],
                        "columns":{"order_id":"Ticket","amount":"Discount"},
                        "roles":{"Ticket":"order_id","Discount":"amount"},
                        "row_keys":row_keys,"row_provenance":{"keys":row_keys}}]},
        "lots":{"status":"error","reason":"missing expiry column","rows":3,"valid_rows":0,"null_rows":3,
                "date_range":[None,None],"sources":[]}}}
    return sem


_COMPACT_CAPABILITIES={
    "invoice_extras":{"status":"available","reason":None,"rows":100_000,"valid_rows":90_000,"null_rows":10_000,
        "date_range":["2026-01-01","2026-06-30"],
        "sources":[{"table":"sales","source_id":"source-a","source_ids":["source-a","source-b"],
                    "columns":{"order_id":"Ticket","amount":"Discount"},
                    "roles":{"Ticket":"order_id","Discount":"amount"}}]},
    "lots":{"status":"error","reason":"missing expiry column","rows":3,"valid_rows":0,"null_rows":3,
            "date_range":[None,None],"sources":[]}}


def test_extended_prompt_summarizes_100k_row_provenance_without_mutating_cache(capability_stress_sem):
    import hashlib
    sem=capability_stress_sem
    before=hashlib.sha256(json.dumps(sem.profile,sort_keys=True).encode()).hexdigest()
    keys=sem.profile["capabilities"]["invoice_extras"]["sources"][0]["row_keys"]
    messages=build_messages("X","2026-06-16",sem,{"revenue"},[],[],extended_tools=True)
    assert sum(len(m["content"]) for m in messages)<40_000
    profile=json.loads(messages[1]["content"].split("## Business profile\n",1)[1].split("\n\n",1)[0])
    assert profile["capabilities"]==_COMPACT_CAPABILITIES
    assert keys is sem.profile["capabilities"]["invoice_extras"]["sources"][0]["row_keys"] and len(keys)==100_000
    assert hashlib.sha256(json.dumps(sem.profile,sort_keys=True).encode()).hexdigest()==before


def test_blind_extractor_uses_same_compact_capability_metadata(capability_stress_sem):
    import hashlib
    from src.plan.names import NameIndex
    from src.plan.pipeline import PlanConfig
    from tests.test_plan_pipeline import Q,ScriptedPlanner,_pipe
    sem=capability_stress_sem
    before=hashlib.sha256(json.dumps(sem.profile,sort_keys=True).encode()).hexdigest()
    llm=ScriptedPlanner([('{"fields":{}}',"stop")])
    pipe=_pipe(sem,llm)
    pipe._sems[Q["business_id"]]=(sem,NameIndex.from_semantic(sem))
    contract,telemetry=pipe._intent(Q,PlanConfig(intent_checks=True,intent_source="model",extended_tools=True))
    messages=llm.calls[0][0]
    assert sum(len(m["content"]) for m in messages)<40_000
    assert json.loads(messages[1]["content"])["profile"]["capabilities"]==_COMPACT_CAPABILITIES
    assert hashlib.sha256(json.dumps(sem.profile,sort_keys=True).encode()).hexdigest()==before
    assert telemetry["call_error"] is None and contract["origin"]=="model"
