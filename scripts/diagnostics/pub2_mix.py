import json, sys
sys.path.insert(0, ".")
import pandas as pd
from src.agent.runner import read_jsonl, gate

S = json.loads(open("submissions/baseline_data_preparation/submission_info.json").read())
G = S["gate"]
dev = read_jsonl("outputs/molab_runs/agent/base/dev/base.jsonl")
pub = read_jsonl("outputs/molab_runs/agent/base/public.jsonl")

def answered(recs):
    return [r for r in recs if gate(r, G)["type"] != "abstain"]

D = pd.DataFrame([{"cat": r["category"], "type": r["prediction"]["type"], "ok": r["correct"] == 1, "biz": r["business_id"]} for r in answered(dev)])
P = pd.DataFrame([{"cat": r["category"], "type": r["prediction"]["type"], "biz": r["business_id"]} for r in answered(pub)])
for key in ("cat", "type"):
    prec = D.groupby(key).ok.mean()
    mix = pd.concat([D[key].value_counts(normalize=True).rename("dev_share"), P[key].value_counts(normalize=True).rename("public_share"),
                     prec.rename("dev_precision")], axis=1).round(3)
    print(mix.to_string())
    expected = (P[key].map(prec).fillna(D.ok.mean())).mean()
    print(f"-> public precision expected from DEV per-{key} precision: {expected:.3f}  (actual 0.562, DEV overall {D.ok.mean():.3f})\n")
print("DEV per-business precision (answered):")
print(D.groupby("biz").ok.agg(["size", "mean"]).round(2).to_string())
