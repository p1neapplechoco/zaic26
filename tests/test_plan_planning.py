import json
import zlib

from src.plan.examples import ExamplePool
from src.plan.pipeline import PlanConfig
from src.plan.prompt import build_messages
from tests.test_plan_pipeline import Q, _pipe
from tests.conftest import GOOD_REPLY


def test_example_retrieval_masks_entities_before_ranking():
    name = "Cà phê sữa đá xay caramel đặc biệt"

    def row(question, measure, entity):
        return {"business_id": "other", "question": question, "as_of_date": "2026-06-30",
                "plan": {"type": "number", "measure": measure, "period": {"kind": "this_month"},
                         "where": [{"field": "item", "value": entity}]}}

    pool = ExamplePool([row(f"Doanh thu {name} tháng 6?", "revenue", name),
                        row("Số lượng Trà đào tháng 6?", "qty", "Trà đào")])
    got = pool.pick(f"Số lượng {name} tháng 6?", "target", k=1,
                    candidates=[{"value": name, "where": ["item"]}])
    assert got[0]["plan"]["measure"] == "qty"


def test_profile_separates_implemented_and_recorded_measures(tiny_sem):
    user = build_messages("nợ bao nhiêu", "2026-06-16", tiny_sem, {"revenue", "debt_left"}, [], [])[1]["content"]
    profile = json.loads(user.split("## Business profile\n", 1)[1].split("\n\n", 1)[0])
    assert profile["measures"] == ["debt_left", "revenue"]
    assert "revenue" in profile["recorded_measures"] and "debt_left" not in profile["recorded_measures"]
    assert profile["ledger_grain"] == "order_line"


def test_stop_after_two_agreeing_samples_preserves_answer(tiny_sem, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 3)
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "number", "answer": 50000}
    assert len(record["samples"]) == 2 and llm.calls == 2
    assert llm.seeds == [zlib.crc32(f"{Q['id']}|{i}".encode()) for i in range(2)]


def test_third_sample_resolves_first_two_disagreement(tiny_sem, FakeLLM):
    other = GOOD_REPLY.replace("revenue", "order_count")
    llm = FakeLLM([GOOD_REPLY, other, GOOD_REPLY])
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 3, 0.6)
    assert record["prediction"] == {"type": "number", "answer": 50000}
    assert len(record["samples"]) == 3 and llm.calls == 3


def test_larger_sample_budget_does_not_stop_at_two(tiny_sem, FakeLLM):
    llm = FakeLLM([GOOD_REPLY] * 4)
    record = _pipe(tiny_sem, llm).solve(Q, PlanConfig(), {}, 4, 0.6)
    assert len(record["samples"]) == 4 and llm.calls == 4


def test_intent_retrieval_uses_allowlist_and_known_tags_without_changing_lexical():
    from src.plan.intent import validate_evidence
    def row(b,q,plan):
        return {"business_id":b,"question":q,"as_of_date":"2026-01-01","plan":plan}
    plain={"type":"number","measure":"revenue"}
    tagged={"type":"table","measure":"order_count","by":"staff","pick":{"output":"table"}}
    rows=[row("evaluation","X",tagged),row("discovery","X",plain),row("discovery","X Y",tagged)]
    pool=ExamplePool(rows)
    fields={k:{"state":"known","value":v,"evidence":[{"source":"question","start":0,"end":1,"text":"X"}]}
            for k,v in [("grouping","staff"),("output",{"type":"table","output":"table"}),("measure","order_count")]}
    evidence=validate_evidence("X",{"origin":"curated_fixture","fields":fields})
    lexical=pool.pick("X","target",allowed_businesses=("discovery",))
    audit=[]
    result=pool.pick("X","target",policy="intent",intent=evidence,allowed_businesses=("discovery",),audit=audit)
    assert [r["question"] for r in lexical]==["X","X Y"]
    assert [r["question"] for r in result]==["X Y","X"]
    assert all(r["business_id"]=="discovery" for r in result) and len(result)==2
    assert pool.pick("X","target",policy="intent",allowed_businesses=("discovery",))==lexical
    assert audit[0]["known_dimensions"]==["measure","output","role"]


def test_direct_example_retrieval_enforces_explicit_surface_without_comparison_filter():
    rows=[{"business_id":"other","question":"X","as_of_date":"2026-06-16","plan":plan} for plan in [
        {"type":"number","measure":"revenue","where":[{"field":"rx","value":True}]},
        {"type":"number","measure":"revenue"}]]
    pool=ExamplePool(rows)
    assert pool.pick("X","target",extended_tools=False)==[rows[1]]
    assert pool.pick("X","target",fields={"staff"})==[rows[1]]
    assert pool.pick("X","target",extended_tools=True)==rows


def test_cafe_size_examples_require_target_profile_evidence():
    row={"business_id":"other","question":"X","as_of_date":"2026-06-16",
         "plan":{"type":"number","measure":"revenue","where":[{"field":"size","value":"M"}]}}
    pool=ExamplePool([row])
    assert pool.pick("X","target",extended_tools=False)==[]
    assert pool.pick("X","target",extended_tools=False,profile={"size_basis":"catalogue"})==[]
    assert pool.pick("X","target",extended_tools=False,profile={"size_basis":"cafe_suffix"})==[row]
