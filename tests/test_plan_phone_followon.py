"""Synthetic schedule/cohort/receipt cases; no business or benchmark fixtures."""
import hashlib
import json
from types import SimpleNamespace

import pandas as pd
import pytest
from jsonschema import Draft202012Validator

from src.plan import json_schema, schema
from src.plan.compiler import ExecError, Query, run
from src.plan.engine import COUNTS, MONEY, STATE
from src.plan.prompt import build_messages
from src.plan.tool_contracts import tool_cards
from test_plan_attributes_debt import sale
from test_plan_auxiliary import answer, aux


def contract(order, terms=4):
    return dict(order_id=order, upfront=20, term_count=terms, monthly_amount=40, due_day=12)


def scheduled(tmp_path, repayments=True):
    tables = {
        "sales": [sale("S1", "Handset", 180, day="2026-01-02", customer_id="C1", payment_method="debt"),
                  sale("S2", "Handset", 100, day="2026-02-02", customer_id="C1", payment_method="debt")],
        "contracts": [contract("S1"), contract("S2", 2)],
    }
    if repayments:
        tables["receipts"] = [dict(order_id="S1", payment_id="P1", instalment_paid_at="2026-02-12", instalment_pay_amount=160),
                              dict(order_id="S2", payment_id="P2", instalment_paid_at="2026-02-03", instalment_pay_amount=80)]
    return aux(tmp_path, tables)


@pytest.mark.parametrize("day, expected", [("2026-03-11", 1), ("2026-03-12", 3), ("2026-04-12", 5)])
def test_matured_counts_paid_entries_at_inclusive_due_boundary(tmp_path, day, expected):
    sem = scheduled(tmp_path)
    assert answer(sem, "instalments_matured", day=day, period=None,
                  where=[dict(field="customer", value="C1")])["answer"] == expected
    assert answer(sem, "instalments_due", day=day, period={"kind": "until", "date": day})["answer"] == 0


def test_matured_uses_earlier_until_cutoff_and_needs_no_repayment_book(tmp_path):
    sem = scheduled(tmp_path, repayments=False)
    assert answer(sem, "instalments_matured", day="2026-04-20",
                  period={"kind": "until", "date": "2026-03-12"})["answer"] == 3
    assert answer(sem, "instalments_matured", day="2026-03-11",
                  period={"kind": "until", "date": "2026-04-20"})["answer"] == 1


def test_matured_does_not_read_invalid_repayments(tmp_path):
    sem = aux(tmp_path, {"sales": [sale("S1", "Handset", 180, day="2026-01-02", payment_method="debt")],
                         "contracts": [contract("S1")],
                         "receipts": [dict(order_id="S1", instalment_paid_at="bad", instalment_pay_amount=40)]})
    assert answer(sem, "instalments_matured", period=None)["answer"] == 4
    with pytest.raises(ExecError, match="unreadable|repayment"):
        answer(sem, "instalments_due", period=None)


def test_missing_repayment_source_does_not_poison_readable_matured_schedule(tmp_path):
    from src.plan.readme import parse_readme
    from src.plan.semantic import _missing_source_errors
    readme = parse_readme("""## Cột trong `Receipts.csv`
- **Order**: mã đơn
- **Paid date**: ngày trả góp
- **Paid amount**: số tiền góp lần đó
""")
    sem = scheduled(tmp_path, repayments=False)
    sem.profile["source_errors"] += _missing_source_errors(readme, ["Receipts.csv"])
    assert answer(sem, "instalments_matured", day="2026-03-12", period=None)["answer"] == 3


def test_matured_retains_returned_credit_but_excludes_cancel_cod_and_marketplace(tmp_path):
    orders = [sale("R", "Handset", 180, day="2026-01-02", status_raw="returned", payment_method="debt"),
              sale("X", "Handset", 180, day="2026-01-02", status_raw="cancelled", payment_method="debt"),
              sale("C", "Handset", 180, day="2026-01-02", payment_method="COD"),
              sale("M", "Handset", 180, day="2026-01-02", payment_method="debt", channel="Shopee"),
              sale("F", "Handset", 180, day="2026-05-02", payment_method="debt")]
    sem = aux(tmp_path, {"sales": orders, "contracts": [contract(o["order_id"]) for o in orders]})
    assert answer(sem, "instalments_matured", day="2026-04-12", period=None)["answer"] == 3


