# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "vllm",
#     "openai",
#     "duckdb>=1.0.0",
#     "pandas>=2.2.0",
#     "openpyxl>=3.1.2",
#     "huggingface_hub",
# ]
# ///

import marimo

__generated_with = "0.17.0"
app = marimo.App(width="full")


@app.cell
def _():
    import marimo as mo

    mo.md(r"""
    # DataMate experiments on Molab

    Attach the GPU, set secrets `HF_TOKEN` and `GH_TOKEN`, then run top to bottom.
    The default is a **DEV-only `tools` experiment**. The verified model stays warm for subsequent runs.

    `STUDY_NAME` names a study. `PLAN_EXPERIMENTS` is a JSON mapping of experiment names to
    `preset` and `overrides`; `PLAN_PRESET` / `PLAN_OVERRIDES` still configure a single experiment.
    For a quick iteration, set `DEV_BUSINESSES=biz_102,biz_103`. A subset cannot authorize public inference.

    Every arm has isolated identity-scoped records and private HF checkpoints every 180 seconds.
    A fresh pod restores completed DEV and public records. Only aggregate HOLDOUT summaries are uploaded.
    Set `RUN_HOLDOUT=1 RUN_PUBLIC=1` explicitly after full DEV comparisons; selection uses one whole
    eligible arm by PA. `RUN_DEV=0` reuses only an exact matching full DEV gate.

    Results live under `runs_plan/<study>/<arm>/<run-id>/`; the report gives their HF paths.
    `CHECKPOINT_SECONDS`, `EXAMPLES_PATH`, `PUBLIC_LIMIT`, `WORKERS`, `MODEL_ID`, `OUTPUT_REPO`
    remain configurable. Set `KEEP_SERVER=0` to stop a server started by this notebook after the study.
    `CODE_REF` selects the helper checkout by origin branch or full commit SHA, independently of this
    notebook's URL. With it unset, an existing checkout stays as-is; a fresh clone uses the default branch.
    See `docs/MOLAB_EXPERIMENTS.md` for comparison, restart and source-version instructions.
    """)
    return (mo,)


@app.cell
def _():
    import importlib.util as _ilu
    import shutil as _sh
    import subprocess as _sp
    import sys as _sys

    _NEED = {
        "vllm": "vllm",
        "openai": "openai",
        "duckdb": "duckdb>=1.0.0",
        "pandas": "pandas>=2.2.0",
        "openpyxl": "openpyxl>=3.1.2",
        "huggingface_hub": "huggingface_hub",
    }
    _missing = [pkg for mod, pkg in _NEED.items() if _ilu.find_spec(mod) is None]
    if _missing:
        _uv = _sh.which("uv")
        _cmd = ([_uv, "pip", "install", "--python", _sys.executable, *_missing] if _uv
                else [_sys.executable, "-m", "pip", "install", *_missing])
        print("installing:", " ".join(_missing))
        _res = _sp.run(_cmd, capture_output=True, text=True)
        print(_res.stdout[-3000:])
        if _res.returncode != 0:
            raise RuntimeError("dependency install failed:\n" + _res.stderr[-4000:])
    import importlib as _il

    _il.invalidate_caches()
    _still = [m for m in _NEED if _ilu.find_spec(m) is None]
    if _still:
        raise RuntimeError(f"still missing after install: {_still}; restart the kernel and re-run")
    print("dependencies ready")
    DEPS_READY = True
    return (DEPS_READY,)


