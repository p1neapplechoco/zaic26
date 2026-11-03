import re, sys
sys.path.insert(0, ".")
from src.agent.data_layer import connect_ro, load_meta

ID = re.compile(r"^[A-Za-z]{1,8}[-_]?\d{3,}$")
for b in ["dev_006", "dev_011", "dev_012", "dev_013", "dev_014"]:
    db = f"outputs/diag_cache/public/{b}.duckdb"
    con = connect_ro(db)
    for t in load_meta(db)["tables"]:
        if t["name"] == "calendar":
            continue
        n = con.execute(f'SELECT count(*) FROM "{t["name"]}"').fetchone()[0]
        idish = []
        for c, ty, *_ in con.execute(f'DESCRIBE "{t["name"]}"').fetchall():
            if ty != "VARCHAR" or c.startswith("_"):
                continue
            v, d = con.execute(f'SELECT any_value("{c}"), count(DISTINCT "{c}") FROM "{t["name"]}"').fetchone()
            if v and ID.match(str(v).strip()):
                idish.append((c, v, d))
        print(b, t["name"], n, "rows | id-like:", idish[:4], "| detected:", (t.get("quality") or {}).get("order_id"))
    con.close()
