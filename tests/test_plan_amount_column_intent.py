"""Fictional2030 contracts: requested names and amounts need paired columns."""
from copy import deepcopy
import unicodedata
import pytest
from src.plan import schema
from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex, RAW

PROFILE = {"fields": ["customer", "item", "staff"], "measures": ["debt_left", "revenue", "qty"],
           "source_errors": [], "unmatched_declared_sources": []}
QUESTION = "Liệt kê 3 khách còn nợ nhiều nhất tới 31/03/2030, kèm số tiền còn nợ."


def names():
    pairs = {field: [] for field in set(RAW) | {"item", "customer", "job", "payment_method"}}
    pairs.update(item=[("Aurora", "aurora")], customer=[("Aster", "aster")], staff=[("Mira", "mira")])
    index = NameIndex(pairs, {"aster"}, set())
    index.staff_aliases = {}
    return index


def evidence(question=QUESTION, index=None, profile=None):
    return question_evidence(question, names() if index is None else index,
        PROFILE if profile is None else profile, as_of="2030-03-31")


@pytest.mark.parametrize("question", [
    QUESTION,
    "Cho bảng 3 khách có doanh thu cao nhất tháng 3/2030, kèm số tiền bán hàng.",
    "Top 3 mặt hàng tháng 3/2030, kèm theo số tiền bán hàng.",
    "Liệt kê các nhân viên tháng 3/2030, kèm số tiền.",
    "Danh sách những thợ tháng 3/2030, kèm tiền.",
    "Liet ke 3 khach thang 3/2030, kem so tien.",
    "Liệt kê danh sách 3 sản phẩm tháng 3/2030, kèm số tiền.",
])
def test_explicit_row_and_amount_spans_establish_table_output_only(question):
    contract = evidence(question)
    entry = contract["fields"]["output"]
    assert entry["state"] == "known" and entry["value"] == {"type": "table", "output": "table"}
    assert len(entry["evidence"]) == 2
    assert all(e["source"] == "question" and question[e["start"]:e["end"]] == e["text"] for e in entry["evidence"])
    assert validate_evidence(question, contract)["fields"]["output"] == entry
    assert not {"k", "measure", "grouping", "period", "where"} & entry["value"].keys()
    before_column = question.split(",", 1)[0]
    baseline = evidence(before_column)
    assert {k: v for k, v in contract["fields"].items() if k != "output"} == {
        k: v for k, v in baseline["fields"].items() if k != "output"}


def test_root_names_only_and_values_only_lose_requested_columns():
    contract = evidence()
    correct = {"type": "table", "measure": "debt_left", "by": "customer", "pick": {"k": 3, "output": "table"}}
    omitted = {**correct, "type": "list", "pick": {"k": 3, "output": "key"}}
    values_only = {**correct, "type": "list", "pick": {"k": 3, "output": "value"}}
    for plan in (correct, omitted, values_only):
        schema.validate(plan)
    assert not [f for f in check_intent(correct, contract) if f["field"] == "output" and f["state"] == "contradiction"]
    for wrong in (omitted, values_only, {"type": "list", "items": [omitted, values_only]}):
        findings = [f for f in check_intent(wrong, contract) if f["field"] == "output"]
        assert len(findings) == 1 and findings[0]["state"] == "contradiction" and findings[0]["plan_path"] == "$"
    assert not [f for f in check_intent({**correct, "measure": "revenue", "pick": {"k": 8, "output": "table"}}, contract)
                if f["field"] == "output" and f["state"] == "contradiction"]


