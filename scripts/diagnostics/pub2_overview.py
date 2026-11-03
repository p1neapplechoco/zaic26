import json, sys, collections
sys.path.insert(0, ".")
import pandas as pd
from pathlib import Path
from src.agent.runner import read_jsonl, gate, calib_features
from src.normalizer.fuzzy_normalizer import LogisticCalibrator

R = Path("outputs/molab_runs")
pub = read_jsonl(R / "agent/base/public.jsonl")
dev = read_jsonl(R / "agent/base/dev/base.jsonl")
S = Path("submissions/baseline_data_preparation")
info = json.loads((S / "submission_info.json").read_text())
G = info["gate"]
sub = [json.loads(l) for l in open(S / "public_submission.jsonl")]
ans = [s for s in sub if s["type"] != "abstain"]
c = (len(ans) + 69) / 2
print(f"answered {len(ans)}  => correct {c:.0f}, wrong {len(ans) - c:.0f}, precision {c / len(ans):.3f}")

def frame(recs):
    cal = LogisticCalibrator(G["calibrator"]["weights"])
    rows = []
    for r in recs:
        g = gate(r, G)
        f = r["features"]
        rows.append({"biz": r["business_id"], "status": r["status"], "type": (r["prediction"] or {}).get("type"),
                     "answered": g["type"] != "abstain", "p": cal.predict(calib_features(r)) if r["prediction"] else 0,
                     "disagree": bool(f.get("disagree")), "zero": bool(f.get("zero_answer")),
                     "raw_messy": bool(f.get("raw_messy_used")), "flags_ignored": bool(f.get("flags_ignored")),
                     "turns": r["samples"][0]["n_turns"], "category": r["category"], "correct": r.get("correct")})
    return pd.DataFrame(rows)

P, D = frame(pub), frame(dev)
pd.set_option("display.width", 200)
for name, df in [("DEV", D), ("PUBLIC", P)]:
    print(f"\n== {name}: n={len(df)} answered={df.answered.mean():.3f} mean p={df.p.mean():.3f}")
    print(" status:", df.status.value_counts().to_dict())
    print(" flags among all:", {k: round(df[k].mean(), 3) for k in ["disagree", "zero", "raw_messy", "flags_ignored"]},
          "turns", round(df.turns.mean(), 2))
    print(" predicted types:", df.type.value_counts(normalize=True).round(3).to_dict())
print("\nPUBLIC answered by business:")
print(P.groupby("biz").agg(n=("answered", "size"), answered=("answered", "mean"), p=("p", "mean"),
                           disagree=("disagree", "mean"), raw_messy=("raw_messy", "mean")).round(2).to_string())
print("\nDEV precision by p-bucket (calibration check):")
D2 = D[D.answered]
D2 = D2.assign(bucket=pd.cut(D2.p, [0, .6, .7, .8, .9, .95, 1.0]))
print(D2.groupby("bucket", observed=True).agg(n=("correct", "size"), precision=("correct", lambda s: (s == 1).mean())).to_string())
P.to_pickle("outputs/diag/pub_frame.pkl")