@pytest.mark.parametrize("source, expected_type", [("missing", "unanswerable"), ("empty", "number"), ("bad", "error")])
def test_matured_distinguishes_missing_empty_and_invalid_schedules(tmp_path, source, expected_type):
    tables = {"sales": [sale("S1", "Handset", 180, day="2026-01-02", payment_method="debt")]}
    if source == "empty":
        tables["contracts"] = pd.DataFrame(columns=["order_id", "upfront", "term_count", "monthly_amount", "due_day"])
    elif source == "bad":
        tables["contracts"] = [dict(contract("S1"), term_count=3)]
    sem = aux(tmp_path, tables)
    if expected_type == "error":
        with pytest.raises(ExecError, match="unreadable"):
            answer(sem, "instalments_matured", period=None)
    else:
        out = answer(sem, "instalments_matured", period=None)
        assert out["type"] == expected_type
        if source == "empty":
            assert out["answer"] == 0


def phones(tmp_path, receipts=None):
    return aux(tmp_path, {
        "sales": [sale("Old", "P", day="2026-01-10", imei="D0"),
                  sale("A", "P", day="2026-02-03", imei="D1"),
                  sale("B", "P", day="2026-02-08", imei="D2"),
                  sale("C", "Q", day="2026-02-10", imei="D3"),
                  sale("Return", "P", day="2026-02-04", imei="D4", status_raw="returned"),
                  sale("Cancel", "P", day="2026-02-05", imei="D5", status_raw="cancelled")],
        "catalogue": [dict(item_id="P", item_name="Handset", model_line="Sold label", brand="Acme"),
                      dict(item_id="Q", item_name="Handset Plus", model_line="Sold label Plus", brand="Acme")],
        "warranty": receipts if receipts is not None else [
            dict(imei="D0", warranty_received_at="2026-03-01", model_line="Series 4G"),
            dict(imei="D1", warranty_received_at="2026-03-02", model_line="Series 4G"),
            dict(imei="D1", warranty_received_at="2026-03-03", model_line="SERIES  4G"),
            dict(imei="D2", warranty_received_at="2026-03-12", model_line="Series 4G Pro"),
            dict(imei="D3", warranty_received_at="2026-03-13", model_line="Series 4G+"),
            dict(imei="D4", warranty_received_at="2026-03-04", model_line="Series 4G"),
            dict(imei="D5", warranty_received_at="2026-03-05", model_line="Series 4G")],
    })


def cohort(sem, **kw):
    return answer(sem, "warrantied_devices", day="2026-03-12",
                  period={"kind": "month", "month": "2026-02"}, **kw)


def test_warrantied_devices_selects_sale_cohort_then_distinct_events_through_asof(tmp_path):
    sem = phones(tmp_path)
    assert cohort(sem)["answer"] == 2
    assert cohort(sem, where=[dict(field="item", value="Q")])["answer"] == 0
    assert cohort(sem, where=[dict(field="brand", value="Acme")])["answer"] == 2
    assert cohort(sem, where=[dict(field="model_line", value="Sold label")])["answer"] == 2
    assert answer(sem, "warrantied_devices", day="2026-02-05", period={"kind": "month", "month": "2026-02"})["answer"] == 0


def test_warrantied_devices_includes_receipt_exactly_at_asof_excludes_next_day(tmp_path):
    sem = phones(tmp_path)
    assert answer(sem, "warrantied_devices", day="2026-03-11", period={"kind": "month", "month": "2026-02"})["answer"] == 1
    assert answer(sem, "warrantied_devices", day="2026-03-13", period={"kind": "month", "month": "2026-02"})["answer"] == 3


