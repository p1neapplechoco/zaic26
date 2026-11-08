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
    # DataMate: structured plan → SQL pipeline (`src/plan`) on molab

    Runs top to bottom with no interaction. Attach the **GPU** first. Results go to `runs_plan/`, mirrored to a
    private Hugging Face repo; after a session timeout run the notebook again and finished questions are skipped.

    | step | what | output |
    |---|---|---|
    | 1 DEV | 20 DEV train businesses, scored per question against train answers | `runs_plan/dev.jsonl`, summary |
    | 2 HOLDOUT | 10 HOLDOUT businesses, **aggregate only** (per-question records stay local, never uploaded) | summary row |
    | 3 public | the full public test through `src.plan.submit` | `runs_plan/public/submission.jsonl`, `logs/` |

    Gate before public: complete DEV preparation/records, no infrastructure failures, precision ≥ 0.9.
    `PLAN_PRESET` selects `source-only` (default), `tools`, `planner` or `v4`; run separate DEV comparisons first.
    `PLAN_OVERRIDES` is JSON, `EXAMPLES_PATH` selects the example pool. Other env overrides: `RUN_DEV`,
    `RUN_HOLDOUT`, `RUN_PUBLIC` (each `1`/`0`), `PUBLIC_LIMIT`, `WORKERS`, `MODEL_ID`, `OUTPUT_REPO`.

    DEV and HOLDOUT are evaluation only: they never update model weights, examples, or a learned gate. After a
    data-layer fix, validate DEV and inspect HOLDOUT only in aggregate. Once validated, `RUN_DEV=0 RUN_HOLDOUT=0`
    skips their GPU calls without changing public inference. Cache-version changes rebuild the data and ignore
    older question records automatically; old records remain on disk for comparison.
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
def _(DEPS_READY):
    assert DEPS_READY
    import os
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

    def _find_repo():
        _here = Path(_mo.notebook_dir() or Path.cwd())
        for p in [Path.cwd(), *Path.cwd().parents, _here, *_here.parents]:
            if (p / "src" / "plan" / "submit.py").exists():
                return p
        return None

    ROOT = _find_repo()
    if ROOT is None:
        ROOT = Path.home() / "zaic26"
        _token = os.environ.get("GH_TOKEN", "")
        if (ROOT / ".git").exists():
            # A clone left by an earlier session would otherwise run old code.
            _res = subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"], capture_output=True, text=True)
            print("git pull:", (_res.stdout + _res.stderr).replace(_token or "\0", "***").strip()[-500:])
            if _res.returncode != 0:
                raise RuntimeError(f"git pull failed in {ROOT}; delete that folder and re-run")
        else:
            _url = f"https://x-access-token:{_token}@{REPO_URL}" if _token else f"https://{REPO_URL}"
            _res = subprocess.run(["git", "clone", "--depth", "1", _url, str(ROOT)], capture_output=True, text=True)
            if _res.returncode != 0:
                raise RuntimeError("git clone failed: " + _res.stderr.replace(_token or "\0", "***"))
    if not (ROOT / "src" / "plan" / "submit.py").exists():
        raise RuntimeError(f"{ROOT} has no src/plan: push main (with the structured pipeline) to GitHub first")
    sys.path.insert(0, str(ROOT))
    # A stale `src` package from elsewhere would shadow the repo.
    for _name in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        del sys.modules[_name]
    import src

    assert Path(src.__file__).resolve().parent == (ROOT / "src").resolve(), src.__file__
    print("repo:", ROOT)
    return ROOT, os, subprocess, sys


