from pathlib import Path

import pytest

from scripts.plan_oracle import oracle_rows, summarize_rows

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.slow
@pytest.mark.skipif(not (ROOT / "data" / "train" / "data").is_dir(), reason="data/train is missing")
def test_oracle_mvp_accuracy():
    s = summarize_rows(oracle_rows(ROOT / "tests" / "fixtures" / "plan_oracle.jsonl"))
    attempted = s["correct"] + s["wrong"] + s["error"]
    assert attempted >= 100
    assert s["correct"] / attempted >= 0.97, s
