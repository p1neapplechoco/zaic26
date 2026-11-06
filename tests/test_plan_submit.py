import json
from src.plan import submit
from tests.conftest import UNSUPPORTED_REPLY

def test_stub_writes_abstain_for_every_question(tmp_path):
    out, logs = tmp_path / "submission.jsonl", tmp_path / "logs"
    assert submit.main(["--data-dir", "data/public_test", "--output", str(out), "--log-dir", str(logs), "--stub"]) == 0
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    qids = [json.loads(l)["id"] for l in open("data/public_test/questions.jsonl")]
    assert [l["id"] for l in lines] == qids
    assert all(l == {"id": l["id"], "type": "abstain"} for l in lines)
    assert len(list(logs.glob("*.json"))) == len(qids)


def _args(tmp_path, limit="5"):
    return ["--data-dir", "data/public_test", "--output", str(tmp_path / "s.jsonl"), "--log-dir", str(tmp_path / "logs"),
            "--work-dir", str(tmp_path / "w"), "--limit", limit]


def test_end_to_end_with_fake_llm(tmp_path, FakeLLM):
    submit.main(_args(tmp_path), llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    lines = [json.loads(l) for l in (tmp_path / "s.jsonl").read_text().splitlines()]
    qids = [json.loads(l)["id"] for l in open("data/public_test/questions.jsonl")]
    assert [l["id"] for l in lines] == qids
    logs = {p.stem: json.loads(p.read_text()) for p in (tmp_path / "logs").glob("*.json")}
    assert set(logs) == set(qids)
    assert {"question_id", "answer", "elapsed_time", "status", "trace"} <= logs[qids[0]].keys()
    assert logs[qids[0]]["trace"]
    assert logs[qids[-1]]["status"] == "not_planned" and logs[qids[-1]]["trace"] == {}


def test_resume_skips_done(tmp_path, FakeLLM):
    submit.main(_args(tmp_path), llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    llm2 = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(_args(tmp_path), llm=llm2)
    assert llm2.calls == 0


def test_business_prepare_failure_abstains(tmp_path, FakeLLM, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(submit, "build_semantic", boom)
    llm = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(_args(tmp_path), llm=llm)
    lines = [json.loads(l) for l in (tmp_path / "s.jsonl").read_text().splitlines()]
    assert all(l["type"] == "abstain" for l in lines) and llm.calls == 0


def test_run_split_scores_one_business(tmp_path, FakeLLM, monkeypatch):
    from pathlib import Path

    import pytest

    from src.plan import eval as plan_eval
    from src.plan.pipeline import PlanConfig

    if not Path("data/train/data").is_dir():
        pytest.skip("data/train is missing")
    qs = [json.loads(l) for l in open("data/train/questions.jsonl")]
    biz = qs[0]["business_id"]
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *a, **k: FakeLLM([UNSUPPORTED_REPLY] * 10000))
    df = plan_eval.run_split(Path("data/train"), [biz], "http://x/v1", "m", tmp_path / "r.jsonl",
                             PlanConfig(), tmp_path / "w", workers=4)
    assert int(df.loc["all", "n"]) == sum(q["business_id"] == biz for q in qs)
    assert df.loc["all", "coverage"] == 0
