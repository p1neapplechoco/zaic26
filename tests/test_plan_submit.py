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


def _spy_build_semantic(monkeypatch):
    seen = []
    real = submit.build_semantic

    def spy(biz, *a, **k):
        seen.append(k)
        return real(biz, *a, **k)

    monkeypatch.setattr(submit, "build_semantic", spy)
    return seen


def test_main_passes_llm_and_metadata_dir_to_build_semantic(tmp_path, FakeLLM, monkeypatch):
    seen = _spy_build_semantic(monkeypatch)
    llm = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(_args(tmp_path), llm=llm)
    assert seen and all(k["llm"] is llm and k["metadata_dir"] == tmp_path / "w" / "metadata" for k in seen)


def test_prepare_without_llm_keeps_rules_only(tmp_path, monkeypatch):
    seen = _spy_build_semantic(monkeypatch)
    biz = json.loads(open("data/public_test/questions.jsonl").readline())["business_id"]
    dbs, failed = submit.prepare("data/public_test", {biz}, tmp_path)
    assert biz in dbs and not failed
    assert seen[0]["llm"] is None and seen[0]["metadata_dir"] == tmp_path / "metadata"


def test_norm_fail_business_stays_in_dbs(tmp_path, FakeLLM, monkeypatch):
    real = submit.build_semantic

    def build(*a, **k):
        sem = real(*a, **k)
        sem.status = "norm_fail"
        return sem

    monkeypatch.setattr(submit, "build_semantic", build)
    biz = json.loads(open("data/public_test/questions.jsonl").readline())["business_id"]
    dbs, failed = submit.prepare("data/public_test", {biz}, tmp_path, llm=FakeLLM([]))
    assert biz in dbs and not failed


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


def _two_train_businesses():
    qs = [json.loads(l) for l in open("data/train/questions.jsonl")]
    return qs, sorted({q["business_id"] for q in qs})[:2]


def test_run_split_counts_failed_business_as_abstain(tmp_path, FakeLLM, monkeypatch):
    from pathlib import Path

    import pytest

    from src.plan import eval as plan_eval
    from src.plan.pipeline import PlanConfig

    if not Path("data/train/data").is_dir():
        pytest.skip("data/train is missing")
    qs, (ok, bad) = _two_train_businesses()
    real = submit.build_semantic

    def build(biz, *a, **k):
        if biz == bad:
            raise RuntimeError("boom")
        return real(biz, *a, **k)

    monkeypatch.setattr(submit, "build_semantic", build)
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *a, **k: FakeLLM([UNSUPPORTED_REPLY] * 10000))
    df = plan_eval.run_split(Path("data/train"), [ok, bad], "http://x/v1", "m", tmp_path / "r.jsonl",
                             PlanConfig(), tmp_path / "w", workers=4)
    n_bad = sum(q["business_id"] == bad for q in qs)
    assert int(df.loc["all", "n"]) == sum(q["business_id"] in (ok, bad) for q in qs)
    assert int(df.loc["all", "missing"]) == n_bad
    assert df.loc["all", "PA"] == 0 and df.loc["all", "coverage"] == 0


def test_run_split_counts_crashed_solve_as_abstain(tmp_path, FakeLLM, monkeypatch):
    from pathlib import Path

    import pytest

    from src.plan import eval as plan_eval
    from src.plan.pipeline import PlanConfig, PlanPipeline

    if not Path("data/train/data").is_dir():
        pytest.skip("data/train is missing")
    qs, (biz, _) = _two_train_businesses()

    def crash(self, q, *a, **k):
        raise RuntimeError("crash")

    monkeypatch.setattr(PlanPipeline, "solve", crash)
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *a, **k: FakeLLM([]))
    df = plan_eval.run_split(Path("data/train"), [biz], "http://x/v1", "m", tmp_path / "r.jsonl",
                             PlanConfig(), tmp_path / "w", workers=4)
    n = sum(q["business_id"] == biz for q in qs)
    assert int(df.loc["all", "n"]) == n and int(df.loc["all", "missing"]) == n


def test_plan_survives_truncated_records_tail(tmp_path, FakeLLM):
    from src.agent.runner import read_jsonl

    work = tmp_path / "w"
    work.mkdir()
    (work / "records.jsonl").write_text('{"id": "cut", "predic')
    submit.main(_args(tmp_path), llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    clean = tmp_path / "clean"
    clean.mkdir()
    submit.main(_args(clean), llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    expected = {r["id"] for r in read_jsonl(clean / "w" / "records.jsonl")}
    assert expected
    assert {r["id"] for r in read_jsonl(work / "records.jsonl")} == expected


def test_prepare_logs_batch_failure(tmp_path, monkeypatch):
    def fake(split_dir, db_dir, bizs, workers=1):
        if len(bizs) > 1:
            raise RuntimeError("batch broke")
        return {}

    monkeypatch.setattr(submit, "prepare_split", fake)
    logged = []
    submit.prepare("data/public_test", {"b1", "b2"}, tmp_path, log=logged.append)
    assert any("batch broke" in m for m in logged)