@pytest.mark.parametrize("question", [
    "Liệt kê 3 khách còn nợ nhiều nhất, không kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, chưa kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, ko kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, đừng kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, khỏi kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, không cần kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, nếu có thể thì kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, kèm số tiền hoặc chỉ tên.",
    "Liệt kê 3 khách còn nợ nhiều nhất, kèm số tiền và doanh thu.",
    "Liệt kê 3 khách còn nợ nhiều nhất, kèm số tiền rồi tính tổng doanh thu.",
    "Liệt kê 3 khách còn nợ nhiều nhất; kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất\nkèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất mỗi tháng, kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất theo nhóm, kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất từng chi nhánh, kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, kèm số điện thoại.",
    "Liệt kê 3 số tiền tháng 3/2030.",
    "Có 3 khách còn nợ nhiều nhất, kèm số tiền.",
    "Liệt kê 3 khách và 3 mặt hàng, kèm số tiền.",
    "Liệt kê 3 khách kèm số tiền, liệt kê 3 mặt hàng kèm số tiền.",
    "Liệt kê 3 khách, kém số tiền hôm trước.",
    "Công tắc Aurora kèm mặt bán được bao nhiêu tiền tháng 3/2030?",
    'Liệt kê 3 khách, ghi lại cụm "kèm số tiền".',
    'Cụm "Liệt kê 3 khách" kèm số tiền.',
    "Liệt kê 3 khách còn nợ nhiều nhất, ghi lại cụm kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, dòng ghi chú có cụm kèm số tiền.",
    "Liệt kê 3 khách còn nợ nhiều nhất, chú thích nhắc đến kèm số tiền.",
])
def test_ambiguous_negated_grouped_and_other_columns_remain_unknown(question):
    assert evidence(question)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("profile", [
    {}, {**PROFILE, "fields": []}, {**PROFILE, "source_errors": [{"error": "unreadable"}]},
    {**PROFILE, "unmatched_declared_sources": ["missing.csv"]},
])
def test_new_output_requires_clean_recorded_row_source(profile):
    assert evidence(profile=profile)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("missing", ["staff_aliases", "ckeys", "pmc"])
def test_missing_or_incomplete_source_name_index_keeps_new_output_unknown(missing):
    assert question_evidence(QUESTION, None, PROFILE)["fields"]["output"]["state"] == "unknown"
    incomplete = names()
    incomplete.pairs.pop("ingredient")
    assert evidence(index=incomplete)["fields"]["output"]["state"] == "unknown"
    incomplete = names()
    delattr(incomplete, missing)
    assert evidence(index=incomplete)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("role,label", [("item", "Kèm Số Tiền"), ("customer", "3 Khách"),
    ("staff", "KÈM SỐ TIỀN"), ("brand", "kèm  số tiền"),
    ("item", "Kèm-Số-Tiền"), ("customer", "3 Khách - 0901234567")])
def test_source_name_overlap_cannot_establish_requested_columns(role, label):
    index = names()
    index.pairs[role].append((label, "fictional-identity"))
    assert evidence(index=index)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("store", ["staff_aliases", "ckeys", "pmc"])
def test_resolvable_aliases_outside_pairs_also_block_column_proof(store):
    index = names()
    if store == "staff_aliases":
        index.staff_aliases["Kèm Số Tiền"] = ["mira"]
        assert index.resolve("staff", "Kèm Số Tiền") == ["mira"]
    else:
        getattr(index, store).add("kem so tien")
    assert evidence(index=index)["fields"]["output"]["state"] == "unknown"


def test_unicode_offsets_and_corrupted_evidence_stay_unknown():
    assert evidence(unicodedata.normalize("NFD", QUESTION))["fields"]["output"]["state"] == "unknown"
    contract = evidence()
    contract["fields"]["output"]["evidence"][0]["text"] = "unrelated"
    assert validate_evidence(QUESTION, contract)["fields"]["output"]["state"] == "unknown"


@pytest.mark.parametrize("plan", [{"type": "unsupported"}, {"type": "unanswerable", "fact": "customer_address"}])
def test_output_contract_preserves_unsupported_and_source_fact_paths(plan):
    assert check_intent(plan, evidence()) == []


