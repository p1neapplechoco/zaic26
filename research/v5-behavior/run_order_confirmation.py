"""Fresh controls for the prompt/grammar ordering repair on reused diagnostic cohorts."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.molab_runtime import HubCheckpoint

OUT = ROOT / "outputs/v5-order-fix"
LOGS = ROOT / "outputs/v5-verification"
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
ALIAS = f"gemma-{REVISION[:12]}-{REVISION[:12]}"


def write(value):
    path = OUT / "orchestration.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def main():
    env = dict(os.environ, MODEL_REVISION=REVISION, TOKENIZER_REVISION=REVISION, MAX_MODEL_LEN="32768")
    OUT.mkdir(parents=True, exist_ok=True)
    state = {"status": "running", "completed": [], "started_at": time.time(), "diagnostic_only": True,
             "cohorts_reused": True, "promotion": False,
             "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    write(state)
    base = [sys.executable, "research/v5-behavior/run_paired.py", "--output", str(OUT),
            "--work-dir", "outputs/v5-behavior/inference-cache", "--model", ALIAS,
            "--expected-model", "google/gemma-4-12B-it"]
    subprocess.run(base + ["--action", "plan"], cwd=ROOT, env=env, check=True)
    assert json.loads((OUT / "selection.json").read_text()) == json.loads((ROOT / "outputs/v5-behavior/selection.json").read_text())
    for phase in ("calibration", "evaluation"):
        for arm in ("source-control", "combined"):
            state.update(phase=phase, arm=arm)
            write(state)
            started = time.monotonic()
            with (LOGS / f"order-{phase}-{arm}.log").open("w") as log:
                result = subprocess.run(base + ["--action", "run", "--phase", phase, "--arm", arm],
                                        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            if result.returncode:
                state.update(status="failed", exit_code=result.returncode)
                write(state)
                raise RuntimeError(f"order confirmation failed: {phase}/{arm}")
            state["completed"].append({"phase": phase, "arm": arm, "wall_time_s": time.monotonic() - started})
            write(state)
            files = {str(path.relative_to(OUT)): path for path in OUT.rglob("*")
                     if path.is_file() and path.suffix in {".json", ".jsonl", ".zip"}}
            checkpoint = HubCheckpoint("pineapplechoco/zaic26-molab-plan-v4-tools",
                                       "diagnostics/2026-11-09-v5-behavior/order-fix", files, 180)
            checkpoint.flush(final=True)
            state["hf_revision"] = checkpoint.last_revision
            write(state)
        subprocess.run(base + ["--action", "report", "--phase", phase, "--arm", "combined"], cwd=ROOT, env=env, check=True)
    state.update(status="complete", completed_at=time.time())
    write(state)


if __name__ == "__main__":
    main()
