# Packaging verification — 2026-11-14

Selected baseline remains **V45**, historical public PA **0.931**. These checks
validate packaging; they do not constitute a new accuracy measurement.

- `pytest tests/test_docker_submission.py tests/test_plan_launch.py -q`:
  **21 passed**. Includes exact frozen source/config checks and real source
  preparation/planner execution on fictional sales with a fake model client.
- `docker build --network none --target validate ...`: passed.
- CPU smoke with `--network none`, `/data:ro` and `/result`: ordered typed
  abstentions and per-question logs; normal mode refuses missing local weights.
- Notebook schema and Python/shell syntax: passed.
- JupyterLab 4.6.6 host smoke: starts on port 9777; token `zac2026` authenticates,
  and the guide's password configuration is accepted.
- Dependency resolution: 267 pinned packages for Python 3.13; CUDA build tools
  constrained to 13.2. CUDA base-image manifest and matching FlashInfer kernel
  indexes exist. Full GPU dependency installation has not been executed here.
- Build context contains the explicit packaging allowlist. Credential-pattern
  scan includes the unpacked release; no detected credentials. Frozen training
  demonstrations are the intentional retrieval asset.

**Still required on the target GPU machine:** build the complete weighted image,
run inference with networking disabled, compare shell/notebook answers and
timings, then export, checksum, reload and test the submitted image. This machine
has about 15 GB free and a 4 GB GPU; model weights alone occupy 23.9 GB. No final
submission image archive or new GPU accuracy result was produced here.
