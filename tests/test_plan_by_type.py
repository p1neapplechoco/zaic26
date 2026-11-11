"""Malformed grouping types produce actionable schema errors, never TypeError."""
import pytest
from src.plan.schema import FIELDS, PlanError, validate


@pytest.mark.parametrize('by', [[], ['item'], {}, {'field': 'item'}, 7, True])
def test_by_type_is_rejected_before_field_membership(by):
    with pytest.raises(PlanError, match=r'\$\.by'):
        validate({'type': 'table', 'measure': 'revenue', 'by': by}, fields=FIELDS)


@pytest.mark.parametrize('by', [None, 'item'])
def test_valid_grouping_types_remain_accepted(by):
    plan = {'type': 'number' if by is None else 'table', 'measure': 'revenue', 'by': by}
    assert validate(plan, fields=FIELDS) is plan


def test_unknown_string_grouping_still_fails_closed():
    with pytest.raises(PlanError, match='bad by'):
        validate({'type': 'table', 'measure': 'revenue', 'by': 'not-a-field'}, fields=FIELDS)
