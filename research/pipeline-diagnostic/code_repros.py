"""Read-only audit reproductions; creates only synthetic scratch files, no model calls.

Run from the repository root: .venv/bin/python research/pipeline-diagnostic/code_repros.py
These assertions document current failure modes, rather than desired fixed behavior.
"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.agent.data_layer import build_business_db
from src.plan.engine import evaluate
from src.plan.names import NameIndex
from src.plan.schema import validate
from src.plan.semantic import build_semantic
from src.plan.submit import append_records, pending


def main():
    root = Path(tempfile.mkdtemp(prefix="plan-code-audit-"))
    days = [dt.date(2026, 1, 1) + dt.timedelta(days=i) for i in range(365)]
    cal = root / "calendar.csv"
    pd.DataFrame({"date": days, "weekday": [d.isoweekday() for d in days], "lunar_day": 1,
                  "lunar_month": 1, "lunar_year": 2026, "lunar_leap": False, "holiday": ""}).to_csv(cal, index=False)
    readme = """# Shop
## Cột trong `BanHang.csv`
- **Mã đơn**: mã đơn
- **Ngày bán**: ngày bán
- **Tên hàng**: tên hàng
- **Số lượng**: số lượng
- **Thành tiền**: thành tiền sau giảm
## Quy ước
- Dữ liệu có đến hết 30/06/2026.
"""
    base = [{"Mã đơn": f"HD{i}", "Ngày bán": f"0{i}/06/2026", "Tên hàng": "Bánh mì",
             "Số lượng": "1", "Thành tiền": "15000"} for i in range(1, 4)]
    plan = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-06"}}
    results = []
    control = None
    for case in ("control", "invalid_date", "missing_amount", "missing_qty"):
        biz = "audit_" + case
        folder = root / "data" / biz
        folder.mkdir(parents=True)
        rows = [dict(row) for row in base]
        if case == "invalid_date":
            rows[1]["Ngày bán"] = "gibberish"
        elif case == "missing_amount":
            rows[1]["Thành tiền"] = ""
        elif case == "missing_qty":
            rows[1]["Số lượng"] = ""
        pd.DataFrame(rows).to_csv(folder / "BanHang.csv", index=False)
        (folder / "README.md").write_text(readme, encoding="utf-8")
        db = build_business_db(folder, root / "db", cal)
        sem = build_semantic(biz, db, readme, root / "sem")
        names = NameIndex.from_semantic(sem)
        revenue = evaluate(plan, sem, names, "2026-06-30", None)
        quantity = evaluate({**plan, "measure": "qty"}, sem, names, "2026-06-30", None)
        assert sem.status == "ok", sem.checks
        results.append({"case": case, "status": sem.status, "revenue": revenue, "quantity": quantity,
                        "checks": sem.checks})
        if case == "control":
            control = sem, names
    assert [r["revenue"]["answer"] for r in results] == [45000, 30000, 30000, 45000]
    assert [r["quantity"]["answer"] for r in results] == [3, 2, 3, 2]
    reversed_plan = {**plan, "period": {"kind": "range", "from": "2026-06-30", "to": "2026-06-01"}}
    validate(reversed_plan)
    reversed_result = evaluate(reversed_plan, *control, "2026-06-30", None)
    assert reversed_result == {"type": "number", "answer": 0}
    q = {"id": "audit_mixed", "business_id": "biz_audit", "question": "doanh thu tháng này", "as_of_date": "2026-06-30"}
    record = {**q, "status": "no_agreement", "prediction": None,
              "samples": [{"status": "answered", "answer": {"type": "number", "answer": 45000}},
                          {"status": "llm_error", "answer": None}, {"status": "unsupported", "answer": None}]}
    records_path = root / "records.jsonl"
    append_records(records_path, [record], run_id="audit")
    remaining = pending([q], records_path, "audit")
    assert remaining == []
    print(json.dumps({"synthetic_cases": results, "reversed_range": reversed_result,
                      "mixed_error_questions_pending_on_resume": len(remaining)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
