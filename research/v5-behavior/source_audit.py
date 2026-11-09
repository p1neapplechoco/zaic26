"""Source-only v5 capability rebuild; never reads public questions or answers."""
import json
import hashlib
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.plan.experiments import preparation_report
from src.plan.rules import enabled_measures
from src.plan.semantic import SEM_VERSION, load_semantic
from src.plan.source_facts import FACTS, verify_source_fact

OUT = ROOT / "outputs/v5-behavior/source-audit"
WORK = ROOT / "local/v5-behavior/public"
SPLIT = ROOT / "data/public_test"


def write(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n")


def main(output=None):
    global OUT
    if output is not None:
        OUT = Path(output)
    started = time.monotonic()
    implementation = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in sorted((ROOT / "src").rglob("*"))
                      if path.is_file() and path.suffix in {".py", ".md", ".json", ".jsonl"}}
    businesses = sorted(p.name for p in (SPLIT / "data").iterdir() if p.is_dir())
    # Copy immutable raw caches only; prepare still checks every source fingerprint.
    # The candidate semantic cache is rebuilt on its own version and paths.
    old_raw = Path("/marimo/zaic26/local/latest-v4-diagnostic/public/db")
    (WORK / "db").mkdir(parents=True, exist_ok=True)
    copied = []
    for business in businesses:
        for suffix in (".duckdb", ".meta.json"):
            source, target = old_raw / (business + suffix), WORK / "db" / (business + suffix)
            if source.is_file() and not target.exists():
                shutil.copy2(source, target)
                copied.append(target.name)
    prep = preparation_report(SPLIT, businesses, WORK)
    write("preparation.json", prep)
    summary = {"scope": "Public sources only; no public questions, gold, inference or submission.",
               "semantic_version": SEM_VERSION, "expected": len(businesses),
               "prepared": prep["prepared_businesses"], "copied_raw_caches": copied,
               "capability_states": Counter(), "businesses": {}}
    fact_questions = {
        "customer_address": "Địa chỉ khách hàng?", "customer_gender": "Giới tính khách hàng?",
        "customer_group": "Nhóm khách hàng?", "payment_method": "Hình thức thanh toán?",
        "staff": "Nhân viên bán hàng?", "staff_rating": "Đánh giá nhân viên?",
        "cancellation_reason": "Lý do hủy đơn?",
    }
    certificates = []
    for business in businesses:
        item = prep["businesses"][business]
        caps = item.get("capabilities", {})
        summary["capability_states"].update(c.get("status", "unknown") for c in caps.values())
        sem = load_semantic(WORK / "sem", business)
        summary["businesses"][business] = {
            "status": item["status"], "ticket_ledger": sem.profile.get("ticket_ledger", False),
            "source_errors": item.get("source_errors"), "fields": sem.profile.get("fields"),
            "measures": sem.profile.get("measures"),
            "capabilities": {k: {field: v[field] for field in ("status", "reason", "rows", "valid_rows", "null_rows")
                                  if field in v} for k, v in caps.items()},
        }
        readme = (SPLIT / "data" / business / "README.md").read_text()
        for fact in sorted(FACTS):
            certificate = verify_source_fact(fact_questions[fact], fact, db_path=WORK / "db" / f"{business}.duckdb",
                                             readme_text=readme, profile=sem.profile)
            certificates.append({"business_id": business, **certificate})
    sem = load_semantic(WORK / "sem", "dev_012")
    with sem.connect() as con:
        warranty = con.execute("SELECT warranty,count(*) FROM repair_tickets GROUP BY warranty ORDER BY warranty").fetchall()
        joins = con.execute("SELECT count(*) FROM orders o JOIN staff_rates r ON o.staff=r.staff").fetchone()[0]
        tickets = con.execute("SELECT count(*) FROM orders").fetchone()[0]
        staff = con.execute("SELECT staff,count(*) FROM orders GROUP BY staff ORDER BY staff").fetchall()
    repair = {"tickets": tickets, "rate_joined_tickets": joins, "staff_groups": staff,
              "warranty_groups": warranty, "staff_aliases": sem.profile.get("staff_aliases"),
              "capabilities": {k: v for k, v in sem.profile["capabilities"].items()
                               if k.startswith("repair_tickets") or k == "staff_rates"}}
    write("repair-source.json", repair)
    delivery = summary["businesses"]["dev_004"]
    assert not delivery["ticket_ledger"], "delivery ledger must not become repair tickets"
    assert delivery["capabilities"]["repair_tickets"]["status"] == "absent"
    assert tickets == joins == 6060 and len(staff) == 4
    assert dict(warranty) == {False: 5896, True: 164}
    summary["capability_states"] = dict(summary["capability_states"])
    summary["fact_certificate_decisions"] = dict(Counter(c["decision"] for c in certificates))
    summary["fact_certificate_reasons"] = dict(Counter(c["reason"] for c in certificates))
    summary["loyalty_rule_enabled"] = "customer_purchase_days" in enabled_measures((SPLIT / "rulebook.md").read_text())
    summary["implementation"] = implementation
    summary["source_fingerprints"] = {
        business: json.loads((WORK / "db" / f"{business}.meta.json").read_text())["fingerprint"]
        for business in businesses}
    assert all(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest for name, digest in implementation.items()), "source changed during audit"
    summary["wall_time_s"] = time.monotonic() - started
    write("fact-certificates.json", certificates)
    write("summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "businesses"}, indent=2))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    main(parser.parse_args().output)
