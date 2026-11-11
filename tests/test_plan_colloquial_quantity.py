"""Fictional 2030 sale-unit minimal pairs; no benchmark examples or labels."""
import pandas as pd
import pytest

from src.agent.data_layer import build_business_db
from src.plan.engine import evaluate
from src.plan.intent import _question_semantics, check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex
from src.plan.semantic import build_semantic


PROFILE = {"measures": ["qty"]}


def empty_names():
    return NameIndex({}, set(), set())


@pytest.mark.parametrize("count,unit", [("bn", "ly"), ("BN", "LY"), ("bn", "chai"),
                                         ("bn", "đĩa"), ("bn", "kg")])
def test_colloquial_sale_unit_has_source_quantity_and_exact_question_evidence(count, unit):
    question = f"Tháng 7/2030 đã bán được {count} {unit}?"
    names = empty_names()
    contract = question_evidence(question, names, PROFILE)
    entry = contract["fields"]["unit"]
    assert entry["state"] == "known" and entry["value"] == unit
    assert entry["argument"] == "base_unit"
    assert entry["evidence"] == [{"source": "question", "start": question.index(count),
                                  "end": question.index(count) + len(count) + 1 + len(unit),
                                  "text": f"{count} {unit}"}]
    assert validate_evidence(question, contract, names=names, profile=PROFILE)["fields"]["unit"] == entry
    assert contract["fields"]["measure"]["value"] == "qty"
    correct = {"type": "number", "measure": "qty", "period": {"kind": "month", "month": "2030-07"},
               "args": {"base_unit": unit}}
    assert not any(f["state"] == "contradiction" for f in check_intent(correct, contract))
    assert any(f["field"] == "unit" and f["state"] == "contradiction"
               for f in check_intent({**correct, "args": {}}, contract))
    assert any(f["field"] == "unit" and f["state"] == "contradiction"
               for f in check_intent({**correct, "args": {"unit": unit}}, contract))


def test_colloquial_sale_unit_validation_without_context_keeps_only_literal_evidence():
    question = "Tháng 7/2030 đã bán được bn ly?"
    contract = question_evidence(question, empty_names(), PROFILE)
    expected = dict(contract["fields"]["unit"])
    assert expected.pop("argument") == "base_unit"
    assert validate_evidence(question, contract)["fields"]["unit"] == expected


def test_colloquial_sale_unit_validation_rederives_role_from_source_context():
    question = "Tháng 7/2030 đã bán được bn ly?"
    names = empty_names()
    contract = question_evidence(question, names, PROFILE)
    expected = dict(contract["fields"]["unit"])
    contract["fields"]["unit"].update(argument="unit", exclusive_argument=True, unfiltered=True)

    validated = validate_evidence(question, contract, origin="model", names=names, profile=PROFILE)

    assert validated["fields"]["unit"] == expected


@pytest.mark.parametrize("profile", [{}, {"measures": ["revenue"]},
                                      {"measures": ["qty"], "source_errors": [{"error": "unreadable"}]},
                                      {"measures": ["qty"], "unmatched_declared_sources": ["missing.csv"]}])
def test_colloquial_sale_unit_does_not_create_quantity_source_evidence(profile):
    contract = question_evidence("Tháng 7/2030 đã bán được bn ly?", empty_names(), profile)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert contract["fields"]["measure"]["state"] == "unknown"


def test_colloquial_sale_unit_stays_unknown_without_a_source_name_index():
    contract = question_evidence("Tháng 7/2030 đã bán được bn ly?", None, PROFILE)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert contract["fields"]["measure"]["state"] == "unknown"


def test_question_only_consumers_keep_the_legacy_call_signature_and_unknown_abbreviation():
    assert _question_semantics("Doanh thu tháng 7/2030?")["fields"]["measure"]["value"] == "revenue"
    contract = _question_semantics("Tháng 7/2030 đã bán được bn ly?", PROFILE)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert contract["fields"]["measure"]["state"] == "unknown"


