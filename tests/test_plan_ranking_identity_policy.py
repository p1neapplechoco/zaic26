"""Customer ranking needs the reviewed input policy for customer identity."""
import datetime as dt
from pathlib import Path

import pytest

from src.plan import engine, intent, rules
from src.plan.names import NameIndex
from src.plan.pipeline import PlanConfig
from test_plan_attributes_debt import sale
from test_plan_auxiliary import aux
from test_plan_pipeline import _pipe


RULEBOOK = (Path(__file__).resolve().parents[1] / "data/public_test/rulebook.md").read_text()
IDENTITY = next(row for row in RULEBOOK.splitlines() if row.startswith("| Xác định khách |"))
QUESTION = {"id": "fictional_identity_policy", "business_id": "fictional", "as_of_date": "2046-09-30",
            "question": "Khách nào hay đổi ý nhất tháng này?"}


def changed_policy(change):
    replacement = "" if change == "missing" else "| Xác định khách | gộp các mã có cùng tên thành một khách |"
    return RULEBOOK.replace(IDENTITY, replacement)


@pytest.fixture
def coded_customers(tmp_path):
    # Two separate codes for Nova have 2 cancellations each; Orion has 3.
    rows = [sale(f"{code}-{i}", "Fictional item", day="2046-09-02", customer_id=code,
                 customer_name=name, status_raw="cancelled")
            for code, name, count in [("K11", "Nova", 2), ("K12", "Nova", 2), ("K20", "Orion", 3)]
            for i in range(count)]
    sem = aux(tmp_path, {"sales": rows})
    sem.data_min, sem.data_end = dt.date(2046, 9, 1), dt.date(2046, 9, 30)
    sem.profile["source_bindings"] = [{"table": "sales", "roles": sem.roles["sales"], "source_identities": [{
        "declared": "fictional.csv", "extracted": "fictional.csv", "identity": "fictional.csv", "transform": "exact"}]}]
    return sem, NameIndex.from_semantic(sem)


@pytest.mark.parametrize("change", ["missing", "changed"])
def test_missing_or_changed_identity_withholds_customer_criteria_only(change):
    baseline = rules.approved_ranking_criteria(RULEBOOK)
    edited = changed_policy(change)
    assert "status_count" in rules.enabled_measures(edited)
    assert rules.approved_ranking_criteria(edited) == {
        label: plan for label, plan in baseline.items() if plan["by"] != "customer"}


@pytest.mark.parametrize("change", ["missing", "changed"])
def test_direct_cancellation_ranking_requires_approved_customer_identity(coded_customers, FakeLLM, change):
    sem, names = coded_customers
    pipe = _pipe(sem, FakeLLM([]))
    pipe._sems["fictional"] = sem, names
    cfg = PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True)
    pipe.rulebook = RULEBOOK
    contract, _ = pipe._intent(QUESTION, cfg)
    direct = pipe._execute_source_plan(QUESTION, cfg, contract, [])
    assert direct["answer"] == {"type": "string", "answer": "Orion"}
    # The alternate input rule would instead merge Nova's 2 + 2 cancellations.
    with sem.connect() as con:
        assert con.execute("SELECT label,count(*) FROM orders JOIN cust_labels USING(ckey) "
                           "WHERE status='cancelled' GROUP BY label ORDER BY count(*) DESC,label LIMIT 1").fetchone() == ("Nova", 4)
    pipe.rulebook = changed_policy(change)
    assert "status_count" in rules.enabled_measures(pipe.rulebook, sem.profile)
    contract, _ = pipe._intent(QUESTION, cfg)
    assert intent.source_plan(QUESTION["question"], names, contract) is None
    assert pipe._execute_source_plan(QUESTION, cfg, contract, []) is None
    generic = {"type": "number", "measure": "status_count", "args": {"status": "cancelled"},
               "period": {"kind": "this_month"}}
    assert engine.evaluate(generic, sem, names, QUESTION["as_of_date"], None) == {"type": "number", "answer": 7}
    assert pipe.llm.calls == 0