@app.cell
def _(ROOT, os):
    import json as _config_json
    from dataclasses import asdict as _config_dict
    from pathlib import Path as _ConfigPath

    from src.plan.experiments import preset_config
    from src.plan.launch import pinned_model_settings
    from src.plan.submit import EXAMPLES

    PLAN_PRESET = os.environ.get("PLAN_PRESET", "source-only")
    PLAN_CONFIG = preset_config(PLAN_PRESET, **_config_json.loads(os.environ.get("PLAN_OVERRIDES", "{}")))
    EXAMPLES_PATH = _ConfigPath(os.environ.get("EXAMPLES_PATH", str(EXAMPLES)))
    print("planner config:", _config_json.dumps({"preset": PLAN_PRESET, "config": _config_dict(PLAN_CONFIG),
                                               "examples": str(EXAMPLES_PATH)}, ensure_ascii=False))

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
    RUN_HOLDOUT = os.environ.get("RUN_HOLDOUT", "1") == "1"
    RUN_PUBLIC = os.environ.get("RUN_PUBLIC", "1") == "1"
    PUBLIC_LIMIT = os.environ.get("PUBLIC_LIMIT", "")
    VLLM_PORT = 8000
    MAX_MODEL_LEN = int(os.environ.get("MAX_MODEL_LEN", "32768"))
    os.environ["MAX_MODEL_LEN"] = str(MAX_MODEL_LEN)
    BASE_URL = f"http://localhost:{VLLM_PORT}/v1"

    DATA = ROOT / "data"
    WORK = ROOT / "runs_plan"  # mirrored to OUTPUT_REPO
    LOCAL = ROOT / "local"  # never uploaded: DuckDB caches, semantic layers, HOLDOUT per-question records
    for _d in (WORK, LOCAL):
        _d.mkdir(parents=True, exist_ok=True)
        (_d / ".gitignore").write_text("*\n")
    URLS = {
        "train": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip",
        "public_test": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip",
    }
    return (
        BASE_URL,
        DATA,
        LOCAL,
        MAX_MODEL_LEN,
        MODEL_ALIAS,
        MODEL_ID,
        MODEL_SETTINGS,
        OUTPUT_REPO,
        PLAN_CONFIG,
        EXAMPLES_PATH,
        PUBLIC_LIMIT,
        RUN_DEV,
        RUN_HOLDOUT,
        RUN_PUBLIC,
        URLS,
        VLLM_PORT,
        WORK,
        WORKERS,
    )


@app.cell
def _(OUTPUT_REPO, WORK, os):
    import time as _time

    from huggingface_hub import HfApi, snapshot_download

    _token = os.environ.get("HF_TOKEN") or None
    hf = HfApi(token=_token)
    hf.create_repo(OUTPUT_REPO, private=True, exist_ok=True, repo_type="model")
    if [f for f in hf.list_repo_files(OUTPUT_REPO) if f != ".gitattributes"]:
        snapshot_download(OUTPUT_REPO, local_dir=str(WORK), token=_token,
                          ignore_patterns=["holdout*.json*", "**/holdout*.json*"])
        print("restored previous progress from", OUTPUT_REPO)
    _last = {"t": 0.0}

    def sync(force: bool = False, message: str = "progress"):
        """Mirror runs_plan/ to the Hub (at most every 5 min unless forced)."""
        if not force and _time.time() - _last["t"] < 300:
            return
        try:
            hf.upload_folder(repo_id=OUTPUT_REPO, folder_path=str(WORK), commit_message=message,
                             ignore_patterns=[".gitignore", "**/*.tmp*", "**/.cache/**",
                                              "holdout*.json*", "**/holdout*.json*"])
            _last["t"] = _time.time()
        except Exception as e:  # a failed upload must not kill a long run; the next sync retries
            print(f"sync failed ({type(e).__name__}: {e}); will retry")

    return (sync,)


@app.cell
def _(DATA, URLS):
    import urllib.request
    import zipfile

    def _ensure(split):
        if (DATA / split / "questions.jsonl").exists():
            return DATA / split
        DATA.mkdir(parents=True, exist_ok=True)
        archive = DATA / f"{split}.zip"
        if not archive.exists():
            print("downloading", split)
            urllib.request.urlretrieve(URLS[split], archive)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(DATA)
        return next(DATA.rglob(f"{split}/questions.jsonl")).parent

    TRAIN_DIR = _ensure("train")
    PUBLIC_DIR = _ensure("public_test")
    print(TRAIN_DIR, PUBLIC_DIR)
    return PUBLIC_DIR, TRAIN_DIR


