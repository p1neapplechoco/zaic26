"""Reference answers for common public question families from canonical columns, compared with the submission."""
import json, re, sys
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
sys.path.insert(0, ".")
from src.agent.data_layer import connect_ro, load_meta, prepare_split
from src.agent.runner import read_jsonl
from src.evaluator import score_single_prediction
from src.normalizer.vn_text import strip_accents

SPLIT = Path("data/public_test")
CACHE = Path("outputs/diag_cache/public")
dbs = prepare_split(SPLIT, CACHE, workers=4)
f = lambda s: re.sub(r"\s+", " ", strip_accents(str(s)).lower()).strip()
qs = {q["id"]: q for q in read_jsonl(SPLIT / "questions.jsonl")}
enc = json.loads(Path("outputs/molab_runs/encoded_public.json").read_text())
# usage: pub2_ref.py [submission.jsonl] [records.jsonl]
SUB = sys.argv[1] if len(sys.argv) > 1 else "submissions/baseline_data_preparation/public_submission.jsonl"
REC = sys.argv[2] if len(sys.argv) > 2 else "outputs/molab_runs/agent/base/public.jsonl"
sub = {s["id"]: s for s in map(json.loads, open(SUB))}
recs = {r["id"]: r for r in read_jsonl(REC)}

ROLE = [("amount", ("thanh tien sau giam", "tien hang cua don", "thanh tien dong")), ("date", ("ngay ban", "thoi diem dat don", "ngay dat")),
        ("status", ("trang thai don",)), ("order", ("ma don", "ma hoa don"))]

def roles(biz):
    out = {}
    p = SPLIT / "data" / biz / "README.md"
    if not p.exists(): return out
    for line in p.read_text().splitlines():
        m = re.match(r"-\s*\*\*(.+?)\*\*:\s*(.+)", line.strip())
        if m:
            for role, keys in ROLE:
                if f(m.group(2)).startswith(keys): out.setdefault(role, []).append(m.group(1).strip())
    return out

def sales_table(biz):
    db = dbs[biz]; r = roles(biz)
    for t in load_meta(db)["tables"]:
        q = t.get("quality") or {}
        con = connect_ro(db); cols = [c for c, *_ in con.execute(f'DESCRIBE "{t["name"]}"').fetchall()]; con.close()
        pick = {k: next((c for c in r.get(k, []) if c in cols), None) for k in ("amount", "date", "status", "order")}
        if all(pick.values()) and "_status" in cols:
            canon = lambda c: q["columns"].get(c, {}).get("canonical", c)
            d = canon(pick["date"]); d = (q.get("order_dates") or {}).get(d, {}).get("canonical", d)
            return db, t["name"], {"amount": canon(pick["amount"]), "date": d, "order": pick["order"]}, set(cols)
    return None

def month(y, m): return date(y, m, 1), date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)

def period(text, asof):
    t = f(text); a = date.fromisoformat(asof)
    if re.search(r"tu dau nam|dau nam (toi|den)|nam nay tu ngay 1/1", t): return a.replace(month=1, day=1), a
    m = re.search(r"(\d+) ngay gan nhat", t)
    if m: return a - timedelta(int(m.group(1)) - 1), a
    m = re.search(r"quy (\d)\s?(?:/|nam )\s?(\d{4})", t)
    if m: q, y = int(m.group(1)), int(m.group(2)); return month(y, 3 * q - 2)[0], month(y, 3 * q)[1]
    if re.search(r"quy|tu ngay|den ngay|tu \d|lan luot", t): return None
    m = re.search(r"(?:thang|th|t)\s?(\d{1,2})\s?(?:/|-|nam )\s?(\d{4}|\d{2})\b", t) or re.search(r"\b(\d{1,2})[/-](\d{4})\b", t)
    if m and not re.search(r"\d{1,2}/\d{1,2}/\d{4}", t):
        y = int(m.group(2)); y = y + 2000 if y < 100 else y
        if 1 <= int(m.group(1)) <= 12: return month(y, int(m.group(1)))
    if re.search(r"hom nay|hnay|bua nay|bua ni|hom ni", t): return a, a
    if re.search(r"hom qua|hqua|bua qua", t): return a - timedelta(1), a - timedelta(1)
    if "tuan nay" in t: return a - timedelta(a.weekday()), a
    if re.search(r"tuan truoc|tuan roi|tuan trc", t): s = a - timedelta(a.weekday() + 7); return s, s + timedelta(6)
    if re.search(r"thang nay|thang ni", t): return a.replace(day=1), a
    return None

