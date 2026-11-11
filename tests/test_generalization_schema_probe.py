"""Exercise frozen V38 with distinct orders, cancelled and future sales, and k-denominated money."""
from pathlib import Path
import runpy
from functools import cache


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/diagnostics/generalization_schema_probe.py"


@cache
def _probe():
    assert SCRIPT.is_file(), "the isolated frozen-source schema diagnostic is missing"
    return runpy.run_path(str(SCRIPT))["run_probe"]()


def test_actual_prepare_and_execution_preserve_renamed_schema():
    probe = _probe()
    # Losing README bindings, counting lines as orders, or including excluded rows must fail.
    expected = {
        "june_revenue": {"type": "number", "answer": 96000},
        "june_orders": {"type": "number", "answer": 2},
        "june_quantity": {"type": "number", "answer": 9},
        "june_apple_quantity": {"type": "number", "answer": 6},
        "all_revenue": {"type": "number", "answer": 171000},
        "first_day_orders": {"type": "number", "answer": 1},
    }
    for name in ("vietnamese_numeric", "renamed_numeric"):
        arm = probe["variants"][name]
        assert arm["prepare_passed"], arm
        assert arm["answers"] == expected
        assert arm["engine_source"].endswith("frozen-source/src/plan/engine.py")
    assert probe["variants"]["renamed_numeric"]["roles"]["ledger_qx"]["c_alpha"] == "order_id"


def test_thousand_denomination_changes_neither_money_nor_counts():
    probe = _probe()
    # Ignoring k suffixes, applying money scaling to quantities, or skipping real execution fails.
    for name in ("vietnamese_shorthand", "renamed_shorthand"):
        arm = probe["variants"][name]
        assert arm["prepare_passed"], arm
        assert arm["answers"]["june_revenue"] == {"type": "number", "answer": 96000}
        assert arm["answers"]["june_orders"] == {"type": "number", "answer": 2}
        assert arm["answers"]["june_quantity"] == {"type": "number", "answer": 9}
        assert arm["answers"] == probe["variants"]["vietnamese_numeric"]["answers"]
    assert probe["summary"] == {"variants": 4, "prepare_passed": 4, "execution_checks": 24,
                                "execution_passed": 24, "all_passed": True}
