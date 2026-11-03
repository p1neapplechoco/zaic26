import re, sys, json
sys.path.insert(0, ".")
import pandas as pd
from src.agent.runner import read_jsonl, gate
from src.normalizer.vn_text import strip_accents

G = json.loads(open("submissions/baseline_data_preparation/submission_info.json").read())["gate"]

def last_code(r):
    c = [s["parsed"].get("code", "") for s in r["samples"][0]["steps"] if s.get("parsed", {}).get("action") in ("run_sql", "run_python")]
    return re.sub(r"\s+", " ", (c[-1] if c else "").lower())

def is_order_count(q):
    t = strip_accents(q).lower()
    return bool(re.search(r"(bao nhieu|may|bnhiu|so) (don|dh)|don (bi )?huy|ti le|ty le", t)) and "khach" not in t

rows = []
for split, path in [("dev", "outputs/molab_runs/agent/base/dev/base.jsonl"), ("public", "outputs/molab_runs/agent/base/public.jsonl")]:
    for r in read_jsonl(path):
        if not is_order_count(r["question_normalized"] or r["question"]):
            continue
        c = last_code(r)
        rows.append({"split": split, "line_count": "count(*)" in c and "distinct" not in c and "group by" not in c,
                     "order_view_like": "distinct" in c or "group by" in c, "answered": gate(r, G)["type"] != "abstain",
                     "ok": r.get("correct")})
df = pd.DataFrame(rows)
print(df.groupby("split")[["line_count", "order_view_like", "answered"]].mean().round(3).to_string())
d = df[df.split == "dev"]
print("\nDEV precision for order-count questions, by SQL style:")
print(d.groupby("line_count").ok.agg(n="size", precision=lambda s: (s == 1).mean()).round(3).to_string())