def test_empty_warranty_book_is_zero_but_missing_book_is_unanswerable(tmp_path):
    sem = phones(tmp_path, pd.DataFrame(columns=["imei", "warranty_received_at", "model_line"]))
    assert cohort(sem)["answer"] == 0
    sem = aux(tmp_path, {"sales": [sale("A", "P", day="2026-02-03", imei="D1")]})
    assert cohort(sem)["type"] == "unanswerable"


@pytest.mark.parametrize("kind", ["unknown", "ambiguous", "predates"])
def test_warrantied_devices_fail_closed_on_invalid_imei_links(tmp_path, kind):
    sales = [sale("A", "P", day="2026-02-03", imei="D1")]
    if kind == "ambiguous":
        sales.append(sale("B", "P", day="2026-02-04", imei="D1"))
    sem = aux(tmp_path, {"sales": sales, "warranty": [dict(imei="missing" if kind == "unknown" else "D1",
                         warranty_received_at="2026-01-01" if kind == "predates" else "2026-03-01")]})
    with pytest.raises(ExecError, match="unreadable"):
        cohort(sem)


def test_warranty_grouping_uses_recorded_models_counts_visits_and_preserves_qualifiers(tmp_path):
    sem = phones(tmp_path)
    out = answer(sem, "warranty_events", day="2026-03-12", period={"kind": "month", "month": "2026-03"},
                 type="table", by="model_line")
    assert out["answer"]["rows"] == [["Series 4G", 5], ["Series 4G Pro", 1]]
    assert answer(sem, "warranty_events", day="2026-03-12", period={"kind": "month", "month": "2026-03"},
                  type="string", by="model_line", pick={"output": "key"})["answer"] == "Series 4G"
    # Existing filters retain their sold-item attribute meaning even for grouped visits.
    assert answer(sem, "warranty_events", day="2026-03-12", period={"kind": "month", "month": "2026-03"},
                  where=[dict(field="model_line", value="Sold label")])["answer"] == 6


def test_warranty_grouping_ties_keep_exact_distinct_model_labels(tmp_path):
    sem = phones(tmp_path, [dict(imei="D1", warranty_received_at="2026-03-01", model_line="Line 5G+"),
                            dict(imei="D1", warranty_received_at="2026-03-02", model_line="Line 5G Pro")])
    assert answer(sem, "warranty_events", period={"kind": "month", "month": "2026-03"},
                  type="list", by="model_line", pick={"output": "key", "k": 2})["answer"] == ["Line 5G Pro", "Line 5G+"]


def test_warranty_missing_selected_recorded_label_fails_without_blocking_scalar_visits(tmp_path):
    sem = phones(tmp_path, [dict(imei="D1", warranty_received_at="2026-03-01", model_line=None),
                            dict(imei="D1", warranty_received_at="2026-04-01", model_line="Line")])
    assert answer(sem, "warranty_events", period={"kind": "month", "month": "2026-03"})["answer"] == 1
    assert answer(sem, "warranty_events", period={"kind": "month", "month": "2026-04"}, type="table", by="model_line")["answer"]["rows"] == [["Line", 1]]
    with pytest.raises(ExecError, match="model_line|model label"):
        answer(sem, "warranty_events", period={"kind": "month", "month": "2026-03"}, type="table", by="model_line")
    with pytest.raises(ExecError, match="grouping"):
        answer(sem, "warranty_rate", period={"kind": "month", "month": "2026-03"}, type="table", by="model_line")


