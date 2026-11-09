"""Read-only live release dashboard; install the two bodies through code mode."""

SETUP = '''def make_v5_release_refresh():
    import marimo
    return marimo.ui.refresh(options=[30, 60, 300], default_interval=60, label="Release progress")

v5_release_refresh = make_v5_release_refresh()

def v5_release_dashboard():
    import json
    from pathlib import Path
    import marimo
    root = Path("/marimo/zaic26-v5/outputs/v5-submission")
    def read(path):
        return json.loads(path.read_text()) if path.is_file() else {}
    state = read(root / "release-status.json")
    parts = [marimo.md("# New submission run"), v5_release_refresh,
             marimo.md(f"Phase: **{state.get('phase', 'preflight')}**. DEV selection: **{state.get('selected_arm', 'pending')}**. Approved configuration: **{state.get('approved_arm', 'pending')}**.")]
    rows = []
    for name in ("control", "compact", "combined"):
        records = list((root / "dev-study" / name).glob("*/dev.jsonl"))
        path = records[0] if records else None
        count = sum(1 for line in path.open() if line.strip()) if path else 0
        arm = read(path.parent / "status.json") if path else {}
        rows.append({"configuration": name, "DEV questions saved": count, "expected": 1897,
                     "status": arm.get("status", "pending"), **arm.get("summary", {})})
    parts.append(marimo.ui.table(rows, selection=None))
    gate = read(root / "holdout-aggregate.json")
    if gate:
        parts.extend([marimo.md("HOLDOUT confirmation: aggregate results only."),
                      marimo.ui.table([{"configuration": k, **v} for k, v in gate["arms"].items()], selection=None)])
    public = list((root / "local").glob("studies/*/*/*/public/*/records.jsonl"))
    if public:
        count = sum(1 for line in public[0].open() if line.strip())
        parts.append(marimo.md(f"Public predictions saved: **{count}/1000**."))
    if state.get("error"):
        parts.append(marimo.md(f"Run stopped: `{state['error']}`"))
    file = root / "deliverables/submission.jsonl"
    info = read(root / "deliverables/info.json")
    if state.get("phase") == "complete" and file.is_file():
        parts.extend([marimo.md(f"Validated: **{info['questions']} questions**, **{info['abstained']} abstentions**. SHA-256: `{info['sha256']}`. Leaderboard score is pending your upload."),
                      marimo.download(file.read_bytes(), filename="submission-v5.jsonl", label="Download new submission")])
    return marimo.vstack(parts)
'''

DISPLAY = '''_ = v5_release_refresh.value
v5_release_dashboard()
'''
