"""Hand-derived intent minimal pairs; no public IDs, answers or business fixtures."""
import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence


def contradictions(plan, contract, **context):
    return [f for f in check_intent(plan, contract, **context) if f["state"] == "contradiction"]


@pytest.mark.parametrize("phrase,month", [
    ("th 7/26", "2026-07"), ("th8/26", "2026-08"),
    ("1/26", "2026-01"), ("Th11/25", "2025-11"),
    ("T2/2025", "2025-02"), ("05/2024", "2024-05"),
    ("tháng 3 năm 2024", "2024-03"),
])
def test_month_year_not_a_day_or_quarter(phrase, month):
    question = f"Tổng doanh thu {phrase} là bao nhiêu?"
    contract = question_evidence(question, None, {})
    assert contract["fields"]["period"]["value"] == {"kind": "month", "month": month}
    good = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": month}}
    assert not contradictions(good, contract)
    assert any(f["field"] == "period" for f in contradictions(
        {**good, "period": {"kind": "day", "date": "2026-07-26"}}, contract))
    assert any(f["field"] == "period" for f in contradictions(
        {**good, "period": {"kind": "quarter", "q": 2, "year": 2025}}, contract))


@pytest.mark.parametrize("question", [
    "Doanh thu ngày 7/8/2025?", "Doanh thu ngày 7/8?", "Doanh thu 7/8?",
])
def test_day_word_or_full_date_does_not_establish_a_month(question):
    entry = question_evidence(question, None, {})["fields"]["period"]
    assert entry["state"] == "unknown" or entry["value"].get("kind") != "month"


@pytest.mark.parametrize("question,period", [
    ("Tháng 4/2024 có bao nhiêu đơn có doanh thu trên 500 nghìn đồng?", {"kind": "month", "month": "2024-04"}),
    ("Đếm số đơn hàng doanh thu từ 800.000 đồng trở lên tháng này.", {"kind": "this_month"}),
    ("Đơn có doanh thu từ 90.000đ trở lên đếm được mấy đơn?", None),
    ("Có bao nhiêu hóa đơn với doanh thu dưới 100 nghìn?", None),
])
def test_revenue_predicate_does_not_replace_requested_order_count(question, period):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["measure"]["value"] == "order_count"
    good = {"type": "number", "measure": "order_count", "period": period}
    assert not contradictions(good, contract)
    assert any(f["field"] == "measure" for f in contradictions({**good, "measure": "revenue"}, contract))


@pytest.mark.parametrize("question,measure,period", [
    ("Tháng này có bao nhiêu lượt sửa xe?", "order_count", {"kind": "this_month"}),
    ("Tổng số phiếu sửa xe tháng trước?", "order_count", {"kind": "last_month"}),
    ("Có mấy phiếu trong tháng này?", "order_count", {"kind": "this_month"}),
    ("Thợ Minh làm việc bao nhiêu ngày tháng này?", "active_days", {"kind": "this_month"}),
    ("Số ngày làm việc của từng thợ tháng trước?", "active_days", {"kind": "last_month"}),
    ("Có bao nhiêu biển số quay lại ít nhất 2 lần có thu tiền tháng này?", "repeat_plates", {"kind": "this_month"}),
    ("Số biển số có từ hai phiếu trả tiền trong tháng trước?", "repeat_plates", {"kind": "last_month"}),
])
def test_requested_count_grain_rejects_ticket_quantity_and_money_substitutes(question, measure, period):
    contract = question_evidence(question, None, {"ticket_ledger": True})
    assert contract["fields"]["measure"]["value"] == measure
    good = {"type": "number", "measure": measure, "period": period}
    assert not contradictions(good, contract)
    for wrong in {"order_count", "qty", "revenue"} - {measure}:
        assert any(f["field"] == "measure" for f in contradictions({**good, "measure": wrong}, contract))


@pytest.mark.parametrize("question", [
    "Có bao nhiêu khách có từ 2 đơn?",
    "Tổng doanh thu và số đơn hàng tháng này?",
    "Có bao nhiêu biển số quay lại tính cả bảo hành?",
    "Số phiếu nhập kho là bao nhiêu?",
    "Doanh thu cho mỗi phiếu sửa xe tháng này?",
])
def test_related_count_words_do_not_authorize_a_different_measure(question):
    assert question_evidence(question, None, {"ticket_ledger": True})["fields"]["measure"]["state"] == "unknown"


