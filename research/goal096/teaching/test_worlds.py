"""Fictional repair/dispensary cases must survive native source preparation."""
import importlib
import importlib.util
from copy import deepcopy

import pytest


@pytest.mark.parametrize("domain", ["repair", "dispensary"])
def test_first_domain_seed_has_native_witnesses_and_distinct_wrong_scopes(tmp_path, domain):
    name = "research.goal096.teaching.worlds"
    assert importlib.util.find_spec(name) is not None, "fictional native worlds are missing"
    module = importlib.import_module(name)
    from research.goal096.teaching.build_teachers import certify_case
    world = next(world for world in module.make_worlds() if domain in world["id"])
    receipt, teacher = certify_case(world, world["cases"][0], module.reference, module.perturbations, tmp_path)
    assert receipt["decision"] == "certified", receipt.get("reason")
    assert teacher["source_profile"]["source_bindings"]
    assert receipt["raw_identity_witnesses"]


@pytest.mark.parametrize("variant", ["train", "validation"])
def test_references_and_perturbation_dependencies_survive_every_table_reversal(variant):
    from research.goal096.teaching import worlds
    for world in worlds.make_worlds(variant):
        reversed_tables = {name: list(reversed(rows)) for name, rows in world["tables"].items()}
        for case in world["cases"]:
            args = (case["id"], case["as_of_date"])
            scope = case["reference_scope"]
            expected = worlds.reference(args[0], world["tables"], args[1], scope=scope)
            assert worlds.reference(args[0], reversed_tables, args[1], scope=scope) == expected
            for original, reordered in zip(worlds.perturbations(args[0], world["tables"], scope=scope),
                                           worlds.perturbations(args[0], reversed_tables, scope=scope)):
                first = worlds.reference(args[0], original["tables"], args[1], scope=scope)
                second = worlds.reference(args[0], reordered["tables"], args[1], scope=scope)
                assert first == second
                assert (first[0] != expected[0]) == (original["expect"] == "change")


def test_independent_request_slots_reject_reversed_plan_and_reviewed_reversed_words():
    from research.goal096.teaching import worlds
    from research.goal096.teaching.build_teachers import check_request_spec, seal_request
    world = worlds.dispensary_world("train")
    case = next(row for row in world["cases"] if row["id"] == "ordered_payments")
    changed = deepcopy(case)
    changed["plan"]["items"].reverse()
    with pytest.raises(ValueError, match="request measure/scope"):
        check_request_spec(changed)
    changed = deepcopy(case)
    changed["question"] = changed["question"].replace("chuyển khoản trước rồi doanh thu tiền mặt", "tiền mặt trước rồi doanh thu chuyển khoản")
    changed = seal_request(changed, changed["request_spec"])
    with pytest.raises(ValueError, match="ordered request operands"):
        check_request_spec(changed)
