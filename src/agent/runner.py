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

from src.agent.canonical import RELIABLE
from src.agent.data_layer import load_meta, schema_profile
from src.agent.grounding import Grounder
from src.agent.llm import LLMClient
from src.agent.loop import AgentConfig, run_episode, system_prompt, user_prompt
from src.agent.metadata import EntityLinks, render_link
from src.agent.sandbox import Sandbox
from src.evaluator import score_single_prediction
from src.normalizer.fuzzy_normalizer import LogisticCalibrator
from src.normalizer.vn_text import strip_accents


def read_jsonl(path: Path) -> List[Dict]:
    if not Path(path).exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # last line cut by a session timeout; that question is simply re-run
    return out


def same_answer(a: Optional[Dict], b: Optional[Dict]) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return score_single_prediction(a, {**b, "alias": []}) == 1


def _quoted(code: str, name: str) -> bool:
    return f'"{name}"' in code or f"'{name}'" in code


def data_quality_features(meta: Dict, episode: Dict) -> Dict:
    """Signals that the executed code bypassed the canonical columns or the row flags."""
    code = "\n".join(
        s["parsed"].get("code", "")
        for s in episode["steps"]
        if s.get("parsed", {}).get("action") in ("run_sql", "run_python")
    )
    raw_used, flags_ignored, unreliable = [], [], []
    for t in meta["tables"]:
        q = t.get("quality") or {}
        if not q or t["name"] not in code:
            continue
        for raw, info in q.get("columns", {}).items():
            if _quoted(code, raw):
                raw_used.append(raw)
            if _quoted(code, info["canonical"]) and info["coverage"] < RELIABLE:
                unreliable.append(info["canonical"])
        for c, info in (q.get("order_dates") or {}).items():
            if _quoted(code, c):
                raw_used.append(c)
        if (q.get("row_kinds") and "_row_kind" not in code) or (q.get("dup_rows") and "_dup" not in code):
            flags_ignored.append(t["name"])
    return {"raw_messy_used": raw_used, "flags_ignored": flags_ignored, "unreliable_used": unreliable}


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
        metadata_dir: Optional[Path] = None,
    ):
        self.split_dir = Path(split_dir)
        self.db_paths = db_paths
        self.llm = llm
        self.rulebook = (self.split_dir / "rulebook.md").read_text(encoding="utf-8")
        self.prompt_dir = Path(prompt_dir)
        self.prompt_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_dir = Path(metadata_dir) if metadata_dir else None
        self._grounders: Dict[str, Grounder] = {}
        self._metas: Dict[str, Dict] = {}
        self._business_meta: Dict[str, Optional[Dict]] = {}
        self._links: Dict[str, EntityLinks] = {}
        self._lock = threading.Lock()

    def readme(self, biz: str) -> str:
        p = self.split_dir / "data" / biz / "README.md"
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def grounder(self, biz: str) -> Grounder:
        with self._lock:
            if biz not in self._grounders:
                self._grounders[biz] = Grounder.from_db(self.db_paths[biz])
            return self._grounders[biz]

    def meta(self, biz: str) -> Dict:
        with self._lock:
            if biz not in self._metas:
                self._metas[biz] = load_meta(self.db_paths[biz])
            return self._metas[biz]

    def business_metadata(self, biz: str) -> Optional[Dict]:
        """Record written by metadata.build_metadata, or None when it was not built."""
        with self._lock:
            if biz not in self._business_meta:
                p = self.metadata_dir / f"{biz}.json" if self.metadata_dir else None
                rec = json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None
                rec = None if rec and rec.get("error") else rec
                self._business_meta[biz] = rec
                self._links[biz] = EntityLinks(rec["entities"] if rec else [])
            return self._business_meta[biz]

    def system(self, cfg: AgentConfig, biz: str) -> Dict[str, str]:
        rec = self.business_metadata(biz) if cfg.metadata else None
        text = system_prompt(
            cfg,
            self.rulebook,
            biz,
            self.readme(biz),
            schema_profile(self.db_paths[biz]),
            metadata_card=rec["card"] if rec else "",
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
        texts = {
            "raw": [q["question"]],
            "normalized": [normalized or q["question"]],
            "both": [q["question"], normalized or q["question"]],
        }[cfg.question_mode]
        entities: List[Dict] = []
        if cfg.grounding:
            entities = self.grounder(biz).find(texts)
        links: List[Dict] = []
        if cfg.metadata and self.business_metadata(biz):
            links = self._links[biz].annotate(texts, entities)
        system = self.system(cfg, biz)
        user = user_prompt(cfg, q, normalized, entities, [render_link(link) for link in links])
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
            "zero_answer": bool(
                main["answer"]
                and main["answer"]["type"] in ("number", "percent")
                and main["answer"]["answer"] == 0
            ),
            **data_quality_features(self.meta(biz), main),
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
            "links": [link["name"] for link in links],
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
    on_progress: Optional[Callable[[], None]] = None,
    progress_every: int = 50,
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
            if on_progress and (k % progress_every == 0 or k == len(todo)):
                on_progress()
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
    "raw_messy": False,
    "flags_ignored": False,
    "zero": False,
}