@pytest.mark.parametrize("question,measure,good", [
    ("Từ đầu năm đến hết hôm nay bán được bao nhiêu đơn?", "order_count", {"kind": "ytd"}),
    ("Tính năm nay tới hôm nay doanh thu bao nhiêu?", "revenue", {"kind": "ytd"}),
    ("Lấy 7 ngày gần nhất kể cả hôm nay, tổng doanh thu?", "revenue", {"kind": "last_n_days", "n": 7}),
    ("Đến hết hôm nay còn nợ bao nhiêu?", "debt_left", {"kind": "until", "date": "2028-04-12"}),
    ("Từ đầu tháng trước tới hết hôm nay doanh thu bao nhiêu?", "revenue", {"kind": "range", "from": "2028-03-01", "to": "2028-04-12"}),
])
def test_endpoint_is_not_a_same_day_contract(question, measure, good):
    contract = question_evidence(question, None, {})
    assert not contradictions({"type": "number", "measure": measure, "period": good}, contract)


@pytest.mark.parametrize("question", [
    "Doanh thu tháng 9/2024, 10/2024 và 11/2024 từng tháng?",
    "Trong 3 tháng 9/2024, 10/2024, 11/2024 tháng nào doanh thu cao nhất?",
    "Từ th9/2024 tới th11/2024 doanh thu tháng sau luôn hơn tháng trước?",
])
def test_multiple_months_never_impose_first_month_on_every_leaf(question):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["period"]["state"] == "unknown"
    plan = {"type": "list", "items": [
        {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2024-09"}},
        {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2024-10"}},
        {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2024-11"}},
    ]}
    assert not contradictions(plan, contract)


@pytest.mark.parametrize("question,as_of,actual,wrong", [
    ("Doanh thu hôm qua?", "2028-03-01", {"kind": "day", "date": "2028-02-29"}, {"kind": "day", "date": "2028-02-28"}),
    ("Doanh thu tháng này?", "2028-04-12", {"kind": "month", "month": "2028-04"}, {"kind": "month", "month": "2028-03"}),
    ("Doanh thu tuần này?", "2028-04-12", {"kind": "range", "from": "2028-04-10", "to": "2028-04-12"}, {"kind": "range", "from": "2028-04-03", "to": "2028-04-09"}),
])
def test_period_equivalence_uses_as_of_and_still_rejects_wrong_dates(question, as_of, actual, wrong):
    contract = question_evidence(question, None, {})
    good = {"type": "number", "measure": "revenue", "period": actual}
    assert not contradictions(good, contract, as_of=as_of)
    assert any(f["field"] == "period" for f in contradictions({**good, "period": wrong}, contract, as_of=as_of))


def test_snapshot_cutoff_not_start_date_and_missing_period_uses_today():
    contract = question_evidence("Tồn kho hôm nay?", None, {})
    for actual in (None, {"kind": "until", "date": "2028-04-12"}):
        plan = {"type": "number", "measure": "stock"}
        if actual:
            plan["period"] = actual
        assert not contradictions(plan, contract, as_of="2028-04-12")
    assert contradictions({"type": "number", "measure": "stock", "period": {"kind": "until", "date": "2028-04-11"}}, contract, as_of="2028-04-12")


def test_comparison_period_equivalence_preserves_explicit_base():
    contract = question_evidence("Doanh thu tháng này so với tháng trước chênh lệch bao nhiêu?", None, {})
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2028-04"},
            "compare": {"kind": "diff", "vs": {"kind": "month", "month": "2028-03"}}}
    assert not contradictions(plan, contract, as_of="2028-04-12")
    plan["compare"]["vs"]["month"] = "2028-02"
    assert contradictions(plan, contract, as_of="2028-04-12")


def test_unanswerable_or_unsupported_does_not_claim_contradictory_measure_or_dates():
    contract = question_evidence("Tổng doanh thu tháng này là bao nhiêu?", None, {})
    for kind in ("unsupported", "unanswerable"):
        assert not contradictions({"type": kind, "reason": "unavailable"}, contract)


def test_model_span_is_not_authority_for_a_conflicting_question_fact():
    question = "Tổng số đơn hàng tháng này?"
    hypothesis = {"origin": "model", "fields": {"measure": {"state": "known", "value": "revenue", "evidence": [
        {"source": "question", "start": 0, "end": len(question), "text": question}]}}}
    checked = validate_evidence(question, hypothesis, origin="model")
    original = question_evidence(question, None, {})
    assert original["fields"]["measure"]["value"] == "order_count"
    plan = {"type": "number", "measure": "order_count", "period": {"kind": "this_month"}}
    assert not contradictions(plan, original)
    # The hypothesis remains visible for audit; enforcement uses original facts.
    assert contradictions(plan, checked)[0]["field"] == "measure"


@pytest.mark.parametrize("phrase,expected", [
    ("quý 2/2024", {"kind": "quarter", "q": 2, "year": 2024}),
    ("Quý 3 năm 2024", {"kind": "quarter", "q": 3, "year": 2024}),
    ("Q1/24", {"kind": "quarter", "q": 1, "year": 2024}),
])
def test_quarter_marker_cannot_establish_a_month(phrase, expected):
    contract = question_evidence(f"Tổng doanh thu {phrase}?", None, {})
    assert contract["fields"]["period"]["value"] == expected
    assert not contradictions({"type": "number", "measure": "revenue", "period": expected}, contract)


@pytest.mark.parametrize("question,measure,period", [
    ("7 ngày qua tính cả hôm nay bán được mấy đơn?", "order_count", {"kind": "last_n_days", "n": 7}),
    ("Hết hnay, khách góp tới hạn mấy kỳ, tính luôn kỳ hạn hôm nay?", "order_count", {"kind": "until", "date": "2028-04-12"}),
    ("Th2, th3, th4/2024 tháng nào doanh thu cao nhất?", "revenue", {"kind": "range", "from": "2024-02-01", "to": "2024-04-30"}),
])
def test_partial_dates_and_colloquial_endpoints_do_not_prove_global_scope(question, measure, period):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["period"]["state"] == "unknown"
    assert not contradictions({"type": "number", "measure": measure, "period": period}, contract)


def test_debt_contract_counts_do_not_prove_ordinary_sales_order_count():
    question = "Tới hôm nay có mấy đơn bán chịu với ngày phải trả còn ở tương lai?"
    assert question_evidence(question, None, {})["fields"]["measure"]["state"] == "unknown"


@pytest.mark.parametrize("phrase,date", [
    ("ngày 9/3/2024", "2024-03-09"), ("09/03/2024", "2024-03-09"),
    ("ngày 2024-03-09", "2024-03-09"),
])
def test_full_date_establishes_day_and_rejects_another_day(phrase, date):
    contract = question_evidence(f"Doanh thu {phrase}?", None, {})
    assert contract["fields"]["period"]["value"] == {"kind": "day", "date": date}
    good = {"type": "number", "measure": "revenue", "period": {"kind": "day", "date": date}}
    assert not contradictions(good, contract)
    assert contradictions({**good, "period": {"kind": "day", "date": "2024-03-10"}}, contract)


def test_invalid_calendar_day_does_not_establish_an_impossible_date():
    assert question_evidence("Doanh thu ngày 31/2/2024?", None, {})["fields"]["period"]["state"] == "unknown"


def test_lunar_period_equivalence_uses_supplied_calendar():
    import pandas as pd

    question = "Tết 2028"
    contract = validate_evidence(question, {"origin": "curated_fixture", "fields": {"period": {
        "state": "known", "value": {"kind": "tet", "year": 2028}, "evidence": [
            {"source": "question", "start": 0, "end": len(question), "text": question}]}}})
    # A synthetic calendar explicitly supplies both lunar boundaries.
    calendar = pd.DataFrame([
        {"date": pd.Timestamp("2028-01-19"), "lunar_year": 2027, "lunar_month": 12, "lunar_day": 23, "lunar_leap": False},
        {"date": pd.Timestamp("2028-02-04"), "lunar_year": 2028, "lunar_month": 1, "lunar_day": 10, "lunar_leap": False},
    ])
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "range", "from": "2028-01-19", "to": "2028-02-04"}}
    assert not contradictions(plan, contract, as_of="2028-04-12", calendar=calendar)
    plan["period"]["from"] = "2028-01-20"
    assert contradictions(plan, contract, as_of="2028-04-12", calendar=calendar)


