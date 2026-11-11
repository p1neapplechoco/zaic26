import shutil
import zlib
from pathlib import Path

import pytest

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig, PlanPipeline
from tests.conftest import GOOD_REPLY, UNSUPPORTED_REPLY

ROOT = Path(__file__).resolve().parent.parent
Q = {"id": "q_t", "business_id": "biz_tiny", "question": "doanh thu tháng này", "as_of_date": "2026-06-16"}


def _pipe(sem, llm):
    return PlanPipeline(ROOT / "data" / "train", {}, sem.path.parent, llm,
                        ExamplePool.load(ROOT / "src" / "plan" / "examples.jsonl"))


@pytest.fixture
def pipe_tiny(tiny_sem):
    return lambda llm: _pipe(tiny_sem, llm)


def test_repair_then_answer(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(["no json", GOOD_REPLY])).run_sample(Q, 0, PlanConfig(n_samples=1))
    assert s["status"] == "answered" and s["answer"] == {"type": "number", "answer": 50000}
    assert len(s["errors"]) == 1 and s["sql"]


def test_repairs_are_capped(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(["x"] * 10)).run_sample(Q, 0, PlanConfig(max_repairs=2))
    assert s["status"] == "failed" and len(s["errors"]) == 3


def test_truncated_reply_is_repaired(pipe_tiny, FakeLLM):
    llm = FakeLLM([('```json\n{"type":', "length"), GOOD_REPLY])
    assert pipe_tiny(llm).run_sample(Q, 0, PlanConfig())["status"] == "answered"


def test_llm_down_is_llm_error(pipe_tiny, FakeLLM):
    s = pipe_tiny(FakeLLM(raise_exc=ConnectionError("down"))).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "llm_error" and s["answer"] is None


