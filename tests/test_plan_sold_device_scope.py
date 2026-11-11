"""Fictional counted sale/device cohorts and closed original-question intent."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path

import pandas as pd
import pytest
from duckdb import CatalogException, IOException

from src.agent.data_layer import build_business_db
from src.plan import names as name_module, pipeline
from src.plan.compiler import ExecError
from src.plan.engine import evaluate
from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.scope import check_scope
from src.plan.semantic import build_semantic


AS_OF = "2038-02-28"
MONTH = {"kind": "month", "month": "2038-02"}
DEVICE_GROUPS = {"field": "item_group", "op": "in", "value": ["máy mới", "máy cũ"]}
README = """# Sổ bán

## Cột trong `Sales.csv`
- **STT**: số thứ tự đơn (hoá đơn) trong sổ
- **Ngày**: ngày bán
- **Hàng**: hàng bán
- **IMEI**: IMEI của máy bán, phụ kiện để trống
- **SL**: số lượng
- **Thành tiền**: thành tiền của dòng
- **Trạng thái**: trạng thái đơn

## Cột trong `Catalog.csv`
- **Ghi tắt**: tên viết tắt
- **Tên hàng**: tên mặt hàng
- **Loại**: nhóm hàng

## Quy ước
- **Đơn**: các dòng cùng **STT** là một đơn.
- Dữ liệu có đến hết 28/02/2038.
"""


@pytest.fixture
def shop(tmp_path):
    def make(damage=None):
        catalog = [
            {"Ghi tắt": "ON128", "Tên hàng": "Orion Nova 128GB", "Loại": "máy mới"},
            {"Ghi tắt": "ON256", "Tên hàng": "Orion Nova 256GB", "Loại": "máy cũ"},
            {"Ghi tắt": "LS64", "Tên hàng": "Lyra Star 64GB", "Loại": "máy mới"},
            {"Ghi tắt": "CABLE", "Tên hàng": "Cáp Orion", "Loại": "phụ kiện"},
        ]

        def line(order, item, quantity, imei, amount, status="hoàn thành"):
            return {"STT": order, "Ngày": "07/02/2038", "Hàng": item, "SL": quantity,
                    "IMEI": imei, "Thành tiền": amount, "Trạng thái": status}

        sales = [
            line(1, "ON128", 2, "490154203237518 / 490154203237526", 900),
            line(1, "CABLE", 4, "", 100),
            line(2, "ON256", 1, "490154203237534", 300),
            line(3, "LS64", 1, "490154203237542", 400),
            line(4, "ON128", 1, "490154203237559", 450, "khách trả"),
        ]
        if damage == "quantity":
            sales[0]["SL"] = 3
        elif damage == "missing_imei":
            sales[2]["IMEI"] = ""
        elif damage == "mixed_group":
            catalog[3]["Loại"] = "máy mới"
        elif damage == "duplicate_imei":
            sales[0]["IMEI"] = "490154203237518 / 490154203237518"
        elif damage == "undated_device":
            sales[3]["Ngày"] = ""
        elif damage == "unknown_catalog":
            catalog.pop()
        source = tmp_path / "source"
        source.mkdir()
        pd.DataFrame(sales).to_csv(source / "Sales.csv", index=False)
        pd.DataFrame(catalog).to_csv(source / "Catalog.csv", index=False)
        (source / "README.md").write_text(README, encoding="utf-8")
        calendar = tmp_path / "calendar.csv"
        days = [date(2038, 2, day) for day in range(1, 29)]
        calendar.write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n" +
                            "".join(f"{day},{day.isoweekday()},1,1,2038,false,\n" for day in days),
                            encoding="utf-8")
        db = build_business_db(source, tmp_path / "db", calendar)
        semantic = build_semantic("fictional_phone_shop", db, README, tmp_path / "semantic")
        assert semantic.status == "ok", semantic.checks
        return semantic, NameIndex.from_semantic(semantic)

    return make


def count(**changes):
    return {"type": "number", "measure": "qty", "period": MONTH, **changes}


def contract(question, sem, names):
    return question_evidence(question, names, sem.profile, as_of=AS_OF)


def conflicts(plan, evidence):
    return [f for f in check_intent(plan, evidence, as_of=AS_OF) if f["state"] == "contradiction"]


def test_device_count_keeps_sale_quantity_and_discards_accessories(shop):
    sem, names = shop()
    question = "Tháng 2/2038 bán được bao nhiêu điện thoại, không kể phụ kiện?"
    evidence = contract(question, sem, names)
    correct = count(where=[DEVICE_GROUPS])
    assert evidence["fields"]["predicates"]["state"] == "known"
    assert not conflicts(correct, evidence)
    assert evaluate(correct, sem, names, AS_OF, None)["answer"] == 4
    assert conflicts(count(), evidence)
    assert conflicts(count(measure="order_count", where=[DEVICE_GROUPS]), evidence)
    assert conflicts(count(args={"base_unit": "chiếc"}, where=[DEVICE_GROUPS]), evidence)


def test_exact_model_selects_all_capacity_variants(shop):
    sem, names = shop()
    question = "Trong tháng 2/2038 bán được bao nhiêu chiếc Orion Nova?"
    evidence = contract(question, sem, names)
    correct = count(where=[{"field": "model_line", "value": "Orion Nova"}])
    assert evidence["fields"]["predicates"]["state"] == "known"
    assert not conflicts(correct, evidence)
    assert evaluate(correct, sem, names, AS_OF, None)["answer"] == 3
    assert conflicts(count(where=[{"field": "item", "value": "Orion Nova 128GB"}]), evidence)


def test_brand_share_uses_the_same_device_population_in_both_parts(shop):
    sem, names = shop()
    question = "Máy Orion chiếm bao nhiêu phần trăm tổng số máy bán ra tháng 2/2038?"
    evidence = contract(question, sem, names)
    brand = {"field": "brand", "value": "Orion"}
    correct = count(type="percent", where=[DEVICE_GROUPS, brand],
                    compare={"kind": "share", "denom_where": [DEVICE_GROUPS]})
    assert evidence["fields"]["comparison"]["state"] == "known"
    assert not conflicts(correct, evidence)
    assert evaluate(correct, sem, names, AS_OF, None)["answer"] == 75
    assert conflicts({**correct, "compare": {"kind": "share"}}, evidence)
    assert conflicts({**correct, "where": [DEVICE_GROUPS]}, evidence)
    previous = count(type="percent", where=[brand], compare={"kind": "share"})
    assert not check_scope(correct, question, names, previous=previous, deterministic_intent=evidence)
    assert check_scope(correct, question, names, previous=previous,
                       deterministic_intent={**evidence, "origin": "model"})
    for wrong in (
        {**correct, "compare": {"kind": "share", "denom_where": [DEVICE_GROUPS], "where": [DEVICE_GROUPS]}},
        {**correct, "compare": {"kind": "share", "denom_where": [
            {"field": "item_group", "value": "phụ kiện"}]}},
        {**correct, "compare": {"kind": "pct_change", "vs": "previous", "denom_where": [DEVICE_GROUPS]}},
        {**correct, "where": [{"field": "item_group", "value": "máy cũ"}, brand]},
    ):
        assert conflicts(wrong, evidence)
        assert check_scope(wrong, question, names, previous=previous, deterministic_intent=evidence)


def test_pipeline_can_repair_brand_share_to_its_proved_device_populations(shop, tmp_path, FakeLLM):
    sem, names = shop()
    brand = {"field": "brand", "value": "Orion"}
    wrong = count(type="percent", where=[brand], compare={"kind": "share"})
    correct = count(type="percent", where=[DEVICE_GROUPS, brand],
                    compare={"kind": "share", "denom_where": [DEVICE_GROUPS]})
    llm = FakeLLM(["```json\n" + json.dumps(plan, ensure_ascii=False) + "\n```"
                   for plan in (wrong, correct)])
    pipe = PlanPipeline(Path("data/public_test"), {}, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, names
    question = {"id": "fictional_device_share", "business_id": sem.biz,
                "question": "Máy Orion chiếm bao nhiêu phần trăm tổng số máy bán ra tháng 2/2038?",
                "as_of_date": AS_OF}
    result = pipe.run_sample(question, 0, PlanConfig(intent_checks=True, extended_tools=True, max_repairs=1))
    assert len(result["errors"]) == 1 and "intent contradiction" in result["errors"][0]
    assert result["answer"] == {"type": "percent", "answer": 75}


@pytest.mark.parametrize(("question", "expected"), [
    ("Tháng 2/2038 bán được bao nhiêu điện thoại, không kể phụ kiện?", {"type": "number", "answer": 4}),
    ("Trong tháng 2/2038 bán được bao nhiêu chiếc Orion Nova?", {"type": "number", "answer": 3}),
    ("Máy Orion chiếm bao nhiêu phần trăm tổng số máy bán ra tháng 2/2038?", {"type": "percent", "answer": 75}),
    ("Top 2 dòng máy bán nhiều máy nhất tháng 2/2038, xếp từ cao xuống thấp?",
     {"type": "list", "answer": ["Orion Nova", "Lyra Star"]}),
    ("Tháng 2/2038, không tính phụ kiện, trung bình mỗi máy bán được bao nhiêu tiền?",
     {"type": "number", "answer": 400}),
])
def test_solve_executes_closed_device_request_without_sampling(shop, tmp_path, FakeLLM, question, expected):
    sem, names = shop()
    llm = FakeLLM(raise_exc=AssertionError("should not sample"))
    pipe = PlanPipeline(Path("data/public_test"), {}, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, names
    query = {"id": "fictional_device", "business_id": sem.biz, "question": question, "as_of_date": AS_OF}
    result = pipe.solve(query, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert result["prediction"] == expected
    assert result["status"] == "source_plan"
    assert result["source_plan"]["sql"]
    assert result["samples"] == [] and llm.calls == 0


@pytest.mark.parametrize("failure", [ExecError, IOException])
def test_solve_falls_back_when_the_source_plan_cannot_execute(shop, tmp_path, FakeLLM, monkeypatch, failure):
    sem, names = shop()
    plan = count(where=[DEVICE_GROUPS])
    llm = FakeLLM(["```json\n" + json.dumps(plan, ensure_ascii=False) + "\n```"] * 2)
    pipe = PlanPipeline(Path("data/public_test"), {}, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, names
    query = {"id": "fictional_device", "business_id": sem.biz, "as_of_date": AS_OF,
             "question": "Tháng 2/2038 bán được bao nhiêu điện thoại, không kể phụ kiện?"}
    attempts = []

    def evaluate_after_one_failure(*args, **kwargs):
        attempts.append(args[0])
        if len(attempts) == 1:
            raise failure("fictional read failure")
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(pipeline, "evaluate", evaluate_after_one_failure)
    result = pipe.solve(query, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    assert result["prediction"] == {"type": "number", "answer": 4}
    assert result["status"] == "agree" and llm.calls == 2
    assert len(attempts) == 3 and result["source_plan"]["error"].endswith("fictional read failure")


def test_rank_preserves_proven_unfiltered_model_grouping(shop):
    sem, names = shop()
    question = "Top 2 dòng máy bán nhiều máy nhất tháng 2/2038, xếp từ cao xuống thấp?"
    evidence = contract(question, sem, names)
    correct = count(type="list", by="model_line", pick={"k": 2, "output": "key"})
    assert evidence["fields"]["operation"]["value"] == "ranking"
    assert not conflicts(correct, evidence)
    assert not conflicts({**correct, "where": [DEVICE_GROUPS]}, evidence)
    assert evaluate(correct, sem, names, AS_OF, None)["answer"] == ["Orion Nova", "Lyra Star"]
    assert conflicts({**correct, "compare": {"kind": "pct_change", "vs": "previous"}}, evidence)
    assert conflicts({**correct, "pick": {"k": 2, "order": "asc", "output": "key"}}, evidence)


def test_average_is_one_amount_per_sold_device(shop):
    sem, names = shop()
    question = "Tháng 2/2038, không tính phụ kiện, trung bình mỗi máy bán được bao nhiêu tiền?"
    evidence = contract(question, sem, names)
    correct = count(measure="avg_unit_revenue", where=[DEVICE_GROUPS])
    assert evidence["fields"]["measure"]["value"] == "avg_unit_revenue"
    assert not conflicts(correct, evidence)
    assert evaluate(correct, sem, names, AS_OF, None)["answer"] == 400
    assert conflicts({**correct, "type": "table", "by": "item_group"}, evidence)


@pytest.mark.parametrize("damage", ["quantity", "missing_imei", "mixed_group", "duplicate_imei", "unknown_catalog", "undated_device"])
def test_incomplete_or_unreconciled_source_withholds_proof(shop, damage):
    sem, names = shop(damage)
    evidence = contract("Tháng 2/2038 bán bao nhiêu máy không tính phụ kiện?", sem, names)
    assert evidence["fields"]["predicates"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Tháng 2/2038 bán bao nhiêu chiếc Cáp Orion?",
    "Máy Orion chiếm bao nhiêu phần trăm tổng doanh thu máy bán ra tháng 2/2038?",
    "Tháng 2/2038 bán được bao nhiêu điện thoại và thu bao nhiêu tiền?",
    "Tháng 2/2038 có bao nhiêu máy bán ra được đem tới bảo hành?",
    "Tháng 2/2038 thu lại bao nhiêu máy cũ của khách?",
    "Tháng 2/2038 bán được bao nhiêu máy cũ?",
    "Tháng 2/2038 bán được bao nhiêu điện thoại so với tháng trước?",
])
def test_other_populations_stay_on_their_existing_paths(shop, question):
    sem, names = shop()
    evidence = contract(question, sem, names)
    assert "sold_device_scope" not in evidence["fields"]["predicates"]


def test_period_text_inside_a_source_model_name_does_not_change_the_scope(shop):
    sem, names = shop()
    model = "Orion Nova 02/2038"
    names.pairs["model_line"].append((model, model))
    evidence = contract(f"Bán được bao nhiêu chiếc {model}?", sem, names)
    assert "sold_device_scope" not in evidence["fields"]["predicates"]


def test_period_removal_preserves_punctuation_inside_the_model_literal(shop):
    sem, names = shop()
    model = "Orion, Nova"
    names.pairs["model_line"].append((model, model))
    evidence = contract("Tháng 2/2038 bán được bao nhiêu chiếc Orion , Nova?", sem, names)
    assert "sold_device_scope" not in evidence["fields"]["predicates"]


@pytest.mark.parametrize("change", ["source_error", "binding"])
def test_name_index_proof_requires_the_same_healthy_source_bindings(shop, change):
    sem, names = shop()
    if change == "source_error":
        sem.profile["source_errors"] = [{"source": "Sales.csv"}]
    else:
        sem.profile["source_bindings"][0]["source_identities"][0]["identity"] = "other.csv"
    evidence = contract("Tháng 2/2038 bán bao nhiêu máy không tính phụ kiện?", sem, names)
    assert "sold_device_scope" not in evidence["fields"]["predicates"]


def test_unavailable_optional_reconciliation_keeps_the_existing_name_index(shop, monkeypatch):
    sem, previous = shop()

    def unavailable(*_args):
        raise CatalogException("optional sold-device relation is unavailable")

    monkeypatch.setattr(name_module, "_sold_device_scope", unavailable)
    names = NameIndex.from_semantic(sem)
    assert {role: sorted(pairs) for role, pairs in names.pairs.items()} == {
        role: sorted(pairs) for role, pairs in previous.pairs.items()
    }
    assert names.sold_device_scope is None


def test_source_role_is_rederived_and_cannot_be_imported_from_model(shop):
    sem, names = shop()
    question = "Tháng 2/2038 bán bao nhiêu máy không tính phụ kiện?"
    deterministic = contract(question, sem, names)
    assert deterministic["fields"]["predicates"].get("sold_device_scope")
    checked = validate_evidence(question, {}, names=names, profile=sem.profile, as_of=AS_OF)
    assert checked["fields"]["predicates"] == deterministic["fields"]["predicates"]
    unrelated = "Tháng 2/2038 bán bao nhiêu đơn?"
    forged = deepcopy(deterministic)
    entry = forged["fields"]["predicates"]
    entry["evidence"] = [{"source": "question", "start": 0, "end": len(unrelated), "text": unrelated}]
    checked = validate_evidence(unrelated, forged, names=names, profile=sem.profile, as_of=AS_OF)
    assert "sold_device_scope" not in checked["fields"]["predicates"]
