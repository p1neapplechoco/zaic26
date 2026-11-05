"""Run 5 (full_thinking_meta) vs run 3 (full_thinking): metadata build health, paired DEV/CAL, public agreement."""
import ast, json, sys
from collections import Counter
from pathlib import Path
import pandas as pd
sys.path.insert(0, ".")
from src.agent.runner import read_jsonl

R = Path("outputs/molab_runs")
pd.set_option("display.width", 230)

def lit(v):
    return ast.literal_eval(v) if isinstance(v, str) and v[:1] in "{[" else v

def load(p):
    return {r["id"]: r for r in read_jsonl(p)}

print("== metadata build ==")
for split in ("train", "public_test"):
    for p in sorted((R / "metadata" / split).glob("*.json")):
        m = json.loads(p.read_text())
        reps = m.get("replies", [])
        print(f"{split:12s} {m['business_id']:8s} err={m.get('error') or '-':22s} tables={len(m['metadata'].get('tables', [])):2d} "
              f"orders={'orders' in m['metadata']!s:5s} checks={len(m.get('checks', [])):2d} rejected={len(m.get('rejected_refs', [])):2d} "
              f"finish={[r.get('finish_reason') for r in reps]} card_chars={len(m.get('card', ''))}")

def pa(recs, ids):
    s = [int(recs[i]["correct"]) for i in ids if recs[i].get("correct") not in (None, "")]
    return sum(s) / len(s) if s else float("nan"), len(s)

for name, a, b in (("DEV", "dev/full_thinking.jsonl", "dev/full_thinking_meta.jsonl"),
                   ("CAL", "cal_full_thinking.jsonl", "cal_full_thinking_meta.jsonl")):
    A, B = load(R / "agent/base" / a), load(R / "agent/base" / b)
    ids = sorted(set(A) & set(B))
    print(f"\n== {name} paired ungated PA ({len(ids)} q; A={len(A)} B={len(B)}) ==")
    rows = []
    for biz in sorted({A[i]["business_id"] for i in ids}):
        bi = [i for i in ids if A[i]["business_id"] == biz]
        meta_ok = not json.loads((R / "metadata/train" / f"{biz}.json").read_text()).get("error") \
            if (R / "metadata/train" / f"{biz}.json").exists() else None
        rows.append({"biz": biz, "n": len(bi), "meta_ok": meta_ok, "ft": round(pa(A, bi)[0], 3), "ft_meta": round(pa(B, bi)[0], 3)})
    df = pd.DataFrame(rows); df["delta"] = df.ft_meta - df.ft
    print(df.to_string(index=False))
    print("overall", round(pa(A, ids)[0], 3), "->", round(pa(B, ids)[0], 3))

print("\n== public: run 3 vs run 5 ==")
P3, P5 = load(R / "agent/base/public_full_thinking.jsonl"), load(R / "agent/base/public_full_thinking_meta.jsonl")
S3 = {s["id"]: s for s in map(json.loads, open("submissions/baseline_data_preparation_full_thinking/public_submission.jsonl"))}
S5 = {s["id"]: s for s in map(json.loads, open("submissions/baseline_data_preparation_full_thinking_metadata/public_submission.jsonl"))}
norm = lambda s: json.dumps(s.get("answer"), ensure_ascii=False, sort_keys=True) if s["type"] != "abstain" else None
rows = []
for biz in sorted({r["business_id"] for r in P5.values()}):
    ids = [i for i, r in P5.items() if r["business_id"] == biz]
    meta_ok = not json.loads((R / "metadata/public_test" / f"{biz}.json").read_text()).get("error")
    both = [i for i in ids if S3[i]["type"] != "abstain" and S5[i]["type"] != "abstain"]
    p3 = [lit(P3[i]["prediction"]) for i in ids]; p5 = [lit(P5[i]["prediction"]) for i in ids]
    rows.append({"biz": biz, "n": len(ids), "meta_ok": meta_ok,
                 "ans3": sum(S3[i]["type"] != "abstain" for i in ids), "ans5": sum(S5[i]["type"] != "abstain" for i in ids),
                 "agree": round(sum(norm(S3[i]) == norm(S5[i]) for i in both) / len(both), 2) if both else None,
                 "unans3": sum((p or {}).get("type") == "unanswerable" for p in p3),
                 "unans5": sum((p or {}).get("type") == "unanswerable" for p in p5),
                 "s_q3": round(sum(float(P3[i]["latency_s"]) for i in ids) / len(ids)),
                 "s_q5": round(sum(float(P5[i]["latency_s"]) for i in ids) / len(ids))})
df = pd.DataFrame(rows)
print(df.to_string(index=False))
print("status run3:", Counter(r["status"] for r in P3.values()), " run5:", Counter(r["status"] for r in P5.values()))