BLOCK = ("nhom", "khach", "so voi", "tang", "giam", "ca sang", "ca chieu", "mat hang", "san pham", "kenh", "nhan vien", "trung binh",
         "binh quan", "lan luot", "tien mat", "chuyen khoan", "no ", "von", "lai", "nhap", "ton", "%", "phan tram", "hon hay kem",
         "tro len", "tro xuong", "duoi", "tren ", "cung ky", "thang truoc", "lien truoc", "size", "loai", "goi", "chai", "lon ", "hop",
         "vi dien tu", "chuyen khoan", "cod", "the ", "ke don", "hoat chat", "dong tro", "zalo", "shopee", "online",
         "thue", "voucher", "giam gia", "ship", "giao", "ngay nao", "ngay mo", "thang nao", "it nhat", "nhieu nhat", "cao nhat", "tung")
def kind(text):
    t = " " + f(text) + " "
    if re.search(r"ti le|ty le|%|phan tram", t) and "huy" in t and not any(b in t for b in ("nhom", "khach", "mat hang", "so voi")): return "cancel_rate"
    if any(b in t for b in BLOCK): return None
    if "huy" in t and re.search(r"bao nhieu don|may don|so don|dem|bnhiu don|nhieu don|may dh|bao nhieu dh", t): return "cancel_count"
    if re.search(r"doanh thu|dthu|ban duoc .*tien|ban dc .*tien|thu ve|tien ban hang|tong tien ban", t): return "revenue"
    if re.search(r"(bao nhieu|may|bnhiu|nhieu|so) (don|dh|o do|hoa don)|so don", t): return "orders"
    return None

def compute(ref, k, a, b):
    db, tb, r, cols = ref
    w = ["TRUE"] + (["_row_kind = 'data'"] if "_row_kind" in cols else []) + (["NOT _dup"] if "_dup" in cols else [])
    A, D, O = f'"{r["amount"]}"', f'"{r["date"]}"', f'"{r["order"]}"'
    base = f'SELECT * FROM "{tb}" WHERE {" AND ".join(w)} AND {O} IS NOT NULL'
    per = f"CAST({D} AS DATE) BETWEEN DATE '{a}' AND DATE '{b}'"
    bad = f"SELECT DISTINCT {O} FROM ({base}) WHERE _status IN ('cancelled','returned')"
    con = connect_ro(db)
    try:
        if k == "revenue":
            v = con.execute(f"SELECT sum({A}) FROM ({base}) WHERE {per} AND {O} NOT IN ({bad})").fetchone()[0]
            return {"type": "number", "answer": int(round(v or 0))}
        if k == "orders":
            return {"type": "number", "answer": con.execute(f"SELECT count(DISTINCT {O}) FROM ({base}) WHERE {per} AND {O} NOT IN ({bad})").fetchone()[0]}
        n, c = con.execute(f"SELECT count(*), sum(c::INT) FROM (SELECT {O}, bool_or(_status='cancelled') c FROM ({base}) WHERE {per} GROUP BY 1)").fetchone()
        if k == "cancel_count": return {"type": "number", "answer": int(c or 0)}
        return {"type": "percent", "answer": round(100 * (c or 0) / n + 1e-9, 2)} if n else None
    finally:
        con.close()

rows = []
tables = {b: sales_table(b) for b in dbs}
print("businesses with a detectable flat sales table:", [b for b, t in tables.items() if t])
for qid, q in qs.items():
    b = q["business_id"]
    if b not in tables or not tables[b]: continue
    text = (enc.get(qid) or {}).get("normalized") or q["question"]
    k = kind(text); p = period(text, q["as_of_date"]) if k else None
    if not k or not p: continue
    ref = compute(tables[b], k, *p)
    if not ref: continue
    s = sub.get(qid, {"type": "abstain"}); r = recs.get(qid)
    pred = r["prediction"] if r else None
    rows.append({"id": qid, "biz": b, "kind": k, "q": q["question"][:55], "period": f"{p[0]}..{p[1]}", "ref": ref["answer"],
                 "pred": pred and pred.get("answer"), "submitted": s["type"] != "abstain",
                 "ungated": score_single_prediction(pred, {**ref, "alias": []}) if pred else 0,
                 "score": score_single_prediction(s, {**ref, "alias": []})})
df = pd.DataFrame(rows)
df.to_pickle("outputs/diag/pub_ref.pkl")
pd.set_option("display.width", 230)
print(f"\nreference-checkable questions: {len(df)}")
print("ungated agent correct:", (df.ungated == 1).sum(), " wrong:", (df.ungated == -1).sum())
print("submitted: correct", (df.score == 1).sum(), " wrong", (df.score == -1).sum(), " abstained", (df.score == 0).sum())
print(df.groupby(["biz"]).agg(n=("id", "size"), ok=("ungated", lambda s: (s == 1).sum()), sub_ok=("score", lambda s: (s == 1).sum()),
                             sub_wrong=("score", lambda s: (s == -1).sum())).to_string())
print(df.groupby("kind").agg(n=("id", "size"), ok=("ungated", lambda s: (s == 1).sum())).to_string())