@app.cell
def source_bootstrap(DEPS_READY):
    assert DEPS_READY
    import base64 as _base64
    import os
    import re as _ref_re
    import subprocess
    import sys
    from pathlib import Path

    import marimo as _mo

    # Paste tokens here. Anyone with the molab link, or the git history if committed, can read them.
    _GH_TOKEN = ""
    _HF_TOKEN = ""
    for _k, _v in {"GH_TOKEN": _GH_TOKEN, "HF_TOKEN": _HF_TOKEN}.items():
        if _v:
            os.environ[_k] = _v

    REPO_URL = "github.com/p1neapplechoco/zaic26.git"
    CODE_REF = os.environ.get("CODE_REF", "").strip()
    _is_commit = bool(_ref_re.fullmatch(r"[0-9a-fA-F]{40}", CODE_REF))
    if CODE_REF and not _is_commit:
        _valid = subprocess.run(["git", "check-ref-format", "--branch", CODE_REF], capture_output=True)
        if _valid.returncode != 0 or CODE_REF.startswith("-"):
            raise ValueError("CODE_REF must be a branch name or a full 40-character commit SHA")

    # Supply authentication only to Git's environment, never its URL/config or displayed output.
    _git_env = os.environ.copy()
    _git_env["GIT_TERMINAL_PROMPT"] = "0"
    _token = os.environ.get("GH_TOKEN", "")
    if _token:
        _slot = int(_git_env.get("GIT_CONFIG_COUNT", "0"))
        _git_env["GIT_CONFIG_COUNT"] = str(_slot + 1)
        _git_env[f"GIT_CONFIG_KEY_{_slot}"] = "http.https://github.com/.extraheader"
        _encoded = _base64.b64encode(f"x-access-token:{_token}".encode()).decode()
        _git_env[f"GIT_CONFIG_VALUE_{_slot}"] = f"AUTHORIZATION: basic {_encoded}"

    def _git(*args, directory=None):
        _command = ["git"] + (["-C", str(directory)] if directory is not None else []) + list(args)
        _result = subprocess.run(_command, env=_git_env, capture_output=True, text=True)
        if _result.returncode != 0:
            # Remote errors can echo credentials from an existing origin URL.
            raise RuntimeError(f"git {args[0]} failed; check the source checkout, CODE_REF and GitHub credentials")
        return _result.stdout.strip()

    def _find_repo():
        _here = Path(_mo.notebook_dir() or Path.cwd())
        for p in [Path.cwd(), *Path.cwd().parents, _here, *_here.parents]:
            if (p / "src" / "plan" / "submit.py").exists():
                return p
        return None

    ROOT = _find_repo()
    if ROOT is None:
        ROOT = Path.home() / "zaic26"
        if not (ROOT / ".git").exists():
            _git("clone", "--depth", "1", f"https://{REPO_URL}", str(ROOT))
    if CODE_REF:
        if _git("status", "--porcelain", "--untracked-files=no", directory=ROOT):
            raise RuntimeError("CODE_REF cannot switch a checkout with dirty tracked files; commit or stash your edits first")
        _fetch_ref = CODE_REF if _is_commit else f"refs/heads/{CODE_REF}"
        _git("fetch", "--depth", "1", "origin", _fetch_ref, directory=ROOT)
        _git("checkout", "--detach", "FETCH_HEAD", directory=ROOT)
    CODE_COMMIT = _git("rev-parse", "HEAD", directory=ROOT)
    _required = ("src/plan/submit.py", "scripts/molab_runtime.py", "scripts/molab_study.py")
    _absent = [name for name in _required if not (ROOT / name).is_file()]
    if _absent:
        raise RuntimeError(f"{ROOT} is missing workflow helpers/source: {_absent}; select a commit containing this workflow")
    sys.path.insert(0, str(ROOT))
    # Preserve runtime-owned Popen handles; source updates require a kernel restart.
    for _name in [m for m in sys.modules if m == "src" or m.startswith("src.") or m == "scripts.molab_study"]:
        del sys.modules[_name]
    import src

    assert Path(src.__file__).resolve().parent == (ROOT / "src").resolve(), src.__file__
    print("repo:", ROOT)
    print("source commit:", CODE_COMMIT, "requested ref:", CODE_REF or "current checkout / remote default branch")
    return CODE_COMMIT, ROOT, os, subprocess, sys


