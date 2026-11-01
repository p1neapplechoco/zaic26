"""Resumable runner, abstain gate, PA/coverage/precision reports and gate tuning."""

from __future__ import annotations

import hashlib
import itertools
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

import pandas as pd

from src.agent.data_layer import schema_profile
from src.agent.grounding import Grounder
from src.agent.llm import LLMClient
from src.agent.loop import AgentConfig, run_episode, system_prompt, user_prompt
from src.agent.sandbox import Sandbox
from src.evaluator import score_single_prediction
from src.vn_text import strip_accents


def read_jsonl(path: Path) -> List[Dict]:
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def same_answer(a: Optional[Dict], b: Optional[Dict]) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return score_single_prediction(a, {**b, "alias": []}) == 1


_CATEGORIES = [
    ("debt", ("no", "cong no", "tra no", "thu no", "mua chiu")),
    ("inventory", ("ton", "nhap", "kho", "han dung", "het han", "lo ")),
    ("ranking", ("nhat", "top", "xep hang", "cao nhat", "nhieu nhat")),
    ("change", ("so voi", "tang", "giam", "chenh")),
    ("ratio", ("%", "ti le", "ty le", "phan tram", "ti trong", "ty trong")),
    ("count", ("bao nhieu don", "may don", "so don", "so khach", "bao nhieu khach")),
    ("revenue", ("doanh thu", "ban duoc", "tien")),
]


def question_category(text: str) -> str:
    """Coarse keyword category (the data has no official question-type field)."""
    t = " " + strip_accents(text or "").lower() + " "
    for name, keys in _CATEGORIES:
        if any(f" {k}" in t for k in keys):
            return name
    return "other"


class Pipeline:
    """Per-split context (rulebook, README, profile, grounder, DuckDB path) shared by all arms."""

    def __init__(
        self,
        split_dir: Path,
        db_paths: Dict[str, Path],
        llm: LLMClient,
        prompt_dir: Path,
    ):
        self.split_dir = Path(split_dir)
        self.db_paths = db_paths
        self.llm = llm
        self.rulebook = (self.split_dir / "rulebook.md").read_text(encoding="utf-8")
        self.prompt_dir = Path(prompt_dir)
        self.prompt_dir.mkdir(parents=True, exist_ok=True)
        self._grounders: Dict[str, Grounder] = {}
        self._lock = threading.Lock()

    def readme(self, biz: str) -> str:
        p = self.split_dir / "data" / biz / "README.md"
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def grounder(self, biz: str) -> Grounder:
        with self._lock:
            if biz not in self._grounders:
                self._grounders[biz] = Grounder.from_db(self.db_paths[biz])
            return self._grounders[biz]

    def system(self, cfg: AgentConfig, biz: str) -> Dict[str, str]:
        text = system_prompt(
            cfg,
            self.rulebook,
            biz,
            self.readme(biz),
            schema_profile(self.db_paths[biz]),
        )
        sha = hashlib.sha1(text.encode()).hexdigest()[:16]
        path = self.prompt_dir / f"system_{sha}.txt"
        if not path.exists():
            path.write_text(text, encoding="utf-8")
        return {"text": text, "sha": sha}

    def solve(
        self, q: Dict, cfg: AgentConfig, enc: Dict, n_samples: int, temperature2: float
    ) -> Dict:
        t0 = time.time()
        biz = q["business_id"]
        normalized = enc.get("normalized")
        entities: List[Dict] = []
        if cfg.grounding:
            texts = {
                "raw": [q["question"]],
                "normalized": [normalized or q["question"]],
                "both": [q["question"], normalized or q["question"]],
            }[cfg.question_mode]
            entities = self.grounder(biz).find(texts)
        system = self.system(cfg, biz)
        user = user_prompt(cfg, q, normalized, entities)
        sandbox = Sandbox(self.db_paths[biz])
        samples = []
        for i in range(n_samples):
            temp = 0.0 if i == 0 else temperature2
            ep = run_episode(
                self.llm,
                sandbox,
                self.db_paths[biz],
                cfg,
                system["text"],
                user,
                temperature=temp,
                seed=1000 + i,
            )
            # The system prompt is stored once under prompts/; the record references it by hash.
            ep["messages"][0] = {
                "role": "system",
                "content_ref": f"system_{system['sha']}.txt",
            }
            if cfg.grounding and ep["answer"]:
                snaps = self._snap(ep["answer"], self.grounder(biz))
                if snaps:
                    ep["snaps"] = snaps
            ep["temperature"] = temp
            samples.append(ep)
        main = samples[0]
        features = {
            "exec_failure": main["status"]
            in ("exec_failure", "max_turns", "llm_error"),
            "invalid": main["status"] == "invalid_answer",
            "empty_result": main["empty_result"],
            "disagree": (
                (not same_answer(main["answer"], samples[1]["answer"]))
                if n_samples > 1
                else None
            ),
            "enc_min_conf": enc.get("min_conf", 1.0),
        }
        return {
            "id": q["id"],
            "business_id": biz,
            "as_of_date": q["as_of_date"],
            "question": q["question"],
            "question_normalized": normalized,
            "category": question_category(normalized or q["question"]),
            "encoder": enc,
            "entities": entities,
            "prediction": main["answer"],
            "status": main["status"],
            "features": features,
            "samples": samples,
            "latency_s": round(time.time() - t0, 2),
        }

    @staticmethod
    def _snap(answer: Dict, grounder: Grounder) -> List[str]:
        notes = []
        if answer["type"] == "string":
            answer["answer"], note = grounder.snap(answer["answer"])
            notes.append(note)
        elif answer["type"] == "list":
            for i, v in enumerate(answer["answer"]):
                answer["answer"][i], note = grounder.snap(v)
                notes.append(note)
        elif answer["type"] == "table":
            for row in answer["answer"]["rows"]:
                for i, v in enumerate(row):
                    row[i], note = grounder.snap(v)
                    notes.append(note)
        return [n for n in notes if n]