def test_seeds_fixed_per_question_and_sample(pipe_tiny, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    rec = pipe_tiny(llm).solve(Q, PlanConfig(early_stop=False), {}, 3, 0.6)
    assert llm.seeds == [zlib.crc32(f"{Q['id']}|{i}".encode()) for i in range(3)]
    assert rec["prediction"] == {"type": "number", "answer": 50000} and rec["features"]["disagree"] is False


def test_disagreeing_samples_abstain(pipe_tiny, FakeLLM):
    other = GOOD_REPLY.replace("revenue", "order_count")
    rec = pipe_tiny(FakeLLM([GOOD_REPLY, other, UNSUPPORTED_REPLY])).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert [s["status"] for s in rec["samples"]] == ["answered", "answered", "unsupported"]
    assert rec["prediction"] is None and rec["status"] == "no_agreement"
    assert rec["features"]["disagree"] is True and rec["features"]["exec_failure"] is False


@pytest.mark.parametrize("reply,status", [(UNSUPPORTED_REPLY, "unsupported"), ("not json", "failed")])
def test_two_failed_samples_skip_third_that_cannot_form_agreement(pipe_tiny, FakeLLM, reply, status):
    llm = FakeLLM([reply, reply, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(max_repairs=0), {}, 3, 0.6)
    assert rec["prediction"] is None and rec["status"] == "all_failed"
    assert [s["status"] for s in rec["samples"]] == [status, status]
    assert [s["i"] for s in rec["samples"]] == [0, 1]
    assert all(len(s["attempts"]) == 1 for s in rec["samples"])
    assert llm.calls == 2


def test_one_answer_and_one_failure_still_need_third_sample(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, GOOD_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert rec["prediction"] == {"type": "number", "answer": 50000} and rec["status"] == "agree"
    assert len(rec["samples"]) == llm.calls == 3


def test_no_answer_early_stop_can_be_disabled(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, UNSUPPORTED_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(early_stop=False), {}, 3, 0.6)
    assert rec["prediction"] is None and rec["status"] == "no_agreement"
    assert len(rec["samples"]) == llm.calls == 3


def test_two_failures_do_not_stop_four_sample_run(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY, UNSUPPORTED_REPLY, GOOD_REPLY, GOOD_REPLY])
    rec = pipe_tiny(llm).solve(Q, PlanConfig(), {}, 4, 0.6)
    assert rec["prediction"] == {"type": "number", "answer": 50000} and rec["status"] == "agree"
    assert len(rec["samples"]) == llm.calls == 4


def test_unsupported_stops_without_repair(pipe_tiny, FakeLLM):
    llm = FakeLLM([UNSUPPORTED_REPLY])
    s = pipe_tiny(llm).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "unsupported" and s["answer"] is None and llm.calls == 1


def test_llm_unanswerable_plan_is_not_an_answer(pipe_tiny, FakeLLM):
    llm = FakeLLM(['```json\n{"type":"unanswerable","reason":"khong co"}\n```'] * 3)
    p = pipe_tiny(llm)
    s = p.run_sample(Q, 0, PlanConfig())
    assert s["status"] == "unsupported" and s["answer"] is None and llm.calls == 1
    assert p.solve(Q, PlanConfig(), {}, 2, 0.6)["prediction"] is None


def test_llm_unanswerable_list_item_is_not_an_answer(pipe_tiny, FakeLLM):
    reply = ('```json\n{"type":"list","items":[{"type":"number","measure":"revenue","period":{"kind":"this_month"}},'
             '{"type":"unanswerable","reason":"x"}]}\n```')
    s = pipe_tiny(FakeLLM([reply])).run_sample(Q, 0, PlanConfig())
    assert s["status"] == "unsupported" and s["answer"] is None


def test_measure_missing_from_shop_is_engine_unanswerable(pipe_tiny, tiny_sem, FakeLLM):
    llm = FakeLLM(['```json\n{"type":"number","measure":"debt_left"}\n```'] * 3)
    p = pipe_tiny(llm)
    assert "debt_left" in p.enabled and "debt_left" not in tiny_sem.profile["measures"]
    rec = p.solve(Q, PlanConfig(), {}, 3, 0.6)
    assert "| debt_left |" in rec["samples"][0]["messages"][0]["content"]
    assert rec["prediction"]["type"] == "unanswerable" and rec["status"] == "agree"


def test_changed_global_rulebook_row_makes_no_llm_call(tiny_sem, FakeLLM, tmp_path):
    rulebook = (ROOT / "data" / "train" / "rulebook.md").read_text(encoding="utf-8")
    edited = rulebook.replace("| Ngày không ghi năm | năm của sheet chứa dòng đó |", "| Ngày không ghi năm | năm hiện tại |")
    assert edited != rulebook
    (tmp_path / "rulebook.md").write_text(edited, encoding="utf-8")
    shutil.copy(ROOT / "data" / "train" / "calendar.csv", tmp_path / "calendar.csv")
    llm = FakeLLM([GOOD_REPLY] * 3)
    p = PlanPipeline(tmp_path, {}, tiny_sem.path.parent, llm, ExamplePool.load(ROOT / "src" / "plan" / "examples.jsonl"))
    rec = p.solve(Q, PlanConfig(), {}, 3, 0.6)
    assert llm.calls == 0 and rec["prediction"] is None
    assert [s["status"] for s in rec["samples"]] == ["guarded"] * 2


def test_norm_fail_makes_no_llm_call(tiny_sem_broken, FakeLLM):
    llm = FakeLLM([GOOD_REPLY])
    s = _pipe(tiny_sem_broken, llm).run_sample({**Q, "business_id": "biz_bad"}, 0, PlanConfig())
    assert s["status"] == "failed" and s["errors"] == ["norm_fail"] and llm.calls == 0

class ScriptedPlanner:
    def __init__(self, replies, budget=None):
        self.replies = iter(replies)
        self.calls = []
        self.budget = budget
        self.budget_calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return {"content": reply[0], "finish_reason": reply[1], "prompt_tokens": 31,
                "completion_tokens": 17, "latency_s": .1, "reasoning": "private thought"}

    def context_budget(self, messages, max_tokens, thinking=False):
        self.budget_calls.append((messages, max_tokens, thinking))
        if self.budget is None:
            raise RuntimeError("unknown tokenizer")
        return self.budget


def test_short_cutoff_restarts_original_request_and_consumes_repair_slot(pipe_tiny):
    llm = ScriptedPlanner([("TRUNCATED PRIVATE", "length"), ("bad", "stop"), (GOOD_REPLY, "stop")])
    rec = pipe_tiny(llm).run_sample(Q, 0, PlanConfig(cutoff_recovery="short"))
    assert rec["status"] == "answered" and len(llm.calls) == 3
    fresh, kwargs = llm.calls[1]
    assert kwargs["thinking"] is False and kwargs["max_tokens"] == 1024
    assert fresh[:2] == llm.calls[0][0]
    assert "TRUNCATED PRIVATE" not in str(fresh) and "private thought" not in str(rec)
    assert llm.calls[2][1]["max_tokens"] == 4096
    assert [(a["mode"], a["finish_reason"], a["completion_tokens"]) for a in rec["attempts"]] == [
        ("initial", "length", 17), ("cutoff_fresh", "stop", 17), ("repair", "stop", 17)]


@pytest.mark.parametrize("budget,want", [({"input_tokens": 100, "max_model_len": 9000, "max_tokens":8192},8192),
                                       ({"input_tokens": 1000, "max_model_len": 9000, "max_tokens":8000},4096), (None,4096)])
def test_large_retry_requires_exact_fresh_request_fit(pipe_tiny, budget, want):
    llm = ScriptedPlanner([("cut", "length"), (GOOD_REPLY,"stop")], budget)
    rec = pipe_tiny(llm).run_sample(Q, 0, PlanConfig(cutoff_recovery="larger"))
    assert rec["status"] == "answered" and llm.calls[1][1]["max_tokens"] == want
    assert llm.budget_calls[0][1:] == (8192, True)
    if want == 8192:
        assert llm.budget_calls[0][0] == llm.calls[1][0]
    else:
        assert "cutoff_large_skipped_context" in rec["errors"]


def test_legacy_cutoff_keeps_history_and_unstructured_client_compatibility(pipe_tiny):
    llm = ScriptedPlanner([("cut", "length"), (GOOD_REPLY,"stop")])
    rec = pipe_tiny(llm).run_sample(Q, 0, PlanConfig())
    assert rec["status"] == "answered"
    assert llm.calls[1][0][2] == {"role":"assistant", "content":"cut"}
    assert "response_format" not in llm.calls[0][1]


def test_attempt_error_has_unknown_usage_instead_of_zero(pipe_tiny):
    llm = ScriptedPlanner([ConnectionError("offline")])
    rec = pipe_tiny(llm).run_sample(Q, 0, PlanConfig())
    assert rec["attempts"][0]["completion_tokens"] is None
    assert rec["attempts"][0]["finish_reason"] is None
    assert rec["attempts"][0]["call_error"] == "ConnectionError: offline"


def test_structured_arm_parses_whole_final_and_never_downgrades(pipe_tiny):
    llm = ScriptedPlanner([('prefix {"type":"number","measure":"revenue"}', "stop"),
                           ('{"type":"number","measure":"revenue","period":{"kind":"this_month"}}', "stop")])
    rec = pipe_tiny(llm).run_sample(Q, 0, PlanConfig(structured_output=True))
    assert rec["status"] == "answered" and len(rec["errors"]) == 1
    assert all(c[1]["response_format"]["type"] == "json_schema" for c in llm.calls)


def test_model_intent_extraction_is_blind_once_before_candidates(tiny_sem):
    import json
    contract = {"fields":{"measure":{"state":"known","value":"order_count", "evidence":[
        {"source":"question","start":0,"end":9,"text":"doanh thu"}]}}}
    llm = ScriptedPlanner([(json.dumps(contract),"stop"), (GOOD_REPLY,"stop"), (GOOD_REPLY,"stop")])
    pipe = _pipe(tiny_sem,llm)
    def candidates(q):
        assert len(llm.calls) == 1
        return [{"value":"candidate-secret", "where":["item"]}]
    pipe.candidates = candidates
    rec = pipe.solve(Q,PlanConfig(intent_checks=True,intent_source="model"),{},3,.6)
    assert rec["prediction"] == {"type":"number","answer":50000}
    assert len(llm.calls)==3 and llm.calls[0][1]["max_tokens"]==1024
    assert llm.calls[0][1]["thinking"] is False
    assert "candidate-secret" not in str(llm.calls[0][0]) and "Examples" not in str(llm.calls[0][0])
    assert rec["intent"]["origin"] == "model" and rec["intent_extraction"]["completion_tokens"] == 17
    # Known deterministic evidence wins over a conflicting same-model hypothesis.
    assert rec["intent"]["fields"]["measure"]["value"] == "revenue"
    assert all(f["state"] != "contradiction" for f in rec["samples"][0]["intent_findings"])


def test_legitimate_corrective_measure_repair_is_retained(pipe_tiny):
    import json
    from src.plan.intent import validate_evidence
    q={**Q,"question":"X"}
    contract=validate_evidence("X",{"origin":"curated_fixture","fields":{"measure":{
        "state":"known","value":"order_count","evidence":[{"source":"question","start":0,"end":1,"text":"X"}]}}})
    llm=ScriptedPlanner([(GOOD_REPLY,"stop"),(GOOD_REPLY.replace("revenue","order_count"),"stop")])
    rec=pipe_tiny(llm).run_sample(q,0,PlanConfig(intent_checks=True),intent=contract)
    assert rec["status"]=="answered" and rec["answer"]=={"type":"number","answer":1}
    assert [p["measure"] for p in rec["plans"]]==["revenue","order_count"]
    assert "intent contradiction" in rec["errors"][0] and len(llm.calls)==2


def test_requested_unit_repair_produces_distinct_executed_amount(pipe_tiny):
    from src.plan.intent import validate_evidence
    q={**Q,"question":"ly"}
    contract=validate_evidence("ly",{"origin":"curated_fixture","fields":{"unit":{
        "state":"known","value":"ly","evidence":[{"source":"question","start":0,"end":2,"text":"ly"}]}}})
    all_units=GOOD_REPLY.replace("revenue","qty")
    cups=all_units.replace('"measure":"qty"','"measure":"qty","args":{"base_unit":"ly"}')
    llm=ScriptedPlanner([(all_units,"stop"),(cups,"stop")])
    rec=pipe_tiny(llm).run_sample(q,0,PlanConfig(intent_checks=True),intent=contract)
    assert rec["status"]=="answered" and rec["answer"]=={"type":"number","answer":2}
    assert len(llm.calls)==2


def test_unknown_model_contract_never_rejects_valid_plan(tiny_sem):
    import json
    bad={"fields":{"measure":{"state":"known","value":"inexistent","evidence":[
        {"source":"question","start":0,"end":9,"text":"doanh thu"}]}}}
    llm=ScriptedPlanner([(json.dumps(bad),"stop"),(GOOD_REPLY,"stop"),(GOOD_REPLY,"stop")])
    rec=_pipe(tiny_sem,llm).solve(Q,PlanConfig(intent_checks=True,intent_source="model"),{},3,.6)
    assert rec["prediction"]=={"type":"number","answer":50000}
    assert rec["intent"]["fields"]["measure"]["state"]=="known"
    assert rec["intent"]["fields"]["measure"]["value"]=="revenue"


def test_second_cutoff_does_not_get_second_fresh_retry(pipe_tiny):
    llm=ScriptedPlanner([("cut","length"),("cut again","length"),(GOOD_REPLY,"stop")])
    rec=pipe_tiny(llm).run_sample(Q,0,PlanConfig(cutoff_recovery="short"))
    assert rec["status"]=="answered"
    assert [kwargs["max_tokens"] for _,kwargs in llm.calls]==[4096,1024,4096]
    assert llm.calls[2][0][3]=={"role":"assistant","content":"cut again"}


def test_default_disallows_new_args_but_extended_tools_consumes_live_catalog(pipe_tiny):
    bad='{"type":"number","measure":"debt_left","args":{"age_buckets":[0,10]},"by":"debt_age_bucket","pick":{"output":"count"}}'
    # The default source-only surface must reject the v4 AST before execution.
    llm=ScriptedPlanner([(bad,"stop"),(GOOD_REPLY,"stop")])
    rec=pipe_tiny(llm).run_sample(Q,0,PlanConfig())
    assert rec["answer"]=={"type":"number","answer":50000} and len(rec["errors"])==1


def test_pipeline_routes_source_and_extended_prompt_surfaces(pipe_tiny):
    default=ScriptedPlanner([(GOOD_REPLY,"stop")])
    extended=ScriptedPlanner([(GOOD_REPLY,"stop")])
    assert pipe_tiny(default).run_sample(Q,0,PlanConfig())["status"]=="answered"
    assert pipe_tiny(extended).run_sample(Q,0,PlanConfig(extended_tools=True))["status"]=="answered"
    assert "age_buckets" not in default.calls[0][0][0]["content"]
    assert "age_buckets" in extended.calls[0][0][0]["content"]


def test_source_only_blocks_new_rx_execution_and_filters_its_examples(tmp_path):
    import json
    from tests.test_plan_attributes_debt import build,sale
    from src.plan.semantic import save_semantic
    sem=build(tmp_path,{"sales":[sale("A","I1",100),sale("B","I2",500)],
        "catalogue":[{"item_id":"I1","item_name":"I1","rx":True},
                     {"item_id":"I2","item_name":"I2","rx":False}]})
    target=sem.path.with_name("fixture.sem.duckdb")
    sem.path.rename(target)
    sem.path=target
    save_semantic(sem,"isolation")
    plan={"type":"number","measure":"revenue","period":{"kind":"this_month"},"where":[{"field":"rx","value":True}]}
    plain={k:v for k,v in plan.items() if k!="where"}
    rows=[{"business_id":"other","question":"X","as_of_date":"2026-06-16","plan":p} for p in [plan,plain]]
    core_llm=ScriptedPlanner([(json.dumps(plan),"stop"),(json.dumps(plain),"stop")])
    extended_llm=ScriptedPlanner([(json.dumps(plan),"stop")])
    q={**Q,"business_id":"fixture","question":"X"}
    core,extended=_pipe(sem,core_llm),_pipe(sem,extended_llm)
    core.examples=extended.examples=ExamplePool(rows)
    a=core.run_sample(q,0,PlanConfig())
    b=extended.run_sample(q,0,PlanConfig(extended_tools=True))
    assert a["answer"]=={"type":"number","answer":600} and len(core_llm.calls)==2
    assert b["answer"]=={"type":"number","answer":100} and len(extended_llm.calls)==1
    assert len(a["example_audit"])==1 and len(b["example_audit"])==2


def test_source_only_cannot_use_auxiliary_debt_principal(tiny_sem):
    from copy import copy
    from src.plan.names import NameIndex
    sem=copy(tiny_sem)
    sem.profile={**tiny_sem.profile,"extended_debt":True,"measures":[*tiny_sem.profile["measures"],"debt_left"]}
    llm=ScriptedPlanner([('{"type":"number","measure":"debt_left"}',"stop"),(GOOD_REPLY,"stop")])
    pipe=_pipe(tiny_sem,llm)
    pipe._sems[Q["business_id"]]=(sem,NameIndex.from_semantic(sem))
    rec=pipe.run_sample(Q,0,PlanConfig())
    assert rec["answer"]=={"type":"number","answer":50000} and len(llm.calls)==2
    assert "measure debt_left is not available" in rec["errors"][0]
    import json
    profile=json.loads(llm.calls[0][0][1]["content"].split("## Business profile\n",1)[1].split("\n\n",1)[0])
    assert "debt_left" not in profile["measures"] and "debt_left" not in profile["recorded_measures"]


def test_blind_core_extractor_sees_only_control_profile(tiny_sem):
    import json
    from copy import copy
    from src.plan.names import NameIndex
    sem=copy(tiny_sem)
    sem.profile={**tiny_sem.profile,"measures":[*tiny_sem.profile["measures"],"active_days","debt_left"],"extended_debt":True}
    llm=ScriptedPlanner([('{}',"stop"),(GOOD_REPLY,"stop"),(GOOD_REPLY,"stop")])
    pipe=_pipe(tiny_sem,llm)
    pipe._sems[Q["business_id"]]=(sem,NameIndex.from_semantic(sem))
    rec=pipe.solve(Q,PlanConfig(intent_checks=True,intent_source="model"),{},3,.6)
    assert rec["prediction"]=={"type":"number","answer":50000}
    payload=json.loads(llm.calls[0][0][1]["content"])
    assert not {"active_days","debt_left"} & set(payload["profile"]["measures"])
    assert not {"active_days","debt_left"} & set(payload["measures"])


@pytest.mark.parametrize('enabled', [False, True])
def test_value_hints_are_opt_in_and_do_not_bypass_execution(pipe_tiny, FakeLLM, enabled):
    import json
    plan = {'type':'number','measure':'revenue','period':{'kind':'this_month'},
            'where':[{'field':'item','value':'Cà phê sữaa'}]}
    corrected = {**plan, 'where':[{'field':'item','value':'Cà phê sữa'}]}
    reply = lambda value: '```json\n'+json.dumps(value,ensure_ascii=False)+'\n```'
    rec = pipe_tiny(FakeLLM([reply(plan),reply(corrected)])).run_sample(Q,0,PlanConfig(value_hints=enabled))
    assert rec['answer'] == {'type':'number','answer':30000}
    assert bool(rec['attempts'][0].get('value_hint')) is enabled
    assert ('Source candidates:' in rec['messages'][-1]['content']) is enabled
    assert len(rec['errors']) == 1 and rec['sql']
