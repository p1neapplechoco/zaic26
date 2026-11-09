"""Run the frozen diagnostic matrix on molab; no tuning or promotion."""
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

OUT = ROOT / "outputs/v5-behavior"
LOGS = ROOT / "outputs/v5-verification"
REVISION = "43c9d014b231474fa7212dbb48a762566c2b255d"
ALIAS = f"gemma-{REVISION[:12]}-{REVISION[:12]}"


def write(value):
    temp = OUT / "orchestration.tmp"
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(OUT / "orchestration.json")


def checkpoint():
    files = {}
    for name in ("selection.json", "orchestration.json", "code_snapshot.zip", "replay-all-plans.json", "replay-all-plans.details.jsonl"):
        if (OUT / name).is_file():
            files[name] = OUT / name
    for phase in ("calibration", "evaluation", "source-audit"):
        for path in (OUT / phase).rglob("*"):
            if path.is_file() and path.suffix in {".json", ".jsonl"}:
                files[str(path.relative_to(OUT))] = path
    backup = HubCheckpoint("pineapplechoco/zaic26-molab-plan-v4-tools",
                           "diagnostics/2026-11-09-v5-behavior", files, interval_seconds=180)
    backup.flush(final=True)
    return backup.last_revision


def main():
    env = dict(os.environ, MODEL_REVISION=REVISION, TOKENIZER_REVISION=REVISION, MAX_MODEL_LEN="32768")
    state = {"status": "waiting_for_verified_replay_and_preparation", "started_at": time.time(), "completed": [],
             "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             "diagnostic_only": True, "promotion": False, "arm_order": "source-control,intent,facts,compact,structured,combined"}
    OUT.mkdir(parents=True, exist_ok=True)
    write(state)
    for name in ("task2-harness-prepare", "dev-all-plan-replay"):
        path = LOGS / (name + ".exit.json")
        while not path.is_file():
            time.sleep(5)
        result = json.loads(path.read_text())
        passed = (result.get("calibration") == result.get("evaluation") == 0
                  if name == "task2-harness-prepare" else result.get("exit_code") == 0)
        if not passed:
            raise RuntimeError(f"prerequisite failed: {name}")
    replay = json.loads((OUT / "replay-all-plans.json").read_text())
    if replay["fingerprints"]["implementation_changed_during_replay"]:
        raise RuntimeError("replay ran across a source change")
    for phase, arms in (("calibration", ("source-control", "intent", "facts", "compact", "structured", "combined")),
                        ("evaluation", ("source-control", "combined"))):
        for arm in arms:
            state.update(status="inference", phase=phase, arm=arm)
            write(state)
            started = time.monotonic()
            cmd = [sys.executable, "research/v5-behavior/run_paired.py", "--action", "run", "--phase", phase,
                   "--arm", arm, "--model", ALIAS, "--expected-model", "google/gemma-4-12B-it",
                   "--work-dir", "outputs/v5-behavior/inference-cache"]
            with (LOGS / f"matrix-{phase}-{arm}.log").open("w") as log:
                result = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            if result.returncode:
                state.update(status="failed", exit_code=result.returncode)
                write(state)
                raise RuntimeError(f"diagnostic arm failed: {phase}/{arm}")
            state["completed"].append({"phase": phase, "arm": arm, "wall_time_s": time.monotonic() - started})
            try:
                state["hf_revision"] = checkpoint()
            except Exception as exc:
                state["checkpoint_error"] = type(exc).__name__
            write(state)
        result = subprocess.run([sys.executable, "research/v5-behavior/run_paired.py", "--action", "report", "--phase", phase], cwd=ROOT, env=env)
        if result.returncode:
            raise RuntimeError(f"report failed: {phase}")
    state.update(status="complete", completed_at=time.time())
    write(state)
    state["hf_revision"] = checkpoint()
    write(state)


if __name__ == "__main__":
    main()
