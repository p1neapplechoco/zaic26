"""Build src/plan/examples.jsonl: stored oracle plans of DEV businesses joined with their train questions (MVP plans only)."""
import json
from pathlib import Path

from src.plan.examples import plan_measures
from src.plan.schema import ENABLED_MEASURES, PlanError, validate

ROOT = Path(__file__).resolve().parent.parent


def main():
    dev = set(json.loads((ROOT / "src/plan/splits.json").read_text(encoding="utf-8"))["dev"])
    qs = {}
    for line in (ROOT / "data/train/questions.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        qs[r["id"]] = r
    rows, seen = [], set()
    for line in (ROOT / "tests/fixtures/plan_oracle.jsonl").read_text(encoding="utf-8").splitlines():
        o = json.loads(line)
        q = qs.get(o["id"])
        if not q or q["business_id"] not in dev or o["spec"].get("type") == "unsupported":
            continue
        try:
            validate(o["spec"], ENABLED_MEASURES)
        except PlanError:
            continue
        if not plan_measures(o["spec"]) <= ENABLED_MEASURES or (q["business_id"], q["question"]) in seen:
            continue
        seen.add((q["business_id"], q["question"]))
        rows.append({"business_id": q["business_id"], "question": q["question"], "as_of_date": q["as_of_date"], "plan": o["spec"]})
    rows.sort(key=lambda r: (r["business_id"], r["question"]))
    out = ROOT / "src/plan/examples.jsonl"
    out.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} examples -> {out}")


if __name__ == "__main__":
    main()
