"""A failed exact lookup gives bounded source values without changing the binding."""
import json
import pytest
from src.plan.names import NameIndex
from src.plan.schema import PlanError


def test_misspelled_item_has_same_role_suggestions_without_binding():
    names = NameIndex({'item': [('Cà phê sữa', 'I1'), ('Trà đào', 'I2')],
                       'customer': [('Cà phê sữa VIP', 'C1')]}, set(), set())
    with pytest.raises(PlanError) as error:
        names.resolve('item', 'Cà phê sữaa')
    message = names.repair_hint(str(error.value))
    assert 'Cà phê sữa' in message.split('Source candidates: ')[1]
    assert 'VIP' not in message
    assert names.resolve('item', 'Cà phê sữa') == ['I1']


def test_unrelated_lookup_does_not_suggest_arbitrary_values():
    names = NameIndex({'item': [('Cà phê sữa', 'I1')]}, set(), set())
    with pytest.raises(PlanError) as error:
        names.resolve('item', 'zzzzzzzz')
    assert names.repair_hint(str(error.value)) == ''


def test_suggestions_are_bounded_and_keep_complete_source_names():
    labels = ['Product Alpha '+str(i) for i in range(30)] + ['Product Alpha '+('a'*1000)]
    names = NameIndex({'item': [(s,s) for s in reversed(labels)]}, set(), set())
    with pytest.raises(PlanError) as error:
        names.resolve('item', 'Product Alpha')
    hint = names.repair_hint(str(error.value)).split('Source candidates: ')[1]
    candidates = json.loads(hint)
    assert 1 <= len(candidates) <= 8
    assert len(hint) <= 600
    assert all(value in labels for value in candidates)


def test_invalid_error_and_ambiguous_identity_do_not_get_guessed():
    names = NameIndex({'customer': [('Lan', 'C1'), ('Lan', 'C2')]}, {'C1','C2'}, set())
    assert names.repair_hint("customer ambiguous: 'Lan' matches ['C1', 'C2']") == ''
    assert names.repair_hint("customer not found: __import__('os').getcwd()") == ''
    assert names.repair_hint("item not found: 'Lan'") == ''
