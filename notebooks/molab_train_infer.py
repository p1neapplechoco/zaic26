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
    # DataMate: train + evaluate + infer in one run (molab)

    Runs top to bottom with no interaction. Attach the **GPU** first. Every stage writes to `runs/` and is
    mirrored to a private Hugging Face repo, so after a session timeout just run the notebook again: finished
    stages are restored and skipped, unfinished ones resume.

    | stage | what | businesses |
    |---|---|---|
    | 1 encoder | fine-tune the question normalizer | SFT + CAL (never DEV) |
    | 1b metadata | per-business metadata (README + tables -> verified JSON), only if a submit arm uses it | DEV / CAL / public |
    | 2 base model | collect trajectories; ablation arms; calibration run | SFT / DEV / CAL |
    | 3 LoRA | fine-tune Gemma on its own correct trajectories, merge | SFT |
    | 4 LoRA model | calibration + dev run | CAL / DEV |
    | 5 gates | per (model, arm in `SUBMIT_ARMS`): hand rules and logistic gate fitted on CAL, scored on DEV | CAL -> DEV |
    | 6 public | best (model, arm, gate) on DEV answers the public test | public |

    Env overrides: `ARMS`, `SUBMIT_ARMS` (e.g. `full_thinking,full_thinking_meta`), `DEV_LIMIT`, `SFT_LIMIT`, `WORKERS`,
    `RUN_PUBLIC`, `SKIP_LORA`, `OUTPUT_REPO`, `DEV_BIZ`, `CAL_BIZ`.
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
        _token = os.environ.get("GH_TOKEN", "")
        if (ROOT / ".git").exists():
            # A clone left by an earlier session would otherwise run old code.
            _res = subprocess.run(["git", "-C", str(ROOT), "pull", "--ff-only"], capture_output=True, text=True)
            print("git pull:", (_res.stdout + _res.stderr).replace(_token or "\0", "***").strip()[-500:])
            if _res.returncode != 0:
                raise RuntimeError(f"git pull failed in {ROOT}; delete that folder and re-run")
        elif not (ROOT / "src" / "agent").exists():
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
    return Path, ROOT, os, subprocess, sys


@app.cell
def _(Path, ROOT, os):
    MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-12B-it")
    OUTPUT_REPO = os.environ.get("OUTPUT_REPO", "pineapplechoco/zaic26-molab-outputs")
    ALL_ARMS = ["base", "q_raw", "q_normalized", "thought", "full_thinking", "no_grounding"]
    ARMS = [a for a in os.environ.get("ARMS", ",".join(ALL_ARMS)).split(",") if a]
    SUBMIT_ARMS = [a for a in os.environ.get("SUBMIT_ARMS", "base,full_thinking").split(",") if a]
    DEV_LIMIT = int(os.environ.get("DEV_LIMIT", "0"))
    SFT_LIMIT = int(os.environ.get("SFT_LIMIT", "0"))
    WORKERS = int(os.environ.get("WORKERS", "32"))
    RUN_PUBLIC = os.environ.get("RUN_PUBLIC", "1") == "1"
    SKIP_LORA = os.environ.get("SKIP_LORA", "0") == "1"
    N_SAMPLES = 2
    # A second full-thinking sample added +0.004 DEV PA (logistic gate, leave-one-business-out) for 2x the time.
    ARM_SAMPLES = {a: 1 if a.startswith("full_thinking") else N_SAMPLES
                   for a in ALL_ARMS + ["meta", "full_thinking_meta", "full_thinking_meta2"]}
    SFT_TEMPERATURE = 0.8
    VLLM_PORT = 8000
    MAX_MODEL_LEN = 65536
    TEMPLATE_KWARGS = {"enable_thinking": False}
    LORA = {"epochs": 1, "lr": 1e-4, "rank": 16, "alpha": 32, "grad_accum": 8, "max_len": 24576}
    # Output/stage name of the fine-tune; v1 (`lora`) was trained with misaligned labels.
    LORA_NAME = "lora_v2"

    DATA = ROOT / "data"
    WORK = ROOT / "runs"  # mirrored to OUTPUT_REPO
    LOCAL = ROOT / "local"  # never uploaded: DuckDB caches, merged weights
    for _d in (WORK, LOCAL):
        _d.mkdir(parents=True, exist_ok=True)
    (ROOT / "local" / ".gitignore").write_text("*\n")
    (WORK / ".gitignore").write_text("*\n")
    URLS = {
        "train": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/train.zip",
        "public_test": "https://dl-challenge.zalo.ai/2026/datamate_dkewxftdzo/public_test.zip",
    }
    return (
        ARMS,
        ARM_SAMPLES,
        DATA,
        DEV_LIMIT,
        LOCAL,
        LORA,
        LORA_NAME,
        MAX_MODEL_LEN,
        MODEL_ID,
        N_SAMPLES,
        OUTPUT_REPO,
        RUN_PUBLIC,
        SFT_LIMIT,
        SFT_TEMPERATURE,
        SKIP_LORA,
        SUBMIT_ARMS,
        TEMPLATE_KWARGS,
        URLS,
        VLLM_PORT,
        WORK,
        WORKERS,
    )