def test_previous_comparison_keeps_its_own_month_to_date_window():
    contract = validate_evidence("X", {"origin": "curated_fixture", "fields": {"period": {
        "state": "known", "value": {"period": {"kind": "this_month"}, "vs": "previous"},
        "evidence": [{"source": "question", "start": 0, "end": 1, "text": "X"}]}}})
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2028-04"},
            "compare": {"kind": "diff", "vs": {"kind": "range", "from": "2028-03-01", "to": "2028-03-12"}}}
    assert not contradictions(plan, contract, as_of="2028-04-12")
    plan["compare"]["vs"] = {"kind": "month", "month": "2028-03"}
    assert contradictions(plan, contract, as_of="2028-04-12")


@pytest.mark.parametrize("question", [
    "Đến hết ngày 12/04/2028, có bao nhiêu khách còn nợ?",
    "Tính tới ngày 12/04/2028, nợ còn lại bao nhiêu?",
])
def test_explicit_date_used_as_cumulative_endpoint_is_not_same_day(question):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["period"]["state"] == "unknown"
    assert not contradictions({"type": "number", "measure": "customer_count", "period": {"kind": "until", "date": "2028-04-12"}}, contract)


@pytest.mark.parametrize("question", [
    "Sau đợt đổi giá ngày 18/07/2028, mặt hàng A tiêu thụ thay đổi bao nhiêu phần trăm trong 1 ngày?",
    "Trước và sau lần tăng giá ngày 18/07/2028, lượng bán mặt hàng A đổi bao nhiêu % trong 1 ngày?",
    "Đợt giảm giá ngày 2028-07-18 làm lượng tiêu thụ mặt hàng A thay đổi bao nhiêu phần trăm trong 1 ngày?",
])
def test_price_change_event_date_does_not_establish_aggregate_period(question):
    from src.plan.schema import validate

    plan = {"type": "percent", "measure": "price_effect", "args": {"date": "2028-07-18", "n": 1},
            "where": [{"field": "item", "value": "A"}]}
    validate(plan)
    contract = question_evidence(question, None, {})
    assert contract["fields"]["period"]["state"] == "unknown"
    assert not contradictions(plan, contract, as_of="2028-08-01")


