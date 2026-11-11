"""Focused fictional-source certification and export checks."""
from copy import deepcopy
import importlib
import importlib.util

import pytest


def builder():
    name = "research.goal096.teaching.build_teachers"
    assert importlib.util.find_spec(name) is not None, "native teacher certification builder is missing"
    return importlib.import_module(name)


def tiny_world():
    return {
        "id": "synth_builder_test", "calendar_start": "2048-01-01", "calendar_end": "2048-01-31",
        "tables": {"Sales.csv": [
            {"ID": "A", "Date": "2048-01-02", "Item": "Silver reed", "Qty": 1, "Money": 17},
            {"ID": "B", "Date": "2048-01-03", "Item": "Gold reed", "Qty": 1, "Money": 29}]},
        "readme": """# Fictional builder check
## Cột trong `Sales.csv`
- **ID**: mã đơn
- **Date**: ngày bán
- **Item**: tên hàng
- **Qty**: số lượng
- **Money**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 31/01/2048.
""", "cases": [],
    }


def tiny_case():
    good = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2048-01"},
            "where": [{"field": "item", "value": "Silver reed"}]}
    row = {"id": "selected_reed", "family": "builder_item_scope", "question": "Doanh thu Silver reed tháng 1/2048 là bao nhiêu?",
            "as_of_date": "2048-01-31", "plan": good,
            "mutants": [{"id": "whole_shop", "plan": {k: v for k, v in good.items() if k != "where"}},
                        {"id": "other_item", "plan": {**good, "where": [{"field": "item", "value": "Gold reed"}]}}],
            "requirements": {"measures": ["revenue"], "fields": ["item"], "capabilities": []},
            "semantics": ["Revenue for the named item only, in the stated month, as one amount."], "reference_scope": {"item": "Silver reed"}}
    return builder().seal_request(row, {"type": "number", "measures": ["revenue"],
        "where": [[{"field": "item", "value": "Silver reed"}]], "periods": [{"kind": "month", "month": "2048-01"}], "mentions": ["Silver reed"]})


def reference(case_id, tables, as_of_date, scope=None):
    from decimal import Decimal
    rows = [row for row in tables["Sales.csv"] if row["Item"] == scope["item"]]
    return {"type": "number", "answer": int(sum(Decimal(str(row["Money"])) for row in rows))}, {"orders": [row["ID"] for row in rows]}


def perturbations(case_id, tables, scope=None):
    relevant, irrelevant = deepcopy(tables), deepcopy(tables)
    relevant["Sales.csv"][0]["Money"] += 7
    irrelevant["Sales.csv"][1]["Money"] += 11
    return [{"id": "relevant", "expect": "change", "tables": relevant},
            {"id": "irrelevant", "expect": "same", "tables": irrelevant}]


def test_real_engine_and_independent_raw_witness_certify_scope_without_answer_export(tmp_path):
    module = builder()
    certificate, teacher = module.certify_case(tiny_world(), tiny_case(), reference, perturbations, tmp_path)
    assert certificate["decision"] == "certified"
    assert certificate["executable_distinct_mutants"] == 2
    assert [row["relation"] for row in certificate["perturbations"]] == ["changed", "unchanged"]
    assert teacher["origin_kind"] == "synthetic" and teacher["source_profile"]["source_bindings"]
    assert set(module.retrieval_row(teacher)) == {"business_id", "question", "as_of_date", "plan"}
    assert not module.has_answer_fields(teacher)
    assert not module.has_answer_fields(module.retrieval_row(teacher))


def test_accidentally_matching_mutant_is_quarantined(tmp_path):
    module = builder()
    case = tiny_case()
    case["mutants"][0]["plan"] = deepcopy(case["plan"])
    certificate, teacher = module.certify_case(tiny_world(), case, reference, perturbations, tmp_path)
    assert teacher is None and certificate["decision"] == "quarantined"
    assert "mutant" in certificate["reason"]


def test_duplicate_wrong_plans_do_not_count_as_two_counterexamples(tmp_path):
    module = builder()
    case = tiny_case()
    case["mutants"][1]["plan"] = deepcopy(case["mutants"][0]["plan"])
    certificate, teacher = module.certify_case(tiny_world(), case, reference, perturbations, tmp_path)
    assert teacher is None and "distinct" in certificate["reason"]


def test_edited_question_cannot_reuse_authored_semantic_certificate(tmp_path):
    module = builder()
    case = tiny_case()
    case["question"] = case["question"].replace("Silver reed", "Gold reed")
    certificate, teacher = module.certify_case(tiny_world(), case, reference, perturbations, tmp_path)
    assert teacher is None and "authored request" in certificate["reason"]


def test_missing_recorded_requirement_is_quarantined(tmp_path):
    module = builder()
    case = tiny_case()
    case["requirements"]["capabilities"] = ["unrecorded_fictional_capability"]
    certificate, teacher = module.certify_case(tiny_world(), case, reference, perturbations, tmp_path)
    assert teacher is None and certificate["decision"] == "quarantined"
    assert "capability" in certificate["reason"]


def test_wrong_reference_does_not_promote_an_executable_target(tmp_path):
    module = builder()
    wrong = lambda *args, **kwargs: ({"type": "number", "answer": 999}, {"orders": ["A"]})
    certificate, teacher = module.certify_case(tiny_world(), tiny_case(), wrong, perturbations, tmp_path)
    assert teacher is None and certificate["decision"] == "quarantined"
    assert "reference" in certificate["reason"]
