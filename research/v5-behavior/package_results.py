"""Verify completed diagnostics and checkpoint explicit artifacts to the private repo."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.molab_runtime import HubCheckpoint


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    out, fixed = (ROOT / "outputs" / name for name in ("v5-behavior", "v5-order-fix"))
    logs = ROOT / "outputs/v5-verification"
    for name in ("order-final-full-suite", "order-source-audit", "order-dev-replay", "order-confirmation"):
        assert read(logs / f"{name}.exit.json")["exit_code"] == 0, name
    assert read(fixed / "orchestration.json")["status"] == "complete"
    assert read(out / "orchestration.json")["status"] == "complete"
    replay = read(fixed / "replay-all-plans.json")
    assert not replay["fingerprints"]["implementation_changed_during_replay"]
    assert replay["fingerprints"]["sources_match_historical"]
    source = read(fixed / "source-audit/summary.json")
    assert all(sha(ROOT / name) == expected for name, expected in source["implementation"].items())
    assert source["source_fingerprints"] == read(out / "source-audit/summary.json")["source_fingerprints"]
    subprocess.run([sys.executable, "research/v5-behavior/summarize.py"], cwd=ROOT, check=True)
    secrets = [value.encode() for name in ("HF_TOKEN", "GH_TOKEN") if (value := os.environ.get(name))]

    def checked(path):
        payload = path.read_bytes()
        if any(secret in payload for secret in secrets):
            raise RuntimeError(f"credential found in selected artifact: {path.name}")
        return payload

    paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "--",
                                    "src", "scripts", "tests", "docs", "research/v5-behavior",
                                    "requirements.txt", "pytest.ini", "README.md"], cwd=ROOT, text=True).splitlines()
    with zipfile.ZipFile(fixed / "code_snapshot.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(set(paths)):
            path = ROOT / name
            if path.is_file():
                archive.writestr(name, checked(path))
    files = {}
    for folder, prefix in ((out, ""), (fixed, "order-fix/")):
        roots = {"selection.json", "orchestration.json", "code_snapshot.zip", "replay-all-plans.json", "replay-all-plans.details.jsonl"}
        for path in folder.rglob("*"):
            relative = path.relative_to(folder)
            if path.is_file() and (str(relative) in roots or relative.parts[0] in {"calibration", "evaluation", "source-audit"}) and path.suffix in {".json", ".jsonl", ".zip"}:
                files[prefix + str(relative)] = path
    for path in logs.rglob("*"):
        if path.is_file() and path.name not in {"package-results.log", "package-results.exit.json"} and path.suffix in {".json", ".jsonl", ".log"}:
            files["verification/" + str(path.relative_to(logs))] = path
    for path in Path(__file__).parent.iterdir():
        if path.is_file() and path.suffix in {".py", ".md"}:
            files["research/" + path.name] = path
    manifest = {name: {"sha256": sha(path), "bytes": path.stat().st_size} for name, path in sorted(files.items())}
    for path in files.values():
        checked(path)
    verification = {"source_commit": args.source_commit, "semantic_version": 25,
                    "source_matches_frozen_audit": True, "raw_public_sources_unchanged": True,
                    "dev_sources_match_historical": True, "final_replay": replay["paired"]["after"]["all"],
                    "cohorts_reused_for_order_confirmation": True, "default_flags_promoted": False,
                    "artifact_manifest": manifest}
    target = fixed / "final-verification.json"
    target.write_text(json.dumps(verification, ensure_ascii=False, indent=2) + "\n")
    files["order-fix/final-verification.json"] = target
    backup = HubCheckpoint("pineapplechoco/zaic26-molab-plan-v4-tools", "diagnostics/2026-11-09-v5-behavior", files, 180)
    backup.flush(final=True)
    receipt = {"repo": backup.repo_id, "prefix": backup.prefix, "revision": backup.last_revision,
               "files": len(files), "source_commit": args.source_commit, "verification_sha256": sha(target)}
    (fixed / "backup-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