@app.cell
def _(OUTPUT_REPO, WORK, os):
    import json
    import time as _time

    from huggingface_hub import HfApi, snapshot_download

    hf = HfApi(token=os.environ.get("HF_TOKEN") or None)
    hf.create_repo(OUTPUT_REPO, private=True, exist_ok=True, repo_type="model")
    if [f for f in hf.list_repo_files(OUTPUT_REPO) if f != ".gitattributes"]:
        snapshot_download(OUTPUT_REPO, local_dir=str(WORK), token=os.environ.get("HF_TOKEN") or None,
                          ignore_patterns=["holdout*.json*", "**/holdout*.json*"])
        print("restored previous progress from", OUTPUT_REPO)

    _STAGES = WORK / "stages.json"
    _last = {"t": 0.0}

    def sync(force: bool = False, message: str = "progress"):
        """Mirror runs/ to the Hub (at most every 5 min unless forced). Uploads only changed files."""
        if not force and _time.time() - _last["t"] < 300:
            return
        try:
            hf.upload_folder(repo_id=OUTPUT_REPO, folder_path=str(WORK), commit_message=message,
                             ignore_patterns=[".gitignore", "**/*.tmp*", "**/.cache/**",
                                              "holdout*.json*", "**/holdout*.json*"])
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

    print("stages done:", json.loads(_STAGES.read_text()) if _STAGES.exists() else {})
    return json, mark_done, stage_done, sync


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
def _(DEV_LIMIT, PUBLIC_DIR, SFT_LIMIT, TRAIN_DIR, json, os):
    import random

    from src.agent.runner import read_jsonl

    # Split by business, never by question. DEV: 5 + 5 messy; CAL fits the gates; SFT feeds encoder and LoRA.
    _all = sorted(p.name for p in (TRAIN_DIR / "data").iterdir() if p.is_dir())
    _dev_default = ["biz_111", "biz_115", "biz_120", "biz_123", "biz_127", "biz_104", "biz_105", "biz_116", "biz_117", "biz_122"]
    DEV_BIZ = [b for b in os.environ.get("DEV_BIZ", ",".join(_dev_default)).split(",") if b]
    _rest = [b for b in _all if b not in DEV_BIZ]
    random.Random(7).shuffle(_rest)
    CAL_BIZ = sorted([b for b in os.environ.get("CAL_BIZ", ",".join(_rest[:6])).split(",") if b])
    SFT_BIZ = sorted(b for b in _rest if b not in CAL_BIZ)

    _train_q = read_jsonl(TRAIN_DIR / "questions.jsonl")
    GOLD = {a["id"]: a for a in read_jsonl(TRAIN_DIR / "answers.jsonl")}

    def _questions(bizs, limit):
        out = []
        for b in bizs:
            qs = sorted((q for q in _train_q if q["business_id"] == b), key=lambda q: q["id"])
            out += qs[:limit] if limit else qs
        return out

    DEV_Q = _questions(DEV_BIZ, DEV_LIMIT)
    CAL_Q = _questions(CAL_BIZ, DEV_LIMIT)
    SFT_Q = _questions(SFT_BIZ, SFT_LIMIT)
    PUBLIC_Q = read_jsonl(PUBLIC_DIR / "questions.jsonl")
    print(json.dumps({"dev": [DEV_BIZ, len(DEV_Q)], "cal": [CAL_BIZ, len(CAL_Q)],
                      "sft": [SFT_BIZ, len(SFT_Q)], "public": len(PUBLIC_Q)}, ensure_ascii=False))
    return CAL_BIZ, CAL_Q, DEV_BIZ, DEV_Q, GOLD, PUBLIC_Q, SFT_BIZ, SFT_Q, read_jsonl


