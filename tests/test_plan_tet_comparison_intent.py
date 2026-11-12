"""Fictional named-calendar comparisons, without business data or model calls."""
from datetime import date

import pandas as pd
import pytest

from src.plan import intent, periods
from src.plan.names import NameIndex, RAW


AS_OF = date(2041, 9, 20)
YEAR = AS_OF.year
CURRENT = {"kind": "tet", "year": YEAR}
PRIOR = {"kind": "tet", "year": YEAR - 1}
QUESTION = "Dthu Tết năm nay so vs Tết năm trc thay đổi mấy phần trăm?"


@pytest.fixture
def source():
    names = NameIndex({role: [] for role in {*RAW, "item", "customer", "job", "payment_method"}}, set(), set())
    names.staff_aliases = {}
    profile = {"measures": ["revenue"], "comparisons": ["pct_change"], "source_bindings": [{
        "table": "fictional_sales", "roles": {"Ref": "order_id", "Placed": "ordered_at", "Amount": "amount"},
        "source_identities": [{"declared": "fictional.csv", "extracted": "fictional.csv",
                               "identity": "fictional.csv", "transform": "exact"}],
    }]}
    calendar = pd.DataFrame([
        (pd.Timestamp(YEAR, 2, 5), YEAR - 1, 12, 23, False),
        (pd.Timestamp(YEAR, 2, 22), YEAR, 1, 10, False),
        (pd.Timestamp(YEAR - 1, 1, 25), YEAR - 2, 12, 23, False),
        (pd.Timestamp(YEAR - 1, 2, 11), YEAR - 1, 1, 10, False),
    ], columns=["date", "lunar_year", "lunar_month", "lunar_day", "lunar_leap"])
    return names, profile, calendar


def evidence(source, question=QUESTION, *, validated=False, **context):
    names, profile, calendar = source
    context = {"as_of": AS_OF, "calendar": calendar, **context}
    if validated:
        span = {"source": "question", "start": 0, "end": len(question), "text": question}
        forged = {"fields": {"period": {"state": "known", "value": {"period": CURRENT, "vs": "previous"},
                                        "evidence": [span]}}}
        return intent.validate_evidence(question, forged, names=names, profile=profile, **context)
    return intent.question_evidence(question, names, profile, **context)


def plan(current=CURRENT, prior=PRIOR, **changes):
    return {"type": "percent", "measure": "revenue", "period": current,
            "compare": {"kind": "pct_change", "vs": prior}, **changes}


def contradictions(value, contract, calendar):
    return {f["field"] for f in intent.check_intent(value, contract, as_of=AS_OF, calendar=calendar)
            if f["state"] == "contradiction"}


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize(("question", "current", "prior"), [
    (QUESTION, CURRENT, PRIOR),
    ("Cho biết doanh thu Tết năm trước so với Tết năm nay thay đổi bao nhiêu phần trăm?", PRIOR, CURRENT),
    (f"Tính doanh thu Tết năm {YEAR} so với Tết năm {YEAR - 1} tăng hay giảm bao nhiêu %?", CURRENT, PRIOR),
])
def test_named_tet_pair_owns_years_direction_and_percent_operation(source, validated, question, current, prior):
    contract = evidence(source, question, validated=validated)
    assert contract["fields"]["period"]["value"] == {"period": current, "vs": prior}
    assert contract["fields"]["operation"]["value"] == "pct_change"
    assert not contradictions(plan(current, prior), contract, source[2])
    assert "period" in contradictions(plan(prior, current), contract, source[2])
    for entry in contract["fields"].values():
        for span in entry["evidence"]:
            if span["source"] == "question":
                assert question[span["start"]:span["end"]] == span["text"]


def test_named_tet_baseline_is_neither_adjacent_days_nor_gregorian_year_shift(source):
    calendar = source[2]
    prior_range = (date(YEAR - 1, 1, 25), date(YEAR - 1, 2, 11))
    assert periods.resolve(PRIOR, AS_OF, calendar) == prior_range
    assert periods.previous(CURRENT, AS_OF, calendar) != prior_range
    assert periods.last_year(CURRENT, AS_OF, calendar) != prior_range
    contract = evidence(source)
    for wrong in ["previous", "same_period_last_year"]:
        assert "period" in contradictions(plan(prior=wrong), contract, calendar)
    for changes in [
        {"compare": {"kind": "diff", "vs": PRIOR}}, {"measure": "order_count"},
        {"args": {"per_day": True}}, {"by": "customer"},
        {"where": [{"field": "weekday", "value": 1}]},
    ]:
        assert contradictions(plan(**changes), contract, calendar)


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize("question", [
    "Không cần " + QUESTION,
    'Giải thích "' + QUESTION + '".',
    QUESTION.rstrip("?") + " và số đơn tháng này?",
    "Doanh thu Tết so với Tết năm trước thay đổi bao nhiêu phần trăm?",
    "check giumf " + QUESTION,
])
def test_unclosed_negated_or_undeclared_wording_does_not_establish_tet_pair(source, validated, question):
    assert evidence(source, question, validated=validated)["fields"]["period"]["state"] == "unknown"


@pytest.mark.parametrize("validated", [False, True])
@pytest.mark.parametrize("change", ["names", "identity_overlap", "source_error", "unbound", "amount", "disabled", "as_of", "calendar", "boundary"])
def test_named_tet_proof_needs_source_identity_and_calendar_evidence(source, validated, change):
    names, profile, calendar = source
    context = {}
    if change == "names": names = None
    elif change == "identity_overlap": names.pairs["item"].append(("Tết năm nay", "FICTIONAL_ITEM"))
    elif change == "source_error": profile["source_errors"] = [{"error": "fictional unreadable source"}]
    elif change == "unbound": profile["source_bindings"][0]["source_identities"] = []
    elif change == "amount": profile["source_bindings"][0]["roles"].pop("Amount")
    elif change == "disabled": profile["comparisons"] = []
    elif change == "as_of": context["as_of"] = None
    elif change == "calendar": context["calendar"] = None
    else: calendar = calendar.iloc[:-1]
    contract = evidence((names, profile, calendar), validated=validated, **context)
    assert contract["fields"]["period"]["state"] == "unknown"
