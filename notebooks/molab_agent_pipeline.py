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
#     "sentencepiece",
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
    # DataMate agent pipeline: dev ablations + public-test submission (molab)

    Runs top to bottom with no interaction. Attach the **GPU** (notebook specs) before running.

    Environment variables (all optional except where noted). `GH_TOKEN` / `HF_TOKEN` can instead be pasted
    into the setup cell below.

    | var | default | use |
    |---|---|---|
    | `GH_TOKEN` | - | **required** if the repo is not already present: clones the private repo |
    | `HF_TOKEN` | - | **required** for the private encoder repo |
    | `MODEL_ID` | `google/gemma-4-12B-it` | fixed backbone |
    | `ENCODER_REPO` | `pineapplechoco/zaic26-encoder-normalizer` | fine-tuned normalizer |
    | `ARMS` | all | comma list of arms to run (see below) |
    | `DEV_LIMIT` | 0 (all) | max dev questions per business, for quick runs |
    | `WORKERS` | 32 | concurrent questions |
    | `RUN_PUBLIC` | 1 | also produce `results/public_submission.jsonl` |

    Every arm writes one JSONL record per question to `runs/dev/<arm>.jsonl` and skips IDs already there,
    so re-running the notebook resumes where it stopped.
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
        "sentencepiece": "sentencepiece",
        "huggingface_hub": "huggingface_hub",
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
        raise RuntimeError(
            f"still missing after install: {_still}; restart the kernel and re-run"
        )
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
            if (p / "src" / "agent" / "runner.py").exists():
                return p
        return None

    ROOT = _find_repo()
    if ROOT is None:
        ROOT = Path.home() / "zaic26"
        if not (ROOT / "src" / "agent").exists():
            _token = os.environ.get("GH_TOKEN", "")
            _url = (
                f"https://x-access-token:{_token}@{REPO_URL}"
                if _token
                else f"https://{REPO_URL}"
            )
            _res = subprocess.run(
                ["git", "clone", "--depth", "1", _url, str(ROOT)],
                capture_output=True,
                text=True,
            )
            if _res.returncode != 0:
                raise RuntimeError(
                    "git clone failed: " + _res.stderr.replace(_token or "\0", "***")
                )
    sys.path.insert(0, str(ROOT))
    # A stale `src` package from elsewhere would shadow the repo.
    for _name in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        del sys.modules[_name]
    import src

    assert Path(src.__file__).resolve().parent == (ROOT / "src").resolve(), src.__file__
    print("repo:", ROOT)
    return Path, ROOT, os, subprocess, sys


@app.cell
def _(Path, ROOT, os):
    MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-12B-it")
    ENCODER_REPO = os.environ.get(
        "ENCODER_REPO", "pineapplechoco/zaic26-encoder-normalizer"
    )
    ENCODER_DIR = ROOT / "outputs" / "encoder_normalizer"
    ALL_ARMS = [
        "base",
        "q_raw",
        "q_normalized",
        "thought",
        "full_thinking",
        "no_grounding",
    ]
    ARMS = [a for a in os.environ.get("ARMS", ",".join(ALL_ARMS)).split(",") if a]
    DEV_LIMIT = int(os.environ.get("DEV_LIMIT", "0"))
    WORKERS = int(os.environ.get("WORKERS", "32"))
    RUN_PUBLIC = os.environ.get("RUN_PUBLIC", "1") == "1"
    N_SAMPLES = 2
    VLLM_PORT = 8000
    MAX_MODEL_LEN = 65536

    DATA = ROOT / "data"
    WORK = ROOT / "runs"
    CACHE = WORK / "duckdb"
    URLS = {
        "train": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip",
        "public_test": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip",
    }
    WORK.mkdir(parents=True, exist_ok=True)
    Path(WORK / ".gitignore").write_text("*\n")
    return (
        ALL_ARMS,
        ARMS,
        CACHE,
        DATA,
        DEV_LIMIT,
        ENCODER_DIR,
        ENCODER_REPO,
        MAX_MODEL_LEN,
        MODEL_ID,
        N_SAMPLES,
        RUN_PUBLIC,
        URLS,
        VLLM_PORT,
        WORK,
        WORKERS,
    )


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
        found = next(DATA.rglob(f"{split}/questions.jsonl")).parent
        return found

    TRAIN_DIR = _ensure("train")
    PUBLIC_DIR = _ensure("public_test")
    print(TRAIN_DIR, PUBLIC_DIR)
    return PUBLIC_DIR, TRAIN_DIR