@pytest.mark.parametrize("question", [
    "Tháng 7/2030 bn ly?", "Tháng 7/2030 nhập bn ly?",
    "Tháng 7/2030 chưa bán được bn ly?", "Tháng 7/2030 không bán bn ly?",
    "Tháng 7/2030 ko bán bn ly?", "Tháng 7/2030 bán bn ly và bn chai?",
    "Tháng 7/2030 bán bn ly, bn chai?", "Tháng 7/2030 bán bn ly hoặc bn chai?",
    "Tháng 7/2030 bán bn ly, chai?", "Tháng 7/2030 bán bn ly; chai?",
    "Tháng 7/2030 bán bn ly/chai?", "Tháng 7/2030 bán ly, bn chai?",
    "Tháng 7/2030 bán ly; bn chai?", "Tháng 7/2030 bán ly/bn chai?",
    "Tháng 7/2030 bán bn ly so với tháng 6/2030?",
    "Tháng 7/2030 mỗi ngày bán bn ly?", "Tháng 7/2030 từng ngày bán bn ly?",
    "Tháng 7/2030 bán bn ly trừ hàng trả lại?",
])
def test_colloquial_sale_unit_preserves_sales_negation_and_compound_guards(question):
    assert question_evidence(question, empty_names(), PROFILE)["fields"]["unit"]["state"] == "unknown"


@pytest.mark.parametrize("question", ["Tháng 7/2030 bán bn đơn?", "Tháng 7/2030 làm bn ngày?",
                                      "Tháng 7/2030 bn phần trăm?", "Tháng 7/2030 bán bnh ly?"])
def test_new_abbreviation_does_not_expand_other_count_patterns(question):
    contract = question_evidence(question, empty_names(), PROFILE)
    assert contract["fields"]["measure"]["state"] == "unknown"
    assert contract["fields"]["unit"]["state"] == "unknown"


@pytest.mark.parametrize("label,question", [("BN Ly", "Tháng 7/2030 đã bán BN Ly?"),
                                           ("BN Ly", "Tháng 7/2030 đã bán bn LY?"),
                                           ("Mẫu BN Ly", "Tháng 7/2030 đã bán Mẫu BN Ly?")])
@pytest.mark.parametrize("role,source_role", [("item", "item_name"), ("customer", "customer_name"), ("staff", "staff")])
def test_a_literal_source_identity_is_not_a_colloquial_unit_request(label, question, role, source_role):
    names = NameIndex({role: [(label, "fictional_identity")]}, set(), set())
    profile = {**PROFILE, "source_bindings": [{"source_identities": [{"extracted": "sales.csv"}],
                                              "roles": {"Name": source_role}}]}
    contract = question_evidence(question, names, profile)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert contract["fields"]["measure"]["state"] == "unknown"
    assert contract["fields"]["entities"]["value"] == [{"value": question[question.lower().index(label.lower()):
                                                                                    question.lower().index(label.lower()) + len(label)],
                                                       "role": role}]


def test_an_ambiguous_source_identity_does_not_establish_a_unit_or_quantity_measure():
    names = NameIndex({"item": [("BN Ly", "item")], "staff": [("BN Ly", "staff")]}, set(), set())
    profile = {**PROFILE, "source_bindings": [{"source_identities": [{"extracted": "sales.csv"}],
                                              "roles": {"Product": "item_name", "Operator": "staff"}}]}
    contract = question_evidence("Tháng 7/2030 đã bán BN Ly?", names, profile)
    assert all(contract["fields"][field]["state"] == "unknown" for field in ("entities", "unit", "measure"))


def test_a_literal_item_collision_does_not_discard_an_independent_explicit_measure():
    names = NameIndex({"item": [("BN Ly", "fictional_item")]}, set(), set())
    contract = question_evidence("Tổng số lượng đã bán BN Ly tháng 7/2030?", names, PROFILE)
    assert contract["fields"]["unit"]["state"] == "unknown"
    assert contract["fields"]["measure"]["value"] == "qty"
    other = question_evidence("Tháng 7/2030 đã bán bn chai?", names, PROFILE)
    assert other["fields"]["unit"]["value"] == "chai"


