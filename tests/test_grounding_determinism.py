"""Fictional tied populations retain the same content across insertion orders."""
import random

import pytest

from src.agent.grounding import Grounder
from src.normalizer.fuzzy_normalizer import EntityMatcher


def shuffled(values, seed):
    result = list(values)
    random.Random(seed).shuffle(result)
    return result


@pytest.mark.parametrize("seed", [3, 19, 77])
def test_matcher_selects_the_same_fifty_from_a_larger_tied_population(seed):
    names = [f"Juniper {i:03d}" for i in range(70)]
    actual = EntityMatcher(shuffled(names, seed)).find("Juniper", min_score=0.6, top_k=50)
    assert actual == [(f"Juniper {i:03d}", 0.7) for i in range(50)]


@pytest.mark.parametrize("seed", [5, 23, 81])
def test_grounder_selects_the_same_eight_names_and_source_columns(seed):
    names = [f"Juniper {i:03d}" for i in range(70)]
    columns = ["sales.item", "catalog.name", "legacy.label", "imports.item"]
    values = {name: set(shuffled(columns, seed+i))
              for i, name in enumerate(shuffled(names, seed))}
    actual = Grounder(values).find(["Juniper"])
    assert actual == [{"value": f"Juniper {i:03d}", "score": 0.7,
                       "where": ["catalog.name", "imports.item", "legacy.label"]}
                      for i in range(8)]


@pytest.mark.parametrize("texts", [["Juniper", "Cypress"], ["Cypress", "Juniper"]])
def test_grounder_breaks_ties_after_combining_complete_text_results(texts):
    names = [f"{tree} {i:03d}" for tree in ["Juniper", "Cypress"] for i in range(12)]
    actual = Grounder({name: {"catalog.name"} for name in names}).find(texts)
    assert [row["value"] for row in actual] == [f"Cypress {i:03d}" for i in range(8)]


@pytest.mark.parametrize("seed", [0, 9, 41])
def test_case_and_accent_equivalent_literals_remain_distinct_and_stable(seed):
    names = ["juniper", "Juniper", "JUNIPER", "júniper", "jùniper"]
    actual = EntityMatcher(shuffled(names, seed)).find("juniper", min_score=0.9, top_k=5)
    assert actual == [("JUNIPER", 1.0), ("Juniper", 1.0), ("juniper", 1.0),
                      ("jùniper", 0.98), ("júniper", 0.98)]


def test_numeric_literal_spelling_scores_thresholds_and_limits_are_preserved():
    matcher = EntityMatcher(["Juniper 010", "Juniper 008", "Juniper 007"])
    assert matcher.find("Juniper", min_score=0.6, top_k=3) == [
        ("Juniper 007", 0.7), ("Juniper 008", 0.7), ("Juniper 010", 0.7)]
    assert matcher.find("Juniper", min_score=0.7001, top_k=3) == []
    assert matcher.find("Juniper", min_score=0.6, top_k=1) == [("Juniper 007", 0.7)]


def test_grounder_keeps_coverage_and_hit_ranks_ahead_of_literal_ties():
    actual = Grounder({"Juniper": {"catalog.name"},
                       "Juniper extra": {"sales.item"}}).find(["Juniper extra"])
    assert [row["value"] for row in actual] == ["Juniper extra", "Juniper"]
