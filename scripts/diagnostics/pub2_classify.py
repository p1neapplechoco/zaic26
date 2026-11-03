import json, re, sys, collections
sys.path.insert(0, ".")
import pandas as pd
from src.agent.runner import read_jsonl

df = pd.read_pickle("outputs/diag/pub_ref.pkl")
recs = {r["id"]: r for r in read_jsonl("outputs/molab_runs/agent/base/public.jsonl")}

def last_sql(r):
    sql = [s["parsed"].get("code", "") for s in r["samples"][0]["steps"] if s.get("parsed", {}).get("action") in ("run_sql", "run_python")]
    return sql[-1] if sql else ""

def classify(row, sql):
    s = re.sub(r"\s+", " ", sql.lower())
    tags = []
    if row.kind in ("cancel_count", "cancel_rate", "orders") and "count(*)" in s and "distinct" not in s:
        tags.append("counts lines not orders")
    if re.search(r"_status\"? ?= ?'completed'", s) or "_status = 'completed'" in s:
        tags.append("completed-only (drops shipping)")
    if row.kind in ("revenue", "orders") and "_status" in s and "not in (select" not in s and "group by" not in s and "bool_or" not in s:
        tags.append("line-level status filter")
    if "_row_kind" not in s:
        tags.append("no _row_kind")
    if re.search(r'"[^"]*(ngày|ngay|date)[^"]*"', s) and "__date" not in s and "__order" not in s:
        tags.append("raw date column")
    if row.kind == "revenue" and "__num" not in s:
        tags.append("raw amount column")
    if isinstance(row.pred, list):
        tags.append("multi-value question")
    return tags or ["other"]

tags = collections.Counter()
for _, row in df[df.ungated != 1].iterrows():
    r = recs[row.id]
    t = classify(row, last_sql(r))
    tags.update(t)
    ratio = row.pred / row.ref if isinstance(row.pred, (int, float)) and row.ref else None
    print(f"{row.biz} {row.kind:12s} ref={row.ref!s:>12} pred={str(row.pred)[:24]:>24} ratio={ratio and round(ratio, 3)!s:>6} {t} | {row.q[:45]}")
print("\nmiss causes:", tags.most_common())