@app.cell
def configuration(ROOT, os):
    import json as _config_json
    import re as _config_re
    from dataclasses import asdict as _config_dict
    from pathlib import Path as _ConfigPath

    from scripts.molab_study import experiment_configs
    from src.plan.launch import pinned_model_settings
    from src.plan.submit import EXAMPLES

    STUDY_NAME = os.environ.get("STUDY_NAME", "molab-plan")
    if not _config_re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", STUDY_NAME):
        raise ValueError("STUDY_NAME must be a simple name, without path separators")
    EXPERIMENT_CONFIGS = experiment_configs(
        preset=os.environ.get("PLAN_PRESET", "tools"),
        overrides=os.environ.get("PLAN_OVERRIDES", "{}"),
        experiments=os.environ.get("PLAN_EXPERIMENTS") or None)
    EXAMPLES_PATH = _ConfigPath(os.environ.get("EXAMPLES_PATH", str(EXAMPLES)))
    print("experiments:", _config_json.dumps({name: _config_dict(cfg) for name, cfg in EXPERIMENT_CONFIGS.items()}, ensure_ascii=False))

    MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-12B-it")
    MODEL_SETTINGS = pinned_model_settings(MODEL_ID, os.environ.get("MODEL_REVISION"),
                                           os.environ.get("TOKENIZER_REVISION"))
    MODEL_ID, MODEL_ALIAS = MODEL_SETTINGS["root"], MODEL_SETTINGS["alias"]
    for _key, _field in (("MODEL_REVISION", "revision"), ("TOKENIZER_REVISION", "tokenizer_revision")):
        if MODEL_SETTINGS[_field]:
            os.environ[_key] = MODEL_SETTINGS[_field]
    OUTPUT_REPO = os.environ.get("OUTPUT_REPO", "pineapplechoco/zaic26-molab-plan")
    WORKERS = int(os.environ.get("WORKERS", "32"))
    RUN_DEV = os.environ.get("RUN_DEV", "1") == "1"
    RUN_HOLDOUT = os.environ.get("RUN_HOLDOUT", "0") == "1"
    RUN_PUBLIC = os.environ.get("RUN_PUBLIC", "0") == "1"
    KEEP_SERVER = os.environ.get("KEEP_SERVER", "1") == "1"
    CHECKPOINT_SECONDS = int(os.environ.get("CHECKPOINT_SECONDS", "180"))
    PUBLIC_LIMIT = int(os.environ["PUBLIC_LIMIT"]) if os.environ.get("PUBLIC_LIMIT") else None
    DEV_BUSINESSES = [b.strip() for b in os.environ["DEV_BUSINESSES"].split(",") if b.strip()] if os.environ.get("DEV_BUSINESSES") else None
    VLLM_PORT = 8000
    MAX_MODEL_LEN = int(os.environ.get("MAX_MODEL_LEN", "32768"))
    os.environ["MAX_MODEL_LEN"] = str(MAX_MODEL_LEN)
    BASE_URL = f"http://localhost:{VLLM_PORT}/v1"

    DATA = ROOT / "data"
    WORK = ROOT / "runs_plan" / STUDY_NAME
    LOCAL = ROOT / "local"
    for _d in (WORK, LOCAL):
        _d.mkdir(parents=True, exist_ok=True)
        (_d / ".gitignore").write_text("*\n")
    URLS = {
        "train": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip",
        "public_test": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip",
    }
    return (BASE_URL, CHECKPOINT_SECONDS, DATA, DEV_BUSINESSES, EXAMPLES_PATH, EXPERIMENT_CONFIGS,
            KEEP_SERVER, LOCAL, MAX_MODEL_LEN, MODEL_ALIAS, MODEL_ID, MODEL_SETTINGS, OUTPUT_REPO,
            PUBLIC_LIMIT, RUN_DEV, RUN_HOLDOUT, RUN_PUBLIC, STUDY_NAME, URLS, VLLM_PORT, WORK, WORKERS)


@app.cell
def datasets(DATA, RUN_PUBLIC, URLS):
    from scripts.molab_runtime import ensure_dataset

    TRAIN_DIR = ensure_dataset(DATA, "train", URLS["train"])
    PUBLIC_DIR = ensure_dataset(DATA, "public_test", URLS["public_test"]) if RUN_PUBLIC else None
    print("train:", TRAIN_DIR, "public:", PUBLIC_DIR)
    return PUBLIC_DIR, TRAIN_DIR