@app.cell
def _(ENCODER_DIR, ENCODER_REPO):
    import json as _json

    from src.agent.question_encoder import encode_questions, load_encoder

    encoder = load_encoder(str(ENCODER_DIR), ENCODER_REPO)
    _info_path = ENCODER_DIR / "training_info.json"
    ENCODER_INFO = _json.loads(_info_path.read_text()) if _info_path.exists() else {}
    print(
        "encoder:",
        (
            "loaded on " + encoder.device
            if encoder
            else "NOT AVAILABLE (raw questions only)"
        ),
    )
    return ENCODER_INFO, encode_questions, encoder


@app.cell
def _(DEV_LIMIT, ENCODER_INFO, PUBLIC_DIR, TRAIN_DIR):
    from src.agent.runner import read_jsonl

    # Dev = the 5 businesses the encoder never saw plus 5 messy ones (subtotals, duplicates, mixed dates,
    # fill-down, status relabelling). Encoder trained on the messy 5's questions: read ablation 1 per business.
    import os as _os

    _held_out = ENCODER_INFO.get("val_businesses") or [
        "biz_111",
        "biz_115",
        "biz_120",
        "biz_123",
        "biz_127",
    ]
    _messy = ["biz_104", "biz_105", "biz_116", "biz_117", "biz_122"]
    DEV_BIZ = [b for b in _os.environ.get("DEV_BIZ", ",".join(_held_out + _messy)).split(",") if b]
    _train_q = read_jsonl(TRAIN_DIR / "questions.jsonl")
    GOLD = {a["id"]: a for a in read_jsonl(TRAIN_DIR / "answers.jsonl")}
    DEV_Q = []
    for _b in DEV_BIZ:
        _qs = sorted(
            [q for q in _train_q if q["business_id"] == _b], key=lambda q: q["id"]
        )
        DEV_Q += _qs[:DEV_LIMIT] if DEV_LIMIT else _qs
    PUBLIC_Q = read_jsonl(PUBLIC_DIR / "questions.jsonl")
    print(f"dev: {len(DEV_Q)} questions from {DEV_BIZ}; public: {len(PUBLIC_Q)}")
    return DEV_BIZ, DEV_Q, GOLD, PUBLIC_Q


@app.cell
def _(CACHE, DEV_BIZ, PUBLIC_DIR, RUN_PUBLIC, TRAIN_DIR):
    import time as _time

    from src.agent.data_layer import prepare_split, schema_profile

    _t = _time.time()
    DEV_DBS = prepare_split(TRAIN_DIR, CACHE / "train", DEV_BIZ, workers=4)
    PUBLIC_DBS = (
        prepare_split(PUBLIC_DIR, CACHE / "public_test", workers=4)
        if RUN_PUBLIC
        else {}
    )
    for _p in [*DEV_DBS.values(), *PUBLIC_DBS.values()]:
        schema_profile(_p)
    print(f"DuckDB caches ready in {_time.time() - _t:.0f}s")
    return DEV_DBS, PUBLIC_DBS


@app.cell
def _(DEV_Q, PUBLIC_Q, WORK, encode_questions, encoder):
    import torch

    DEV_ENC = encode_questions(encoder, DEV_Q, WORK / "encoder_dev.json")
    PUBLIC_ENC = encode_questions(encoder, PUBLIC_Q, WORK / "encoder_public.json")
    _ms = [v["ms"] for v in DEV_ENC.values() if v.get("ms")]
    print(f"encoder: {sum(_ms) / max(len(_ms), 1):.1f} ms/question (batched)")
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return DEV_ENC, PUBLIC_ENC


