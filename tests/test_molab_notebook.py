"""Exercise notebook cells without installing packages, starting vLLM or running inference."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def notebook(monkeypatch):
    for name in ("PLAN_PRESET", "PLAN_OVERRIDES", "PLAN_EXPERIMENTS", "STUDY_NAME", "DEV_BUSINESSES",
                 "RUN_DEV", "RUN_HOLDOUT", "RUN_PUBLIC", "KEEP_SERVER", "PUBLIC_LIMIT", "OUTPUT_REPO", "CODE_REF"):
        monkeypatch.delenv(name, raising=False)
    for name in ("MODEL_REVISION", "TOKENIZER_REVISION", "MAX_MODEL_LEN"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    monkeypatch.setenv("MAX_MODEL_LEN", "32768")
    monkeypatch.setattr("src.plan.launch.pinned_model_settings", lambda *args: {
        "root": "test/model", "alias": "pinned-model", "revision": "weights", "tokenizer_revision": "tokenizer"})
    path = Path(__file__).resolve().parents[1] / "notebooks/molab_plan.py"
    spec = importlib.util.spec_from_file_location("molab_notebook_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_defaults_run_tools_dev_and_keep_model_warm(notebook, tmp_path):
    _, values = notebook.configuration.run(ROOT=tmp_path, os=os)
    assert list(values["EXPERIMENT_CONFIGS"]) == ["tools"]
    assert values["EXPERIMENT_CONFIGS"]["tools"].extended_tools
    assert values["RUN_DEV"] is True
    assert values["RUN_HOLDOUT"] is values["RUN_PUBLIC"] is False
    assert values["KEEP_SERVER"] is True
    assert values["WORK"] == tmp_path / "runs_plan" / "molab-plan"


def test_configuration_passes_named_overrides_and_quick_cohort(notebook, tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NAME", "temperature-study")
    monkeypatch.setenv("DEV_BUSINESSES", "biz_102,biz_103")
    monkeypatch.setenv("PLAN_EXPERIMENTS", json.dumps({
        "control": {"preset": "tools"}, "candidate": {"preset": "tools", "overrides": {"temperature": .2}}}))
    _, values = notebook.configuration.run(ROOT=tmp_path, os=os)
    assert values["WORK"] == tmp_path / "runs_plan" / "temperature-study"
    assert list(values["EXPERIMENT_CONFIGS"]) == ["control", "candidate"]
    assert values["EXPERIMENT_CONFIGS"]["candidate"].temperature == .2
    assert values["DEV_BUSINESSES"] == ["biz_102", "biz_103"]


def test_configuration_rejects_duplicate_experiment_names(notebook, tmp_path, monkeypatch):
    monkeypatch.setenv("PLAN_EXPERIMENTS", '{"candidate":{"preset":"tools"},"candidate":{"preset":"v4"}}')
    with pytest.raises(ValueError, match="duplicate"):
        notebook.configuration.run(ROOT=tmp_path, os=os)


def test_dev_only_does_not_download_public(notebook, tmp_path, monkeypatch):
    train = tmp_path / "train"
    (train / "data").mkdir(parents=True)
    (train / "questions.jsonl").write_text('{}\n')
    (train / "data" / "source.csv").write_text("value\n1\n")
    (train / "rulebook.md").write_text("Test rules\n")
    (train / "calendar.csv").write_text("date\n2026-01-01\n")
    (train / "answers.jsonl").write_text('{"id":"test","type":"number","answer":1}\n')
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: pytest.fail("DEV-only must not download public"))
    _, values = notebook.datasets.run(DATA=tmp_path, RUN_PUBLIC=False,
                                      URLS={"train": "https://example.invalid/train.zip",
                                            "public_test": "https://example.invalid/public.zip"})
    assert values["TRAIN_DIR"] == train
    assert values["PUBLIC_DIR"] is None


@pytest.fixture
def model_transport(monkeypatch):
    """Replace only vLLM and HTTP transport; lifecycle uses real owned process groups."""
    from scripts import molab_runtime as runtime

    started = []
    healthy = [False]
    real_popen = subprocess.Popen

    def launch(command, **kwargs):
        assert command[1:4] == ["-m", "vllm.entrypoints.cli.main", "serve"]
        process = real_popen([sys.executable, "-c", "import time; time.sleep(30)"],
                             start_new_session=kwargs["start_new_session"])
        started.append(process)
        healthy[0] = True
        return process

    def health(url, **kwargs):
        assert url == "http://localhost:8000/health"
        if not healthy[0]:
            raise OSError("not listening")
        return SimpleNamespace(status=200)

    models = SimpleNamespace(list=lambda: SimpleNamespace(data=[
        SimpleNamespace(id="pinned-model", root="test/model", parent=None)]))
    client = SimpleNamespace(with_options=lambda **kwargs: SimpleNamespace(models=models))
    monkeypatch.setattr("src.agent.llm.OpenAI", lambda **kwargs: client)
    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr("urllib.request.urlopen", health)
    try:
        yield healthy, started, real_popen, models
    finally:
        for process in started:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=5)
        getattr(runtime, "MODEL_SERVERS", {}).pop("http://localhost:8000/v1", None)


def _server(notebook, directory, *, keep=True):
    return notebook.model_server.run(
        BASE_URL="http://localhost:8000/v1", MAX_MODEL_LEN=32768,
        MODEL_ALIAS="pinned-model", MODEL_ID="test/model",
        MODEL_SETTINGS={"revision": "weights", "tokenizer_revision": "tokenizer"},
        VLLM_PORT=8000, WORK=directory, os=os, subprocess=subprocess, sys=sys,
        KEEP_SERVER=keep)[1]


def _study(notebook, directory, server, *, keep):
    values = dict(BASE_URL="http://localhost:8000/v1", CHECKPOINT_SECONDS=180,
                  DEV_BUSINESSES=None, EXAMPLES_PATH=directory / "examples.jsonl",
                  EXPERIMENT_CONFIGS={}, LLM=server["LLM"], LOCAL=directory / "local",
                  MODEL_ALIAS="pinned-model", OUTPUT_REPO="test/private", PUBLIC_DIR=None,
                  PUBLIC_LIMIT=None, RUN_DEV=True, RUN_HOLDOUT=False, STUDY_NAME="test-study",
                  TRAIN_DIR=directory / "train", WORK=directory / "runs", WORKERS=1,
                  KEEP_SERVER=keep, SERVER=server["SERVER"], stop_server=server["stop_server"])
    return notebook.study.run(**values)


def test_owned_warm_server_survives_model_cell_rerun(notebook, tmp_path, model_transport):
    first = _server(notebook, tmp_path)
    second = _server(notebook, tmp_path)
    assert len(model_transport[1]) == 1
    assert second["SERVER"] is first["SERVER"]
    second["stop_server"](second["SERVER"])
    assert first["SERVER"].wait(timeout=5) is not None


@pytest.mark.parametrize("keep", [True, False])
@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_model_preflight_failure_applies_keep_server_to_owned_process(notebook, tmp_path, model_transport, keep, failure):
    from scripts.molab_runtime import MODEL_SERVERS

    def failed_model_list():
        raise failure("synthetic preflight failed")

    model_transport[3].list = failed_model_list
    with pytest.raises(failure, match="synthetic preflight failed"):
        _server(notebook, tmp_path, keep=keep)
    process, = model_transport[1]
    if keep:
        assert process.poll() is None
        assert MODEL_SERVERS["http://localhost:8000/v1"] is process
    else:
        assert process.poll() is not None
        assert "http://localhost:8000/v1" not in MODEL_SERVERS


def test_model_startup_cancellation_cleans_owned_process_when_requested(notebook, tmp_path, model_transport, monkeypatch):
    from scripts.molab_runtime import MODEL_SERVERS

    def not_healthy(*args, **kwargs):
        raise OSError("synthetic service still starting")

    import time
    real_sleep = time.sleep

    def cancelled(*args):
        monkeypatch.setattr(time, "sleep", real_sleep)
        raise KeyboardInterrupt("synthetic startup cancelled")

    monkeypatch.setattr("urllib.request.urlopen", not_healthy)
    monkeypatch.setattr("time.sleep", cancelled)
    with pytest.raises(KeyboardInterrupt, match="synthetic startup cancelled"):
        _server(notebook, tmp_path, keep=False)
    process, = model_transport[1]
    assert process.poll() is not None
    assert "http://localhost:8000/v1" not in MODEL_SERVERS


def test_model_preflight_failure_never_stops_external_service(notebook, tmp_path, model_transport):
    external = model_transport[2]([sys.executable, "-c", "import time; time.sleep(30)"],
                                  start_new_session=True)
    try:
        model_transport[0][0] = True

        def failed_model_list():
            raise RuntimeError("synthetic external model mismatch")

        model_transport[3].list = failed_model_list
        with pytest.raises(RuntimeError, match="synthetic external model mismatch"):
            _server(notebook, tmp_path, keep=False)
        assert model_transport[1] == []
        assert external.poll() is None
    finally:
        external.terminate()
        external.wait(timeout=5)


@pytest.mark.parametrize("keep", [True, False])
@pytest.mark.parametrize("fails", [True, False])
def test_study_cleans_owned_server_after_success_or_error(notebook, tmp_path, model_transport, monkeypatch, keep, fails):
    server = _server(notebook, tmp_path)

    def study_transport(*args, **kwargs):
        if fails:
            raise ValueError("synthetic study failed")
        return {"status": "complete"}

    monkeypatch.setattr("scripts.molab_study.run_study", study_transport)
    if fails:
        with pytest.raises(ValueError, match="synthetic study failed"):
            _study(notebook, tmp_path, server, keep=keep)
    else:
        _, values = _study(notebook, tmp_path, server, keep=keep)
        assert values["STUDY_REPORT"] == {"status": "complete"}
    if keep:
        assert server["SERVER"].poll() is None
    else:
        assert server["SERVER"].wait(timeout=5) is not None


def test_external_healthy_server_is_never_owned_or_stopped(notebook, tmp_path, model_transport, monkeypatch):
    # A live service from another process/kernel has no handle in this kernel's registry.
    external = model_transport[2]([sys.executable, "-c", "import time; time.sleep(30)"],
                                  start_new_session=True)
    try:
        model_transport[0][0] = True
        server = _server(notebook, tmp_path)
        assert server["SERVER"] is None
        assert model_transport[1] == []
        monkeypatch.setattr("scripts.molab_study.run_study", lambda *args, **kwargs: {"status": "complete"})
        _study(notebook, tmp_path, server, keep=False)
        assert external.poll() is None
    finally:
        external.terminate()
        external.wait(timeout=5)


@pytest.fixture
def source_checkout(tmp_path, monkeypatch):
    """Two synthetic commits; no project checkout or remote network access."""
    def git(root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    remote = tmp_path / "remote"
    remote.mkdir()
    git(remote, "init", "-b", "main")
    git(remote, "config", "user.name", "Notebook Test")
    git(remote, "config", "user.email", "test@example.invalid")
    for name in ("src/__init__.py", "src/plan/submit.py", "scripts/molab_runtime.py", "scripts/molab_study.py"):
        path = remote / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# main fixture\n")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "main fixture")
    main = git(remote, "rev-parse", "HEAD")
    git(remote, "checkout", "-b", "candidate")
    (remote / "src/plan/submit.py").write_text("# candidate fixture\n")
    git(remote, "commit", "-am", "candidate fixture")
    candidate = git(remote, "rev-parse", "HEAD")
    git(remote, "checkout", "main")
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "clone", str(remote), str(checkout)], check=True, capture_output=True)
    monkeypatch.chdir(checkout)
    monkeypatch.setattr("marimo.notebook_dir", lambda: checkout)
    # Bootstrap imports its synthetic src. Restore the real test process import state afterward.
    original_path = sys.path[:]
    original_modules = {name: module for name, module in sys.modules.items()
                        if name == "src" or name.startswith("src.") or name.startswith("scripts.")}
    try:
        yield SimpleNamespace(root=checkout, remote=remote, main=main, candidate=candidate, git=git)
    finally:
        for name in list(sys.modules):
            if name == "src" or name.startswith("src.") or name.startswith("scripts."):
                sys.modules.pop(name)
        sys.modules.update(original_modules)
        sys.path[:] = original_path


@pytest.mark.parametrize("ref_kind", ["branch", "commit"])
def test_bootstrap_selects_code_ref_in_discovered_checkout(notebook, source_checkout, monkeypatch, ref_kind, capsys):
    source = source_checkout
    monkeypatch.setenv("CODE_REF", "candidate" if ref_kind == "branch" else source.candidate)
    _, values = notebook.source_bootstrap.run(DEPS_READY=True)
    assert source.git(source.root, "rev-parse", "HEAD") == source.candidate
    assert values["CODE_COMMIT"] == source.candidate
    assert source.candidate in capsys.readouterr().out


@pytest.mark.parametrize("staged", [False, True])
def test_bootstrap_refuses_dirty_tracked_code_before_selecting_ref(notebook, source_checkout, monkeypatch, staged):
    source = source_checkout
    tracked = source.root / "src/plan/submit.py"
    tracked.write_text("# user experiment must survive\n")
    if staged:
        source.git(source.root, "add", str(tracked))
    monkeypatch.setenv("CODE_REF", "candidate")
    with pytest.raises(RuntimeError, match="dirty|tracked"):
        notebook.source_bootstrap.run(DEPS_READY=True)
    assert tracked.read_text() == "# user experiment must survive\n"
    assert source.git(source.root, "rev-parse", "HEAD") == source.main


def test_bootstrap_without_ref_preserves_current_dirty_checkout_and_runtime_owner(notebook, source_checkout):
    from scripts import molab_runtime as runtime

    source = source_checkout
    tracked = source.root / "src/plan/submit.py"
    tracked.write_text("# local experiment\n")
    _, values = notebook.source_bootstrap.run(DEPS_READY=True)
    assert values["CODE_COMMIT"] == source.main
    assert source.git(source.root, "rev-parse", "HEAD") == source.main
    assert tracked.read_text() == "# local experiment\n"
    after = importlib.import_module("scripts.molab_runtime")
    assert after is runtime


def test_bootstrap_rejects_checkout_without_workflow_helpers(notebook, source_checkout):
    (source_checkout.root / "scripts/molab_study.py").unlink()
    with pytest.raises(RuntimeError, match="molab_study|workflow helpers"):
        notebook.source_bootstrap.run(DEPS_READY=True)


def test_bootstrap_fresh_clone_selects_ref_without_storing_or_printing_token(notebook, source_checkout, tmp_path, monkeypatch, capsys):
    source = source_checkout
    home = tmp_path / "pod-home"
    home.mkdir()
    standalone = tmp_path / "standalone"
    standalone.mkdir()
    monkeypatch.chdir(standalone)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr("marimo.notebook_dir", lambda: standalone)
    monkeypatch.setenv("GH_TOKEN", "synthetic-never-log-token")
    monkeypatch.setenv("CODE_REF", "candidate")
    run = subprocess.run

    def local_transport(command, **kwargs):
        # Git transport alone is local; checkout/ref validation still use real Git.
        if command[:2] == ["git", "clone"]:
            assert "synthetic-never-log-token" not in repr(command)
            command = [*command[:-2], str(source.remote), command[-1]]
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", local_transport)
    _, values = notebook.source_bootstrap.run(DEPS_READY=True)
    assert values["ROOT"] == home / "zaic26"
    assert source.git(values["ROOT"], "rev-parse", "HEAD") == source.candidate
    assert values["CODE_COMMIT"] == source.candidate
    assert "synthetic-never-log-token" not in (values["ROOT"] / ".git/config").read_text()
    assert "synthetic-never-log-token" not in capsys.readouterr().out


@pytest.mark.parametrize("reference", ["-option", "candidate:refs/heads/main", "HEAD~1", ".."])
def test_bootstrap_rejects_invalid_refs_without_checkout(notebook, source_checkout, monkeypatch, reference):
    monkeypatch.setenv("CODE_REF", reference)
    with pytest.raises(ValueError, match="CODE_REF"):
        notebook.source_bootstrap.run(DEPS_READY=True)
    assert source_checkout.git(source_checkout.root, "rev-parse", "HEAD") == source_checkout.main
