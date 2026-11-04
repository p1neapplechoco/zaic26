# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "vllm",
#     "openai",
#     "duckdb>=1.0.0",
#     "pandas>=2.2.0",
#     "openpyxl>=3.1.2",
#     "transformers",
#     "huggingface_hub",
#     "peft",
#     "accelerate",
# ]
# ///

import marimo

__generated_with = "0.17.0"
app = marimo.App(width="full")


@app.cell
def _():
    import marimo as mo

    mo.md(r"""
    # DataMate: LoRA v2 evaluation (molab)

    Evaluates the adapter trained by `molab_train_infer.py` (stage `lora_v2_trained`) and answers the public test
    with it. Attach the **GPU**, paste the tokens, run all. Uses the same Hugging Face repo as the main notebook, so
    it later reuses these runs (stage `lora_v2_runs`); rerunning after a timeout resumes where it stopped.

    | step | what |
    |---|---|
    | 1 | restore the adapter, encoded questions and existing DEV/CAL records from the repo |
    | 2 | merge base + adapter, serve with vLLM (thinking off, as trained) |
    | 3 | finish the DEV run, run CAL |
    | 4 | gates fitted on CAL, scored on DEV, next to base (thinking off) and full thinking |
    | 5 | public test with the best LoRA gate -> `runs/results/lora_v2/public_submission.jsonl` |

    Env overrides: `OUTPUT_REPO`, `MODEL_ID`, `LORA_NAME`, `WORKERS`, `RUN_PUBLIC`, `DEV_BIZ`, `CAL_BIZ`.
    """)
    return (mo,)


