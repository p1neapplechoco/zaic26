from pathlib import Path

import pandas as pd
import pytest

from src.agent.data_layer import build_business_db
from src.plan.engine import evaluate
from src.plan.intent import question_evidence
from src.plan.names import NameIndex
from src.plan.pipeline import ExamplePool, PlanConfig, PlanPipeline
from src.plan.schema import PlanError
from src.plan.scope import check_scope
from src.plan.semantic import build_semantic


def sales_context(tmp_path, direct_labels, table=None, item="Hạt Vườn"):
    directory = tmp_path / "data" / "fictional_sales"
    directory.mkdir(parents=True)
    rows = [
        {"Mã đơn": f"D{i}", "Ngày bán": "2042-04-03", "Tên hàng": item,
         "Số lượng": 1, "Thành tiền": 120 if i == 0 else 80, "Kênh bán": channel}
        for i, channel in enumerate([*direct_labels, "phone"])
    ]
    if table is not None:
        for row in rows:
            row["Bàn"] = table
    pd.DataFrame(rows).to_csv(directory / "sales.csv", index=False)
    readme = """# Fictional shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng bán
- **Thành tiền**: thành tiền dòng
- **Kênh bán**: kênh bán
"""
    if table is not None:
        readme += "- **Bàn**: bàn\n"
    readme += "\n## Quy ước\n- Dữ liệu có đến hết 30/04/2042.\n"
    (directory / "README.md").write_text(readme)
    days = pd.date_range("2042-04-01", "2042-04-30")
    calendar = tmp_path / "calendar.csv"
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "weekday": days.day_of_week + 1,
                  "holiday": ""}).to_csv(calendar, index=False)
    db = build_business_db(directory, tmp_path / "raw-cache", calendar)
    sem = build_semantic("fictional_sales", db, readme, tmp_path / "semantic")
    assert sem.status == "ok" and "channel" in sem.profile["fields"]
    return sem


@pytest.mark.parametrize("direct", ["store", "Tại tiệm"])
def test_counter_words_bind_to_recorded_sales_channel(tmp_path, direct):
    sem = sales_context(tmp_path, [direct])
    names = NameIndex.from_semantic(sem)
    assert names.resolve("channel", "quay") == [direct]
    assert names.resolve("channel", "tại quầy") == [direct]
    assert names.resolve("channel", "store") == [direct]
    assert names.resolve("channel", "phone") == ["phone"]
    request = "Tháng 4/2042 doanh thu đơn bán tai quay chiếm bao nhiêu phần trăm tổng doanh thu?"
    plan = {"type": "percent", "measure": "revenue", "period": {"kind": "month", "month": "2042-04"},
            "where": [{"field": "channel", "value": "quay"}], "compare": {"kind": "share"}}
    original = {**plan, "where": []}
    assert check_scope(plan, request, names, previous=original) == []
    assert check_scope(plan, "Khách quay lại mua bao nhiêu?", names, previous=original)
    assert check_scope(plan, "Khách quay lại mua bao nhiêu?", names)
    if direct == "Tại tiệm":
        translated = {**plan, "where": [{"field": "channel", "value": "store"}]}
        assert check_scope(translated, request, names) == []
        assert check_scope(translated, "Doanh thu của online store?", names)
    entities = question_evidence(request, names, sem.profile)["fields"]["entities"]
    assert entities["value"] == [{"value": "tai quay", "role": "channel"}]
    assert evaluate(plan, sem, names, "2042-04-30", None) == {"type": "percent", "answer": 60.0}


@pytest.mark.parametrize("case", ["missing", "mixed", "conflicting_literal", "damaged_source"])
def test_counter_scope_withholds_ambiguous_or_unproved_aliases(tmp_path, case):
    direct = {"missing": ["web"], "mixed": ["store", "Tại tiệm"]}.get(case, ["store"])
    sem = sales_context(tmp_path, direct, table="Quầy" if case == "conflicting_literal" else None)
    if case == "damaged_source":
        sem.profile["source_errors"] = [{"source": "fictional"}]
    names = NameIndex.from_semantic(sem)
    with pytest.raises(PlanError, match="channel not found"):
        names.resolve("channel", "quay")
    assert names.resolve("channel", direct[0]) == [direct[0]]


@pytest.mark.parametrize(("labels", "negative", "expect_direct"), [
    (["store"], False, True),
    (["store", "web"], False, False),
    (["store"], True, False),
])
def test_solve_executes_only_bound_positive_counter_share(tmp_path, FakeLLM, labels, negative, expect_direct):
    sem = sales_context(tmp_path, labels)
    llm = FakeLLM(['```json\n{"type":"unsupported"}\n```'] * 3)
    (tmp_path / "rulebook.md").write_bytes(Path("data/public_test/rulebook.md").read_bytes())
    databases = {sem.biz: tmp_path / "raw-cache" / f"{sem.biz}.duckdb"}
    pipe = PlanPipeline(tmp_path, databases, tmp_path, llm, ExamplePool([]))
    pipe._sems[sem.biz] = sem, NameIndex.from_semantic(sem)
    wording = "Tháng 4/2042 doanh thu đơn bán tại quầy chiếm bao nhiêu % tổng doanh thu?"
    if negative:
        wording = wording.replace("đơn bán", "đơn không bán")
    query = {"id": "fictional_counter", "business_id": sem.biz, "question": wording, "as_of_date": "2042-04-30"}
    result = pipe.solve(query, PlanConfig(intent_checks=True, source_fact_checks=True, extended_tools=True), {}, 3, .6)
    if expect_direct:
        assert result["prediction"] == {"type": "percent", "answer": 60}
        assert result["status"] == "source_plan" and llm.calls == 0
        assert result["source_fact_certificates"][0]["decision"] == "present"
    else:
        assert result["prediction"] is None and llm.calls == 2


