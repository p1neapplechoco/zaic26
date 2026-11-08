"""One question -> N seeded LLM samples (plan + bounded repair rounds) -> typed answer, in the old runner's record shape."""
import threading
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from src.agent.answers import coerce_answer
from src.agent.grounding import Grounder
from src.agent.runner import question_category
from src.plan import periods
from src.plan.compiler import ExecError, Unanswerable
from src.plan.engine import evaluate
from src.plan.examples import ExamplePool
from src.plan.names import NameIndex
from src.plan.prompt import build_messages, extract_plan, repair_message
from src.plan.rules import enabled_comparisons, enabled_measures
from src.plan.schema import validate
from src.plan.semantic import Semantic, load_semantic
from src.plan.vote import decide

REPAIRABLE = (ValueError, TypeError, KeyError, IndexError, ExecError)


@dataclass
class PlanConfig:
    n_samples: int = 3
    temperature: float = 0.6
    thinking: bool = True
    max_tokens: int = 4096
    max_repairs: int = 2
    n_examples: int = 2
    early_stop: bool = True


def _err(e: Exception) -> str:
    return str(e) if isinstance(e, (ValueError, ExecError)) and str(e) else f"{type(e).__name__}: {e}"


class PlanPipeline:
    def __init__(self, split_dir: Path, db_paths: dict, sem_dir: Path, llm, examples: ExamplePool, metadata_dir: Path | None = None):
        self.split_dir, self.db_paths, self.sem_dir = Path(split_dir), db_paths, Path(sem_dir)
        self.llm, self.examples = llm, examples
        self.metadata_dir = Path(metadata_dir) if metadata_dir else None
        self.rulebook = (self.split_dir / "rulebook.md").read_text(encoding="utf-8")
        # the shop's own data decides availability in the engine; the prompt shows every rulebook-enabled measure
        self.enabled = enabled_measures(self.rulebook)
        self.comparisons = enabled_comparisons(self.rulebook)
        self.cal = periods.load_calendar(str(self.split_dir / "calendar.csv"))
        self._sems: dict[str, tuple[Semantic, NameIndex]] = {}
        self._grounders: dict[str, Grounder] = {}
        self._lock = threading.Lock()

    def _sem_names(self, biz: str):
        with self._lock:
            if biz not in self._sems:
                sem = load_semantic(self.sem_dir, biz)
                self._sems[biz] = (sem, NameIndex.from_semantic(sem) if sem.status == "ok" else None)
            return self._sems[biz]

    def semantic(self, biz: str) -> Semantic:
        return self._sem_names(biz)[0]

    def candidates(self, q: dict) -> list[dict]:
        biz = q["business_id"]
        if biz not in self.db_paths:
            return []
        with self._lock:
            if biz not in self._grounders:
                self._grounders[biz] = Grounder.from_db(self.db_paths[biz])
            grounder = self._grounders[biz]
        return grounder.find([q["question"]])

    def run_sample(self, q: dict, i: int, cfg: PlanConfig, candidates: list[dict] | None = None) -> dict:
        seed = zlib.crc32(f"{q['id']}|{i}".encode())
        rec = {"i": i, "seed": seed, "status": "failed", "answer": None, "plans": [], "errors": [], "sql": [],
               "messages": [], "llm_time_s": 0.0, "completion_tokens": 0}
        sem, names = self._sem_names(q["business_id"])
        if sem.status != "ok":
            rec["errors"].append("norm_fail")
            return rec
        enabled = enabled_measures(self.rulebook, sem.profile)
        if not enabled:
            rec["status"] = "guarded"
            rec["errors"].append("rulebook_guard")
            return rec
        if candidates is None:
            candidates = self.candidates(q)
        examples = self.examples.pick(q["question"], q["business_id"], cfg.n_examples, enabled,
                                      candidates=candidates, comparisons=self.comparisons)
        messages = build_messages(q["question"], q["as_of_date"], sem, enabled, candidates, examples, self.comparisons)
        rec["messages"] = messages
        for attempt in range(cfg.max_repairs + 1):
            try:
                reply = self.llm.chat(messages, temperature=cfg.temperature, max_tokens=cfg.max_tokens,
                                      thinking=cfg.thinking, seed=seed)
            except Exception as e:
                rec["status"] = "llm_error"
                rec["errors"].append(f"{type(e).__name__}: {e}")
                return rec
            rec["llm_time_s"] = round(rec["llm_time_s"] + (reply.get("latency_s") or 0), 3)
            rec["completion_tokens"] += reply.get("completion_tokens") or 0
            content = reply["content"]
            plan, trace = None, []
            try:
                if reply.get("finish_reason") == "length":
                    raise ValueError("the reply was cut off at the token limit; answer with a shorter reasoning and one complete ```json block")
                plan = extract_plan(content)
                validate(plan, enabled, self.comparisons)
                # only the engine may answer unanswerable; the LLM's own claim is abstained on
                if plan["type"] in {"unsupported", "unanswerable"} \
                        or any(s["type"] == "unanswerable" for s in plan.get("items") or []):
                    rec["plans"].append(plan)
                    rec["status"] = "unsupported"
                    return rec
                try:
                    answer = evaluate(plan, sem, names, q["as_of_date"], self.cal, trace)
                except Unanswerable as e:
                    answer, err = coerce_answer("unanswerable", str(e))
                    if err:
                        raise ExecError(err)
                rec["sql"].extend(trace)
                rec["plans"].append(plan)
                rec["answer"], rec["status"] = answer, "answered"
                return rec
            except REPAIRABLE as e:
                rec["sql"].extend(trace)
                rec["plans"].append(plan)
                rec["errors"].append(_err(e))
                messages = messages + [{"role": "assistant", "content": content}, repair_message(rec["errors"][-1])]
                rec["messages"] = messages
        return rec

    def solve(self, q: dict, cfg: PlanConfig, enc: dict, n_samples: int, temperature2: float) -> dict:
        t0 = time.time()
        cands = self.candidates(q)
        samples = []
        for i in range(n_samples):
            samples.append(self.run_sample(q, i, cfg, cands))
            if cfg.early_stop and n_samples == 3 and len(samples) == 2:
                if decide(samples, self.semantic(q["business_id"]).status)[0] is not None:
                    break
        pred, reason = decide(samples, self.semantic(q["business_id"]).status)
        features = {
            "exec_failure": pred is None and reason in ("all_failed", "norm_fail"),
            "invalid": False,
            "empty_result": False,
            "disagree": reason == "no_agreement",
            "enc_min_conf": 1.0,
            "zero_answer": bool(pred and pred["type"] in ("number", "percent") and pred["answer"] == 0),
        }
        return {
            "id": q["id"],
            "business_id": q["business_id"],
            "as_of_date": q["as_of_date"],
            "question": q["question"],
            "question_normalized": None,
            "category": question_category(q["question"]),
            "encoder": {},
            "entities": cands,
            "links": [],
            "prediction": pred,
            "status": reason,
            "features": features,
            "samples": samples,
            "latency_s": round(time.time() - t0, 2),
        }
