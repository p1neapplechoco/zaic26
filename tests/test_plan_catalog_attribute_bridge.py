"""Code-only catalogue attributes must reach uniquely named uncoded sales."""
import pytest

from src.plan.compiler import ExecError
from src.plan.names import NameIndex
from src.plan.schema import PlanError
from test_plan_attributes_debt import build, ev, sale


def named_sale(order, name, amount=100):
    row = sale(order, name, amount)
    row.pop("item_id")
    return row


def test_code_only_attributes_follow_unique_recorded_catalogue_name(tmp_path):
    sem = build(tmp_path, {
        "sales": [named_sale("A", "Cold tablet"), named_sale("B", "Combination tablet", 200)],
        "products": [dict(item_id="SKU1", item_name="Cold tablet"),
                     dict(item_id="SKU2", item_name="Combination tablet")],
        "medicines": [dict(item_id="SKU1", ingredient="Alpha", rx=True),
                      dict(item_id="SKU2", ingredient="Alpha + Beta", rx=False)],
    }, complete=True)
    assert ev(sem, where=[dict(field="ingredient", value="Alpha")]) == {"type": "number", "answer": 100}
    assert ev(sem, where=[dict(field="ingredient", value="Alpha + Beta")])["answer"] == 200
    assert ev(sem, where=[dict(field="rx", value=True)])["answer"] == 100
    assert ev(sem, where=[dict(field="rx", value=False)])["answer"] == 200


def test_code_name_attribute_conflict_blocks_only_affected_field(tmp_path):
    sem = build(tmp_path, {
        "sales": [named_sale("A", "Cold tablet")],
        "products": [dict(item_id="SKU1", item_name="Cold tablet")],
        "name_attributes": [dict(item_name="Cold tablet", ingredient="Alpha")],
        "medicines": [dict(item_id="SKU1", ingredient="Beta")],
    })
    assert ev(sem)["answer"] == 100
    with pytest.raises(ExecError, match="unreadable|conflict"):
        ev(sem, where=[dict(field="ingredient", value="Alpha")])


def test_shared_uncoded_name_cannot_choose_one_catalogue_code(tmp_path):
    sem = build(tmp_path, {
        "sales": [named_sale("A", "Shared tablet")],
        "products": [dict(item_id="SKU1", item_name="Shared tablet"),
                     dict(item_id="SKU2", item_name="Shared tablet")],
        "medicines": [dict(item_id="SKU1", ingredient="Alpha"),
                      dict(item_id="SKU2", ingredient="Beta")],
    })
    assert ev(sem)["answer"] == 100
    with sem.connect() as con:
        assert con.execute("SELECT ingredient FROM item_attributes").fetchall() == [(None,)]
    with pytest.raises(PlanError, match="not found"):
        NameIndex.from_semantic(sem).resolve("ingredient", "Alpha")