def run_arm(
    pipe: Pipeline,
    name: str,
    cfg: AgentConfig,
    questions: List[Dict],
    enc: Dict[str, Dict],
    out_path: Path,
    gold: Optional[Dict[str, Dict]] = None,
    n_samples: int = 2,
    temperature2: float = 0.7,
    workers: int = 16,
    log: Callable[[str], None] = print,
) -> List[Dict]:
    """Run every question not yet in out_path (resumable); one JSONL record per question."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in read_jsonl(out_path)}
    todo = [q for q in questions if q["id"] not in done]
    log(f"[{name}] {len(done)} done, {len(todo)} to run")
    lock = threading.Lock()
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool, open(
        out_path, "a", encoding="utf-8"
    ) as f:
        futures = {
            pool.submit(
                pipe.solve, q, cfg, enc.get(q["id"], {}), n_samples, temperature2
            ): q
            for q in todo
        }
        for k, fut in enumerate(as_completed(futures), 1):
            q = futures[fut]
            try:
                rec = fut.result()
            except Exception as e:
                log(f"[{name}] {q['id']} crashed: {type(e).__name__}: {e}")
                continue
            rec["arm"] = name
            rec["config"] = {
                **asdict(cfg),
                "n_samples": n_samples,
                "temperature2": temperature2,
            }
            if gold is not None and q["id"] in gold:
                rec["gold"] = gold[q["id"]]
                rec["correct"] = (
                    score_single_prediction(rec["prediction"], gold[q["id"]])
                    if rec["prediction"]
                    else 0
                )
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                f.flush()
            if k % 25 == 0 or k == len(todo):
                log(f"[{name}] {k}/{len(todo)}  {time.time() - t0:.0f}s")
    return read_jsonl(out_path)


# ---------------------------------------------------------------------------
# Abstain gate and metrics
# ---------------------------------------------------------------------------

DEFAULT_GATE = {
    "exec": True,
    "invalid": True,
    "empty": True,
    "disagree": False,
    "enc_conf": 0.0,
}


def gate(rec: Dict, rules: Dict) -> Dict:
    """Submission line for a record under the given abstain rules."""
    f, pred = rec["features"], rec["prediction"]
    abstain = (
        pred is None
        or (rules.get("exec") and f["exec_failure"])
        or (rules.get("invalid") and f["invalid"])
        or (rules.get("empty") and f["empty_result"])
        or (rules.get("disagree") and f.get("disagree"))
        or (f["enc_min_conf"] < rules.get("enc_conf", 0.0))
    )
    if abstain:
        return {"id": rec["id"], "type": "abstain"}
    return {"id": rec["id"], **pred}


def scored(records: Iterable[Dict], rules: Dict) -> pd.DataFrame:
    rows = []
    for r in records:
        if "gold" not in r:
            continue
        sub = gate(r, rules)
        rows.append(
            {
                "id": r["id"],
                "business_id": r["business_id"],
                "category": r["category"],
                "answer_type": r["gold"]["type"],
                "score": score_single_prediction(sub, r["gold"]),
                "answered": sub["type"] != "abstain",
                "latency_s": r["latency_s"],
            }
        )
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame, by: Optional[str] = None) -> pd.DataFrame:
    def agg(g: pd.DataFrame) -> pd.Series:
        answered = g[g["answered"]]
        return pd.Series(
            {
                "n": len(g),
                "PA": g["score"].mean(),
                "coverage": g["answered"].mean(),
                "precision": (
                    (answered["score"] == 1).mean() if len(answered) else float("nan")
                ),
                "correct": int((g["score"] == 1).sum()),
                "wrong": int((g["score"] == -1).sum()),
                "latency_s": g["latency_s"].mean(),
            }
        )

    if df.empty:
        return pd.DataFrame()
    if by is None:
        return agg(df).to_frame("all").T
    return (
        df.groupby(by)
        .apply(agg, include_groups=False)
        .sort_values("n", ascending=False)
    )


def gate_grid(has_disagree: bool) -> List[Dict]:
    confs = [0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99]
    grid = []
    for empty, disagree, conf in itertools.product(
        [False, True], [False, True] if has_disagree else [False], confs
    ):
        grid.append(
            {
                "exec": True,
                "invalid": True,
                "empty": empty,
                "disagree": disagree,
                "enc_conf": conf,
            }
        )
    return grid


def tune_gate(records: List[Dict]) -> Dict:
    """Best rules by PA on the given records, plus leave-one-business-out PA as an honest estimate."""
    records = [r for r in records if "gold" in r]
    has_dis = any(r["features"].get("disagree") is not None for r in records)
    grid = gate_grid(has_dis)

    def pa(recs, rules):
        df = scored(recs, rules)
        return df["score"].mean() if len(df) else 0.0

    best = max(grid, key=lambda g: pa(records, g))
    bizs = sorted({r["business_id"] for r in records})
    held_scores = []
    for b in bizs:
        train = [r for r in records if r["business_id"] != b]
        test = [r for r in records if r["business_id"] == b]
        rules = max(grid, key=lambda g: pa(train, g))
        held_scores += list(scored(test, rules)["score"])
    return {
        "rules": best,
        "in_sample_pa": pa(records, best),
        "lobo_pa": sum(held_scores) / len(held_scores) if held_scores else float("nan"),
    }


def write_submission(
    records: List[Dict], rules: Dict, questions: List[Dict], path: Path
) -> None:
    by_id = {r["id"]: r for r in records}
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for q in questions:
            line = (
                gate(by_id[q["id"]], rules)
                if q["id"] in by_id
                else {"id": q["id"], "type": "abstain"}
            )
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
