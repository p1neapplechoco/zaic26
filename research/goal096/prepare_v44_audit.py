#!/usr/bin/env python3
"""Offline source-only SEM35 preparation; refuse to overwrite a prior audit."""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "research/v38-goal/evaluations/20261111T0355"
PUBLIC_SEED = Path("/tmp/zaic26-v38-input-smoke-tgevskkw/pod/local/v38-reeval-20261111T0355/public")
FORBIDDEN_MODULES = {"src.plan.rules", "src.plan.intent", "src.plan.pipeline", "src.agent.llm"}
ARCHIVE_PIN = "128a9524cac74ceabe364492b1400c8b8aea226c10be127f7aefde28882b0831"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(root: Path) -> dict:
    return {str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*")) if p.is_file()}


def normalization_dependencies() -> dict:
    pending = [ROOT / "src/plan/semantic.py", ROOT / "src/agent/metadata.py"]
    paths = set()
    while pending:
        path = pending.pop()
        if path in paths:
            continue
        paths.add(path)
        for parent in path.parents:
            if parent == ROOT:
                break
            package = parent / "__init__.py"
            if package.is_file():
                paths.add(package)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            imports = ([entry.name for entry in node.names] if isinstance(node, ast.Import)
                       else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
            for module in imports:
                if module.startswith("src."):
                    assert module not in FORBIDDEN_MODULES, module
                    dependency = ROOT.joinpath(*module.split(".")).with_suffix(".py")
                    if dependency.is_file():
                        pending.append(dependency)
    return {str(path.relative_to(ROOT)): digest(path) for path in sorted(paths)}


def install_boundary_guard() -> set:
    reads = set()

    def audit(event, args):
        if event.startswith("socket.") or event in {"subprocess.Popen", "os.system"}:
            raise RuntimeError(f"Offline audit blocked {event}")
        if event == "import" and args[0] in FORBIDDEN_MODULES:
            raise RuntimeError(f"Source-only audit blocked import {args[0]}")
        if event == "open" and isinstance(args[0], (str, bytes)):
            path = Path(args[0].decode() if isinstance(args[0], bytes) else args[0])
            if path.name.lower() in {"questions.jsonl", "answers.jsonl", "references.jsonl", "labels.jsonl"}:
                raise RuntimeError(f"Source-only audit blocked {path}")
            if path.is_absolute() and path.is_relative_to(ROOT / "data"):
                reads.add(str(path.relative_to(ROOT)))

    sys.addaudithook(audit)
    return reads


def summary(record: dict, database: Path) -> dict:
    from src.agent.data_layer import _q, connect_ro

    with connect_ro(database) as con:
        tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
        counts = {table: con.execute(f"SELECT count(*) FROM {_q(table)}").fetchone()[0] for table in tables}
        quantities = dict(zip(["qty", "qty_base", "cost", "base_cost"], con.execute(
            "SELECT count(qty),count(qty_base),count(cost),count(base_cost) FROM lines").fetchone()))
    profile = record.get("profile", {})
    return {"version": record["version"], "status": record["status"], "roles": record["roles"],
            "checks": record["checks"], "orders": counts.get("orders", 0), "lines": counts.get("lines", 0),
            "relation_rows": counts, "line_nonnull_counts": quantities,
            "capabilities": profile.get("capabilities", {}), "source_errors": profile.get("source_errors", []),
            "metadata_conflicts": profile.get("metadata_conflicts", []),
            "imports_unreadable": profile.get("imports_unreadable"), "stock_unreadable": profile.get("stock_unreadable")}


def changes(before: dict, after: dict) -> dict:
    tables = set(before["roles"]) | set(after["roles"])
    role_changes = [dict(table=t, column=c, before=before["roles"].get(t, {}).get(c), after=after["roles"].get(t, {}).get(c))
                    for t in sorted(tables) for c in sorted(set(before["roles"].get(t, {})) | set(after["roles"].get(t, {})))
                    if before["roles"].get(t, {}).get(c) != after["roles"].get(t, {}).get(c)]
    return {"roles": role_changes,
            "relation_rows": {key: [before["relation_rows"].get(key), after["relation_rows"].get(key)]
                              for key in sorted(set(before["relation_rows"]) | set(after["relation_rows"]))
                              if before["relation_rows"].get(key) != after["relation_rows"].get(key)},
            "capabilities": {key: [before["capabilities"].get(key), after["capabilities"].get(key)]
                             for key in sorted(set(before["capabilities"]) | set(after["capabilities"]))
                             if before["capabilities"].get(key) != after["capabilities"].get(key)}}


def build_one(biz: str, db: Path, split: Path, destination: Path, baseline_record: dict, baseline_db: Path,
              expected_raw: list | None = None, metadata_dir: Path | None = None) -> dict:
    from src.agent.data_layer import _fingerprint, load_meta
    from src.plan.semantic import SEM_VERSION, build_semantic

    fingerprint = _fingerprint(split / "data" / biz, split / "calendar.csv")
    assert load_meta(db)["fingerprint"] == fingerprint, f"Raw source mismatch: {biz}"
    if expected_raw is not None:
        assert fingerprint == expected_raw, f"Frozen raw source mismatch: {biz}"
    assert baseline_record["fingerprint"] == fingerprint
    assert baseline_record["version"] == 34
    before = summary(baseline_record, baseline_db)
    started = time.monotonic()
    sem = build_semantic(biz, db, (split / "data" / biz / "README.md").read_text(encoding="utf-8"),
                         destination, llm=None, metadata_dir=metadata_dir)
    record = json.loads((destination / f"{biz}.semantic.json").read_text(encoding="utf-8"))
    assert SEM_VERSION == record["version"] == 35
    after = summary(record, sem.path)
    print(f"{biz}: {before['status']} -> {after['status']}; orders={after['orders']}; lines={after['lines']}", flush=True)
    return {"raw_fingerprint": fingerprint, "wall_s": round(time.monotonic() - started, 3),
            "before": before, "after": after, "changes": changes(before, after)}


def optional_biz124(output: Path) -> dict:
    backup = EVIDENCE / "prepared-train-production-backup"
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    verification = json.loads((backup / "verification.json").read_text(encoding="utf-8"))
    archive = backup / "archive.tar.xz"
    assert manifest["archive_sha256"] == verification["archive_sha256"] == ARCHIVE_PIN
    assert verification["verified"] and manifest["references_included"] is False
    assert archive.stat().st_size == manifest["archive_size"]
    assert digest(archive) == ARCHIVE_PIN
    train = output / "train"
    (train / "db").mkdir(parents=True)
    card = EVIDENCE / "production-work-metadata/metadata/biz_124.json"
    card_hash = digest(card)
    assert card_hash == manifest["files"]["prepared/metadata/biz_124.json"]["sha256"]
    (train / "metadata").mkdir()
    shutil.copy2(card, train / "metadata/biz_124.json")
    members = ["prepared/db/biz_124.duckdb", "prepared/db/biz_124.meta.json",
               "prepared/sem/biz_124.sem.duckdb", "prepared/sem/biz_124.semantic.json"]
    verified = {}
    with tempfile.TemporaryDirectory(prefix="zaic26-v44-baseline-") as temporary:
        baseline = Path(temporary)
        with tarfile.open(archive, "r:xz") as tar:
            for name in members:
                member = tar.getmember(name)
                assert member.isfile() and member.size == manifest["files"][name]["bytes"]
                target = (train / "db" if "/db/" in name else baseline) / Path(name).name
                with tar.extractfile(member) as source, target.open("xb") as sink:
                    shutil.copyfileobj(source, sink)
                verified[name] = digest(target)
                assert verified[name] == manifest["files"][name]["sha256"]
        old = json.loads((baseline / "biz_124.semantic.json").read_text(encoding="utf-8"))
        result = build_one("biz_124", train / "db/biz_124.duckdb", ROOT / "data/train", train / "sem", old,
                           baseline / "biz_124.sem.duckdb", metadata_dir=train / "metadata")
    assert digest(archive) == ARCHIVE_PIN and digest(card) == card_hash
    return {"archive_sha256": ARCHIVE_PIN, "manifest_sha256": digest(backup / "manifest.json"),
            "selected_members": verified, "metadata_card_sha256": card_hash, "source_only": True, "business": result}


def write_report(output: Path, report: dict) -> None:
    (output / "audit.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = ["# V44 source preparation audit", "", report["measurement_boundary"], "",
             "Public preparation uses fresh SEM35 output and no metadata cards. Public SEM34 files are read only as baselines; none are copied into the new cache.", "",
             "| Business | SEM34 → SEM35 | Orders | Lines | Role changes | Row changes | Capability changes | Source errors |",
             "|---|---|---:|---:|---:|---:|---:|---:|"]
    for biz, result in report["public"].items():
        old, new, delta = result["before"], result["after"], result["changes"]
        lines.append(f"| {biz} | {old['status']} → {new['status']} | {new['orders']} | {new['lines']} | {len(delta['roles'])} | {len(delta['relation_rows'])} | {len(delta['capabilities'])} | {len(new['source_errors'])} |")
    lines += ["", f"Integrity checks: {report.get('integrity', {})}."]
    if "biz124" in report:
        result = report["biz124"]["business"]
        lines += ["", "## Optional train source witness", "",
                  f"biz_124: {result['before']['status']} → {result['after']['status']}; {result['after']['orders']} orders, {result['after']['lines']} lines; "
                  f"{len(result['changes']['roles'])} role changes, {len(result['changes']['relation_rows'])} relation row changes, {len(result['changes']['capabilities'])} capability changes. "
                  "Existing metadata card reused unchanged. Archived SEM34 comparison files were extracted only to a temporary directory, outside the fresh cache.", "",
                  "Source errors and capability details are preserved in audit.json. No accuracy or PA result is measured."]
    (output / "audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-seed", type=Path, default=PUBLIC_SEED)
    parser.add_argument("--output", type=Path, default=ROOT / "research/goal096/runs/v44-prep")
    parser.add_argument("--include-biz124", action="store_true")
    args = parser.parse_args()
    assert not args.output.exists(), f"Fresh output required: {args.output}"
    sys.path.insert(0, str(ROOT))
    source_before = normalization_dependencies()
    seed_before = snapshot(args.public_seed)
    frozen_path = EVIDENCE / "full-public-v38/frozen-artifacts.before.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
    for relative, expected in frozen["prepared"].items():
        assert seed_before[relative] == expected, f"Frozen seed mismatch: {relative}"
    raw_files = {name: value for name, value in frozen["prepared"].items() if name.startswith("db/")}
    assert len(raw_files) == 28
    assert not (args.public_seed / "metadata").exists()
    reads = install_boundary_guard()
    args.output.mkdir(parents=True)
    destination = args.output / "public"
    (destination / "db").mkdir(parents=True)
    for relative, expected in raw_files.items():
        shutil.copy2(args.public_seed / relative, destination / relative)
        assert digest(destination / relative) == expected
    assert not (destination / "sem").exists()
    report = {"measurement_boundary": "Offline normalization audit using raw source files, READMEs, calendar, verified database caches, and existing source metadata only. "
              "No questions, answers, labels, model calls, network access, plan execution, or scoring. The result establishes preparation integrity and source capabilities, not public PA.",
              "created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "script_sha256": digest(Path(__file__)),
              "public_seed": str(args.public_seed), "frozen_manifest_sha256": digest(frozen_path),
              "normalization_dependencies_before": source_before, "seed_before": seed_before, "public": {}}
    for biz in sorted(frozen["context_fingerprints"]):
        old = json.loads((args.public_seed / f"sem/{biz}.semantic.json").read_text(encoding="utf-8"))
        report["public"][biz] = build_one(biz, destination / f"db/{biz}.duckdb", ROOT / "data/public_test",
                                          destination / "sem", old, args.public_seed / f"sem/{biz}.sem.duckdb",
                                          expected_raw=frozen["context_fingerprints"][biz]["raw"])
        write_report(args.output, report)
    assert len(report["public"]) == 14
    if args.include_biz124:
        report["biz124"] = optional_biz124(args.output)
    source_after = normalization_dependencies()
    assert source_before == source_after, "Normalization source changed during audit"
    imported = {name: str(Path(module.__file__).resolve().relative_to(ROOT))
                for name, module in sys.modules.items() if name == "src" or name.startswith("src.")
                if getattr(module, "__file__", None)}
    assert not set(imported) & FORBIDDEN_MODULES
    assert set(imported.values()) <= set(source_before), "Unpinned runtime normalization dependency"
    seed_after = snapshot(args.public_seed)
    assert seed_before == seed_after, "Seed cache changed during audit"
    assert {name: digest(destination / name) for name in raw_files} == raw_files
    report.update(normalization_dependencies_after=source_after, seed_after=seed_after,
                  imported_project_modules=imported, raw_source_files_read=sorted(reads),
                  integrity={"public_raw_pairs_match_frozen": 28, "public_sem35_builds": 14,
                             "normalization_source_unchanged": True, "seed_unchanged": True,
                             "forbidden_modules_imported": [], "model_calls": 0, "network_calls": 0})
    write_report(args.output, report)
    print(json.dumps(report["integrity"], sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
