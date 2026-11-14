"""Fictional retrieval cases; no benchmark questions or answer references."""
import importlib.util
import math
from pathlib import Path
import sys

import pytest


HERE = Path(__file__).resolve().parent


def implementation():
    path = HERE / "reranker.py"
    if not path.exists():
        pytest.fail("normalized retrieval is not implemented")
    spec = importlib.util.spec_from_file_location("retrieval_reranker", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(question, business="A", **plan):
    return {"question": question, "business_id": business,
            "plan": {"type": "number", "measure": "revenue", **plan}}


def test_words_remove_punctuation_without_losing_mask_markers():
    tokens = implementation().normalized_tokens("Bán, 17/08 tại Quán Mây?", ["Quán Mây"])
    assert tokens == {"ban", "#", "tai", "@entity"}


def test_rerank_preserves_business_exclusion_plan_validation_and_audits():
    pool = implementation().NormalizedPool([
        row("sales", "receiving"), row("sales", "forbidden"),
        row("sales", "A", type="unsupported", reason="fictional"),
        row("sales", "A", measure="order_count"),
        row("sales", "A", period={"kind": "invalid"}),
        row("sales,", "A"), row("sales plus", "B"),
    ])
    audit = []
    picked = pool.pick("sales!", "receiving", k=20, enabled={"revenue"},
                       comparisons={"diff"}, allowed_businesses={"A", "B"}, audit=audit)
    assert picked == [pool.rows[5], pool.rows[6]]
    assert [entry["row_index"] for entry in audit] == [5, 6]
    assert audit[0]["lexical"] == 1.0
    assert audit[0]["original_lexical"] == 0.0
    assert len(audit[0]["row_digest"]) == 64


def test_idf_promotes_rare_overlap_using_only_pool_document_frequency():
    rows = [row("common"), row("rare", "B"), row("common filler1", "C"),
            row("common filler2", "C"), row("common filler3", "C")]
    module = implementation()
    uniform = module.NormalizedPool(rows)
    weighted = module.NormalizedPool(rows, weighting="idf")
    assert uniform.pick("common rare", "receiving", k=1, allowed_businesses={"A", "B"}) == [rows[0]]
    assert weighted.pick("common rare", "receiving", k=1, allowed_businesses={"A", "B"}) == [rows[1]]
    assert weighted.idf["common"] == pytest.approx(1 + math.log(6 / 5))
    assert weighted.idf["rare"] == pytest.approx(1 + math.log(6 / 2))


def test_intent_bonus_survives_reranking():
    rows = [row("x y", "A"), row("x y z q r s", "B", measure="order_count")]
    pool = implementation().NormalizedPool(rows)
    intent = {"fields": {"measure": {"state": "known", "value": "order_count"}}}
    audit = []
    result = pool.pick("x y z", "receiving", k=1, policy="intent", intent=intent, audit=audit)
    assert result == [rows[1]]
    assert audit[0]["matched_dimensions"] == ["measure"]
    assert audit[0]["score"] == pytest.approx(0.75)


def test_query_entity_generator_is_not_consumed_by_original_gate():
    pool = implementation().NormalizedPool([
        row("sales Alpha 4", where=[{"field": "item", "value": "Alpha"}])])
    audit = []
    pool.pick("sales Beta, 9", "receiving", candidates=iter([{"value": "Beta"}]), audit=audit)
    assert audit[0]["lexical"] == 1.0


def test_screen_reports_operation_macro_instead_of_majority_only():
    path = HERE / "screen.py"
    if not path.exists():
        pytest.fail("offline retrieval screen is not implemented")
    sys.path.insert(0, str(HERE))
    spec = importlib.util.spec_from_file_location("retrieval_screen", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cases = [{"operation": "aggregate", "matches": {"measure": [True, True]}},
             {"operation": "aggregate", "matches": {"measure": [True, False]}},
             {"operation": "threshold", "matches": {"measure": [False, False]}}]
    summary = module.summarize(cases)
    assert summary["micro"]["measure"]["neighbor_agreement_at2"] == pytest.approx(0.5)
    assert summary["macro_by_operation"]["measure"]["neighbor_agreement_at2"] == pytest.approx(0.375)
    assert summary["by_operation"]["threshold"]["count"] == 1