@app.cell
def _(BASE_URL, MAX_MODEL_LEN, MODEL_ALIAS, MODEL_ID, MODEL_SETTINGS, VLLM_PORT, WORK, os, subprocess, sys):
    import signal
    import time as _t
    import urllib.request as _req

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

    # The alias identifies both pinned revisions, so a stale healthy service fails model preflight.
    _cmd = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", MODEL_ID,
            "--served-model-name", MODEL_ALIAS, "--port", str(VLLM_PORT), "--max-model-len", str(MAX_MODEL_LEN),
            "--gpu-memory-utilization", "0.85", "--max-num-seqs", "64", "--enable-prefix-caching",
            "--reasoning-parser", "gemma4"]
    if MODEL_SETTINGS["revision"]:
        _cmd += ["--revision", MODEL_SETTINGS["revision"], "--tokenizer-revision", MODEL_SETTINGS["tokenizer_revision"]]
    SERVER = None
    if not _healthy():
        _env = os.environ.copy()
        _env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"  # FlashInfer's sampler JIT fails on molab's CUDA headers
        _log = WORK / "vllm.log"
        SERVER = subprocess.Popen(_cmd, stdout=open(_log, "w"), stderr=subprocess.STDOUT, env=_env,
                                  start_new_session=True)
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
    print("smoke test:", LLM.chat([{"role": "user", "content": "Trả lời đúng một từ: thủ đô Việt Nam?"}],
                                  max_tokens=16)["content"])
    return LLM, SERVER, stop_server


@app.cell
def _(BASE_URL, EXAMPLES_PATH, LOCAL, MODEL_ALIAS, PLAN_CONFIG, ROOT, RUN_DEV, TRAIN_DIR, WORK, WORKERS, json_mod, sync):
    from src.plan.eval import run_split

    SPLITS = json_mod.loads((ROOT / "src" / "plan" / "splits.json").read_text())
    DEV_SUMMARY = None
    if RUN_DEV:
        DEV_SUMMARY = run_split(TRAIN_DIR, SPLITS["dev"], BASE_URL, MODEL_ALIAS, WORK / "dev.jsonl", PLAN_CONFIG,
                                LOCAL / "plan_work" / "train", workers=WORKERS, examples_path=EXAMPLES_PATH)
        DEV_SUMMARY.to_csv(WORK / "dev_summary.csv")
        (WORK / "dev_validation.json").write_text(
            json_mod.dumps(DEV_SUMMARY.attrs["validation"], ensure_ascii=False, indent=2, allow_nan=False))
        sync(force=True, message="plan DEV")
        print("DEV\n", DEV_SUMMARY.to_string())
    return DEV_SUMMARY, SPLITS, run_split


@app.cell
def _():
    import json as json_mod

    return (json_mod,)


@app.cell
def _(BASE_URL, DEV_SUMMARY, EXAMPLES_PATH, LOCAL, MODEL_ALIAS, PLAN_CONFIG, RUN_HOLDOUT, SPLITS, TRAIN_DIR, WORK, WORKERS, run_split, sync):
    _ = DEV_SUMMARY  # run after DEV
    HOLDOUT_SUMMARY = None
    if RUN_HOLDOUT:
        # HOLDOUT is read in aggregate only: per-question records stay under local/ and are never uploaded.
        _df = run_split(TRAIN_DIR, SPLITS["holdout"], BASE_URL, MODEL_ALIAS, LOCAL / "holdout.jsonl", PLAN_CONFIG,
                        LOCAL / "plan_work" / "train", workers=WORKERS, examples_path=EXAMPLES_PATH)
        HOLDOUT_SUMMARY = _df.loc[["all"]] if "all" in _df.index else _df
        HOLDOUT_SUMMARY.to_csv(WORK / "holdout_summary.csv")
        sync(force=True, message="plan HOLDOUT aggregate")
        print("HOLDOUT (aggregate)\n", HOLDOUT_SUMMARY.to_string())
    return (HOLDOUT_SUMMARY,)


