"""Fictional contracts: one scalar unit cohort must survive planning and repair."""
from copy import deepcopy

import pytest

from src.plan import engine, intent
from test_plan_quantity_unit_roles import ASOF, COHORT, unit_shop


REVERSED = "Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly?"
EXPECTED = {"type": "number", "measure": "qty", "args": {"base_unit": "ly"},
            "period": {"kind": "yesterday"}}


@pytest.mark.parametrize("question", [
    REVERSED,
    "Ngày 04/03/2038 bán ra được mấy ly, tính tất cả các mặt hàng bán theo ly?",
    "Hom qua ban dc bnhiu ly, tinh tat ca mat hang ban theo ly?",
])
def test_reversed_complete_cohort_proves_scalar_quantity_and_source(unit_shop, question):
    sem, names = unit_shop()
    contract = intent.question_evidence(question, names, sem.profile, as_of=ASOF)
    fields = contract["fields"]
    assert fields["output"]["value"] == {"type": "number", "output": "scalar"}
    assert fields["grouping"]["state"] == "known" and fields["grouping"]["value"] is None
    assert fields["unit"]["value"] == "ly" and fields["unit"]["argument"] == "base_unit"
    assert any(e["source"] == "semantic" for e in fields["unit"]["evidence"])
    for entry in fields.values():
        for evidence in entry["evidence"]:
            if evidence["source"] == "question":
                assert question[evidence["start"]:evidence["end"]] == evidence["text"]
    table = {**EXPECTED, "type": "table", "by": "item", "pick": {"output": "table"}}
    assert any(f["state"] == "contradiction" for f in intent.check_intent(table, contract, as_of=ASOF))


@pytest.mark.parametrize("question", [COHORT, REVERSED])
def test_closed_source_quantity_plan_returns_one_cohort_sum(unit_shop, question):
    sem, names = unit_shop()
    contract = intent.question_evidence(question, names, sem.profile, as_of=ASOF)
    plan = intent.source_plan(question, names, contract)
    assert plan == EXPECTED
    assert engine.evaluate(plan, sem, names, ASOF, None) == {"type": "number", "answer": 7}


@pytest.mark.parametrize("question", [
    "Hôm qua bán được bao nhiêu ly, tính mỗi mặt hàng bán theo ly?",
    "Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo cái?",
    "Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly và cái?",
    "Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly, chia theo nhân viên?",
    "Không tính tất cả mặt hàng bán theo ly, hôm qua bán được bao nhiêu ly?",
    'Giải thích "bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly".',
    "Hôm qua bán được bao nhiêu ly, tính tất cả mặt hàng bán theo ly và doanh thu bao nhiêu?",
])
def test_incomplete_distributed_or_compound_cohort_cannot_close_source_plan(unit_shop, question):
    sem, names = unit_shop()
    contract = intent.question_evidence(question, names, sem.profile, as_of=ASOF)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert intent.source_plan(question, names, contract) is None


@pytest.mark.parametrize("change", ["alternate", "native_alternate", "unknown_base"])
def test_reversed_frame_with_ambiguous_unit_domain_remains_unknown(unit_shop, change):
    sem, names = unit_shop(**{change: True})
    contract = intent.question_evidence(REVERSED, names, sem.profile, as_of=ASOF)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert intent.source_plan(REVERSED, names, contract) is None


def test_source_identity_cannot_authorize_reversed_cohort(unit_shop):
    sem, names = unit_shop()
    names.pairs["customer"].append(("Tính tất cả mặt hàng bán theo ly", "COHORT_PERSON"))
    contract = intent.question_evidence(REVERSED, names, sem.profile, as_of=ASOF)
    assert contract["fields"]["unit"]["state"] == "unknown"


@pytest.mark.parametrize("change", ["no_bindings", "source_error", "no_qty"])
def test_missing_source_cannot_authorize_reversed_cohort(unit_shop, change):
    sem, names = unit_shop()
    profile = deepcopy(sem.profile)
    if change == "no_bindings":
        profile["source_bindings"] = []
    elif change == "source_error":
        profile["source_errors"] = [{"family": "units", "error": "unknown"}]
    else:
        profile["measures"] = [measure for measure in profile["measures"] if measure != "qty"]
    contract = intent.question_evidence(REVERSED, names, profile, as_of=ASOF)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert intent.source_plan(REVERSED, names, contract) is None


def test_model_contract_or_partial_quantity_contract_never_closes_source_plan(unit_shop):
    sem, names = unit_shop()
    contract = intent.question_evidence(COHORT, names, sem.profile, as_of=ASOF)
    contract["origin"] = "model"
    assert intent.source_plan(COHORT, names, contract) is None
    contract["origin"] = "deterministic"
    contract["fields"]["grouping"] = intent.unknown_contract()["fields"]["grouping"]
    assert intent.source_plan(COHORT, names, contract) is None