@app.cell
def _(LOCAL, PUBLIC_DIR, RUN_PUBLIC, TRAIN_DIR):
    import time as _t2

    from src.agent.data_layer import prepare_split, schema_profile

    _t = _t2.time()
    TRAIN_DBS = prepare_split(TRAIN_DIR, LOCAL / "duckdb" / "train", workers=4)
    PUBLIC_DBS = prepare_split(PUBLIC_DIR, LOCAL / "duckdb" / "public_test", workers=4) if RUN_PUBLIC else {}
    for _p in [*TRAIN_DBS.values(), *PUBLIC_DBS.values()]:
        schema_profile(_p)
    print(f"DuckDB caches ready in {_t2.time() - _t:.0f}s")
    return PUBLIC_DBS, TRAIN_DBS


@app.cell
def _(CAL_BIZ, DEV_BIZ, SFT_BIZ, TRAIN_DIR, WORK, json, mark_done, mo, stage_done, sync):
    # Stage 1: question normalizer trained on SFT + CAL businesses only, so DEV measures unseen businesses.
    import random as _rnd

    import torch

    from src.normalizer.encoder_normalizer import EncoderNormalizer, SHARED, collect_corpus, merge_sources
    from src.normalizer.vn_text import LabelSpace, LookupBaseline, make_pairs, score_normalization

    ENCODER_DIR = WORK / "encoder"
    if not stage_done("encoder"):
        _corpus_path = WORK / "encoder_corpus.json"
        if _corpus_path.exists():
            _corpus = json.loads(_corpus_path.read_text(encoding="utf-8"))
        else:
            _corpus = collect_corpus(TRAIN_DIR)
            _corpus_path.write_text(json.dumps(_corpus, ensure_ascii=False), encoding="utf-8")
            sync(force=True, message="encoder corpus")
        _train_biz = [b for b in SFT_BIZ + CAL_BIZ if b in _corpus]
        _train_pairs = make_pairs(merge_sources(_corpus, _train_biz + [SHARED]),
                                  {"question": 8, "answer": 4, "readme": 2, "table": 2, "rulebook": 2}, _rnd.Random(42))
        _val_pairs = make_pairs(merge_sources(_corpus, DEV_BIZ), {"question": 2, "answer": 1, "table": 1}, _rnd.Random(43))
        _space = LabelSpace.build(t for _, t in _train_pairs)
        _norm = EncoderNormalizer.from_base("FacebookAI/xlm-roberta-base", _space, max_len=128)
        print(f"encoder pairs: train {len(_train_pairs):,} val {len(_val_pairs):,} labels {len(_space.labels):,}")

        def _eval(n):
            pred, _ = n.predict_words([x for x, _ in _val_pairs])
            return score_normalization(pred, _val_pairs)

        _norm.train(_train_pairs, epochs=3, batch_size=64, lr=5e-5, seed=42, eval_fn=_eval)
        _norm.save(str(ENCODER_DIR))
        _info = {"base_model": "FacebookAI/xlm-roberta-base", "train_businesses": _train_biz, "val_businesses": DEV_BIZ,
                 "train_pairs": len(_train_pairs), "num_labels": len(_space.labels), "val_metrics": _eval(_norm),
                 "lookup_baseline": score_normalization(LookupBaseline(_train_pairs).predict_words([x for x, _ in _val_pairs]), _val_pairs)}
        (ENCODER_DIR / "training_info.json").write_text(json.dumps(_info, ensure_ascii=False, indent=1))
        del _norm
        torch.cuda.empty_cache()
        mark_done("encoder", _info["val_metrics"])
    _enc_info = json.loads((ENCODER_DIR / "training_info.json").read_text())
    mo.md(f"**Encoder** on unseen DEV businesses: `{_enc_info['val_metrics']}`; lookup baseline `{_enc_info['lookup_baseline']}`")
    return ENCODER_DIR, torch


