import sys
sys.path.insert(0, ".")
from pathlib import Path
from src.agent.data_layer import connect_ro, load_meta, prepare_split

dbs = prepare_split(Path("data/train"), Path("outputs/diag_cache/train"), workers=4)
line_only = []
for biz, db in dbs.items():
    con = connect_ro(db)
    has_order = False
    for t in load_meta(db)["tables"]:
        oid = (t.get("quality") or {}).get("order_id")
        if oid:
            n, d = con.execute(f'SELECT count("{oid}"), count(DISTINCT "{oid}") FROM "{t["name"]}"').fetchone()
            has_order |= d >= 0.98 * n
    con.close()
    if not has_order:
        line_only.append(biz)
print(f"train businesses with only line-level order tables (as detected): {len(line_only)}/{len(dbs)}")
print(line_only)
