import json
from pathlib import Path

import pytest

from src.plan import submit
from tests.conftest import BAD_README, UNSUPPORTED_REPLY, _write_calendar

needs_public = pytest.mark.skipif(not Path("data/public_test/data").is_dir(), reason="data/public_test is missing")


@needs_public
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


@needs_public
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


@needs_public
def test_resume_skips_done(tmp_path, FakeLLM):
    submit.main(_args(tmp_path), llm=FakeLLM([UNSUPPORTED_REPLY] * 100))
    llm2 = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(_args(tmp_path), llm=llm2)
    assert llm2.calls == 0


def test_resume_retries_questions_lost_to_llm_errors(tmp_path, tiny_sem, FakeLLM):
    from src.agent.runner import read_jsonl
    from src.plan.examples import ExamplePool
    from src.plan.pipeline import PlanConfig, PlanPipeline
    from tests.conftest import GOOD_REPLY

    root = Path(__file__).resolve().parent.parent
    q = {"id": "q_t", "business_id": "biz_tiny", "question": "doanh thu tháng này", "as_of_date": "2026-06-16"}
    records = tmp_path / "records.jsonl"

    def run(llm):
        pipe = PlanPipeline(root / "data" / "train", {}, tiny_sem.path.parent, llm, ExamplePool.load(submit.EXAMPLES))
        submit.plan(pipe, submit.pending([q], records), PlanConfig(), records, 1)

    run(FakeLLM(raise_exc=ConnectionError("vllm not up")))
    assert [s["status"] for r in read_jsonl(records) for s in r["samples"]] == ["llm_error"] * 3
    assert read_jsonl(records)[0]["status"] == "solve_failed"
    assert read_jsonl(records)[0]["retryable"] is True
    assert "vllm not up" in read_jsonl(records)[0]["error"]
    assert submit.pending([q], records) == [q]
    llm2 = FakeLLM([GOOD_REPLY] * 3)
    run(llm2)
    assert llm2.calls == 2 and submit.pending([q], records) == []
    assert {r["id"]: r for r in read_jsonl(records)}["q_t"]["prediction"] == {"type": "number", "answer": 50000}


@pytest.mark.parametrize("version", [None, "obsolete"])
def test_resume_retries_records_from_older_data_versions(tmp_path, version):
    q = {"id": "q_old"}
    record = {"id": q["id"], "prediction": {"type": "number", "answer": 123}, "samples": [{"status": "answered"}]}
    if version is not None:
        record["data_version"] = version
    records = tmp_path / "records.jsonl"
    records.write_text(json.dumps(record) + "\n", encoding="utf-8")
    assert submit.pending([q], records) == [q]


def test_stale_answer_is_not_submitted_when_rebuild_fails(tmp_path, FakeLLM, monkeypatch):
    split = tmp_path / "split"
    qs = _fake_split(split, n=1)
    work = tmp_path / "work"
    work.mkdir()
    stale = {"id": qs[0]["id"], "prediction": {"type": "number", "answer": 999}, "status": "agree",
             "latency_s": 1, "samples": [{"status": "answered"}]}
    (work / "records.jsonl").write_text(json.dumps(stale) + "\n", encoding="utf-8")
    monkeypatch.setattr(submit, "prepare", lambda *a, **k: ({}, {"biz_bad": "broken source"}))
    out = tmp_path / "submission.jsonl"
    submit.main(["--data-dir", str(split), "--output", str(out), "--log-dir", str(tmp_path / "logs"),
                 "--work-dir", str(work)], llm=FakeLLM([]))
    assert json.loads(out.read_text()) == {"id": qs[0]["id"], "type": "abstain"}
    records = [json.loads(line) for line in (work / "records.jsonl").read_text().splitlines()]
    assert records[0] == stale
    assert records[1]["status"] == "prepare_failed"
    assert records[1]["error"] == "broken source"


