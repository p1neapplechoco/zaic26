"""Synthetic auxiliary integration cases; no benchmark question fixtures."""
from test_plan_attributes_debt import build, ev, sale
from src.plan.names import NameIndex
from src.plan.schema import PlanError
import pytest


def test_shared_display_name_preserves_distinct_coded_attributes(tmp_path):
    sem = build(tmp_path, {
        "sales": [sale("O1", "A", 100), sale("O2", "B", 200)],
        "catalogue": [dict(item_id="A", item_name="Shared label", size="S"),
                      dict(item_id="B", item_name="Shared label", size="L")],
    })
    assert ev(sem, where=[dict(field="size", value="S")])["answer"] == 100
    assert ev(sem, where=[dict(field="size", value="L")])["answer"] == 200
    with pytest.raises(PlanError, match="ambiguous"):
        NameIndex.from_semantic(sem).resolve("item", "Shared label")


@pytest.mark.parametrize("blank", ["", "  "])
def test_whitespace_rx_is_unknown_not_malformed(tmp_path, blank):
    sem = build(tmp_path, {
        "sales": [sale("O1", "A", 100), sale("O2", "B", 200)],
        "catalogue": [dict(item_id="A", rx=blank), dict(item_id="B", rx=True)],
    }, complete=True)
    assert ev(sem, where=[dict(field="rx", value=False)])["answer"] == 100


def test_unsold_recorded_catalogue_code_resolves(tmp_path):
    sem = build(tmp_path, {"sales": [sale("O1", "A")],
                           "catalogue": [dict(item_id="B", item_name="Unsold label", size="S")]})
    assert NameIndex.from_semantic(sem).resolve("item", "B") == ["B"]
