"""Offline DEV32 verification fixtures with fictional questions and labels."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from src.plan.run_identity import digest, question_digest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n")
    return path


def lines(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in data))
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def completed(tmp_path, monkeypatch):
    script = HERE / "independent_dev32_score.py"
    assert script.is_file(), "missing V38 independent DEV32 scorer"
    spec = importlib.util.spec_from_file_location("v38_dev_score_test", script)
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    source = tmp_path / "source"
    research = tmp_path / "research"
    research.mkdir()
    baseline = tmp_path / "baseline"
    run = tmp_path / "completed"
    split = tmp_path / "data/train"
    for name in ("candidate_dev.py", "full_public.py", "runner_readiness.py", "candidate-config.json"):
        (research / name).write_bytes((HERE.parent / "v34-goal" / name).read_bytes())
    config_path = research / "candidate-config.json"
    config = json.loads(config_path.read_text())
    for name in ("src/evaluator.py", "src/plan/run_identity.py"):
        p = source / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes((ROOT / name).read_bytes())

    businesses = [f"fixture-{i:02}" for i in range(20)]
    questions = [dict(id=f"fictional-{i:02}", business_id=businesses[i % 16],
                      question=f"Fictional counted orders {i}", as_of_date="2038-03-01")
                 for i in range(32)]
    cohort_path = write(research / "config-pilot/selection.json", {"questions": questions})
    question_path = lines(split / "questions.jsonl", questions)
    examples = questions[:5] + [{**questions[5], "as_of_date": "2038-04-01"}]
    examples_path = lines(source / "src/plan/examples.jsonl", examples)
    write(source / "src/plan/splits.json", {"dev": businesses})
    source_map = {str(p.relative_to(source)): sha(p) for p in (source / "src").rglob("*") if p.is_file()}
    freeze_path = write(research / "source-freeze.json", source_map)
    labels = {q["id"]: dict(id=q["id"], type="number", answer=3) for q in questions}
    labels[questions[0]["id"]] = dict(id=questions[0]["id"], type="string", answer="Fictional canonical",
                                      alias=["Fictional alias"])
    label_path = lines(split / "answers.jsonl", labels.values())
    with label_path.open("a") as stream:
        stream.write('{"id":"fictional-held-out","answer":BROKEN_CANARY}\n')
    label_pin = sha(label_path)
    remote = "/marimo/zaic26-v38"
    remote_research = remote + "/research/v34-goal"
    remote_split = remote + "/data/train"
    fixed = {remote_research + "/" + name: sha(research / name)
             for name in ("candidate-config.json", "config-pilot/selection.json", "source-freeze.json",
                          "candidate_dev.py", "full_public.py", "runner_readiness.py")}
    fixed.update({remote + "/src/plan/examples.jsonl": sha(examples_path),
                  remote_split + "/answers.jsonl": label_pin})
    source_files = [["calendar.csv", "1" * 64], ["rulebook.md", "2" * 64]]
    context = {b: {"raw": [8, ["README.md", 5, "3" * 64]], "semantic": [8, ["README.md", 5, "3" * 64]]}
               for b in businesses[:16]}
    snapshot = dict(source=source_map, prepared_root=remote + "/local/v38-goal/dev",
                    prepared={f"{family}/{biz}{suffix}": "4" * 64 for biz in businesses
                              for family,suffix in (("db",".duckdb"),("db",".meta.json"),
                                                    ("sem",".sem.duckdb"),("sem",".semantic.json"))},
                    context_fingerprints=context, fixed=fixed,
                    source_inputs={remote_split + "/" + name: pin for name,pin in source_files})
    manifest = dict(format=2, config=config, questions=[question_digest(q) for q in questions],
                    business_ids=businesses[:16], source_files=source_files, examples=sha(examples_path),
                    implementation=[[name[4:], pin] for name,pin in sorted(source_map.items())],
                    model={"requested":"fictional-gemma","tokenizer_revision":"fictional"},
                    runtime={"workers":24}, candidate_dev=dict(frozen_artifacts=snapshot,
                    reference_used_only_after_all_terminal=True, infra_retry_passes=2, server_max_num_seqs_declared=48))
    manifest["run_id"] = digest(manifest)
    manifest_path = write(run / "records.run.json", manifest)
    preflight = write(tmp_path / "preflight.json", dict(checked=True, n=32, businesses=businesses[:16],
                      semantic_version=34, config=config, frozen_artifacts=snapshot))
    write(run / "frozen-artifacts.before.json", snapshot)
    write(run / "frozen-artifacts.after.json", {**snapshot, "unchanged":True})
    records = []
    for i,q in enumerate(questions):
        prediction = {"type":"number","answer":3 if i<30 else 4} if i<31 else None
        if i == 0:
            prediction = {"type":"string","answer":"Fictional alias"}
        records.append(dict(**q, run_id=manifest["run_id"], question_hash=question_digest(q), data_version="8:34",
                            status="agree", prediction=prediction,
                            samples=[{"status":"answered","attempts":[dict(prompt_tokens=5, completion_tokens=2,
                               reasoning_tokens=1, finish_reason="length" if i==0 else "stop")]}]))
    lines(run / "records.jsonl", records)
    lines(run / "attempt-records.jsonl", records)
    terminal = dict(n=32, correct=30, wrong=1, abstained=1, PA=29/32, config=config,
                    run_id=manifest["run_id"], manifest_sha256=sha(manifest_path),
                    inference_reference_blind=True, all_terminal_noninfra=True, frozen_artifacts_unchanged=True,
                    calls=32, prompt_tokens=160, completion_tokens=64, reasoning_tokens=32, cutoffs=1,
                    call_errors=0, record_attempts=32, historical_infrastructure_records=0, wall_s=10.5)
    write(run / "metrics.json", terminal)
    write(run / "scored.json", [{**{k:r[k] for k in ("id","business_id","question","prediction","status")},
                                  "score":1 if i<30 else -1 if i==30 else 0, "gold":labels[r["id"]]}
                                 for i,r in enumerate(records)])
    write(run / "evaluation-oracle-freeze.json", dict(unchanged=True, path=remote_split+"/answers.jsonl",
                                                      before=label_pin, after=label_pin))
    old_manifest = deepcopy(manifest)
    old_manifest.pop("run_id")
    old_manifest["run_id"] = digest(old_manifest)
    old_path = write(baseline / "records.run.json", old_manifest)
    old_score = write(baseline / "independent-score.json", {
        "passed": True, "independently_rescored": True,
        "metrics":{"all":{"n":32,"correct":32,"wrong":0,"abstain":0,"PA":1.0}},
        "details":[{"id":q["id"],"score":1,"example_exact_context":i<5,"example_exact_text":i<6}
                   for i,q in enumerate(questions)],
    })
    for name,value in dict(MAIN=tmp_path,HERE=research,BASELINE=baseline,
                           BASELINE_MANIFEST_SHA256=sha(old_path), BASELINE_SCORE_SHA256=sha(old_score),
                           COHORT_SHA256=sha(cohort_path), COHORT_DIGEST=digest(questions),
                           TRAIN_QUESTIONS_SHA256=sha(question_path), TRAIN_LABELS_SHA256=label_pin).items():
        monkeypatch.setattr(verifier,name,value)
    monkeypatch.setattr(verifier, "RUNNERS", research, raising=False)

    def pins():
        return dict(run_id=manifest["run_id"],source_freeze_sha256=sha(freeze_path), preflight_sha256=sha(preflight),
                    files={name:sha(run / name) for name in (
                        "records.run.json","records.jsonl","attempt-records.jsonl","frozen-artifacts.before.json",
                        "frozen-artifacts.after.json","metrics.json","scored.json","evaluation-oracle-freeze.json")})
    return verifier, run, source, preflight, records, label_path, pins


def test_independent_dev32_companion_exists():
    assert (HERE / "independent_dev32_score.py").is_file()


def test_complete_dev32_recomputes_scores_strata_and_counters(completed):
    verifier,run,source,preflight,_,_,pins = completed
    result = verifier.verify(run,source,preflight,pins())
    assert result["metrics"]["all"] == {"n":32,"correct":30,"wrong":1,"abstain":1,"PA":29/32}
    assert [result["metrics"][k]["n"] for k in ("exact_example_context","not_exact_example_context",
                                                "exact_example_text","not_exact_example_text")] == [5,27,6,26]
    assert result["baseline"]["all"]["PA"] == 1
    assert len(result["changes"]) == 2
    assert result["trace_accounting"]["calls"] == 32
    assert result["trace_accounting"]["cutoffs"] == 1
    assert "gold" not in result["details"][0]


@pytest.mark.parametrize("damage,expected", [
    ("partial","canonical DEV32"), ("journal","latest journal"), ("infra","nonterminal"),
    ("preflight","preflight"), ("tokens","trace accounting"), ("source","source payload"),
    ("semantic","foreign/stale"),
])
def test_corruption_refuses_before_access_to_official_labels(completed,damage,expected):
    verifier,run,source,preflight,records,labels,pins = completed
    labels.unlink()
    if damage=="partial":
        lines(run/"records.jsonl",records[:-1])
    elif damage=="journal":
        lines(run/"attempt-records.jsonl",[{**records[0],"prediction":None},*records[1:]])
    elif damage=="infra":
        records[0]["samples"][0]["status"]="llm_error"
        lines(run/"attempt-records.jsonl",records)
        lines(run/"records.jsonl",records)
    elif damage=="preflight":
        write(preflight,{**json.loads(preflight.read_text()),"semantic_version":32})
    elif damage=="tokens":
        path=run/"metrics.json"
        write(path,{**json.loads(path.read_text()),"calls":33})
    elif damage=="semantic":
        records[0]["data_version"]="8:32"
        lines(run/"attempt-records.jsonl",records)
        lines(run/"records.jsonl",records)
    else:
        with (source/"src/evaluator.py").open("a") as stream:
            stream.write("\n# drift\n")
    with pytest.raises(RuntimeError,match=expected):
        verifier.verify(run,source,preflight,pins())


def test_scored_file_must_be_pinned_before_official_label_access(completed):
    verifier,run,source,preflight,_,labels,pins = completed
    expected = pins()
    write(run/"scored.json", [])
    labels.unlink()
    with pytest.raises(RuntimeError,match=r"artifact digest differs: .*scored\.json"):
        verifier.verify(run,source,preflight,expected)


def test_model_drift_fails_even_under_recomputed_manifest_identity(completed):
    verifier,run,source,preflight,_,labels,pins = completed
    path = run/"records.run.json"
    changed = json.loads(path.read_text())
    changed["model"]["tokenizer_revision"] = "different-fictional-revision"
    changed.pop("run_id")
    changed["run_id"] = digest(changed)
    write(path,changed)
    metrics = run/"metrics.json"
    write(metrics,{**json.loads(metrics.read_text()),"run_id":changed["run_id"],"manifest_sha256":sha(path)})
    labels.unlink()
    with pytest.raises(RuntimeError,match="model or runtime identity"):
        verifier.verify(run,source,preflight,{**pins(),"run_id":changed["run_id"]})


def test_cli_publishes_checked_report_with_review_pin(completed,tmp_path):
    verifier,run,source,preflight,_,_,pins = completed
    review = write(tmp_path/"review-pins.json",pins())
    verifier.main(["--run",str(run),"--source",str(source),"--preflight",str(preflight),
                   "--pins",str(review),"--pins-sha256",sha(review)])
    published = json.loads((run/"independent-score.json").read_text())
    assert published["reviewed_pins_sha256"] == sha(review)
    assert published["metrics"]["all"]["PA"] == 29/32


def test_cli_never_overwrites_existing_verified_report(completed,tmp_path):
    verifier,run,source,preflight,_,_,pins = completed
    review = write(tmp_path/"review-pins.json",pins())
    dest = run/"independent-score.json"
    dest.write_text("previous result\n")
    with pytest.raises(RuntimeError,match="existing independent score"):
        verifier.main(["--run",str(run),"--source",str(source),"--preflight",str(preflight),
                       "--pins",str(review),"--pins-sha256",sha(review)])
    assert dest.read_text()=="previous result\n"
