#!/usr/bin/env python3
"""Bounded source-only schema transfer probe; never reads answers or calls a model."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
FROZEN = ROOT / "research/v38-goal/evaluations/20261111T0355/frozen-source"
OUTPUT = ROOT / "research/generalization-v38-20261111"
AS_OF = "2026-06-16"
FIELDS = ["Mã đơn", "Ngày bán", "Tên hàng", "Số lượng", "Đơn vị", "Đơn giá", "Thành tiền", "Trạng thái"]
RENAMED = ["c_alpha", "c_beta", "c_gamma", "c_delta", "c_epsilon", "c_zeta", "c_eta", "c_theta"]
DESCRIPTIONS = ["mã đơn", "ngày bán", "tên hàng", "số lượng", "đơn vị tính", "đơn giá", "thành tiền sau giảm", "trạng thái đơn"]
# Fictional physical sales, independent of any benchmark business or answers.
FACTS = [
    ("O1", "02/06/2026", "Táo Sao", 2, "cái", 12500, 25000, "completed"),
    ("O1", "02/06/2026", "Lê Mây", 3, "cái", 7000, 21000, "completed"),
    ("O2", "04/06/2026", "Táo Sao", 4, "cái", 12500, 50000, "completed"),
    ("O3", "05/06/2026", "Lê Mây", 9, "cái", 7000, 63000, "cancelled"),
    ("O4", "20/05/2026", "Táo Sao", 6, "cái", 12500, 75000, "completed"),
    ("O5", "20/06/2026", "Lê Mây", 8, "cái", 7000, 56000, "completed"),
]
PLANS = {
    "june_revenue": {"type": "number", "measure": "revenue", "period": {"kind": "this_month"}},
    "june_orders": {"type": "number", "measure": "order_count", "period": {"kind": "this_month"}},
    "june_quantity": {"type": "number", "measure": "qty", "period": {"kind": "this_month"}},
    "june_apple_quantity": {"type": "number", "measure": "qty", "period": {"kind": "this_month"},
                            "where": [{"field": "item", "value": "Táo Sao"}]},
    "all_revenue": {"type": "number", "measure": "revenue", "period": {"kind": "all"}},
    "first_day_orders": {"type": "number", "measure": "order_count", "period": {"kind": "day", "date": "2026-06-02"}},
}


def expected_truth():
    """Compute physical truth from dated orders, with no semantic/compiler helpers."""
    eligible = [r for r in FACTS if r[7] == "completed" and dt.datetime.strptime(r[1], "%d/%m/%Y").date() <= dt.date.fromisoformat(AS_OF)]
    june = [r for r in eligible if dt.datetime.strptime(r[1], "%d/%m/%Y").month == 6]
    values = {"june_revenue": sum(r[6] for r in june), "june_orders": len({r[0] for r in june}),
              "june_quantity": sum(r[3] for r in june),
              "june_apple_quantity": sum(r[3] for r in june if r[2] == "Táo Sao"),
              "all_revenue": sum(r[6] for r in eligible),
              "first_day_orders": len({r[0] for r in eligible if r[1] == "02/06/2026"})}
    return {key: {"type": "number", "answer": value} for key, value in values.items()}


def write_split(path, renamed, shorthand):
    biz = path / "data/synthetic"
    biz.mkdir(parents=True)
    filename = "ledger_qx.csv" if renamed else "BanHang.csv"
    columns = RENAMED if renamed else FIELDS
    with (biz / filename).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        for row in FACTS:
            values = list(row)
            if shorthand:
                for i in (5, 6):
                    values[i] = f"{row[i] / 1000:g}k"
            writer.writerow(values)
    readme = f"# Cửa hàng hư cấu\n## File\n- `{filename}`\n## Cột trong `{filename}`\n"
    readme += "".join(f"- **{column}**: {description}\n" for column, description in zip(columns, DESCRIPTIONS))
    readme += ("## Quy ước\n- Dữ liệu có đến hết 30/06/2026.\n"
               "- completed là đơn hoàn tất; cancelled là đơn huỷ, không tính doanh thu và số lượng.\n"
               "- Một đơn có thể có nhiều dòng; tiền ghi bằng đồng Việt Nam, k = 1000 đồng.\n")
    (biz / "README.md").write_text(readme, encoding="utf-8")
    with (path / "calendar.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date", "weekday", "lunar_day", "lunar_month", "lunar_year", "lunar_leap", "holiday"])
        for n in range(365):
            day = dt.date(2026, 1, 1) + dt.timedelta(days=n)
            writer.writerow([day.isoformat(), day.isoweekday(), 1, 1, 2026, "false", ""])
    (path / "rulebook.md").write_text("# Quy tắc hư cấu\nChỉ tính đơn hoàn tất đến ngày tham chiếu; tiền trả bằng đồng Việt Nam.\n", encoding="utf-8")


def worker(split, work, frozen):
    # The launcher owns this interpreter; never inherit HEAD's imported src package.
    sys.path.insert(0, str(frozen))
    from src.plan import engine, submit
    from src.plan.names import NameIndex
    from src.plan.semantic import load_semantic

    assert Path(engine.__file__).resolve().is_relative_to(frozen.resolve())
    logs = []
    dbs, failed = submit.prepare(split, ["synthetic"], work, log=logs.append, llm=None)
    result = {"prepare_passed": "synthetic" in dbs, "prepare_failures": failed, "prepare_log": logs,
              "engine_source": str(Path(engine.__file__).resolve()), "answers": {}, "execution_errors": {}}
    if "synthetic" in dbs:
        semantic = load_semantic(work / "sem", "synthetic")
        result["roles"] = semantic.roles
        result["semantic_checks"] = semantic.checks
        for key, plan in PLANS.items():
            try:
                result["answers"][key] = engine.evaluate(plan, semantic, NameIndex.from_semantic(semantic), AS_OF, None)
            except Exception as error:
                result["execution_errors"][key] = f"{type(error).__name__}: {error}"
    return result


def run_probe(frozen_source=FROZEN):
    frozen = Path(frozen_source).resolve()
    if not (frozen / "src/plan/submit.py").is_file():
        raise FileNotFoundError(f"frozen V38 source missing: {frozen}")
    variants = {}
    truth = expected_truth()
    with tempfile.TemporaryDirectory(prefix="v38-schema-probe-") as directory:
        for renamed in (False, True):
            for shorthand in (False, True):
                name = ("renamed" if renamed else "vietnamese") + ("_shorthand" if shorthand else "_numeric")
                root = Path(directory) / name
                split, work = root / "split", root / "work"
                write_split(split, renamed, shorthand)
                process = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--worker", str(split), str(work), str(frozen)],
                                         cwd=frozen, env={**os.environ, "PYTHONPATH": str(frozen), "PYTHONDONTWRITEBYTECODE": "1"},
                                         text=True, capture_output=True, timeout=90)
                if process.returncode:
                    raise RuntimeError(f"{name}: frozen worker failed ({process.returncode}): {process.stderr[-4000:]}")
                arm = json.loads(process.stdout)
                arm["checks"] = {key: arm["answers"].get(key) == expected for key, expected in truth.items()}
                arm["source_filename"] = "ledger_qx.csv" if renamed else "BanHang.csv"
                arm["source_columns"] = RENAMED if renamed else FIELDS
                arm["money_representation"] = "k shorthand, 1k = 1000 VND" if shorthand else "numeric VND"
                variants[name] = arm
    passed = sum(sum(arm["checks"].values()) for arm in variants.values())
    prepared = sum(arm["prepare_passed"] for arm in variants.values())
    return {"probe_kind": "source-only native-adapter probe without LLM metadata fallback", "frozen_source": str(frozen),
            "scope": "Synthetic CSV file/column renaming with explicit canonical Vietnamese README descriptions, same physical facts and hand-authored plans; no model or production evaluation.",
            "source_sha256": {str(path): hashlib.sha256((frozen / path).read_bytes()).hexdigest()
                              for path in ("src/plan/submit.py", "src/plan/engine.py", "src/plan/semantic.py", "src/plan/roles.py")},
            "as_of_date": AS_OF, "physical_facts": [dict(zip(FIELDS, row)) for row in FACTS],
            "plans": PLANS, "expected_truth": truth, "variants": variants,
            "summary": {"variants": 4, "prepare_passed": prepared, "execution_checks": 24,
                        "execution_passed": passed, "all_passed": prepared == 4 and passed == 24},
            "interpretation": "Limited positive evidence for these native CSV adapters and explicit canonical descriptions." if prepared == 4 and passed == 24
                              else "A bounded native-adapter limitation was observed; this is not evidence of production preparation failure because llm=None disables metadata fallback.",
            "limitations": ["No question-to-plan or paraphrase inference was measured.", "No unseen business, arbitrary README wording, spreadsheet/SQLite format, or LLM metadata recovery claim follows.",
                            "Synthetic calendar lunar fields are placeholders; no lunar plan is exercised.", "No reference answers, production records, model, pod, or network were used."]}


def write_report(report, output):
    output.mkdir(parents=True, exist_ok=True)
    (output / "SCHEMA_REPORT.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = report["summary"]
    lines = ["# Frozen V38 bounded schema transfer probe", "", report["interpretation"], "", report["scope"], "",
             f"Classification: **{report['probe_kind']}**. `prepare(..., llm=None)` deliberately disables metadata fallback; failures here must not be described as production preparation failures.", "",
             f"Fresh isolated subprocesses imported `{report['frozen_source']}` using the parent virtualenv interpreter. Each arm used a fresh temporary split and work cache, an explicit README, a synthetic calendar, and a rulebook. No production files were edited.", "",
             "| Source schema | Money notation | Prepare | Execution checks |", "|---|---|---|---|"]
    for name, arm in report["variants"].items():
        lines.append(f"| {name} | {arm['money_representation']} | {'pass' if arm['prepare_passed'] else 'fail'} | {sum(arm['checks'].values())}/6 |")
    lines += ["", f"Total: {summary['prepare_passed']}/4 preparation arms; {summary['execution_passed']}/24 literal execution checks.", "",
              "The six physical sales lines contain a repeated two-line order, one cancelled order, one future order, and one prior-month order. Independently summing eligible completed lines gives June revenue **96,000 VND**, **2 distinct orders**, **9 pieces**, **6 pieces of Táo Sao**, and all-time revenue **171,000 VND**. June 2 has **1 distinct order**, despite two lines. Numeric VND and k shorthand encode identical amounts.", "",
              "Arbitrary identifiers (`ledger_qx.csv`, `c_alpha` through `c_theta`) retain explicit canonical role descriptions in README. The probe runs actual frozen `submit.prepare`, loads its generated semantic database, then calls actual `engine.evaluate`; it does not inject semantic tables or role mappings.", "",
              "This addendum is separate from model evaluations. The hand-authored plans bypass natural-language interpretation; passing establishes a narrow adapter property only.", "", "Limitations:", ""]
    lines += [f"- {item}" for item in report["limitations"]]
    (output / "SCHEMA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        print(json.dumps(worker(*map(Path, sys.argv[2:5])), ensure_ascii=False, default=str))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    report = run_probe()
    write_report(report, args.output_dir)
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