@app.cell
def _(CAL_Q, DEV_Q, ENCODER_DIR, PUBLIC_Q, SFT_Q, WORK, torch):
    from src.agent.question_encoder import encode_questions, load_encoder

    _enc = load_encoder(str(ENCODER_DIR))
    _cache = WORK / "encoded_questions.json"
    ENC = encode_questions(_enc, SFT_Q + CAL_Q + DEV_Q, _cache)
    ENC.update(encode_questions(_enc, PUBLIC_Q, WORK / "encoded_public.json"))
    del _enc
    torch.cuda.empty_cache()
    print(f"encoded {len(ENC)} questions")
    return (ENC,)


@app.cell
def _(MAX_MODEL_LEN, VLLM_PORT, WORK, os, subprocess, sys):
    import signal
    import time as _t3
    import urllib.request as _req

    from src.agent.llm import LLMClient

    BASE_URL = f"http://localhost:{VLLM_PORT}/v1"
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

    def start_server(model_path: str, timeout: float = 600) -> LLMClient:
        """Serve one model as `gemma`; restarts only if a different model is running."""
        if _server["model"] == model_path and _healthy():
            return LLMClient(BASE_URL, "gemma", timeout=timeout)
        stop_server()
        cmd = [sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", model_path,
               "--served-model-name", "gemma", "--port", str(VLLM_PORT), "--max-model-len", str(MAX_MODEL_LEN),
               "--gpu-memory-utilization", "0.85", "--max-num-seqs", "64", "--enable-prefix-caching",
               "--reasoning-parser", "gemma4"]
        env = os.environ.copy()
        env["VLLM_USE_FLASHINFER_SAMPLER"] = "0"  # FlashInfer's sampler JIT fails on molab's CUDA headers
        log = WORK / "vllm.log"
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
        client = LLMClient(BASE_URL, "gemma", timeout=timeout)
        r = client.chat([{"role": "user", "content": "Trả lời đúng một từ: thủ đô Việt Nam?"}], max_tokens=16)
        print("smoke test:", r["content"])
        return client

    return start_server, stop_server


@app.cell
def _(PUBLIC_DBS, PUBLIC_DIR, TRAIN_DBS, TRAIN_DIR, WORK):
    from src.agent.loop import AgentConfig
    from src.agent.runner import Pipeline, run_arm

    ARM_CONFIGS = {
        "base": AgentConfig(question_mode="both", thought_mode="off", grounding=True),
        "q_raw": AgentConfig(question_mode="raw"),
        "q_normalized": AgentConfig(question_mode="normalized"),
        "thought": AgentConfig(thought_mode="thought"),
        "full_thinking": AgentConfig(thought_mode="full"),
        "no_grounding": AgentConfig(grounding=False),
        "meta": AgentConfig(metadata=True),
        "full_thinking_meta": AgentConfig(thought_mode="full", metadata=True),
        # Same config; run 5's `full_thinking_meta` ran with 23/30 cards missing, so its records are kept apart.
        "full_thinking_meta2": AgentConfig(thought_mode="full", metadata=True),
    }
    METADATA_DIR = WORK / "metadata"

    def make_pipes(llm):
        train_pipe = Pipeline(TRAIN_DIR, TRAIN_DBS, llm, WORK / "prompts", metadata_dir=METADATA_DIR / "train")
        public_pipe = (Pipeline(PUBLIC_DIR, PUBLIC_DBS, llm, WORK / "prompts", metadata_dir=METADATA_DIR / "public_test")
                       if PUBLIC_DBS else None)
        return train_pipe, public_pipe

    def cal_file(model, arm):
        return WORK / "agent" / model / ("cal.jsonl" if arm == "base" else f"cal_{arm}.jsonl")

    return ARM_CONFIGS, METADATA_DIR, cal_file, make_pipes, run_arm