def test_eval_does_not_score_stale_predictions(tmp_path, FakeLLM, monkeypatch):
    from src.plan import eval as plan_eval
    from src.plan.pipeline import PlanConfig

    split = tmp_path / "split"
    qs = _fake_split(split, n=1)
    records = tmp_path / "dev.jsonl"
    stale = {**qs[0], "prediction": {"type": "number", "answer": 1}, "status": "agree", "category": "revenue",
             "gold": {"type": "number", "value": 1}, "latency_s": 1,
             "features": {"exec_failure": False, "invalid": False, "empty_result": False, "enc_min_conf": 1}}
    records.write_text(json.dumps(stale) + "\n", encoding="utf-8")
    monkeypatch.setattr(plan_eval, "prepare", lambda *a, **k: ({}, {"biz_bad": "broken source"}))
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *a: FakeLLM([]))
    summary = plan_eval.run_split(split, ["biz_bad"], "http://unused", "unused", records, PlanConfig(), tmp_path / "w")
    assert summary.loc["all", "coverage"] == 0
    assert summary.loc["all", "missing"] == 0
    assert summary.loc["all", "prepare_failed"] == 1


@needs_public
def test_business_prepare_failure_abstains(tmp_path, FakeLLM, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(submit, "build_semantic", boom)
    llm = FakeLLM([UNSUPPORTED_REPLY] * 100)
    submit.main(_args(tmp_path), llm=llm)
    lines = [json.loads(l) for l in (tmp_path / "s.jsonl").read_text().splitlines()]
    assert all(l["type"] == "abstain" for l in lines) and llm.calls == 0


def _fake_split(root, biz="biz_bad", n=2):
    root.mkdir(parents=True, exist_ok=True)
    qs = [{"id": f"q{i}", "business_id": biz, "question": "Doanh thu tháng này?", "as_of_date": "2026-06-30"}
          for i in range(n)]
    (root / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in qs), encoding="utf-8")
    (root / "answers.jsonl").write_text("".join(json.dumps({"id": q["id"], "type": "number", "answer": 1}) + "\n" for q in qs),
                                       encoding="utf-8")
    (root / "rulebook.md").write_text("# rulebook\n", encoding="utf-8")
    _write_calendar(root / "calendar.csv")
    (root / "data" / biz).mkdir(parents=True)
    (root / "data" / biz / "README.md").write_text(BAD_README, encoding="utf-8")
    return qs


def _stub_pipeline_calls(monkeypatch, module):
    seen = {}
    monkeypatch.setattr(module, "prepare", lambda split_dir, bizs, work, log=None, llm=None:
                        seen.update(prepare_llm=llm) or ({b: Path("x.duckdb") for b in bizs}, {}))
    monkeypatch.setattr(module, "make_pipeline", lambda split_dir, dbs, work, llm: seen.update(pipeline_llm=llm))
    monkeypatch.setattr(module, "plan", lambda *a, **k: None)
    return seen


def test_main_passes_llm_to_prepare_and_pipeline(tmp_path, FakeLLM, monkeypatch):
    split = tmp_path / "split"
    _fake_split(split)
    seen = _stub_pipeline_calls(monkeypatch, submit)
    llm = FakeLLM([])
    submit.main(["--data-dir", str(split), "--output", str(tmp_path / "s.jsonl"), "--log-dir", str(tmp_path / "logs"),
                 "--work-dir", str(tmp_path / "w")], llm=llm)
    assert seen["prepare_llm"] is llm and seen["pipeline_llm"] is llm


def test_run_split_passes_llm_to_prepare_and_pipeline(tmp_path, FakeLLM, monkeypatch):
    from src.plan import eval as plan_eval
    from src.plan.pipeline import PlanConfig

    split = tmp_path / "split"
    _fake_split(split)
    seen = _stub_pipeline_calls(monkeypatch, plan_eval)
    llm = FakeLLM([])
    monkeypatch.setattr(plan_eval, "LLMClient", lambda *a, **k: llm)
    plan_eval.run_split(split, ["biz_bad"], "http://x/v1", "m", tmp_path / "r.jsonl", PlanConfig(), tmp_path / "w")
    assert seen["prepare_llm"] is llm and seen["pipeline_llm"] is llm


def test_prepare_passes_llm_and_metadata_dir_to_build_semantic(tmp_path, FakeLLM, monkeypatch):
    from types import SimpleNamespace

    seen = []
    monkeypatch.setattr(submit, "prepare_split", lambda split_dir, db_dir, bizs, workers=1: {b: Path("x.duckdb") for b in bizs})
    monkeypatch.setattr(submit, "build_semantic",
                        lambda biz, db, readme, out, **k: seen.append(k) or SimpleNamespace(status="ok"))
    llm = FakeLLM([])
    dbs, failed = submit.prepare(tmp_path, {"b1"}, tmp_path / "w", llm=llm)
    assert set(dbs) == {"b1"} and not failed
    assert seen == [{"llm": llm, "metadata_dir": tmp_path / "w" / "metadata"}]
    seen.clear()
    submit.prepare(tmp_path, {"b1"}, tmp_path / "w")
    assert seen[0]["llm"] is None


