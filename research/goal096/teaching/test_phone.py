"""Focused checks of fictional phone teaching sources and independent witnesses."""
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path


def phone_module():
    path = Path(__file__).with_name("phone.py")
    assert path.exists(), "The fictional phone teacher module is not implemented yet"
    return import_module("research.goal096.teaching.phone")


def test_phone_world_has_seven_plan_only_cases_and_disjoint_validation():
    phone = phone_module()
    train, validation = phone.make_world(), phone.make_world("validation")
    assert len(train["cases"]) == 7
    assert len(validation["cases"]) == 2
    assert train["calendar_start"].startswith("2046-")
    assert validation["calendar_start"].startswith("2047-")
    assert {c["question"] for c in train["cases"]}.isdisjoint(c["question"] for c in validation["cases"])
    assert {r["order_id"] for r in train["tables"]["Sales.csv"]}.isdisjoint(
        r["order_id"] for r in validation["tables"]["Sales.csv"])
    assert {r["item_name"] for r in train["tables"]["Catalogue.csv"]}.isdisjoint(
        r["item_name"] for r in validation["tables"]["Catalogue.csv"])
    for world in (train, validation):
        for case in world["cases"]:
            assert "answer" not in case
            assert len(case["mutants"]) >= 2
            assert all(m["plan"] != case["plan"] for m in case["mutants"])
            scope = case["reference_scope"]
            for field in ("brand", "customer_name"):
                if field in scope:
                    assert scope[field] in case["question"]


def test_reference_responds_only_to_relevant_coherent_source_changes():
    phone = phone_module()
    for variant in ("train", "validation"):
        world = phone.make_world(variant)
        before = deepcopy(world["tables"])
        for case in world["cases"]:
            answer, witnesses = phone.reference(case["id"], world["tables"], case["as_of_date"], scope=case["reference_scope"])
            assert answer["type"] in {"number", "percent", "list"}
            assert witnesses["sale_lines"]
            trials = phone.perturbations(case["id"], world["tables"], scope=case["reference_scope"])
            assert {p["expect"] for p in trials} == {"change", "same"}
            for trial in trials:
                changed, _ = phone.reference(case["id"], trial["tables"], case["as_of_date"], scope=case["reference_scope"])
                assert (changed != answer) == (trial["expect"] == "change")
        assert world["tables"] == before


def test_instalment_boundary_keeps_requested_order_and_strict_overdue_date():
    phone = phone_module()
    world = phone.make_world()
    case = next(c for c in world["cases"] if c["family"] == "instalment_boundary")
    on_day, witnesses = phone.reference(case["id"], world["tables"], case["as_of_date"], scope=case["reference_scope"])
    prior_day = case["as_of_date"][:-2] + "11"
    before, _ = phone.reference(case["id"], world["tables"], prior_day, scope=case["reference_scope"])
    assert on_day["answer"][0] > on_day["answer"][1]
    assert on_day["answer"][1] == before["answer"][0]
    assert witnesses["contracts"] and witnesses["receipts"]


def test_native_execution_agrees_with_reference_and_every_mutant_executes(tmp_path):
    from research.goal096.teaching.build_teachers import build_native, check_requirements, execute
    from src.plan.intent import check_intent, question_evidence

    phone = phone_module()
    for variant in ("train", "validation"):
        world = phone.make_world(variant)
        sem, names = build_native(world, tmp_path / variant)
        assert names.sold_device_scope
        for case in world["cases"]:
            check_requirements(sem, case)
            evidence = question_evidence(case["question"], names, sem.profile, as_of=case["as_of_date"])
            assert not [f for f in check_intent(case["plan"], evidence, as_of=case["as_of_date"])
                        if f["state"] == "contradiction"]
            if case["family"] not in {"instalments_left", "instalment_boundary"}:
                assert evidence["fields"]["predicates"].get("exact")
            actual = execute(case["plan"], sem, names, case["as_of_date"])
            expected, _ = phone.reference(case["id"], world["tables"], case["as_of_date"], scope=case["reference_scope"])
            assert actual == expected
            for mutant in case["mutants"]:
                assert execute(mutant["plan"], sem, names, case["as_of_date"]) != actual


def test_reordering_every_raw_book_preserves_reference_and_perturbation_meaning():
    phone = phone_module()
    for variant in ("train", "validation"):
        world = phone.make_world(variant)
        reordered = {name: list(reversed(rows)) for name, rows in world["tables"].items()}
        for case in world["cases"]:
            before = phone.reference(case["id"], world["tables"], case["as_of_date"], scope=case["reference_scope"])
            after = phone.reference(case["id"], reordered, case["as_of_date"], scope=case["reference_scope"])
            assert before == after, case["family"]
            original_trials = phone.perturbations(case["id"], world["tables"], scope=case["reference_scope"])
            reordered_trials = phone.perturbations(case["id"], reordered, scope=case["reference_scope"])
            normalise = lambda tables: {name: sorted(rows, key=lambda row: json.dumps(row, sort_keys=True))
                                        for name, rows in tables.items()}
            for original, permuted in zip(original_trials, reordered_trials):
                assert (original["id"], original["expect"]) == (permuted["id"], permuted["expect"])
                assert normalise(original["tables"]) == normalise(permuted["tables"])


def test_authored_request_spec_names_scope_and_boundary_order_independently():
    phone = phone_module()
    for variant in ("train", "validation"):
        for case in phone.make_world(variant)["cases"]:
            spec = case["request_spec"]
            assert spec["type"] == case["reference_scope"]["output_type"]
            assert len(spec["periods"]) == len(spec["measures"])
            assert all(entity in case["question"] for entity in spec.get("mentions", []))
            if case["family"] == "instalment_boundary":
                assert spec["type"] == "list"
                assert spec["measures"] == ["instalments_due", "instalments_overdue"]
                assert spec["ordered_mentions"] == ["đến hạn", "quá hạn"]
