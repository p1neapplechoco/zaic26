from src.plan.vote import decide

A = {"type": "number", "answer": 100}
B = {"type": "number", "answer": 200}
C = {"type": "number", "answer": 300}
U1 = {"type": "unanswerable", "reason": "khong co du lieu"}
U2 = {"type": "unanswerable", "reason": "ngoai pham vi"}


def S(a, st="answered"):
    return {"status": st, "answer": a}


def test_two_of_three():
    assert decide([S(A), S(B), S(A)], "ok") == (A, "agree")


def test_no_agreement():
    assert decide([S(A), S(B), S(None, "failed")], "ok") == (None, "no_agreement")


def test_norm_fail_abstains():
    assert decide([S(A), S(A), S(A)], "norm_fail") == (None, "norm_fail")


def test_all_failed():
    assert decide([S(None, "failed"), S(None, "unsupported"), S(None, "llm_error")], "ok") == (None, "all_failed")


def test_single_answer_is_no_agreement():
    assert decide([S(A), S(None, "failed"), S(None, "failed")], "ok") == (None, "no_agreement")


def test_unanswerable_agree_despite_different_reasons():
    assert decide([S(U1), S(B), S(U2)], "ok") == (U1, "agree")


def test_unanswerable_vs_number_disagree():
    assert decide([S(U1), S(A), S(None, "failed")], "ok") == (None, "no_agreement")


def test_largest_group_wins():
    assert decide([S(A), S(B), S(B), S(B), S(A)], "ok") == (B, "agree")


def test_tie_goes_to_group_with_lowest_first_index():
    assert decide([S(C), S(A), S(A), S(C)], "ok") == (C, "agree")


def test_percent_agrees_after_rounding():
    p1 = {"type": "percent", "answer": 12.341}
    p2 = {"type": "percent", "answer": 12.344}
    assert decide([S(p1), S(p2), S(B)], "ok") == (p1, "agree")


def test_agreement_is_symmetric():
    s1 = {"type": "string", "answer": "Cà phê"}
    s2 = {"type": "string", "answer": "ca phe"}
    assert decide([S(s1), S(s2), S(B)], "ok") == (None, "no_agreement")
