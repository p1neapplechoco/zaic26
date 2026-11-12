"""Fictional courtesy requests recover only a source-proved named-calendar pair."""
import pytest

from src.plan import intent
from src.normalizer.vn_text import to_telex
from test_plan_tet_comparison_intent import AS_OF, CURRENT, PRIOR, QUESTION, plan, source


def evidence(source, question, validated=False):
    names, profile, calendar = source
    if validated:
        span = {"source": "question", "start": 0, "end": len(question), "text": question}
        forged = {"fields": {"period": {"state": "known", "value": {"period": CURRENT, "vs": "previous"},
                                          "evidence": [span]}}}
        return intent.validate_evidence(question, forged, names=names, profile=profile, as_of=AS_OF, calendar=calendar)
    return intent.question_evidence(question, names, profile, as_of=AS_OF, calendar=calendar)


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize("prefix", [
    "Xem giúp mình ", "Nhờ bạn xem giúp tôi ", "Shop ơi check giùm em ",
    "checkgiupminh ", "Nhờ chị xem giusp minhf ", "Cho mình ",
    "check " + to_telex("giùm") + " ",
])
def test_courtesy_recovers_only_the_ordered_period_and_original_spans(source, validated, prefix):
    question = prefix + QUESTION
    contract = evidence(source, question, validated)
    pair = contract["fields"]["period"]
    assert pair["state"] == "known" and pair["value"] == {"period": CURRENT, "vs": PRIOR}
    assert all(contract["fields"][field]["state"] == "unknown"
               for field in ("measure", "operation", "grouping", "entities", "predicates"))
    assert contract["fields"]["output"]["value"] == (None if validated else {"type": "percent"})
    assert intent.source_plan(question, source[0], contract) is None
    spans = [e for e in pair["evidence"] if e["source"] == "question"]
    assert any(e["start"] == len(prefix) for e in spans)
    for span in spans:
        assert question[span["start"]:span["end"]] == span["text"]
    for baseline in ("previous", "same_period_last_year"):
        findings = intent.check_intent(plan(prior=baseline), contract, as_of=AS_OF, calendar=source[2])
        assert any(f["state"] == "contradiction" and f["field"] == "period" for f in findings)
    assert not any(f["state"] == "contradiction" for f in intent.check_intent(plan(), contract, as_of=AS_OF, calendar=source[2]))


@pytest.mark.parametrize("validated", [False, True])
def test_relative_years_keep_operand_order_without_a_recovered_operation(source, validated):
    question = "Xem giúp mình Dthu Tết năm trước so với Tết năm nay thay đổi bao nhiêu phần trăm?"
    fields = evidence(source, question, validated)["fields"]
    assert fields["period"]["value"] == {"period": PRIOR, "vs": CURRENT}
    assert fields["operation"]["state"] == "unknown"


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize("question", [
    "Không xem giúp mình " + QUESTION,
    "Khoong xem giúp mình " + QUESTION,
    "Giải thích xem giúp mình " + QUESTION,
    "Ví dụ xem giúp mình " + QUESTION,
    "xyz xem giúp mình " + QUESTION,
    "Chờ mình " + QUESTION,
    "Nhớ bạn xem " + QUESTION,
    "Xem giụm mình " + QUESTION,
    'Xem giúp mình "' + QUESTION + '"',
    "Xem giúp mình ‘" + QUESTION + "’",
    "Xem giúp mình `" + QUESTION + "`",
    "Xem giúp mình " + QUESTION + " Và số đơn tháng này?",
    "Xem giúp mình " + QUESTION.rstrip("?") + " của khách Willow?",
    "Của shop xem giúp mình " + QUESTION,
    "Cho khách Willow xem " + QUESTION,
    "checkdthu Tết năm nay so với Tết năm trước thay đổi bao nhiêu phần trăm?",
    "Xem giúp mình doanh thu Tết năm nay bằng bao nhiêu phần trăm doanh thu Tết năm trước?",
    "Xem\ngiúp mình " + QUESTION,
    "Xem giúp mình; " + QUESTION,
    "xem " * 40 + QUESTION,
])
def test_unknown_wrappers_scopes_quotes_and_extra_tasks_do_not_bind_a_period(source, validated, question):
    assert evidence(source, question, validated)["fields"]["period"]["state"] == "unknown"


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize(("role", "label", "prefix"), [
    ("item", "Xem", "Xem giúp mình "),
    ("customer", "Giúp 0901234567", "Xem giusp mình "),
    ("supplier", "checkgiupminh", "checkgiupminh "),
    ("item", "checkgiúpminh", "checkgiuspminhf "),
    ("staff", "mình Dthu", "Xem giúp mình "),
    ("item_group", "Giúp mình Dthu", "Xem giusp mình "),
    ("model", "C-H-E-C-K", "checkgiupminh "),
])
def test_raw_decoded_segmented_and_boundary_crossing_names_are_not_courtesy(source, validated, role, label, prefix):
    source[0].pairs[role].append((label, "fictional-key"))
    assert evidence(source, prefix + QUESTION, validated)["fields"]["period"]["state"] == "unknown"


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize("change", ["names", "source", "calendar", "as_of", "year", "body", "customer_key", "payment", "staff_alias"])
def test_fallback_keeps_all_original_source_and_calendar_proof_gates(source, validated, change):
    names, profile, calendar = source
    question = "Xem giúp mình " + QUESTION
    if change == "names": names = None
    elif change == "source": profile["source_bindings"][0]["source_identities"] = []
    elif change == "calendar": calendar = calendar.iloc[:-1]
    elif change == "year": question = question.replace("năm nay", "năm")
    elif change == "body": question = question.replace("Dthu", "doanhthu")
    elif change == "customer_key": names.ckeys.add("Giúp 0901234567")
    elif change == "payment": names.pmc.add("giúp")
    elif change == "staff_alias": names.staff_aliases["giúp"] = "fictional-staff"
    if change == "as_of":
        if validated:
            contract = intent.validate_evidence(question, intent.unknown_contract("model"), names=names, profile=profile, as_of=None, calendar=calendar)
        else:
            contract = intent.question_evidence(question, names, profile, as_of=None, calendar=calendar)
    else:
        contract = evidence((names, profile, calendar), question, validated)
    assert contract["fields"]["period"]["state"] == "unknown"


def test_existing_full_request_still_owns_its_original_scope_and_output(source):
    fields = evidence(source, QUESTION)["fields"]
    assert fields["period"]["value"] == {"period": CURRENT, "vs": PRIOR}
    assert fields["measure"]["value"] == "revenue"
    assert fields["operation"]["value"] == "pct_change"
    assert fields["predicates"]["tet_comparison_scope"] is True
    assert fields["output"]["value"] == {"type": "percent", "output": "scalar"}


def test_fallback_does_not_replace_an_independently_known_period(source, monkeypatch):
    original = intent._question_semantics
    def with_stronger_period(*args, **kwargs):
        contract = original(*args, **kwargs)
        contract["fields"]["period"] = {"state": "known", "value": {"kind": "yesterday"}, "evidence": []}
        return contract
    monkeypatch.setattr(intent, "_question_semantics", with_stronger_period)
    fields = evidence(source, "Xem giúp mình " + QUESTION)["fields"]
    assert fields["period"]["value"] == {"kind": "yesterday"}