@app.cell
def _(ARMS, ARM_CONFIGS, CAL_BIZ, DEV_BIZ, METADATA_DIR, MODEL_ID, PUBLIC_DBS, PUBLIC_DIR, SUBMIT_ARMS, TRAIN_DBS,
      TRAIN_DIR, WORKERS, json, mo, start_server, sync):
    # Stage 1b: business metadata, built once per business, before any arm that uses it. Failed cards are retried.
    import pandas as _pd

    from src.agent.metadata import build_split_metadata

    def _record(split, biz):
        p = METADATA_DIR / split / f"{biz}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    _needed = any(ARM_CONFIGS[a].metadata for a in [*ARMS, *SUBMIT_ARMS] if a in ARM_CONFIGS)
    _jobs = [("train", TRAIN_DIR, TRAIN_DBS, DEV_BIZ + CAL_BIZ), ("public_test", PUBLIC_DIR, PUBLIC_DBS, sorted(PUBLIC_DBS))]
    _todo = {s: [b for b in bizs if not (_record(s, b) and not _record(s, b)["error"])] for s, _, _, bizs in _jobs}
    if _needed and any(_todo.values()):
        _llm = start_server(MODEL_ID, timeout=1800)  # one long reply per business
        for _split, _dir, _dbs, _ in _jobs:
            if _todo[_split]:
                build_split_metadata(_dir, _dbs, _todo[_split], _llm, METADATA_DIR / _split, workers=min(WORKERS, 16))
        sync(force=True, message="business metadata")
    _rows = []
    for _split, _, _, _bizs in _jobs:
        for _b in _bizs:
            _r = _record(_split, _b)
            _rows.append({"split": _split, "business": _b, "built": bool(_r and not _r["error"]),
                          "industry": _r and _r["metadata"].get("industry"),
                          "thinking": _r and _r["replies"][-1].get("thinking"),
                          "checks_passed": _r and sum(c["passed"] for c in _r["checks"]), "checks": _r and len(_r["checks"]),
                          "rejected_refs": _r and len(_r["rejected_refs"]), "entity_links": _r and len(_r["entities"])})
    _df = _pd.DataFrame(_rows)
    _missing = _df[~_df.built].business.tolist() if _needed else []
    if _missing:
        print("no card for", _missing, "(see <biz>.failed.json); arms run without a card there, rerun to retry")
    METADATA_READY = True
    mo.vstack([mo.md("## Business metadata"), _df]) if _needed else mo.md("(no arm uses business metadata)")
    return (METADATA_READY,)


@app.cell
def _(ARMS, ARM_CONFIGS, ARM_SAMPLES, CAL_Q, DEV_Q, ENC, GOLD, METADATA_READY, MODEL_ID, N_SAMPLES, SFT_Q,
      SFT_TEMPERATURE, SUBMIT_ARMS, WORK, WORKERS, cal_file, make_pipes, mark_done, run_arm, stage_done, start_server,
      stop_server, sync):
    # Stage 2: base model. Most important runs first, in case the session ends early.
    assert METADATA_READY
    _runs = WORK / "agent" / "base"
    _kw = dict(gold=GOLD, workers=WORKERS, on_progress=sync)
    if not stage_done("base_runs"):
        _llm = start_server(MODEL_ID)
        _pipe, _ = make_pipes(_llm)
        run_arm(_pipe, "base", ARM_CONFIGS["base"], DEV_Q, ENC, _runs / "dev" / "base.jsonl", n_samples=N_SAMPLES, **_kw)
        run_arm(_pipe, "cal", ARM_CONFIGS["base"], CAL_Q, ENC, cal_file("base", "base"), n_samples=N_SAMPLES, **_kw)
        run_arm(_pipe, "sft_collect", ARM_CONFIGS["base"], SFT_Q, ENC, _runs / "sft_collect.jsonl",
                n_samples=2, temperature2=SFT_TEMPERATURE, **_kw)
        for _arm in [a for a in ARMS if a != "base"]:
            run_arm(_pipe, _arm, ARM_CONFIGS[_arm], DEV_Q, ENC, _runs / "dev" / f"{_arm}.jsonl",
                    n_samples=ARM_SAMPLES[_arm], **_kw)
        mark_done("base_runs")
    # Other submission candidates need DEV and CAL runs too, so their gate is fitted and scored like the base one.
    for _arm in [a for a in SUBMIT_ARMS if a != "base" and not stage_done(f"candidate_{a}")]:
        _llm = start_server(MODEL_ID)
        _pipe, _ = make_pipes(_llm)
        run_arm(_pipe, _arm, ARM_CONFIGS[_arm], DEV_Q, ENC, _runs / "dev" / f"{_arm}.jsonl",
                n_samples=ARM_SAMPLES[_arm], **_kw)
        run_arm(_pipe, f"cal_{_arm}", ARM_CONFIGS[_arm], CAL_Q, ENC, cal_file("base", _arm),
                n_samples=ARM_SAMPLES[_arm], **_kw)
        mark_done(f"candidate_{_arm}")
    stop_server()  # free the GPU for LoRA training
    BASE_DONE = True
    return (BASE_DONE,)