@app.cell
def _():
    import importlib.util as _ilu
    import shutil as _sh
    import subprocess as _sp
    import sys as _sys

    # import name -> pip name; installed into this kernel's interpreter before anything imports torch.
    _NEED = {
        "vllm": "vllm",
        "openai": "openai",
        "duckdb": "duckdb>=1.0.0",
        "pandas": "pandas>=2.2.0",
        "openpyxl": "openpyxl>=3.1.2",
        "transformers": "transformers",
        "huggingface_hub": "huggingface_hub",
        "peft": "peft",
        "accelerate": "accelerate",
    }
    _missing = [pkg for mod, pkg in _NEED.items() if _ilu.find_spec(mod) is None]
    if _missing:
        _uv = _sh.which("uv")
        _cmd = (
            [_uv, "pip", "install", "--python", _sys.executable, *_missing]
            if _uv
            else [_sys.executable, "-m", "pip", "install", *_missing]
        )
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
            if (p / "src" / "agent" / "sft.py").exists():
                return p
        return None

    ROOT = _find_repo()
    if ROOT is None:
        ROOT = Path.home() / "zaic26"
        if not (ROOT / "src" / "agent").exists():
            _token = os.environ.get("GH_TOKEN", "")
            _url = f"https://x-access-token:{_token}@{REPO_URL}" if _token else f"https://{REPO_URL}"
            _res = subprocess.run(["git", "clone", "--depth", "1", _url, str(ROOT)], capture_output=True, text=True)
            if _res.returncode != 0:
                raise RuntimeError("git clone failed: " + _res.stderr.replace(_token or "\0", "***"))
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
    import json
    import time as _time

    from huggingface_hub import HfApi, snapshot_download

    MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-12B-it")
    OUTPUT_REPO = os.environ.get("OUTPUT_REPO", "pineapplechoco/zaic26-molab-outputs")
    LORA_NAME = os.environ.get("LORA_NAME", "lora_v2")
    WORKERS = int(os.environ.get("WORKERS", "64"))
    RUN_PUBLIC = os.environ.get("RUN_PUBLIC", "1") == "1"
    N_SAMPLES = 2  # as in the main notebook, so the gate keeps the disagreement feature
    VLLM_PORT = 8000
    MAX_MODEL_LEN = 65536

    DATA = ROOT / "data"
    WORK = ROOT / "runs"  # mirrored to OUTPUT_REPO
    LOCAL = ROOT / "local"  # never uploaded: DuckDB caches, merged weights
    for _d in (WORK, LOCAL):
        _d.mkdir(parents=True, exist_ok=True)
    (LOCAL / ".gitignore").write_text("*\n")
    (WORK / ".gitignore").write_text("*\n")

    _token = os.environ.get("HF_TOKEN") or None
    hf = HfApi(token=_token)
    # Only what this evaluation reads; the rest of the repo (encoder, v1 LoRA, SFT data) stays remote.
    snapshot_download(OUTPUT_REPO, local_dir=str(WORK), token=_token, allow_patterns=[
        "stages.json", "encoded_questions.json", "encoded_public.json",
        f"{LORA_NAME}/adapter/*", f"{LORA_NAME}/train_info.json", f"agent/{LORA_NAME}/*",
        "agent/base/dev/base.jsonl", "agent/base/dev/full_thinking.jsonl",
        "agent/base/cal.jsonl", "agent/base/cal_full_thinking.jsonl",
    ])
    if not (WORK / LORA_NAME / "adapter" / "adapter_config.json").exists():
        raise FileNotFoundError(f"no {LORA_NAME}/adapter in {OUTPUT_REPO}; train it with molab_train_infer.py first")
    print("adapter:", json.loads((WORK / LORA_NAME / "train_info.json").read_text()))

    _STAGES = WORK / "stages.json"
    _last = {"t": 0.0}

    def sync(force: bool = False, message: str = "progress"):
        """Mirror runs/ to the Hub (at most every 5 min unless forced). Uploads only changed files."""
        if not force and _time.time() - _last["t"] < 300:
            return
        try:
            hf.upload_folder(repo_id=OUTPUT_REPO, folder_path=str(WORK), commit_message=message,
                             ignore_patterns=[".gitignore", "**/*.tmp*", "**/.cache/**"])
            _last["t"] = _time.time()
        except Exception as e:  # a failed upload must not kill a long run; the next sync retries
            print(f"sync failed ({type(e).__name__}: {e}); will retry")

    def stage_done(name: str) -> bool:
        return _STAGES.exists() and name in json.loads(_STAGES.read_text())

    def mark_done(name: str, info=None):
        stages = json.loads(_STAGES.read_text()) if _STAGES.exists() else {}
        stages[name] = info or True
        _STAGES.write_text(json.dumps(stages, indent=1, default=str))
        sync(force=True, message=f"stage {name} done")

    return (
        DATA,
        LOCAL,
        LORA_NAME,
        MAX_MODEL_LEN,
        MODEL_ID,
        N_SAMPLES,
        RUN_PUBLIC,
        VLLM_PORT,
        WORK,
        WORKERS,
        json,
        mark_done,
        stage_done,
        sync,
    )