@pytest.mark.parametrize("question", [
    "Có bao nhiêu biển số quay lại ít nhất 2 lần chưa trả tiền tháng này?",
    "Số xe có từ hai phiếu không thu tiền trong tháng này?",
    "Có bao nhiêu biển số quay lại ít nhất 2 lần chưa có thu tiền tháng này?",
    "Thợ Minh không làm việc bao nhiêu ngày tháng này?",
    "Thợ Minh chưa đi làm bao nhiêu ngày tháng này?",
])
def test_unsupported_negated_measure_remains_unknown(question):
    contract = question_evidence(question, None, {"ticket_ledger": True})
    assert contract["fields"]["measure"]["state"] == "unknown"
    assert contract["fields"]["period"]["value"] == {"kind": "this_month"}


def test_revenue_per_order_threshold_with_count_output_has_order_count_grain(tiny_sem):
    from src.plan.engine import evaluate
    from src.plan.names import NameIndex

    question = "Tháng 6/2026 có bao nhiêu đơn có doanh thu trên 40.000 đồng?"
    contract = question_evidence(question, None, {})
    canonical = {"type": "number", "measure": "order_count", "period": {"kind": "month", "month": "2026-06"},
                 "where": [{"field": "order_revenue", "op": "gt", "value": 40000}]}
    equivalent = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-06"},
                  "by": "order", "having": {"op": "gt", "value": 40000}, "pick": {"output": "count"}}
    names = NameIndex.from_semantic(tiny_sem)
    # Fixture: one completed order of 50,000 before June 16; other June orders
    # are cancelled or dated after the cutoff. Both formulations count one.
    for plan in (canonical, equivalent):
        assert evaluate(plan, tiny_sem, names, "2026-06-16", None) == {"type": "number", "answer": 1}
        assert not contradictions(plan, contract, as_of="2026-06-16")
    for wrong in (
        {**equivalent, "pick": {"output": "value"}},
        {**equivalent, "by": "customer"},
        {**equivalent, "measure": "order_count", "by": "customer"},
        {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-06"}},
    ):
        assert any(f["field"] == "measure" for f in contradictions(wrong, contract, as_of="2026-06-16"))


def test_count_of_revenue_groups_cannot_satisfy_a_revenue_measure():
    contract = question_evidence("Doanh thu tháng này?", None, {})
    wrong = {"type": "number", "measure": "revenue", "period": {"kind": "this_month"},
             "by": "order", "having": {"op": "gt", "value": 500}, "pick": {"output": "count"}}
    assert any(f["field"] == "measure" for f in contradictions(wrong, contract))


@pytest.mark.parametrize("question,by", [
    ("Tháng 4/2028 có bao nhiêu ngày đạt doanh thu trên 70 triệu đồng?", "day"),
    ("Tháng 4/2028 có mấy bữa doanh thu của tiệm từ 70 triệu trở lên?", "day"),
    ("Tháng 4/2028 có bao nhiêu khách hàng doanh thu trên 70 triệu đồng?", "customer"),
    ("Tháng 4/2028 có bao nhiêu mặt hàng doanh thu trên 70 triệu đồng?", "item"),
])
def test_revenue_threshold_for_a_counted_group_is_not_output_money(question, by):
    contract = question_evidence(question, None, {})
    assert contract["fields"]["measure"]["state"] == "unknown"
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2028-04"},
            "by": by, "having": {"op": "gt", "value": 70000000}, "pick": {"output": "count"}}
    assert not contradictions(plan, contract)