@app.cell
def _(BASE_DONE, GOLD, LOCAL, LORA, LORA_NAME, MODEL_ID, SKIP_LORA, TEMPLATE_KWARGS, WORK, json, mark_done,
      read_jsonl, stage_done, sync):
    # Stage 3: LoRA on the base model's own correct SFT-business trajectories (rejection sampling).
    from src.agent.sft import merge_lora, sft_examples, train_lora
    from src.evaluator import score_single_prediction as _score

    assert BASE_DONE
    MERGED_DIR = None
    if not SKIP_LORA:
        _recs = read_jsonl(WORK / "agent" / "base" / "sft_collect.jsonl")
        for _r in _recs:
            _r.setdefault("gold", GOLD.get(_r["id"]))
        _examples = sft_examples(_recs, WORK / "prompts", per_question=1)
        _n_ok = sum(any(s["answer"] and _score(s["answer"], r["gold"]) == 1 for s in r["samples"]) for r in _recs)
        print(f"SFT questions: {len(_recs)}; with >=1 correct sample: {_n_ok}; examples: {len(_examples)}")
        (WORK / "sft").mkdir(exist_ok=True)
        (WORK / "sft" / "examples.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in _examples))
        _adapter = train_lora(MODEL_ID, _examples, WORK / LORA_NAME, template_kwargs=TEMPLATE_KWARGS,
                              on_checkpoint=lambda: sync(force=True, message=f"{LORA_NAME} checkpoint"), **LORA)
        if not stage_done(f"{LORA_NAME}_trained"):
            mark_done(f"{LORA_NAME}_trained", json.loads((WORK / LORA_NAME / "train_info.json").read_text()))
        MERGED_DIR = merge_lora(MODEL_ID, _adapter, LOCAL / f"{LORA_NAME}_merged")
    return (MERGED_DIR,)


@app.cell
def _(CAL_Q, DEV_Q, ENC, GOLD, LORA_NAME, MERGED_DIR, N_SAMPLES, WORK, WORKERS, ARM_CONFIGS, cal_file, make_pipes,
      mark_done, run_arm, stage_done, start_server, sync):
    # Stage 4: fine-tuned model on CAL (gate fitting) and DEV (evaluation).
    if MERGED_DIR is not None and not stage_done(f"{LORA_NAME}_runs"):
        _llm = start_server(str(MERGED_DIR))
        _pipe, _ = make_pipes(_llm)
        _kw = dict(gold=GOLD, workers=WORKERS, on_progress=sync, n_samples=N_SAMPLES)
        run_arm(_pipe, f"{LORA_NAME}_base", ARM_CONFIGS["base"], DEV_Q, ENC,
                WORK / "agent" / LORA_NAME / "dev" / "base.jsonl", **_kw)
        run_arm(_pipe, f"{LORA_NAME}_cal", ARM_CONFIGS["base"], CAL_Q, ENC, cal_file(LORA_NAME, "base"), **_kw)
        mark_done(f"{LORA_NAME}_runs")
    LORA_DONE = True
    return (LORA_DONE,)


@app.cell
def _(ARM_SAMPLES, LORA_DONE, LORA_NAME, MERGED_DIR, SUBMIT_ARMS, WORK, cal_file, json, mo, read_jsonl):
    # Stage 5: gates fitted on CAL only, compared on DEV, for every (model, arm) submission candidate.
    import pandas as pd

    from src.agent.runner import DEFAULT_GATE, fit_calibrator, scored, summarize, tune_gate

    assert LORA_DONE
    RESULTS = {"base": {p.stem: read_jsonl(p) for p in sorted((WORK / "agent" / "base" / "dev").glob("*.jsonl"))}}
    _cands = [("base", a) for a in SUBMIT_ARMS]
    if MERGED_DIR is not None:
        RESULTS[LORA_NAME] = {"base": read_jsonl(WORK / "agent" / LORA_NAME / "dev" / "base.jsonl")}
        _cands.append((LORA_NAME, "base"))

    _rows, GATES = [], {}
    for _model, _arm in _cands:
        _dev = RESULTS[_model].get(_arm, [])
        _cal = read_jsonl(cal_file(_model, _arm))
        if not _dev or not _cal:
            print(f"skipping {_model}/{_arm}: {len(_dev)} DEV and {len(_cal)} CAL records")
            continue
        _key = f"{_model}/{_arm}"
        GATES[_key] = {"default": DEFAULT_GATE, "hand_rules_from_cal": tune_gate(_cal)["rules"],
                       "logistic_from_cal": fit_calibrator(_cal)}
        # Ungated CAL PA: every candidate's CAL run is recent, unlike some older DEV records.
        _cal_pa = sum(r.get("correct") or 0 for r in _cal) / len(_cal)
        for _gname, _rules in GATES[_key].items():
            _s = summarize(scored(_dev, _rules)).iloc[0].to_dict()
            _rows.append({"model": _model, "arm": _arm, "n_samples": ARM_SAMPLES[_arm], "gate": _gname, **_s,
                          "CAL_PA_ungated": _cal_pa})
    GATE_TABLE = pd.DataFrame(_rows)
    _best = GATE_TABLE.sort_values("PA", ascending=False).iloc[0]
    BEST = {"model": _best["model"], "arm": _best["arm"], "n_samples": int(_best["n_samples"]),
            "gate_name": _best["gate"], "gate": GATES[f"{_best['model']}/{_best['arm']}"][_best["gate"]],
            "dev_PA": float(_best["PA"])}
    (WORK / "reports").mkdir(exist_ok=True)
    (WORK / "reports" / "gates.json").write_text(json.dumps({"table": _rows, "best": BEST, "gates": GATES}, default=str, indent=1))
    mo.vstack([mo.md("## Models, thinking modes and gates: fitted on CAL businesses, scored on DEV"), GATE_TABLE,
               mo.md(f"**Selected:** model `{BEST['model']}`, arm `{BEST['arm']}` ({BEST['n_samples']} sample), "
                     f"gate `{BEST['gate_name']}`, DEV PA {BEST['dev_PA']:.4f} "
                     "(selection on DEV makes this slightly optimistic)")])
    return BEST, DEFAULT_GATE, RESULTS, pd, scored, summarize, tune_gate


@app.cell
def _(DEFAULT_GATE, RESULTS, mo, pd, scored, summarize, tune_gate):
    def _tokens(recs):
        return sum(r["samples"][0]["completion_tokens"] for r in recs) / max(len(recs), 1)

    _rows = []
    for _arm, _recs in RESULTS["base"].items():
        _s = summarize(scored(_recs, DEFAULT_GATE)).iloc[0].to_dict()
        _t = tune_gate(_recs)
        _rows.append({"arm": _arm, **_s, "tokens/q": _tokens(_recs), "PA tuned (in-sample)": _t["in_sample_pa"],
                      "PA tuned (leave-one-biz-out)": _t["lobo_pa"]})
    if LORA_NAME in RESULTS:
        _recs = RESULTS[LORA_NAME]["base"]
        _rows.append({"arm": "lora (fine-tuned)", **summarize(scored(_recs, DEFAULT_GATE)).iloc[0].to_dict(),
                      "tokens/q": _tokens(_recs)})
    _base = RESULTS["base"]["base"]
    _conf = tune_gate(_base)["rules"]["enc_conf"]
    _variants = {
        "exec/invalid only": {**DEFAULT_GATE, "empty": False},
        "+ empty result": DEFAULT_GATE,
        "+ data-quality flags": {**DEFAULT_GATE, "raw_messy": True, "flags_ignored": True, "zero": True},
        "+ two-sample disagreement": {**DEFAULT_GATE, "raw_messy": True, "flags_ignored": True, "zero": True, "disagree": True},
        f"+ encoder confidence >= {_conf}": {**DEFAULT_GATE, "raw_messy": True, "flags_ignored": True, "zero": True,
                                              "disagree": True, "enc_conf": _conf},
    }
    _abl4 = pd.concat({k: summarize(scored(_base, v)) for k, v in _variants.items()}).droplevel(1)
    _abl5 = pd.concat({
        "1 sample": summarize(scored(_base, DEFAULT_GATE)),
        "2 samples (abstain on disagreement)": summarize(scored(_base, {**DEFAULT_GATE, "disagree": True})),
    }).droplevel(1)
    mo.vstack([
        mo.md("## Ablations on DEV (base model unless noted)\n`q_raw`/`q_normalized` = 1, `thought`/`full_thinking` = 2, "
              "`no_grounding` = 3, LoRA row = fine-tuning. The encoder never saw DEV businesses."),
        pd.DataFrame(_rows).set_index("arm"),
        mo.md("## Ablation 4: abstain rules"), _abl4,
        mo.md("## Ablation 5: one vs two samples"), _abl5,
    ])
    return


@app.cell
def _(BEST, RESULTS, mo, scored, summarize):
    _recs = RESULTS[BEST["model"]][BEST["arm"]]
    _df = scored(_recs, BEST["gate"])
    _errors = [
        {"id": r["id"], "biz": r["business_id"], "question": r["question"], "pred": r["prediction"],
         "gold": {k: r["gold"][k] for k in ("type", "answer")}, "features": {k: v for k, v in r["features"].items() if v}}
        for r in _recs if r.get("correct") == -1
    ]
    mo.vstack([
        mo.md(f"## Selected setup on DEV: `{BEST['model']}` / `{BEST['arm']}` + `{BEST['gate_name']}`"),
        mo.md("### by business"), summarize(_df, "business_id"),
        mo.md("### by answer type"), summarize(_df, "answer_type"),
        mo.md("### by question category (keyword heuristic)"), summarize(_df, "category"),
        mo.md(f"### wrong answers before gating: {len(_errors)} (full traces in the run files)"),
        _errors[:40],
    ])
    return


@app.cell
def _(ARM_CONFIGS, BEST, ENC, MERGED_DIR, MODEL_ID, PUBLIC_Q, RUN_PUBLIC, WORK, WORKERS, json, make_pipes,
      mark_done, run_arm, start_server, stop_server, sync):
    # Stage 6: public test with the selected model, arm and gate.
    from src.agent.runner import write_submission

    if RUN_PUBLIC:
        _model_path = str(MERGED_DIR) if BEST["model"] == LORA_NAME else MODEL_ID
        _llm = start_server(_model_path)
        _, _pipe = make_pipes(_llm)
        _out = WORK / "agent" / BEST["model"] / ("public.jsonl" if BEST["arm"] == "base" else f"public_{BEST['arm']}.jsonl")
        _recs = run_arm(_pipe, f"public_{BEST['model']}_{BEST['arm']}", ARM_CONFIGS[BEST["arm"]], PUBLIC_Q, ENC, _out,
                        n_samples=BEST["n_samples"], workers=WORKERS, on_progress=sync)
        SUBMISSION = WORK / "results" / "public_submission.jsonl"
        write_submission(_recs, BEST["gate"], PUBLIC_Q, SUBMISSION)
        _answered = sum(1 for line in SUBMISSION.read_text().splitlines() if '"abstain"' not in line)
        (WORK / "results" / "submission_info.json").write_text(json.dumps({**BEST, "answered": _answered}, default=str, indent=1))
        mark_done("public", {"answered": _answered, "model": BEST["model"], "arm": BEST["arm"], "gate": BEST["gate_name"]})
        print(f"wrote {SUBMISSION}: {_answered}/{len(PUBLIC_Q)} answered")
    stop_server()
    sync(force=True, message="final")
    return


@app.cell
def _(LOCAL, MODEL_ID, ROOT, TRAIN_DIR, VLLM_PORT, WORK, WORKERS, json, os, start_server, stop_server, sync):
    # Structured-plan pipeline (src/plan), opt-in: RUN_PLAN=1. DEV and HOLDOUT, each printed as one aggregate row.
    if os.environ.get("RUN_PLAN") == "1":
        from src.plan.eval import run_split
        from src.plan.pipeline import PlanConfig

        _splits = json.loads((ROOT / "src" / "plan" / "splits.json").read_text())
        start_server(MODEL_ID)
        _kw = dict(base_url=f"http://localhost:{VLLM_PORT}/v1", model="gemma", cfg=PlanConfig(),
                   work_dir=LOCAL / "plan_work" / "train", workers=WORKERS)
        _dev = run_split(TRAIN_DIR, _splits["dev"], out_path=WORK / "plan" / "dev.jsonl", **_kw)
        print("PLAN DEV\n", _dev.to_string())
        _hold = run_split(TRAIN_DIR, _splits["holdout"], out_path=LOCAL / "plan" / "holdout.jsonl", **_kw)
        _hold = _hold.loc[["all"]]
        _hold.to_csv(WORK / "plan" / "holdout_summary.csv")
        print("PLAN HOLDOUT (aggregate)\n", _hold.to_string())
        stop_server()
        sync(force=True, message="plan run")
    return


if __name__ == "__main__":
    app.run()