@app.cell
def _(DATA, LOCAL, RUN_PUBLIC, WORK, json, os):
    import random
    import urllib.request
    import zipfile

    from src.agent.data_layer import prepare_split, schema_profile
    from src.agent.runner import read_jsonl

    _URLS = {
        "train": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip",
        "public_test": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip",
    }

    def _ensure(split):
        if (DATA / split / "questions.jsonl").exists():
            return DATA / split
        DATA.mkdir(parents=True, exist_ok=True)
        archive = DATA / f"{split}.zip"
        if not archive.exists():
            print("downloading", split)
            urllib.request.urlretrieve(_URLS[split], archive)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(DATA)
        return next(DATA.rglob(f"{split}/questions.jsonl")).parent

    TRAIN_DIR = _ensure("train")
    PUBLIC_DIR = _ensure("public_test")

    # Must match molab_train_infer.py: DEV list, CAL = first 6 of the seed-7 shuffle of the rest.
    _all = sorted(p.name for p in (TRAIN_DIR / "data").iterdir() if p.is_dir())
    _dev_default = ["biz_111", "biz_115", "biz_120", "biz_123", "biz_127", "biz_104", "biz_105", "biz_116", "biz_117", "biz_122"]
    _dev_biz = [b for b in os.environ.get("DEV_BIZ", ",".join(_dev_default)).split(",") if b]
    _rest = [b for b in _all if b not in _dev_biz]
    random.Random(7).shuffle(_rest)
    _cal_biz = sorted(b for b in os.environ.get("CAL_BIZ", ",".join(_rest[:6])).split(",") if b)

    _train_q = read_jsonl(TRAIN_DIR / "questions.jsonl")
    GOLD = {a["id"]: a for a in read_jsonl(TRAIN_DIR / "answers.jsonl")}
    DEV_Q = [q for b in _dev_biz for q in sorted((q for q in _train_q if q["business_id"] == b), key=lambda q: q["id"])]
    CAL_Q = [q for b in _cal_biz for q in sorted((q for q in _train_q if q["business_id"] == b), key=lambda q: q["id"])]
    PUBLIC_Q = read_jsonl(PUBLIC_DIR / "questions.jsonl")

    ENC = {}
    for _name in ("encoded_questions.json", "encoded_public.json"):
        ENC.update(json.loads((WORK / _name).read_text(encoding="utf-8")))
    _missing = [q["id"] for q in DEV_Q + CAL_Q + PUBLIC_Q if q["id"] not in ENC]
    assert not _missing, f"{len(_missing)} questions have no cached normalization (run the main notebook's encoder stage)"

    TRAIN_DBS = prepare_split(TRAIN_DIR, LOCAL / "duckdb" / "train", business_ids=_dev_biz + _cal_biz, workers=4)
    PUBLIC_DBS = prepare_split(PUBLIC_DIR, LOCAL / "duckdb" / "public_test", workers=4) if RUN_PUBLIC else {}
    for _p in [*TRAIN_DBS.values(), *PUBLIC_DBS.values()]:
        schema_profile(_p)
    print(json.dumps({"dev": [_dev_biz, len(DEV_Q)], "cal": [_cal_biz, len(CAL_Q)], "public": len(PUBLIC_Q)}))
    return CAL_Q, DEV_Q, ENC, GOLD, PUBLIC_DBS, PUBLIC_DIR, PUBLIC_Q, TRAIN_DBS, TRAIN_DIR, read_jsonl


@app.cell
def _(MAX_MODEL_LEN, VLLM_PORT, WORK, WORKERS, os, subprocess, sys):
    import signal
    import time as _t3
    import urllib.request as _req

    from src.agent.llm import LLMClient

    _BASE_URL = f"http://localhost:{VLLM_PORT}/v1"
    _server = {"proc": None, "model": None}

    def _healthy():
        try:
            return _req.urlopen(f"http://localhost:{VLLM_PORT}/health", timeout=5).status == 200
        except Exception:
            return False

    def stop_server():
        p = _server["proc"]
        if p is not None and p.poll() is None:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
            try:
                p.wait(timeout=120)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        _server.update(proc=None, model=None)
        _t0 = _t3.time()
        while _healthy() and _t3.time() - _t0 < 60:
            _t3.sleep(2)

    def start_server(model_path: str) -> LLMClient:
        """Serve one model as `gemma`; restarts only if a different model is running."""
        if _server["model"] == model_path and _healthy():
            return LLMClient(_BASE_URL, "gemma")
        stop_server()
        cmd = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", model_path,
               "--served-model-name", "gemma", "--port", str(VLLM_PORT), "--max-model-len", str(MAX_MODEL_LEN),
               "--gpu-memory-utilization", "0.85", "--max-num-seqs", str(max(64, 2 * WORKERS)),
               "--enable-prefix-caching", "--reasoning-parser", "gemma4"]
        env = os.environ.copy()
        env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"  # FlashInfer's sampler JIT fails on molab's CUDA headers
        log = WORK / "vllm_lora_eval.log"
        proc = subprocess.Popen(cmd, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=env, start_new_session=True)
        t0 = _t3.time()
        while not _healthy():
            if proc.poll() is not None:
                print(log.read_text(errors="replace"), flush=True)
                raise RuntimeError(f"vLLM exited with code {proc.returncode}; log above")
            if _t3.time() - t0 > 2400:
                proc.terminate()
                raise TimeoutError("vLLM not healthy after 40 min")
            _t3.sleep(10)
        _server.update(proc=proc, model=model_path)
        print(f"vLLM serving {model_path} ({_t3.time() - t0:.0f}s)")
        client = LLMClient(_BASE_URL, "gemma")
        r = client.chat([{"role": "user", "content": "Trả lời đúng một từ: thủ đô Việt Nam?"}], max_tokens=16)
        print("smoke test:", r["content"])
        return client

    return start_server, stop_server


