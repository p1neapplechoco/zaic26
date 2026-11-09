"""Collect a completed Molab release into the root-managed worktree."""
import argparse
import base64
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

WORKTREE = Path("/home/pineapple/.codex/worktrees/da66/zaic26")
HELPER = Path("/home/pineapple/.agents/skills/marimo-pair/scripts/execute-code.sh")
MARKER = "ZAIC26_RELEASE_EXPORT="
REQUIRED = {"submission.jsonl", "config.json", "info.json", "dev-comparison.json",
            "holdout-aggregate.json", "source-freeze.json", "release-status.json", "public-run-info.json"}
LOGS = {"tests-red.log", "tests-green.log", "tests-green-final.log"}

# This exporter only reads named release artifacts; it never opens question records or references.
EXPORT = r'''
import base64, json
from pathlib import Path
out = Path("/marimo/zaic26-v5/outputs/v5-submission")
state = json.loads((out / "release-status.json").read_text())
if state.get("phase") != "complete":
    raise RuntimeError("release is incomplete; no artifacts exported")
files = {name: (out / "deliverables" / name).read_bytes() for name in
         ("submission.jsonl", "config.json", "info.json", "holdout-aggregate.json")}
public_info = (Path(state["public"]["submission"]).resolve().parent / "info.json").resolve()
if not public_info.is_relative_to(out.resolve()):
    raise RuntimeError("public run metadata resolves outside the release output directory")
files["public-run-info.json"] = public_info.read_bytes()
for name in ("source-freeze.json", "release-status.json", "tests-red.log", "tests-green.log", "tests-green-final.log"):
    if (out / name).is_file():
        files[name] = (out / name).read_bytes()
study = json.loads((out / "dev-selection.json").read_text())
comparison = {"selected_arm": study["selected_arm"], "arms": {
    name: {key: arm.get(key) for key in ("run_id", "config", "eligible", "summary")}
    for name, arm in study["arms"].items()}, "comparability": study.get("comparability")}
files["dev-comparison.json"] = json.dumps(comparison, allow_nan=False, indent=2).encode()
print("ZAIC26_RELEASE_EXPORT=" + json.dumps({name: base64.b64encode(data).decode() for name, data in files.items()}))
'''


def parse_output(output):
    """The helper decodes SSE stdout events; consume one marked JSON export."""
    matches = [line[len(MARKER):] for line in output.splitlines() if line.startswith(MARKER)]
    if len(matches) != 1:
        raise ValueError("execute-code did not return exactly one release export")
    return json.loads(matches[0])


def strict_json(data):
    def unique(pairs):
        row = {}
        for key, value in pairs:
            if key in row:
                raise ValueError("duplicate JSON key")
            row[key] = value
        return row
    result = json.loads(data, object_pairs_hook=unique)
    json.dumps(result, allow_nan=False)
    return result


def verify_files(payload):
    if not REQUIRED <= set(payload) or set(payload) - REQUIRED - LOGS:
        raise ValueError("export does not match the release artifact whitelist")
    files = {name: base64.b64decode(data, validate=True) for name, data in payload.items()}
    info, state = (strict_json(files[n]) for n in ("info.json", "release-status.json"))
    public = info.get("public", {})
    if public.get("complete_public") is not True or public.get("preview") is not False:
        raise ValueError("artifact must be the complete public release, not a preview")
    digest = hashlib.sha256(files["submission.jsonl"]).hexdigest()
    if state.get("phase") != "complete" or info.get("sha256") != digest:
        raise ValueError("release is incomplete or submission SHA256 does not match info")
    if state.get("artifact", {}).get("sha256", digest) != digest:
        raise ValueError("submission SHA256 does not match the completion receipt")
    rows = [strict_json(line) for line in files["submission.jsonl"].splitlines()]
    ids = [row.get("id") for row in rows]
    if len(rows) != 1000 or any(not isinstance(qid, str) or not qid for qid in ids) or len(set(ids)) != 1000:
        raise ValueError("submission must contain 1000 unique question IDs")
    if "expected_ids" in public and ids != public["expected_ids"]:
        raise ValueError("submission order does not match the released question IDs")
    sys.path.insert(0, str(WORKTREE))
    from src.agent.answers import coerce_answer
    for row in rows:
        if row.get("type") == "abstain":
            valid = row == {"id": row["id"], "type": "abstain"}
        else:
            typed, error = coerce_answer(row.get("type"), row.get("reason") if row.get("type") == "unanswerable" else row.get("answer"))
            valid = error is None and row == {"id": row["id"], **(typed or {})}
        if not valid:
            raise ValueError("submission contains an invalid typed answer")
    counts = dict(Counter(row["type"] for row in rows))
    if (info.get("questions") != 1000 or info.get("by_type") != counts or
            info.get("abstained") != counts.get("abstain", 0) or info.get("answered") != 1000-counts.get("abstain", 0)):
        raise ValueError("submission counts do not match info")
    dev, held, config = (strict_json(files[n]) for n in ("dev-comparison.json", "holdout-aggregate.json", "config.json"))
    public_run = strict_json(files["public-run-info.json"])
    if (public_run.get("status") != "complete" or public_run.get("preview") is not False or
            public_run.get("complete_public") is not True or public_run.get("expected_ids") != ids or
            public_run.get("identity", {}).get("config") != config or not public_run.get("run_id") or
            public_run["run_id"] != public.get("run_id")):
        raise ValueError("public run metadata does not match the completed file, configuration and run identity")
    approved = held["approved_arm"]
    if (info.get("approved_arm") != approved or state.get("approved_arm") != approved or
            held["selected_arm"] != dev["selected_arm"] or approved not in {"control", dev["selected_arm"]} or
            config != dev["arms"][approved]["config"]):
        raise ValueError("artifact configuration does not match the frozen release decision")
    for data in files.values():
        data.decode("utf-8")
    strict_json(files["source-freeze.json"])
    return files