def gate(rec: Dict, rules: Dict) -> Dict:
    """Submission line for a record under the given abstain rules (hand rules or a fitted calibrator)."""
    f, pred = rec["features"], rec["prediction"]
    if "calibrator" in rules:
        cal = rules["calibrator"]
        abstain = (
            pred is None
            or f["exec_failure"]
            or f["invalid"]
            or LogisticCalibrator(cal["weights"]).predict(calib_features(rec)) < cal["threshold"]
        )
        return {"id": rec["id"], "type": "abstain"} if abstain else {"id": rec["id"], **pred}
    abstain = (
        pred is None
        or (rules.get("exec") and f["exec_failure"])
        or (rules.get("invalid") and f["invalid"])
        or (rules.get("empty") and f["empty_result"])
        or (rules.get("disagree") and f.get("disagree"))
        or (f["enc_min_conf"] < rules.get("enc_conf", 0.0))
        or (rules.get("raw_messy") and (f.get("raw_messy_used") or f.get("unreliable_used")))
        or (rules.get("flags_ignored") and f.get("flags_ignored"))
        or (rules.get("zero") and f.get("zero_answer"))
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
    for empty, disagree, conf, raw, flags, zero in itertools.product(
        [False, True], [False, True] if has_disagree else [False], confs,
        [False, True], [False, True], [False, True],
    ):
        grid.append(
            {
                "exec": True,
                "invalid": True,
                "empty": empty,
                "disagree": disagree,
                "enc_conf": conf,
                "raw_messy": raw,
                "flags_ignored": flags,
                "zero": zero,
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


ANSWER_TYPES = ["number", "percent", "string", "date", "boolean", "list", "table", "unanswerable"]
CATEGORY_NAMES = [name for name, _ in _CATEGORIES] + ["other"]


def calib_features(rec: Dict) -> List[float]:
    """Features of one record for the learned abstain gate; the first entry is the bias."""
    f, s0 = rec["features"], rec["samples"][0]
    pred = rec["prediction"] or {}
    tool_errors = sum(1 for s in s0["steps"] if s.get("observation") and not s["observation"]["ok"])
    x = [
        1.0,
        float(bool(f.get("disagree"))),
        float(f.get("enc_min_conf", 1.0)),
        float(bool(f.get("zero_answer"))),
        float(bool(f.get("raw_messy_used"))),
        float(bool(f.get("flags_ignored"))),
        float(bool(f.get("unreliable_used"))),
        float(bool(f.get("empty_result"))),
        float(s0["n_turns"]),
        float(tool_errors),
        min(float(s0.get("completion_tokens") or 0), 4000.0) / 1000.0,
        float(bool(s0.get("snaps"))),
    ]
    x += [float(pred.get("type") == t) for t in ANSWER_TYPES]
    x += [float(rec.get("category") == c) for c in CATEGORY_NAMES]
    return x


def _calib_rows(records: List[Dict]) -> List[Dict]:
    return [r for r in records if "gold" in r and r["prediction"] is not None
            and not r["features"]["exec_failure"] and not r["features"]["invalid"]]


def fit_calibrator(records: List[Dict], thresholds=(0.3, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)) -> Dict:
    """Logistic P(correct) gate. The threshold is picked on leave-one-business-out predictions."""
    rows = _calib_rows(records)
    if len({r["correct"] == 1 for r in rows}) < 2:
        return {"calibrator": {"weights": [-50.0] + [0.0] * (len(calib_features(rows[0])) - 1) if rows else [-50.0],
                               "threshold": 0.5}, "note": "degenerate: all answers right or all wrong"}
    oof: List[tuple] = []
    for b in sorted({r["business_id"] for r in rows}):
        train = [r for r in rows if r["business_id"] != b]
        if len({r["correct"] == 1 for r in train}) < 2:
            continue
        model = LogisticCalibrator.fit([calib_features(r) for r in train], [r["correct"] == 1 for r in train], error_weight=1.0)
        oof += [(model.predict(calib_features(r)), r["correct"]) for r in rows if r["business_id"] == b]
    n_all = len([r for r in records if "gold" in r])

    def pa(t):
        return sum(c for p, c in oof if p >= t) / max(n_all, 1)

    best_t = max(thresholds, key=pa) if oof else 0.5
    model = LogisticCalibrator.fit([calib_features(r) for r in rows], [r["correct"] == 1 for r in rows], error_weight=1.0)
    return {"calibrator": {"weights": model.weights, "threshold": best_t}, "oof_pa": pa(best_t),
            "oof_pa_by_threshold": {t: round(pa(t), 4) for t in thresholds}}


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
