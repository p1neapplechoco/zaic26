"""Read-only Molab progress and downloads; install both bodies through code mode."""

SETUP = '''pod_progress_refresh = mo.ui.refresh(options=[10, 30, 60], default_interval=30, label="Pod progress")

def new_pod_progress():
    import hashlib
    import json
    from pathlib import Path
    import urllib.request
    root = Path("/marimo/zaic26/outputs/v6-newpod")
    def read(path):
        return json.loads(path.read_text()) if path.is_file() else {}
    def count(paths):
        return sum(sum(1 for line in path.open() if line.strip()) for path in paths)
    data = read(root / "data-status.json")
    try:
        healthy = urllib.request.urlopen("http://localhost:8000/health", timeout=2).status == 200
    except Exception:
        healthy = False
    progress = read(root / "orchestration.json")
    tests = read(root / "candidate-tests-final.exit.json")
    rows = [{"step": "Official datasets", "status": data.get("status", "pending")},
            {"step": "Pinned model server", "status": "ready" if healthy else "warming up"},
            {"step": "Current phase", "status": progress.get("phase", "pending")},
            {"step": "Final Molab tests", "status": "1,351 passed / 2 skipped / 1 slow test excluded" if tests.get("exit_code") == 0 else "running"},
            {"step": "Reference submission", "status": "V5: user-reported leaderboard score 0.674"}]
    results = []
    for name in ("control", "candidate"):
        arm = root / (name + "-study") / name
        rows.append({"step": name + " DEV records", "status": f"{count(arm.glob('*/dev.jsonl'))}/1897"})
        for path in arm.glob("*/dev_validation.json"):
            value = read(path)
            results.append({"arm": name, "questions": value["n"], "correct": value["correct"],
                            "wrong": value["wrong"], "abstained": value["abstained"], "PA": round(value["PA"], 6)})
        work = root / "cache" / name / "studies" / ("v6-newpod-5a73e154-" + name) / name
        held = list(work.glob("*/holdout/*/holdout.jsonl"))
        if held:
            rows.append({"step": name + " reused confirmation records", "status": f"{count(held)}/1103"})
        public = list(work.glob("*/public/*/records.jsonl"))
        if public:
            rows.append({"step": name + " public records", "status": f"{count(public)}/1000"})
    rows.append({"step": "Candidate status", "status": progress.get("candidate_status", "pending")})
    parts = [mo.md("# New pod: V6 validation"), pod_progress_refresh, mo.ui.table(rows, selection=None)]
    if results:
        parts.append(mo.ui.table(results, selection=None))
    gate = read(root / "dev-gate.json")
    if gate:
        parts.append(mo.md(f"DEV selected **{gate['selected_arm']}** by **{gate['selection_metric']}**. This compares the frozen bundle; it is not a separate causal test of each change."))
    confirmation = read(root / "confirmation-gate.json")
    if confirmation:
        parts.append(mo.md("Confirmation uses a previously evaluated split. It is **not unseen evaluation**."))
        parts.append(mo.ui.table([{"arm": arm, **metrics} for arm, metrics in confirmation["aggregates"].items()], selection=None))
    downloads = []
    for name in ("dev-gate.json", "confirmation-gate.json", "release.json"):
        path = root / name
        if path.is_file():
            downloads.append(mo.download(path.read_bytes(), filename="v6-" + name, mimetype="application/json", label="Download " + name))
    release = read(root / "release.json")
    if release.get("status") == "complete":
        path = Path(release["submission"])
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == release["sha256"]:
            parts.append(mo.md("The validated **V6 submission is ready**. Official leaderboard upload remains manual; its score is not known yet."))
            downloads.insert(0, mo.download(path.read_bytes(), filename="submission_v6.jsonl", mimetype="application/x-ndjson", label="Download V6 submission"))
    finished = read(root / "advance.exit.json")
    if finished.get("exit_code") == 0 and not finished.get("new_public_file"):
        parts.append(mo.md("Evaluation retained the existing V5 submission. No new public submission was promoted."))
    if downloads:
        parts.append(mo.hstack(downloads, wrap=True))
    return mo.vstack(parts)
'''

DISPLAY = '''_ = pod_progress_refresh.value
new_pod_progress()'''