def report_text(files):
    info, dev, held, freeze = (strict_json(files[n]) for n in
                             ("info.json", "dev-comparison.json", "holdout-aggregate.json", "source-freeze.json"))
    lines = ["# V5 generated submission", "", "Fresh full DEV selected one complete configuration. Aggregate HOLDOUT compared that choice with the fresh source-fix control before public generation.", "",
             f"Frozen DEV choice: **{dev['selected_arm']}**. Approved public configuration: **{held['approved_arm']}**.", "",
             "| DEV arm | Correct | Wrong | Abstained | PA | Precision | Coverage |", "|---|---:|---:|---:|---:|---:|---:|"]
    def row(name, m):
        return f"| {name} | {int(m['correct'])} | {int(m['wrong'])} | {int(m['n']-m['correct']-m['wrong'])} | {m['PA']:.6f} | {m['precision']:.6f} | {m['coverage']:.6f} |"
    lines.extend(row(name, arm["summary"]) for name, arm in dev["arms"].items() if arm.get("summary") and arm["summary"].get("precision") is not None)
    lines += ["", "DEV denominator: 1,897 questions across 20 businesses. Examples exclude each question's own business; DEV remains development evidence.", "",
              "| HOLDOUT arm | Correct | Wrong | Abstained | PA | Precision | Coverage |", "|---|---:|---:|---:|---:|---:|---:|"]
    lines.extend(row(name, m) for name, m in held["arms"].items() if m.get("precision") is not None)
    chosen, control = held["arms"][held["approved_arm"]], held["arms"]["control"]
    delta = int(chosen["correct"]-chosen["wrong"]-control["correct"]+control["wrong"])
    lines += ["", f"HOLDOUT denominator: 1,103 questions across 10 businesses. Approved configuration versus fresh control: **{delta:+d} net points**. Adoption requires complete validation, precision ≥0.90, and selected net points at least the control; otherwise only the control may be used.", "",
              "Historical v4 HOLDOUT: 955 correct / 56 wrong / 92 abstained, PA 0.815050 and precision 0.944609. Historical differences are descriptive and did not set the adoption threshold.", "",
              f"Generated **{info['questions']}** public predictions: **{info['answered']} answered / {info['abstained']} abstained**. SHA256 confirms this is the exact final file validated on the pod; released ID order, public configuration and typed JSON formats were also checked during collection. No leaderboard upload or measured leaderboard gain is claimed.", "",
              f"Pod base commit (dirty checkout; exact source hashes in `source-freeze.json`): `{freeze.get('provenance', {}).get('git_commit')}`. Exact source, protocol, model and tokenizer identities are retained in the collected artifacts.", "",
              "Exact public run metadata and the ordered released IDs are preserved in `submissions/rework_v5/public-run-info.json`.", "",
              f"Submission: [`submissions/rework_v5/submission.jsonl`](../../submissions/rework_v5/submission.jsonl). SHA256: `{info['sha256']}`.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--session")
    args = parser.parse_args(argv)
    if Path(__file__).resolve().parents[2] != WORKTREE or not os.environ.get("MARIMO_TOKEN"):
        raise RuntimeError("run from the root-managed worktree with MARIMO_TOKEN set")
    # The dedicated help(cm) inspection must already have succeeded for this live session.
    code = "import subprocess, sys\n_r = subprocess.run([sys.executable, '-c', " + repr(EXPORT) + "], capture_output=True, text=True)\nif _r.returncode: raise RuntimeError(_r.stderr)\nprint(_r.stdout, end='')"
    command = ["bash", str(HELPER), "--url", args.url]
    if args.session:
        command += ["--session", args.session]
    result = subprocess.run(command + ["-"], input=code, capture_output=True, text=True, check=True, timeout=120)
    files = verify_files(parse_output(result.stdout))
    dest = WORKTREE / "submissions/rework_v5"
    report = WORKTREE / "research/v5-submission/REPORT.md"
    writes = {dest / name: data for name, data in files.items()}
    writes[report] = report_text(files).encode()
    for path, data in writes.items():
        if path.exists() and path.read_bytes() != data:
            raise RuntimeError(f"refusing to overwrite a different collected artifact: {path}")
    for path, data in writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        temporary.replace(path)
    print(json.dumps({"submission": str(dest / "submission.jsonl"), "report": str(report), "sha256": strict_json(files["info.json"])["sha256"]}, indent=2))


if __name__ == "__main__":
    main()