def test_norm_fail_business_abstains_without_planning_calls(tmp_path, tiny_source, FakeLLM, monkeypatch):
    rows = [{"Mã đơn": f"HD{i:03d}", "Ngày bán": f"0{i}/06/2026", "Tên hàng": "Bánh mì", "Số lượng": "1", "Thành tiền": "0"}
            for i in range(1, 4)]
    db = tiny_source("biz_bad", "BanHang.csv", rows, BAD_README)
    split = tmp_path / "split"
    qs = _fake_split(split)
    monkeypatch.setattr(submit, "prepare_split", lambda split_dir, db_dir, bizs, workers=1: {b: db for b in bizs})
    llm = FakeLLM([])  # the metadata card is unusable, so the role fallback cannot repair the mapping
    out, logs = tmp_path / "s.jsonl", tmp_path / "logs"
    submit.main(["--data-dir", str(split), "--output", str(out), "--log-dir", str(logs), "--work-dir", str(tmp_path / "w")],
                llm=llm)
    assert llm.calls and set(llm.seeds) == {7}  # only metadata calls (seed 7); planning seeds are per-question crc32
    assert [json.loads(l) for l in out.read_text().splitlines()] == [{"id": q["id"], "type": "abstain"} for q in qs]
    assert all(json.loads((logs / f"{q['id']}.json").read_text())["status"] == "prepare_failed" for q in qs)
    recs = [json.loads(l) for l in (tmp_path / "w" / "records.jsonl").read_text().splitlines()]
    assert len(recs) == len(qs) and all(r["prediction"] is None for r in recs)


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
    assert int(df.loc["all", "missing"]) == 0
    assert int(df.loc["all", "prepare_failed"]) == n_bad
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
    assert int(df.loc["all", "n"]) == n and int(df.loc["all", "missing"]) == 0
    assert int(df.loc["all", "solve_failed"]) == n


@needs_public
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


def test_solver_crash_is_durable_and_retried_with_current_identity(tmp_path):
    from src.agent.runner import read_jsonl
    from src.plan.pipeline import PlanConfig
    from src.plan.run_identity import question_digest

    q = {"id": "q_crash", "business_id": "b1", "question": "Doanh thu?", "as_of_date": "2026-06-30"}
    path = tmp_path / "records.jsonl"

    class CrashingPipeline:
        def solve(self, *args):
            raise ConnectionError("worker disconnected")

    submit.plan(CrashingPipeline(), [q], PlanConfig(), path, 1, run_id="current")
    records = read_jsonl(path)
    assert len(records) == 1
    assert records[0]["status"] == "solve_failed"
    assert records[0]["prediction"] is None
    assert records[0]["error"] == "ConnectionError: worker disconnected"
    assert records[0]["retryable"] is True
    assert records[0]["question_hash"] == question_digest(q)
    assert records[0]["run_id"] == "current" and records[0]["data_version"] == submit.DATA_VERSION
    assert submit.pending([q], path, "current") == [q]

    class UnsupportedPipeline:
        def solve(self, question, *args):
            return {**question, "status": "all_unsupported", "prediction": None, "latency_s": 0,
                    "samples": [{"status": "unsupported"}]}

    submit.plan(UnsupportedPipeline(), submit.pending([q], path, "current"), PlanConfig(), path, 1, run_id="current")
    assert len(read_jsonl(path)) == 2
    assert submit.pending([q], path, "current") == []
    assert submit.pending([q], path, "changed") == [q]


def test_prepare_rejects_normalization_failure_and_missing_business(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(submit, "prepare_split", lambda *args, **kwargs: {"bad": Path("bad.duckdb")})
    monkeypatch.setattr(submit, "build_semantic", lambda *args, **kwargs: SimpleNamespace(
        status="norm_fail", checks=[{"passed": False, "detail": "uncovered sales ledger"}]))
    dbs, failed = submit.prepare(tmp_path, {"bad", "missing"}, tmp_path / "work")
    assert dbs == {}
    assert "norm_fail" in failed["bad"] and "uncovered sales ledger" in failed["bad"]
    assert "missing" in failed
