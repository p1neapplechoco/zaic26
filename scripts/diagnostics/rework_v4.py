#!/usr/bin/env python3
"""Offline source preflight and reproducible DEV comparisons. Never reads HOLDOUT labels."""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.agent.runner import read_jsonl
from src.plan.experiments import (comparability, load_run_records, paired_report, partition_businesses,
                                  preparation_report, preset_config)
from src.plan.run_identity import question_digest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "partition", "compare", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("--data-dir", type=Path, default=ROOT / "data/train")
        sub.add_argument("--out", type=Path, required=True)
        if name in {"prepare", "run"}:
            sub.add_argument("--work-dir", type=Path, required=True)
        if name == "prepare":
            sub.add_argument("--businesses", nargs="+")
        if name == "partition":
            sub.add_argument("--salt", default="rework-v4")
        if name == "compare":
            sub.add_argument("--before", type=Path, required=True)
            sub.add_argument("--after", type=Path, required=True)
        if name == "run":
            sub.add_argument("--preset", choices=("source-only", "tools", "planner", "v4"), default="source-only")
            sub.add_argument("--partition", type=Path, required=True)
            sub.add_argument("--role", choices=("discovery", "calibration", "evaluation"), default="evaluation")
            sub.add_argument("--records", type=Path, required=True)
            sub.add_argument("--examples", type=Path)
            sub.add_argument("--base-url", default="http://localhost:8000/v1")
            sub.add_argument("--model", default="gemma")
            sub.add_argument("--workers", type=int, default=16)
            sub.add_argument("--overrides", default="{}", help="JSON PlanConfig overrides")
    args = parser.parse_args(argv)
    dev = json.loads((ROOT / "src/plan/splits.json").read_text())["dev"]
    code = 0
    if args.command == "prepare":
        report = preparation_report(args.data_dir, args.businesses or dev, args.work_dir)
        code = 0 if report["prepared_businesses"] == report["expected_businesses"] else 2
    elif args.command == "partition":
        report = {"salt": args.salt, **partition_businesses(dev, args.salt)}
    elif args.command == "compare":
        before, before_id = load_run_records(args.before)
        after, after_id = load_run_records(args.after)
        qs = [q for q in read_jsonl(args.data_dir / "questions.jsonl") if q["business_id"] in dev]
        # Only label the requested DEV cohort; no HOLDOUT reference rows enter the report.
        scope = set(before_id.get("business_ids", dev)) | set(after_id.get("business_ids", dev))
        qs = [q for q in qs if q["business_id"] in scope]
        expected = set(before_id.get("questions", [])) | set(after_id.get("questions", []))
        if expected:
            unresolved = expected - {question_digest(q) for q in qs}
            if unresolved:
                parser.error(f"comparison has {len(unresolved)} unresolved manifest question hashes in the DEV input; restore matching inputs")
            qs = [q for q in qs if question_digest(q) in expected]
        ids = {q["id"] for q in qs}
        gold = {r["id"]: r for r in read_jsonl(args.data_dir / "answers.jsonl") if r["id"] in ids}
        report = {**paired_report(qs, gold, before, after), "comparability": comparability(before_id, after_id)}
    else:
        from src.plan.eval import run_split
        groups = json.loads(args.partition.read_text())
        selected = [groups[k] for k in ("discovery", "calibration", "evaluation")]
        sets = list(map(set, selected))
        if any(not s or not s <= set(dev) for s in sets) or any(a & b for i, a in enumerate(sets) for b in sets[i + 1:]):
            parser.error("partition must contain disjoint, nonempty DEV-only business groups")
        overrides = json.loads(args.overrides)
        overrides["allowed_example_businesses"] = groups["discovery"]
        cfg = preset_config(args.preset, **overrides)
        print(json.dumps({"preset": args.preset, "role": args.role, "config": asdict(cfg)}, indent=2))
        frame = run_split(args.data_dir, groups[args.role], args.base_url, args.model, args.records, cfg,
                          args.work_dir, workers=args.workers, examples_path=args.examples)
        report = frame.attrs["validation"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(f"{args.command}: {args.out}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