@app.cell
def _(BASE_URL, EXAMPLES_PATH, HOLDOUT_SUMMARY, LLM, LOCAL, MODEL_ALIAS, PLAN_CONFIG, PUBLIC_DIR, PUBLIC_LIMIT, RUN_PUBLIC, SPLITS, TRAIN_DIR,
      WORK, WORKERS, json_mod, sync):
    _ = HOLDOUT_SUMMARY  # run after HOLDOUT
    from collections import Counter

    from src.plan import submit
    from src.plan.run_identity import build_run_identity, require_dev_validation

    PUBLIC_OUT = WORK / "public" / "submission.jsonl"
    if RUN_PUBLIC:
        _dev_qs = [json_mod.loads(l) for l in (TRAIN_DIR / "questions.jsonl").read_text().splitlines() if l.strip()]
        _dev_qs = [q for q in _dev_qs if q["business_id"] in SPLITS["dev"]]
        _identity = build_run_identity(TRAIN_DIR, _dev_qs, PLAN_CONFIG, MODEL_ALIAS, examples=EXAMPLES_PATH,
                                       base_url=BASE_URL, model_info=LLM.check_model(), workers=WORKERS, business_ids=SPLITS["dev"])
        _validation = WORK / "dev_validation.json"
        require_dev_validation(_identity["run_id"], json_mod.loads(_validation.read_text()) if _validation.exists() else {})
        _argv = ["--data-dir", str(PUBLIC_DIR), "--output", str(PUBLIC_OUT), "--log-dir", str(WORK / "public" / "logs"),
                 "--work-dir", str(LOCAL / "plan_work" / "public"), "--workers", str(WORKERS), "--base-url", BASE_URL,
                 "--model", MODEL_ALIAS]
        if PUBLIC_LIMIT:
            _argv += ["--limit", PUBLIC_LIMIT]
        _rc = submit.main(_argv, llm=LLM, cfg=PLAN_CONFIG, examples_path=EXAMPLES_PATH)
        if _rc:
            raise RuntimeError(f"public inference failed with exit code {_rc}")
        _lines = [json_mod.loads(l) for l in PUBLIC_OUT.read_text(encoding="utf-8").splitlines()]
        print(f"submit exit {_rc}; {len(_lines)} lines; types:", dict(Counter(l["type"] for l in _lines)))
        sync(force=True, message="plan public submission")
    return (PUBLIC_OUT,)


@app.cell
def _(DEV_SUMMARY, HOLDOUT_SUMMARY, PUBLIC_OUT, SERVER, mo, stop_server):
    stop_server(SERVER)
    _parts = [mo.md("## Results")]
    if DEV_SUMMARY is not None:
        from src.plan.run_identity import require_dev_validation as _require_validation

        _validation = DEV_SUMMARY.attrs["validation"]
        try:
            _require_validation(_validation["run_id"], _validation)
            _gate = "PASS"
        except RuntimeError:
            _gate = "FAIL"
        _parts += [mo.md(f"**DEV** (complete preparation and records, precision ≥ 0.9 → {_gate})"), DEV_SUMMARY]
    if HOLDOUT_SUMMARY is not None:
        _parts += [mo.md("**HOLDOUT (aggregate)**"), HOLDOUT_SUMMARY]
    if PUBLIC_OUT.exists():
        _parts.append(mo.md(f"**Public submission:** `{PUBLIC_OUT}` (also on the Hub repo under `public/`)"))
    mo.vstack(_parts)
    return


if __name__ == "__main__":
    app.run()
