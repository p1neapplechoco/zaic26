"""Generic intent contracts; no benchmark phrases or inferred natural language labels."""
import pytest

from src.plan.intent import check_intent, question_evidence, validate_evidence
from src.plan.names import NameIndex


def known(field, value, text="X"):
    return {"origin":"curated_fixture", "fields":{field:{"state":"known", "value":value,
            "evidence":[{"source":"question","start":0,"end":len(text),"text":text}]}}}


@pytest.mark.parametrize("field,value,good,bad", [
    ("unit","cup", {"args":{"base_unit":"cup"}}, {"args":{}}),
    ("measure","order_count", {"measure":"order_count"}, {"measure":"revenue"}),
    ("grouping","item_group", {"by":"item_group"}, {"by":"item"}),
    ("grouping","staff", {"by":"staff"}, {"by":"customer"}),
    ("operation","aggregate", {}, {"by":"item","pick":{"k":1}}),
    ("output",{"type":"list","output":"value"}, {"type":"list","by":"item","pick":{"output":"value"}},
                {"type":"table","by":"item","pick":{"output":"table"}}),
    ("period",{"kind":"this_month"}, {"period":{"kind":"this_month"}}, {"period":{"kind":"last_month"}}),
])
def test_known_contract_minimal_pairs(field,value,good,bad):
    base={"type":"number","measure":"qty"}
    contract=validate_evidence("X",known(field,value))
    assert check_intent(base | good,contract)[0]["state"] == "match"
    assert check_intent(base | bad,contract)[0]["state"] == "contradiction"


def test_bad_spans_and_unsupported_contract_values_become_unknown():
    bad=known("measure","revenue","Y")
    assert validate_evidence("X",bad)["fields"]["measure"]["state"]=="unknown"
    bad=known("measure","invented")
    assert validate_evidence("X",bad)["fields"]["measure"]["state"]=="unknown"
    assert check_intent({"type":"number","measure":"qty"},validate_evidence("X",bad))==[]


def test_deterministic_checks_require_bound_complete_source_and_exact_identity():
    names=NameIndex({"staff":[("Mira","m")],"item":[],"customer":[]},set(),set())
    profile={"source_bindings":[{"table":"sales","source_identities":[{"extracted":"sales.csv"}],
                               "roles":{"operator":"staff"}}],"source_errors":[],"unmatched_declared_sources":[]}
    evidence=question_evidence("Mira?", names, profile)
    wrong={"type":"number","measure":"revenue","where":[{"field":"item","value":"Mira"}]}
    assert check_intent(wrong,evidence)[0]["state"]=="contradiction"
    assert check_intent(wrong,question_evidence("Mirabelle?",names,profile))==[]
    assert check_intent(wrong,question_evidence("Mira?",names,{**profile,"source_errors":[{"fields":["staff"]}]}))==[]
    ambiguous=NameIndex({"staff":[("Mira","m")],"customer":[("Mira","c")]},set(),set())
    assert check_intent(wrong,question_evidence("Mira?",ambiguous,profile))==[]
    assert check_intent(wrong,question_evidence("Mira?",names,{}))==[]


def test_entity_role_checks_cover_comparison_denominator_and_nested_leaves():
    contract=validate_evidence("X",known("entities",[{"value":"X","role":"staff"}]))
    plan={"type":"list","items":[{"type":"percent","measure":"revenue","compare":{
        "kind":"share","denom_where":[{"field":"customer","value":"X"}]}}]}
    finding=check_intent(plan,contract)[0]
    assert finding["state"]=="contradiction" and "denom_where" in finding["plan_path"]


@pytest.mark.parametrize("field,value", [("output",{"type":[],"output":"scalar"}),
                                          ("output",{"type":"number","output":[]}),
                                          ("entities",[{"value":"X","role":[]}])])
def test_malformed_model_contract_values_are_unknown(field,value):
    assert validate_evidence("X",known(field,value),origin="model")["fields"][field]["state"]=="unknown"


def test_non_entity_field_equal_to_name_is_not_role_evidence():
    contract=validate_evidence("X",known("entities",[{"value":"X","role":"staff"}]))
    plan={"type":"number","measure":"revenue","where":[{"field":"status","value":"X"}]}
    assert check_intent(plan,contract)==[]


def test_unit_identity_uses_the_executors_normalization():
    contract=validate_evidence("Ly",known("unit","Ly",text="Ly"))
    plan={"type":"number","measure":"qty","args":{"base_unit":"ly"}}
    assert check_intent(plan,contract)[0]["state"]=="match"


def test_known_comparison_base_is_checked_independently_of_current_period():
    expected={"period":{"kind":"this_month"},"vs":{"kind":"last_month"}}
    contract=validate_evidence("X",known("period",expected))
    plan={"type":"number","measure":"revenue","period":{"kind":"this_month"},
          "compare":{"kind":"diff","vs":{"kind":"last_month"}}}
    assert check_intent(plan,contract)[0]["state"]=="match"
    plan["compare"]["vs"]={"kind":"this_week"}
    finding=check_intent(plan,contract)[0]
    assert finding["state"]=="contradiction" and finding["actual"]["period"]=={"kind":"this_month"}


def test_conflicting_alternatives_remain_unknown():
    contract=known("measure","revenue")
    contract["fields"]["measure"]["alternatives"]=["revenue","qty"]
    assert validate_evidence("X",contract)["fields"]["measure"]["state"]=="unknown"


@pytest.mark.parametrize("other_role,other_label", [("staff","Míra"),("customer","Míra")])
def test_cross_role_resolver_normalization_collisions_stay_unknown(other_role,other_label):
    names=NameIndex({"item":[("Mira","item-1")],other_role:[(other_label,"other-1")]},set(),set())
    profile={"source_bindings":[{"table":"sales","source_identities":[{"extracted":"sales.csv"}],
                               "roles":{"product":"item_name","operator":"staff","buyer":"customer_name"}}],
             "source_errors":[],"unmatched_declared_sources":[]}
    # The executor accepts the exact question spelling in both roles.
    assert names.resolve("item","Mira")==["item-1"]
    assert names.resolve(other_role,"Mira")==["other-1"]
    evidence=question_evidence("Mira",names,profile)
    assert evidence["fields"]["entities"]["state"]=="unknown"
    assert check_intent({"type":"number","measure":"revenue","where":[{"field":other_role,"value":"Mira"}]},evidence)==[]