def test_declared_warranty_model_column_survives_raw_source_binding(tiny_source, tmp_path):
    from src.plan.semantic import build_semantic
    readme = """# Synthetic handset books
## Cột trong `Sales.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
- **Tổng tiền đơn**: tổng tiền đơn
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
- **Sổ bảo hành**: mỗi lần mang máy tới một dòng (**Ngày nhận**), theo **IMEI**. **Máy** ghi dòng máy; không phải đơn bán.
"""
    db = tiny_source("phone_followon", "Sales.csv", [
        {"Mã đơn": "A", "Ngày bán": "01/02/2026", "Tên hàng": "Handset 64GB", "Số lượng": 1,
         "Thành tiền": 180, "Tổng tiền đơn": 180, "IMEI": "DEVICE-A"}], readme,
        extra={"Warranty.csv": [{"Ngày nhận": "02/03/2026", "Máy": "Recorded Series", "IMEI": "DEVICE-A"}]})
    sem = build_semantic("phone_followon", db, readme, tmp_path / "semantic", llm=None)
    assert sem.status == "ok", sem.checks
    assert answer(sem, "warranty_events", period={"kind": "month", "month": "2026-03"},
                  type="string", by="model_line", pick={"output": "key"})["answer"] == "Recorded Series"


@pytest.mark.parametrize("measure", ["instalments_matured", "warrantied_devices"])
def test_new_counts_are_extended_only_and_not_money(measure):
    assert measure in COUNTS and measure not in MONEY
    assert (measure in STATE) == (measure == "instalments_matured")
    plan = dict(type="number", measure=measure, period={"kind": "until", "date": "2026-06-01"})
    schema.validate(plan)
    json_schema.validate_surface(plan, True)
    with pytest.raises(schema.PlanError):
        json_schema.validate_surface(plan, False)
    assert Draft202012Validator(json_schema.build_plan_json_schema({measure}, extended_tools=True)).is_valid(plan)
    assert not Draft202012Validator(json_schema.build_plan_json_schema({measure})).is_valid(plan)


@pytest.mark.parametrize("measure", ["instalments_matured", "warrantied_devices"])
@pytest.mark.parametrize("extra", [{"type": "percent"}, {"by": "customer"}, {"args": {"per_day": True}},
                                  {"compare": {"kind": "diff"}}, {"where": [{"field": "channel", "value": "Online"}]}])
def test_new_counts_keep_narrow_runtime_and_typed_contracts(measure, extra):
    plan = dict(type="number", measure=measure, period={"kind": "until", "date": "2026-06-01"})
    plan.update(extra)
    with pytest.raises(schema.PlanError):
        schema.validate(plan)
    assert not Draft202012Validator(json_schema.build_plan_json_schema({measure}, extended_tools=True)).is_valid(plan)


def test_matured_rejects_period_ranges_and_warrantied_requires_a_sale_period():
    with pytest.raises(schema.PlanError):
        schema.validate(dict(type="number", measure="instalments_matured", period={"kind": "this_month"}))
    with pytest.raises(schema.PlanError):
        schema.validate(dict(type="number", measure="warrantied_devices"))


@pytest.mark.parametrize("measure", ["instalments_matured", "warrantied_devices"])
def test_native_decoder_obeys_count_shape_and_selected_source_fields(measure):
    value = json_schema.build_decoder_json_schema({measure}, extended_tools=True, fields={"staff"})
    validator = Draft202012Validator(value)
    plan = dict(type="number", measure=measure, period={"kind": "until", "date": "2026-06-01"})
    assert validator.is_valid(plan)
    assert not validator.is_valid({**plan, "type": "percent"})
    field = "customer" if measure == "instalments_matured" else "item"
    assert not validator.is_valid({**plan, "where": [dict(field=field, value="unrecorded")]})


def test_new_counts_reach_source_profile_rule_gates_and_cards(tmp_path):
    from pathlib import Path
    from src.plan.rules import enabled_measures
    matured = scheduled(tmp_path, repayments=False)
    assert "instalments_matured" in matured.profile["measures"]
    phone = phones(tmp_path)
    assert "warrantied_devices" in phone.profile["measures"]
    public = Path("data/public_test/rulebook.md").read_text()
    assert {"instalments_matured", "warrantied_devices"} <= enabled_measures(public)
    cards = tool_cards({"instalments_matured", "warrantied_devices", "warranty_events"}, extended_tools=True)
    for card in cards.values():
        schema.validate(card["example"])
    assert cards["instalments_matured"]["output"] == "number, schedule-entry count"
    assert cards["warrantied_devices"]["output"] == "number, distinct sold-device count"