@app.cell
def _(LOCAL, LORA_NAME, MODEL_ID, WORK):
    from src.agent.sft import merge_lora

    # Merged weights live in local/ only, so a fresh session merges again (needs the GPU before vLLM starts).
    MERGED_DIR = merge_lora(MODEL_ID, WORK / LORA_NAME / "adapter", LOCAL / f"{LORA_NAME}_merged")
    return (MERGED_DIR,)


@app.cell
def _(CAL_Q, DEV_Q, ENC, GOLD, LORA_NAME, MERGED_DIR, N_SAMPLES, TRAIN_DBS, TRAIN_DIR, WORK, WORKERS, mark_done,
      stage_done, start_server, sync):
    from src.agent.loop import AgentConfig
    from src.agent.runner import Pipeline, run_arm

    # Same config and file names as the main notebook's stage 4, which then skips these runs.
    CFG = AgentConfig(question_mode="both", thought_mode="off", grounding=True)
    if not stage_done(f"{LORA_NAME}_runs"):
        _llm = start_server(str(MERGED_DIR))
        _pipe = Pipeline(TRAIN_DIR, TRAIN_DBS, _llm, WORK / "prompts")
        _kw = dict(gold=GOLD, workers=WORKERS, on_progress=sync, n_samples=N_SAMPLES)
        run_arm(_pipe, f"{LORA_NAME}_base", CFG, DEV_Q, ENC, WORK / "agent" / LORA_NAME / "dev" / "base.jsonl", **_kw)
        run_arm(_pipe, f"{LORA_NAME}_cal", CFG, CAL_Q, ENC, WORK / "agent" / LORA_NAME / "cal.jsonl", **_kw)
        mark_done(f"{LORA_NAME}_runs")
    RUNS_DONE = True
    return CFG, Pipeline, RUNS_DONE, run_arm


