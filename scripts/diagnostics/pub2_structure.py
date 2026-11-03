import sys
sys.path.insert(0, ".")
from pathlib import Path
from src.agent.data_layer import connect_ro, load_meta, prepare_split

DEV = ["biz_111", "biz_115", "biz_120", "biz_123", "biz_127", "biz_104", "biz_105", "biz_116", "biz_117", "biz_122"]
splits = {"DEV": prepare_split(Path("data/train"), Path("outputs/diag_cache/train"), DEV, workers=4),
          "PUBLIC": prepare_split(Path("data/public_test"), Path("outputs/diag_cache/public"), workers=4)}
for name, dbs in splits.items():
    only_lines = 0
    for biz, db in dbs.items():
        kinds = []
        con = connect_ro(db)
        for t in load_meta(db)["tables"]:
            oid = (t.get("quality") or {}).get("order_id")
            if not oid:
                continue
            n, d = con.execute(f'SELECT count("{oid}"), count(DISTINCT "{oid}") FROM "{t["name"]}"').fetchone()
            kinds.append(f'{t["name"]}:{"order" if d >= 0.98 * n else "lines"}')
        con.close()
        has_order = any(k.endswith(":order") for k in kinds)
        only_lines += not has_order
        print(f"{name} {biz}: {'order table' if has_order else 'ONLY LINE TABLES'}  {kinds}")
    print(f"== {name}: {only_lines}/{len(dbs)} businesses have only line-level order tables\n")