@pytest.mark.parametrize("question,expected", [
    ("Liệt kê danh sách mặt hàng tháng 3/2030.", {"type": "list"}),
    ("Lập bảng doanh thu theo từng mặt hàng tháng 3/2030.", {"type": "table", "output": "table"}),
    ("Khách hàng nào có doanh thu cao nhất tháng 3/2030?", {"type": "string", "output": "key", "k": 1}),
    ("Khách nào còn nợ nhiều nhất, kèm số tiền?", {"type": "string", "output": "key", "k": 1}),
    ("Bao nhiêu phần trăm khách hàng tháng 3/2030?", {"type": "percent"}),
    ("Tổng doanh thu tháng 3/2030 là bao nhiêu?", {"type": "number", "output": "scalar"}),
    ("Cho bảng hoa hồng mọi thợ tháng 3/2030.", {"type": "table", "output": "table", "k": None}),
])
def test_existing_output_contracts_keep_their_values(question, expected):
    assert evidence(question)["fields"]["output"]["value"] == expected


@pytest.fixture
def fictional_source(tmp_path):
    import datetime as dt
    import pandas as pd
    from src.agent.data_layer import connect_ro
    from src.plan.semantic import Semantic, make_profile, write_tables
    orders = pd.DataFrame([(str(i), pd.Timestamp("2030-03-03"), "completed", True, False, key,
        "debt", "debt", True, False, amount, amount) for i, (key, amount) in enumerate(
        (("aster", 17), ("mira", 29), ("orion", 43)))], columns=["order_id", "d", "status", "counted", "walk_in",
        "ckey", "payment_method", "pmc", "debt", "market", "order_total", "debt_left"])
    lines = orders[["order_id"]].assign(ik="aurora", item_name="Aurora", unit="piece", qty=1, qty_base=1,
        amount=orders["order_total"], service=False).merge(orders.drop(columns=["order_total"]), on="order_id")
    items = pd.DataFrame([("aurora", "Aurora")], columns=["ik", "label"])
    customers = pd.DataFrame([("aster", "Aster"), ("mira", "Mira"), ("orion", "Orion")], columns=["ckey", "label"])
    path = tmp_path / "aurora_atelier.sem.duckdb"
    write_tables(path, orders, lines, items, customers)
    start, end = dt.date(2030, 3, 1), dt.date(2030, 3, 31)
    con = connect_ro(path)
    try:
        profile = make_profile(con, has_status=True, has_customers=True, no_items=False, data_min=start, data_end=end)
    finally:
        con.close()
    profile.update(source_errors=[], unmatched_declared_sources=[])
    return Semantic("aurora_atelier", path, "ok", {}, [], start, end, False, False, True, False, profile)


@pytest.mark.parametrize("measure", ["revenue", "debt_left"])
def test_engine_witness_same_selected_names_table_retains_requested_amounts(fictional_source, measure):
    from src.plan.engine import evaluate
    sem = fictional_source
    index = NameIndex.from_semantic(sem)
    question = "Liệt kê 2 khách tháng 3/2030, kèm số tiền."
    contract = question_evidence(question, index, sem.profile, as_of="2030-03-31")
    table = {"type": "table", "measure": measure, "period": {"kind": "month", "month": "2030-03"},
             "by": "customer", "pick": {"order": "desc", "k": 2, "output": "table"}}
    omitted = {**deepcopy(table), "type": "list", "pick": {"order": "desc", "k": 2, "output": "key"}}
    table_result = evaluate(table, sem, index, "2030-03-31", None)
    omitted_result = evaluate(omitted, sem, index, "2030-03-31", None)
    assert omitted_result == {"type": "list", "answer": ["Orion", "Mira"]}
    assert table_result == {"type": "table", "answer": {"columns": ["customer", measure], "rows": [["Orion", 43], ["Mira", 29]]}}
    assert [row[0] for row in table_result["answer"]["rows"]] == omitted_result["answer"]
    assert not any(f["state"] == "contradiction" for f in check_intent(table, contract))
    assert any(f["field"] == "output" and f["state"] == "contradiction" for f in check_intent(omitted, contract))

