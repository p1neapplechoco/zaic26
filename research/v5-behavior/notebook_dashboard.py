def v5_behavior_status():
    """Read saved molab diagnostics; rendering never starts experiments."""
    import json
    from pathlib import Path
    import marimo

    root = Path("/marimo/zaic26-v5")
    verification = root / "outputs/v5-verification"
    study = root / "outputs/v5-behavior"
    repaired = root / "outputs/v5-order-fix"

    def read(path):
        return json.loads(path.read_text()) if path.is_file() else None

    checks = []
    for name in ("task1-driver-green", "task2-mixed-fact-reviewed-green", "task3-review-green",
                 "task4-connected-final-green", "final-full-suite", "source-audit", "dev-all-plan-replay",
                 "task3-order-green", "order-final-full-suite", "order-dev-replay"):
        result = read(verification / (name + ".exit.json"))
        status = ("passed" if result["exit_code"] == 0 else "failed — see log") if result else "pending/running"
        checks.append({"check": name, "status": status})
    parts = [marimo.md("# V5 implementation and behavior checks"),
             marimo.md("Candidate: `/marimo/zaic26-v5`. Most checks and every model experiment run on molab. Optional planner features remain off by default."),
             marimo.ui.table(checks, selection=None)]
    source = read(study / "source-audit/summary.json")
    if source:
        parts.append(marimo.md(f"Source audit: **{source['prepared']}/{source['expected']} businesses prepared**, semantic cache version {source['semantic_version']}. Public sources only."))
    replay = read(study / "replay-all-plans.json")
    if replay:
        pair = replay["paired"]
        rows = [{"arm": arm, **pair[arm]["all"]} for arm in ("before", "after")]
        parts.extend([marimo.md("Saved DEV plans: executor counterfactual, not fresh model accuracy."),
                      marimo.ui.table(rows, selection=None)])
    rows = []
    for folder, version in ((study, "initial prototype"), (repaired, "order repair")):
        for path in sorted(folder.glob("*/paired-report.json")):
            for arm, result in read(path)["arms"].items():
                rows.append({"version": version, "phase": path.parent.name, "arm": arm, **result["after"]["all"],
                             "net_points_vs_fresh_control": result["net_points"]})
    if rows:
        parts.extend([marimo.md("Fresh paired DEV screen: discovery-only examples; small diagnostic cohorts, no promotion."),
                      marimo.ui.table(rows, selection=None)])
    active = repaired if (repaired / "orchestration.json").exists() else study
    orchestration = read(active / "orchestration.json")
    if orchestration:
        phase, arm = orchestration.get("phase", "preparation"), orchestration.get("arm", "")
        records = active / phase / arm / "records.jsonl"
        completed_questions = len(records.read_text().splitlines()) if records.is_file() else 0
        total = 4 if active == repaired else 8
        parts.append(marimo.md(f"Model study: **{orchestration['status']}**. {len(orchestration['completed'])}/{total} arm runs completed. Current: {phase} {arm}, {completed_questions}/20 questions saved."))
    parts.append(marimo.md("Decoder probe: 8/8 requests parsed; 7/8 passed runtime validation; 6/8 matched expected synthetic shapes. Both top-k mismatches are retained in the artifacts."))
    if (active / "code_snapshot.zip").is_file():
        parts.append(marimo.download(data=(active / "code_snapshot.zip").read_bytes(), filename="zaic26-v5-source.zip", label="Download source snapshot"))
    report = root / "research/v5-behavior/REPORT.md"
    if report.is_file():
        parts.append(marimo.download(data=report.read_bytes(), filename="v5-behavior-report.md", label="Download validation report"))
    return marimo.vstack(parts)


v5_behavior_status()