@pytest.mark.parametrize("count", ["bao nhiêu", "bnhiu", "mấy"])
def test_established_count_words_still_work_without_a_name_index(count):
    contract = question_evidence(f"Tháng 7/2030 bán được {count} ly?", None, PROFILE)
    assert contract["fields"]["unit"]["value"] == "ly"
    assert contract["fields"]["unit"]["argument"] == "base_unit"


def test_punctuation_between_the_period_and_sale_is_not_a_multiple_unit_request():
    contract = question_evidence("Tháng 7/2030, đã bán được bn ly?", empty_names(), PROFILE)
    assert contract["fields"]["unit"]["value"] == "ly"


@pytest.mark.parametrize("names", [None, empty_names()])
@pytest.mark.parametrize("unit", ["ml", "kg"])
def test_explicit_conversion_keeps_its_unit_argument_instead_of_a_base_unit_filter(names, unit):
    contract = question_evidence(f"Tháng 7/2030 bán bn ly, quy đổi sang đơn vị {unit}?", names, PROFILE)
    assert contract["fields"]["unit"]["value"] == unit
    assert "argument" not in contract["fields"]["unit"]


def test_source_backed_cup_count_rejects_the_mixed_unit_sum(tmp_path):
    directory = tmp_path / "data" / "fictional_cups"
    directory.mkdir(parents=True)
    rows = [{"Mã đơn": "F1", "Ngày bán": "2030-07-02", "Tên hàng": "Trà Vườn", "Đơn vị tính": "ly", "Số lượng": 4, "Đơn giá": 20, "Thành tiền": 80},
            {"Mã đơn": "F2", "Ngày bán": "2030-07-03", "Tên hàng": "Trà Núi", "Đơn vị tính": "ly", "Số lượng": 6, "Đơn giá": 20, "Thành tiền": 120},
            {"Mã đơn": "F3", "Ngày bán": "2030-07-04", "Tên hàng": "Nước Vườn", "Đơn vị tính": "chai", "Số lượng": 7, "Đơn giá": 30, "Thành tiền": 210}]
    pd.DataFrame(rows).to_csv(directory / "sales.csv", index=False)
    readme = """# Fictional 2030 shop
## Cột trong `sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Đơn vị tính**: đơn vị tính
- **Số lượng**: số lượng bán
- **Đơn giá**: đơn giá
- **Thành tiền**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 31/07/2030.
"""
    (directory / "README.md").write_text(readme)
    days = pd.date_range("2030-07-01", "2030-07-31")
    calendar = tmp_path / "calendar.csv"
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "weekday": days.day_of_week + 1,
                  "holiday": ""}).to_csv(calendar, index=False)
    db = build_business_db(directory, tmp_path / "raw-cache", calendar)
    sem = build_semantic("fictional_cups", db, readme, tmp_path / "semantic")
    assert sem.status == "ok" and "qty" in sem.profile["measures"]
    assert not sem.profile["source_errors"] and sem.profile["source_bindings"]
    assert sem.roles["sales"]["Đơn vị tính"] == "unit"
    connection = sem.connect()
    try:
        assert sorted(connection.execute("SELECT i_base_unit,qty_base FROM lines").fetchall()) == [
            ("chai", 7), ("ly", 4), ("ly", 6)]
    finally:
        connection.close()
    names = NameIndex.from_semantic(sem)
    all_units = {"type": "number", "measure": "qty", "period": {"kind": "month", "month": "2030-07"}}
    cups = {**all_units, "args": {"base_unit": "ly"}}
    assert evaluate(cups, sem, names, "2030-07-31", None)["answer"] == 10
    assert evaluate(all_units, sem, names, "2030-07-31", None)["answer"] == 17
    contract = question_evidence("Tháng 7/2030 đã bán được bn ly?", names, sem.profile)
    assert contract["fields"]["unit"]["value"] == "ly"
    assert not any(f["state"] == "contradiction" for f in check_intent(cups, contract))
    assert any(f["field"] == "unit" and f["state"] == "contradiction" for f in check_intent(all_units, contract))