def test_counter_alias_cannot_change_polarity_output_or_operand(tmp_path):
    sem = sales_context(tmp_path, ["store"])
    names = NameIndex.from_semantic(sem)
    counter = {"field": "channel", "value": "quay"}
    scalar = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2042-04"},
              "where": [counter]}
    share = {**scalar, "type": "percent", "compare": {"kind": "share"}}
    positive = "Tháng 4/2042 doanh thu đơn bán tại quầy chiếm bao nhiêu % tổng doanh thu?"
    assert check_scope(share, positive, names) == []
    for period in ({"kind": "month", "year": 2042, "month": 4}, {"kind": "month", "month": "2042-4"}):
        assert check_scope({**share, "period": period}, positive, names) == []
    excluded = "Tháng 4/2042 doanh thu không tính đơn bán tại quầy là bao nhiêu?"
    quoted = "Tháng 4/2042 cụm từ 'tại quầy' trong ghi chú có bao nhiêu lần?"
    ordered = "Tháng 4/2042 doanh thu đơn bán tại quầy và đơn qua phone lần lượt bao nhiêu?"
    for request, plan in [
        (excluded, scalar),
        (quoted, scalar),
        (ordered, {"type": "list", "items": [scalar, scalar]}),
    ]:
        assert check_scope(plan, request, names)
        entities = question_evidence(request, names, sem.profile)["fields"]["entities"]
        assert not any(entity["value"] == "tại quầy" for entity in entities.get("value") or [])
    reversed_share = {**share, "where": [], "compare": {"kind": "share", "denom_where": [counter]}}
    assert check_scope(reversed_share, positive, names)
    assert check_scope({**share, "measure": "order_count"}, positive, names)
    assert check_scope({**share, "where": [{"field": "channel", "value": "store", "op": "ne"}]},
                       positive, names)
    native = {**scalar, "where": [{"field": "channel", "value": "store"}]}
    assert check_scope(native, "Doanh thu tại store tháng 4/2042 là bao nhiêu?", names) == []


@pytest.mark.parametrize("other", ["Tại quán", "Kênh khác", None])
def test_counter_scope_withholds_on_unclassified_channel_rows(tmp_path, other):
    sem = sales_context(tmp_path, ["store", other])
    names = NameIndex.from_semantic(sem)
    with pytest.raises(PlanError, match="channel not found"):
        names.resolve("channel", "quay")
    assert names.resolve("channel", "store") == ["store"]
    if other:
        assert names.resolve("channel", other) == [other]


def test_counter_words_inside_recorded_table_name_do_not_create_channel_evidence(tmp_path):
    table = "Bàn tại quầy"
    sem = sales_context(tmp_path, ["store"], table=table)
    names = NameIndex.from_semantic(sem)
    question = f"Doanh thu của {table} tháng 4/2042 là bao nhiêu?"
    entities = question_evidence(question, names, sem.profile)["fields"]["entities"]
    assert entities["value"] == [{"value": table, "role": "table"}]
    with pytest.raises(PlanError, match="channel not found"):
        names.resolve("channel", "tại quầy")
    assert names.resolve("table", table) == [table]
    assert names.resolve("channel", "store") == ["store"]


def test_roasted_item_name_does_not_block_the_full_counter_phrase(tmp_path):
    sem = sales_context(tmp_path, ["store"], item="Hạt quay giòn")
    names = NameIndex.from_semantic(sem)
    assert names.resolve("channel", "quay") == ["store"]
    assert names.resolve("item", "Hạt quay giòn")
    question = "Tháng 4/2042 doanh thu đơn bán tại quầy chiếm bao nhiêu % tổng doanh thu?"
    entities = question_evidence(question, names, sem.profile)["fields"]["entities"]
    assert entities["value"] == [{"value": "tại quầy", "role": "channel"}]


def test_synthetic_store_cannot_reinterpret_a_native_item_name(tmp_path):
    sem = sales_context(tmp_path, ["Tại tiệm"], item="Tại tiệm")
    names = NameIndex.from_semantic(sem)
    assert names.resolve("channel", "store") == ["Tại tiệm"]
    assert names.resolve("item", "Tại tiệm")
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2042-04"},
            "where": [{"field": "channel", "value": "store"}]}
    question = "Doanh thu mặt hàng Tại tiệm tháng 4/2042 là bao nhiêu?"
    assert check_scope(plan, question, names)