@app.cell
def _(MAX_MODEL_LEN, MODEL_ID, Path, VLLM_PORT, WORK, os, subprocess, sys):
    import time
    import urllib.request as _req

    BASE_URL = f"http://localhost:{VLLM_PORT}/v1"

    def _healthy():
        try:
            return (
                _req.urlopen(f"http://localhost:{VLLM_PORT}/health", timeout=5).status
                == 200
            )
        except Exception:
            return False

    _log = WORK / "vllm.log"
    if not _healthy():
        # Run the CLI module with this interpreter; the `vllm` script may not be on PATH.
        _cmd = [
            sys.executable,
            "-m",
            "vllm.entrypoints.cli.main",
            "serve",
            MODEL_ID,
            "--served-model-name",
            "gemma",
            "--port",
            str(VLLM_PORT),
            "--max-model-len",
            str(MAX_MODEL_LEN),
            "--gpu-memory-utilization",
            "0.85",
            "--max-num-seqs",
            "64",
            "--enable-prefix-caching",
            "--reasoning-parser",
            "gemma4",
        ]
        _server_env = os.environ.copy()
        _server_env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"
        print("VLLM_USE_FLASHINFER_SAMPLER=0 " + " ".join(_cmd))
        VLLM_PROC = subprocess.Popen(
            _cmd,
            stdout=open(_log, "w"),
            stderr=subprocess.STDOUT,
            env=_server_env,
        )
        _t0 = time.time()
        while not _healthy():
            if VLLM_PROC.poll() is not None:
                print(_log.read_text(errors="replace"), flush=True)
                raise RuntimeError(
                    f"vLLM exited with code {VLLM_PROC.returncode}. "
                    f"Full startup log printed above and saved to {_log}."
                )
            if time.time() - _t0 > 2400:
                print(_log.read_text(errors="replace"), flush=True)
                VLLM_PROC.terminate()
                raise TimeoutError(
                    f"vLLM not healthy after 40 min. Full startup log saved to {_log}."
                )
            time.sleep(10)
        print(f"vLLM up in {time.time() - _t0:.0f}s")
    else:
        VLLM_PROC = None
        print("reusing running vLLM server")
    return BASE_URL, VLLM_PROC


@app.cell
def _(BASE_URL):
    from src.agent.llm import LLMClient

    llm = LLMClient(BASE_URL, "gemma")
    _r = llm.chat(
        [{"role": "user", "content": "Trả lời đúng một từ: thủ đô Việt Nam?"}],
        max_tokens=16,
    )
    print("smoke test:", _r["content"], f"({_r['latency_s']}s)")
    return (llm,)


@app.cell
def _(DEV_DBS, PUBLIC_DBS, PUBLIC_DIR, TRAIN_DIR, WORK, llm):
    from src.agent.loop import AgentConfig
    from src.agent.runner import Pipeline, run_arm

    DEV_PIPE = Pipeline(TRAIN_DIR, DEV_DBS, llm, WORK / "dev" / "prompts")
    PUBLIC_PIPE = (
        Pipeline(PUBLIC_DIR, PUBLIC_DBS, llm, WORK / "public" / "prompts")
        if PUBLIC_DBS
        else None
    )

    # One factor changed per arm relative to `base`.
    ARM_CONFIGS = {
        "base": AgentConfig(question_mode="both", thought_mode="off", grounding=True),
        "q_raw": AgentConfig(question_mode="raw"),
        "q_normalized": AgentConfig(question_mode="normalized"),
        "thought": AgentConfig(thought_mode="thought"),
        "full_thinking": AgentConfig(thought_mode="full"),
        "no_grounding": AgentConfig(grounding=False),
    }
    return ARM_CONFIGS, AgentConfig, DEV_PIPE, PUBLIC_PIPE, run_arm


@app.cell
def _(
    ARMS, ARM_CONFIGS, DEV_ENC, DEV_PIPE, DEV_Q, GOLD, N_SAMPLES, WORK, WORKERS, run_arm
):
    RESULTS = {}
    for _arm in ARMS:
        RESULTS[_arm] = run_arm(
            DEV_PIPE,
            _arm,
            ARM_CONFIGS[_arm],
            DEV_Q,
            DEV_ENC,
            WORK / "dev" / f"{_arm}.jsonl",
            gold=GOLD,
            n_samples=N_SAMPLES,
            workers=WORKERS,
        )
    return (RESULTS,)


@app.cell
def _(RESULTS, mo):
    import pandas as pd

    from src.agent.runner import DEFAULT_GATE, scored, summarize, tune_gate

    def _tokens(recs):
        return sum(r["samples"][0]["completion_tokens"] for r in recs) / max(
            len(recs), 1
        )

    _rows = []
    for _arm, _recs in RESULTS.items():
        _s = summarize(scored(_recs, DEFAULT_GATE)).iloc[0].to_dict()
        _t = tune_gate(_recs)
        _rows.append(
            {
                "arm": _arm,
                **_s,
                "tokens/q (sample 1)": _tokens(_recs),
                "PA tuned gate (in-sample)": _t["in_sample_pa"],
                "PA tuned gate (leave-one-biz-out)": _t["lobo_pa"],
                "tuned rules": str(_t["rules"]),
            }
        )
    ARM_TABLE = pd.DataFrame(_rows).set_index("arm")
    mo.vstack(
        [
            mo.md(
                "## Ablations 1-3: one factor per arm (default gate: abstain on exec failure / invalid / empty)\n"
                "`base` = raw+normalized question, thinking off, grounding on. "
                "`q_raw` / `q_normalized` = ablation 1; `thought` / `full_thinking` = ablation 2 (see latency); "
                "`no_grounding` = ablation 3. Leave-one-business-out PA is the honest estimate of the tuned gate."
            ),
            ARM_TABLE,
        ]
    )
    return DEFAULT_GATE, pd, scored, summarize, tune_gate