def core_surface_payload():
    payload = []
    for size_basis in (None, "cafe_suffix"):
        for extended_debt in (False, True):
            profile = dict(fields=sorted(schema.FIELDS), measures=sorted(schema.MEASURES),
                           size_basis=size_basis, extended_debt=extended_debt)
            sem = SimpleNamespace(profile=profile, no_items=False)
            for facts in (False, True):
                payload.append(json_schema.build_plan_json_schema(schema.MEASURES, profile=profile, source_fact_checks=facts))
                payload.append(json_schema.build_decoder_json_schema(schema.MEASURES, profile=profile, source_fact_checks=facts))
                for docs in ("legacy", "compact"):
                    payload.append(build_messages("Synthetic core request", "2026-06-16", sem, schema.MEASURES, [], [],
                                                  tool_docs=docs, source_fact_checks=facts))
            payload.append(tool_cards(schema.MEASURES, profile=profile))
    return payload


def test_core_surface_records_the_narrow_scalar_decoder_enhancement():
    payload = core_surface_payload()
    # Registration adds one reviewed source-absence request, independently of
    # the extended numeric operation. Compare every other core byte with the
    # existing snapshot; do not rebaseline unrelated schema/prompt/card changes.
    from copy import deepcopy
    from src.plan.source_facts import FACTS
    payload = deepcopy(payload)
    registrations = 0
    for entry in payload:
        if not isinstance(entry, dict) or "fact_request" not in entry.get("$defs", {}):
            continue
        facts = entry["$defs"]["fact_request"]["properties"]["fact"]["enum"]
        assert set(facts) == FACTS
        assert facts.count("member_registration") == 1
        facts.remove("member_registration")
        registrations += 1
    assert registrations == 8
    new_facts = "Supported facts: " + ", ".join(sorted(FACTS)) + "."
    old_facts = "Supported facts: " + ", ".join(sorted(FACTS - {"member_registration"})) + "."
    fact_lists = 0
    for entry in payload:
        if isinstance(entry, list) and entry and new_facts in entry[0].get("content", ""):
            assert entry[0]["content"].count(new_facts) == 1
            entry[0]["content"] = entry[0]["content"].replace(new_facts, old_facts)
            fact_lists += 1
    assert fact_lists == 8
    # Each profile has two (schema, decoder, legacy, compact) groups and cards.
    # Compact docs intentionally changed in V9, V12 and V17. The serving decoder also
    # compiles scalar string/date k=1. V47 only narrows reviewed per_day tool
    # permissions; the independent whole-payload audit preserves all other content.
    unchanged = [entry for index, entry in enumerate(payload) if index % 9 not in (1, 3, 5, 7)]
    encoded = json.dumps(unchanged, ensure_ascii=False, sort_keys=True).encode()
    assert hashlib.sha256(encoded).hexdigest() == "6156aa0ffe93c2f3b0c512b9544917d37192d43c0be175a80b9ef275079eab4a"
    # Core snapshots include the reviewed argument restrictions. Compact prompts
    # intentionally include grouped-list and scalar/ordered-amount grain guidance.
    non_decoder = [entry for index, entry in enumerate(payload) if index % 9 not in (1, 5)]
    encoded = json.dumps(non_decoder, ensure_ascii=False, sort_keys=True).encode()
    assert hashlib.sha256(encoded).hexdigest() == "8aebd9ce32554ff21d9bbd065289f88ffd020aabe526a2f1408612a609a28dda"
    decoders = [entry for index, entry in enumerate(payload) if index % 9 in (1, 5)]
    encoded = json.dumps(decoders, ensure_ascii=False, sort_keys=True).encode()
    assert hashlib.sha256(encoded).hexdigest() == "8e07a8084cdeb95c696115937b21850c64c1e247d5751c40f5d2d50a57c1f5ec"
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    assert hashlib.sha256(encoded).hexdigest() == "69c889ffd4392a927f867ca897154ba95bd239f1c7912ec64e17d55f8f9345cb"
