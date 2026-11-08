"""Hand-derived conversion ratios and consistency checks across the whole graph."""
import importlib
import itertools

import pytest


def factors(edges, base):
    return importlib.import_module('src.plan.unit_graph').conversion_factors(edges, base)


def test_two_hops_and_inverse_queries_use_the_requested_base():
    edges = [('carton', 'pack', 6), ('pack', 'piece', 10)]
    assert factors(edges, 'piece') == {'piece': 1, 'pack': 10, 'carton': 60}
    assert factors(edges, 'carton') == pytest.approx({'carton': 1, 'pack': 1 / 6, 'piece': 1 / 60})
    assert factors(edges, 'pack') == pytest.approx({'pack': 1, 'carton': 6, 'piece': .1})


def test_edge_order_and_direction_do_not_change_conversion():
    edges = [('carton', 'pack', 6), ('piece', 'pack', .1), ('carton', 'piece', 60)]
    for order in itertools.permutations(edges):
        assert factors(iter(order), 'piece') == pytest.approx({'piece': 1, 'pack': 10, 'carton': 60})


def test_equivalent_duplicate_edges_and_consistent_self_edge_are_allowed():
    edges = [('pack', 'piece', 10), ('pack', 'piece', 10), ('piece', 'pack', .1), ('piece', 'piece', 1)]
    assert factors(edges, 'piece') == {'piece': 1, 'pack': 10}


@pytest.mark.parametrize('edges', [
    [('pack', 'piece', 10), ('pack', 'piece', 11)],
    [('pack', 'piece', 10), ('piece', 'pack', .2)],
    [('carton', 'pack', 6), ('pack', 'piece', 10), ('carton', 'piece', 61)],
    [('piece', 'piece', 2)],
])
def test_inconsistent_direct_reverse_transitive_and_self_cycles_are_rejected(edges):
    with pytest.raises(ValueError):
        factors(edges, 'piece')


def test_disconnected_inconsistent_component_is_not_ignored():
    edges = [('pack', 'piece', 10), ('crate', 'bottle', 12), ('crate', 'bottle', 13)]
    with pytest.raises(ValueError):
        factors(edges, 'piece')


def test_unknown_base_has_no_hidden_connection_to_other_components():
    assert factors([('pack', 'piece', 10), ('crate', 'bottle', 12)], 'gram') == {'gram': 1}
    assert factors([], 'piece') == {'piece': 1}
    assert factors([('pack', 'piece', 10), ('crate', 'bottle', 12)], 'piece') == {'piece': 1, 'pack': 10}


@pytest.mark.parametrize('value', [0, -1, float('inf'), float('-inf'), float('nan'), True, False])
def test_invalid_factors_are_rejected_even_in_disconnected_components(value):
    with pytest.raises(ValueError):
        factors([('other', 'unit', value)], 'piece')


@pytest.mark.parametrize('unit', ['', '   ', None, 7, True])
def test_invalid_unit_names_are_rejected_for_edges_and_base(unit):
    with pytest.raises(ValueError):
        factors([('pack', unit, 10)], 'piece')
    with pytest.raises(ValueError):
        factors([], unit)


def test_consistency_tolerance_allows_roundoff_but_not_material_disagreement():
    assert factors([('pack', 'piece', 10), ('piece', 'pack', .10000000001)], 'piece') == pytest.approx({'piece': 1, 'pack': 10})
    with pytest.raises(ValueError):
        factors([('pack', 'piece', 10), ('piece', 'pack', .100001)], 'piece')


def test_small_edge_inconsistency_cannot_hide_behind_arbitrary_component_anchor():
    edges = [('large', 'tiny', 1e12), ('tiny', 'speck', 1e12), ('tiny', 'speck', 2e12)]
    with pytest.raises(ValueError):
        factors(edges, 'large')
