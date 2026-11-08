"""Oracle check: stored hand-written train plans -> semantic layer + engine -> train gold.

Usage: .venv/bin/python scripts/plan_oracle.py --out outputs/plan_oracle.json
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agent.data_layer import prepare_split  # noqa: E402
from src.evaluator import score_single_prediction  # noqa: E402
from src.plan.engine import evaluate  # noqa: E402
from src.plan.names import NameIndex  # noqa: E402
from src.plan.periods import load_calendar  # noqa: E402
from src.plan.schema import MVP_COMPARE, ENABLED_MEASURES  # noqa: E402
from src.plan.semantic import build_semantic  # noqa: E402

TRAIN = ROOT / "data" / "train"
CACHE = ROOT / "outputs" / "plan_cache" / "train"
BUCKETS = ("correct", "wrong", "error", "skipped")


def read_jsonl(path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def plan_parts(spec: dict) -> tuple[set, set]:
    """All measures and compare kinds in a plan, including list-of-plans items."""
    measures, kinds = set(), set()
    for s in spec.get("items") or []:
        m, k = plan_parts(s)
        measures |= m
        kinds |= k
    if other := (spec.get("compare") or {}).get("other"):
        m, k = plan_parts(other)
        measures |= m
        kinds |= k
    if spec.get("measure"):
        measures.add(spec["measure"])
    if (spec.get("compare") or {}).get("kind"):
        kinds.add(spec["compare"]["kind"])
    return measures, kinds


def plan_label(spec: dict) -> str:
    return spec.get("measure") or ("items" if spec.get("items") else spec.get("type", "?"))


def _is_mvp(spec: dict) -> bool:
    measures, kinds = plan_parts(spec)
    return measures <= ENABLED_MEASURES and kinds <= MVP_COMPARE


def oracle_rows(path) -> list[dict]:
    plans = read_jsonl(path)
    gold = {r["id"]: r for r in read_jsonl(TRAIN / "answers.jsonl")}
    bizs = sorted({p["business_id"] for p in plans if _is_mvp(p["spec"])})
    dbs = prepare_split(TRAIN, CACHE, bizs, workers=4) if bizs else {}
    cal = load_calendar(str(TRAIN / "calendar.csv"))
    sems: dict = {}
    for b in bizs:
        readme = (TRAIN / "data" / b / "README.md").read_text(encoding="utf-8")
        sem = build_semantic(b, dbs[b], readme, CACHE)
        sems[b] = (sem, NameIndex.from_semantic(sem))
    rows = []
    for p in plans:
        row = {"id": p["id"], "biz": p["business_id"], "measure": plan_label(p["spec"]), "status": "skipped",
               "reason": "", "pred": None, "gold": gold.get(p["id"])}
        rows.append(row)
        if not _is_mvp(p["spec"]):
            row["reason"] = "non-MVP measure or compare kind"
            continue
        sem, names = sems[p["business_id"]]
        if sem.status != "ok":
            row["reason"] = "norm_fail"
            continue
        if row["gold"] is None:
            row.update(status="error", reason="no gold answer for id")
            continue
        try:
            pred = evaluate(p["spec"], sem, names, p["as_of_date"], cal)
        except Exception as e:  # noqa: BLE001 - every failure is recorded with type and message
            row.update(status="error", reason=f"{type(e).__name__}: {e}")
            continue
        row["pred"] = pred
        if pred["type"] == "unsupported":
            row.update(status="error", reason=f"unsupported: {pred.get('reason', '')}")
        else:
            row["status"] = "correct" if score_single_prediction(pred, row["gold"]) == 1 else "wrong"
    return rows


def summarize_rows(rows: list[dict]) -> dict:
    s = {"n": len(rows), **{b: 0 for b in BUCKETS}, "unsupported": 0}
    for r in rows:
        s[r["status"]] += 1
        s["unsupported"] += (r["pred"] or {}).get("type") == "unsupported"
    return s


def per_measure(rows: list[dict]) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[r["measure"]].append(r)
    return {m: summarize_rows(rs) for m, rs in sorted(groups.items())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="outputs/plan_oracle.json")
    ap.add_argument("--plans", default=str(ROOT / "tests" / "fixtures" / "plan_oracle.jsonl"))
    args = ap.parse_args()
    rows = oracle_rows(args.plans)
    overall, by_measure = summarize_rows(rows), per_measure(rows)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"overall": overall, "per_measure": by_measure, "rows": rows}, ensure_ascii=False,
                              indent=1, default=str), encoding="utf-8")
    print(f"{'measure':<18}{'n':>5}{'correct':>9}{'wrong':>7}{'error':>7}{'skipped':>9}")
    for m, s in {**by_measure, "ALL": overall}.items():
        print(f"{m:<18}{s['n']:>5}{s['correct']:>9}{s['wrong']:>7}{s['error']:>7}{s['skipped']:>9}")
    attempted = overall["correct"] + overall["wrong"] + overall["error"]
    print(f"attempted={attempted} accuracy={overall['correct'] / attempted if attempted else 0:.4f} "
          f"unsupported={overall['unsupported']}")
    for r in rows:
        if r["status"] in ("wrong", "error"):
            print(r["status"].upper(), r["id"], r["measure"], r["reason"], "pred=", r["pred"], "gold=",
                  (r["gold"] or {}).get("answer"))


if __name__ == "__main__":
    main()