@app.cell
def model_server(BASE_URL, KEEP_SERVER, MAX_MODEL_LEN, MODEL_ALIAS, MODEL_ID, MODEL_SETTINGS, VLLM_PORT, WORK, os, subprocess, sys):
    import signal
    import time as _t
    import urllib.request as _req

    from scripts.molab_runtime import MODEL_SERVERS
    from src.agent.llm import LLMClient

    def _healthy():
        try:
            return _req.urlopen(f"http://localhost:{VLLM_PORT}/health", timeout=5).status == 200
        except Exception:
            return False

    def stop_server(proc):
        if proc is not None and proc.poll() is None:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(timeout=120)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait(timeout=120)
        if MODEL_SERVERS.get(BASE_URL) is proc:
            MODEL_SERVERS.pop(BASE_URL, None)

    # The alias identifies both pinned revisions, so a stale healthy service fails model preflight.
    _cmd = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", MODEL_ID,
            "--served-model-name", MODEL_ALIAS, "--port", str(VLLM_PORT), "--max-model-len", str(MAX_MODEL_LEN),
            "--gpu-memory-utilization", "0.85", "--max-num-seqs", "64", "--enable-prefix-caching",
            "--reasoning-parser", "gemma4"]
    if MODEL_SETTINGS["revision"]:
        _cmd += ["--revision", MODEL_SETTINGS["revision"], "--tokenizer-revision", MODEL_SETTINGS["tokenizer_revision"]]
    SERVER = MODEL_SERVERS.get(BASE_URL)
    if SERVER is not None and SERVER.poll() is not None:
        MODEL_SERVERS.pop(BASE_URL)
        SERVER = None
    try:
        if not _healthy():
            stop_server(SERVER)
            _env = os.environ.copy()
            _env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"  # FlashInfer's sampler JIT fails on molab's CUDA headers
            _log = WORK / "vllm.log"
            SERVER = subprocess.Popen(_cmd, stdout=open(_log, "w"), stderr=subprocess.STDOUT, env=_env,
                                      start_new_session=True)
            MODEL_SERVERS[BASE_URL] = SERVER
            _t0 = _t.time()
            while not _healthy():
                if SERVER.poll() is not None:
                    print(_log.read_text(errors="replace")[-8000:], flush=True)
                    raise RuntimeError(f"vLLM exited with code {SERVER.returncode}; log above")
                if _t.time() - _t0 > 2400:
                    stop_server(SERVER)
                    raise TimeoutError("vLLM not healthy after 40 min")
                _t.sleep(10)
            print(f"vLLM serving {MODEL_ID} as {MODEL_ALIAS} ({_t.time() - _t0:.0f}s)")
        LLM = LLMClient(BASE_URL, MODEL_ALIAS)
        print("verified model:", LLM.check_model(MODEL_ID))
    except BaseException:
        if not KEEP_SERVER:
            stop_server(SERVER)
        raise
    return LLM, SERVER, stop_server


@app.cell
def study(BASE_URL, CHECKPOINT_SECONDS, DEV_BUSINESSES, EXAMPLES_PATH, EXPERIMENT_CONFIGS, KEEP_SERVER, LLM,
          LOCAL, MODEL_ALIAS, OUTPUT_REPO, PUBLIC_DIR, PUBLIC_LIMIT, RUN_DEV, RUN_HOLDOUT,
          SERVER, STUDY_NAME, TRAIN_DIR, WORK, WORKERS, stop_server):
    from scripts.molab_study import run_study

    _ = LLM  # Exact pinned model preflight completes before the study starts.
    try:
        STUDY_REPORT = run_study(
            TRAIN_DIR, WORK, LOCAL, experiments=EXPERIMENT_CONFIGS, base_url=BASE_URL, model=MODEL_ALIAS,
            workers=WORKERS, examples_path=EXAMPLES_PATH, output_repo=OUTPUT_REPO, study_name=STUDY_NAME,
            dev_businesses=DEV_BUSINESSES, run_dev=RUN_DEV, run_holdout=RUN_HOLDOUT,
            public_dir=PUBLIC_DIR, public_limit=PUBLIC_LIMIT, checkpoint_seconds=CHECKPOINT_SECONDS)
    finally:
        if not KEEP_SERVER:
            stop_server(SERVER)
    return (STUDY_REPORT,)


@app.cell
def results(STUDY_REPORT, mo):
    mo.vstack([mo.md("## Experiment results"), mo.json(STUDY_REPORT)])
    return


if __name__ == "__main__":
    app.run()
