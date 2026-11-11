"""Fictional item identity questions and source-identity controls."""
import pytest

from src.plan.source_facts import (
    _mask_source_identities,
    _rating_request,
    requested_source_facts,
)


@pytest.mark.parametrize("copula", ["", "có "])
def test_item_superlative_asks_for_the_item_identity(copula):
    question = f"Mặt hàng {copula}chất lượng tốt nhất tháng 10/2038 là gì?"
    assert "item_rating" in requested_source_facts(question)
    proof = _rating_request(question, "item_rating", question, {})
    assert any(span["text"] == "là gì" for span in proof)


@pytest.mark.parametrize(("fact", "question"), [
    ("item_rating", "Chất lượng là gì?"),
    ("item_rating", "Đánh giá sản phẩm là gì?"),
    ("item_rating", "Câu “mặt hàng có chất lượng tốt nhất tháng 10/2038 là gì” nghĩa là gì?"),
    ("item_rating", "Đừng hỏi mặt hàng có chất lượng tốt nhất tháng 10/2038 là gì?"),
    ("item_rating", "Mặt hàng có chất lượng tốt nhất tháng 10/2038 là gì và doanh thu bao nhiêu?"),
    ("item_rating", "Mặt hàng chất lượng tốt nhất theo doanh thu tháng 10/2038 là gì?"),
    ("customer_rating", "Khách trung thực nhất tháng 10/2038 là gì?"),
])
def test_non_identity_frames_have_no_item_rating_proof(fact, question):
    assert not _rating_request(question, fact, question, {})


def test_literal_item_name_cannot_supply_the_superlative_property():
    question = "Mặt hàng có Chất Lượng Tốt Nhất tháng 10/2038 là gì?"
    identities = {"chat": [(("chat", "luong", "tot", "nhat"), "catalog",
                             "Tên hàng", "item_name", "Chất Lượng Tốt Nhất")]}
    masked, evidence = _mask_source_identities(question, identities, "item_rating")
    assert evidence and evidence[0]["value"] == "Chất Lượng Tốt Nhất"
    assert not _rating_request(question, "item_rating", masked, {})