@app.cell
def _(DEFAULT_GATE, RESULTS, mo, pd, scored, summarize, tune_gate):
    _base = RESULTS.get("base") or next(iter(RESULTS.values()))
    _conf = tune_gate(_base)["rules"]["enc_conf"]
    _variants = {
        "exec/invalid only": {**DEFAULT_GATE, "empty": False},
        "+ empty result": DEFAULT_GATE,
        "+ two-sample disagreement": {**DEFAULT_GATE, "disagree": True},
        f"+ encoder confidence >= {_conf}": {
            **DEFAULT_GATE,
            "disagree": True,
            "enc_conf": _conf,
        },
    }
    _abl4 = pd.concat(
        {k: summarize(scored(_base, v)) for k, v in _variants.items()}
    ).droplevel(1)
    # One sample = the greedy first sample without the disagreement rule; same records, no extra calls.
    _abl5 = pd.concat(
        {
            "1 sample": summarize(scored(_base, {**DEFAULT_GATE, "disagree": False})),
            "2 samples (abstain on disagreement)": summarize(
                scored(_base, {**DEFAULT_GATE, "disagree": True})
            ),
        }
    ).droplevel(1)
    mo.vstack(
        [
            mo.md("## Ablation 4: abstain rules (on `base`)"),
            _abl4,
            mo.md("## Ablation 5: one vs two samples (on `base`)"),
            _abl5,
        ]
    )
    return


@app.cell
def _(RESULTS, mo, scored, summarize, tune_gate):
    _base = RESULTS.get("base") or next(iter(RESULTS.values()))
    BEST_GATE = tune_gate(_base)["rules"]
    _df = scored(_base, BEST_GATE)
    mo.vstack(
        [
            mo.md(f"## Breakdown of `base` with the tuned gate `{BEST_GATE}`"),
            mo.md("### by answer type"),
            summarize(_df, "answer_type"),
            mo.md("### by question category (keyword heuristic)"),
            summarize(_df, "category"),
            mo.md("### by business"),
            summarize(_df, "business_id"),
        ]
    )
    return (BEST_GATE,)


@app.cell
def _(RESULTS, mo, pd):
    _base = RESULTS.get("base") or next(iter(RESULTS.values()))
    _errors = [
        {
            "id": r["id"],
            "biz": r["business_id"],
            "question": r["question"],
            "normalized": r["question_normalized"],
            "status": r["status"],
            "pred": r["prediction"],
            "gold": {k: r["gold"][k] for k in ("type", "answer")},
            "turns": r["samples"][0]["n_turns"],
            "disagree": r["features"]["disagree"],
        }
        for r in _base
        if r.get("correct") == -1
    ]
    mo.vstack(
        [
            mo.md(
                f"## Wrong answers before gating (`base`): {len(_errors)} — full traces in `runs/dev/base.jsonl`"
            ),
            pd.DataFrame(_errors).head(50),
        ]
    )
    return


@app.cell
def _(
    ARM_CONFIGS,
    BEST_GATE,
    N_SAMPLES,
    PUBLIC_ENC,
    PUBLIC_PIPE,
    PUBLIC_Q,
    ROOT,
    WORK,
    WORKERS,
    run_arm,
):
    from src.agent.runner import write_submission

    if PUBLIC_PIPE is not None:
        _recs = run_arm(
            PUBLIC_PIPE,
            "public_base",
            ARM_CONFIGS["base"],
            PUBLIC_Q,
            PUBLIC_ENC,
            WORK / "public" / "base.jsonl",
            n_samples=N_SAMPLES,
            workers=WORKERS,
        )
        SUBMISSION = ROOT / "results" / "public_submission.jsonl"
        write_submission(_recs, BEST_GATE, PUBLIC_Q, SUBMISSION)
        _answered = sum(
            1 for line in SUBMISSION.read_text().splitlines() if '"abstain"' not in line
        )
        print(
            f"wrote {SUBMISSION}: {_answered}/{len(PUBLIC_Q)} answered, gate {BEST_GATE}"
        )
    return


@app.cell
def _(WORK):
    import shutil as _shutil

    _zip = _shutil.make_archive(str(WORK.parent / "runs_export"), "zip", WORK, ".")
    print("all logs packed for download:", _zip)
    return


if __name__ == "__main__":
    app.run()