@app.cell
def _(LORA_NAME, RUNS_DONE, WORK, json, mo, read_jsonl):
    import pandas as pd

    from src.agent.runner import DEFAULT_GATE, fit_calibrator, scored, summarize, tune_gate

    assert RUNS_DONE
    _setups = {
        "base / thinking off": ("agent/base/dev/base.jsonl", "agent/base/cal.jsonl"),
        "base / full thinking": ("agent/base/dev/full_thinking.jsonl", "agent/base/cal_full_thinking.jsonl"),
        f"{LORA_NAME} / thinking off": (f"agent/{LORA_NAME}/dev/base.jsonl", f"agent/{LORA_NAME}/cal.jsonl"),
    }
    _rows, _gates, _dev = [], {}, {}
    for _setup, (_dev_p, _cal_p) in _setups.items():
        _dev[_setup], _cal = read_jsonl(WORK / _dev_p), read_jsonl(WORK / _cal_p)
        if not _dev[_setup] or not _cal:
            print(f"skipping {_setup}: {len(_dev[_setup])} DEV / {len(_cal)} CAL records")
            continue
        _gates[_setup] = {"default": DEFAULT_GATE, "hand_rules_from_cal": tune_gate(_cal)["rules"],
                          "logistic_from_cal": fit_calibrator(_cal)}
        _llm_s = sum(r["samples"][0]["llm_time_s"] for r in _dev[_setup]) / len(_dev[_setup])
        for _gname, _rules in _gates[_setup].items():
            _s = summarize(scored(_dev[_setup], _rules)).iloc[0].to_dict()
            _rows.append({"setup": _setup, "gate": _gname, **_s, "llm_s_per_sample": _llm_s})
    COMPARE = pd.DataFrame(_rows)
    _lora_key = f"{LORA_NAME} / thinking off"
    _best = COMPARE[COMPARE.setup == _lora_key].sort_values("PA", ascending=False).iloc[0]
    LORA_GATE = {"gate_name": _best["gate"], "gate": _gates[_lora_key][_best["gate"]], "dev_PA": float(_best["PA"])}
    (WORK / "reports").mkdir(exist_ok=True)
    (WORK / "reports" / f"{LORA_NAME}_eval.json").write_text(
        json.dumps({"table": _rows, "lora_gate": LORA_GATE, "gates": _gates}, default=str, indent=1))
    mo.vstack([
        mo.md("## DEV, gates fitted on CAL (full-thinking DEV records predate the bare TYPE/VALUE parse fix)"),
        COMPARE,
        mo.md(f"**{LORA_NAME} gate for public:** `{LORA_GATE['gate_name']}`, DEV PA {LORA_GATE['dev_PA']:.4f}"),
        mo.md(f"### {LORA_NAME} on DEV by business"), summarize(scored(_dev[_lora_key], LORA_GATE["gate"]), "business_id"),
    ])
    return (LORA_GATE,)


@app.cell
def _(CFG, ENC, LORA_GATE, LORA_NAME, MERGED_DIR, N_SAMPLES, PUBLIC_DBS, PUBLIC_DIR, PUBLIC_Q, Pipeline, RUN_PUBLIC,
      WORK, WORKERS, json, mark_done, read_jsonl, run_arm, start_server, stop_server, sync):
    import time as _t4

    from src.agent.runner import write_submission

    if RUN_PUBLIC:
        _llm = start_server(str(MERGED_DIR))
        _pipe = Pipeline(PUBLIC_DIR, PUBLIC_DBS, _llm, WORK / "prompts")
        _out = WORK / "agent" / LORA_NAME / "public.jsonl"
        _before = len(read_jsonl(_out))
        _t0 = _t4.time()
        _recs = run_arm(_pipe, f"public_{LORA_NAME}_base", CFG, PUBLIC_Q, ENC, _out, n_samples=N_SAMPLES,
                        workers=WORKERS, on_progress=sync)
        _wall = _t4.time() - _t0
        _res = WORK / "results" / LORA_NAME
        write_submission(_recs, LORA_GATE["gate"], PUBLIC_Q, _res / "public_submission.jsonl")
        _answered = sum(1 for line in (_res / "public_submission.jsonl").read_text().splitlines() if '"abstain"' not in line)
        _info = {"model": LORA_NAME, "arm": "base", "n_samples": N_SAMPLES, **LORA_GATE, "answered": _answered,
                 "public_wall_s": round(_wall), "questions_run": len(PUBLIC_Q) - _before, "workers": WORKERS}
        (_res / "submission_info.json").write_text(json.dumps(_info, default=str, indent=1))
        mark_done(f"{LORA_NAME}_public", {k: _info[k] for k in ("answered", "gate_name", "public_wall_s", "questions_run")})
        print(f"wrote {_res / 'public_submission.jsonl'}: {_answered}/{len(PUBLIC_Q)} answered, "
              f"{len(PUBLIC_Q) - _before} questions in {_wall:.0f}s with {WORKERS} workers")
    stop_server()
    sync(force=True, message=f"{LORA_NAME} evaluation done")
    return


if __name__ == "__main__":
    app.run()
