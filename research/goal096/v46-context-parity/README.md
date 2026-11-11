# V45 → frozen V46 source-context parity

This is a reference-blind replay audit, not inference, rescoring, or answer overrides. No ground-truth/reference answer file is read. The staged expected answers are V45's saved native execution outputs, including wrong outputs. No model/GPU/network call is made by these scripts.

## Already established locally

- All 14 saved rendered Business profiles are exactly equal between V45 and V46. Every encountered profile for each business is internally consistent within each run.
- 912 unique `(business, as-of, exact final-plan JSON)` keys occur among answered samples in both runs. Every shared key has identical saved typed-answer hashes; zero mismatches.
- V45 has 1,831 answered samples plus 46 answered direct source plans. The payload covers all **1,877 cases /1,060 unique executions**, including numeric, percent, list, table, categorical, date, and boolean outputs. Every answered sample has a valid final plan.
- All 14 raw/semantic context fingerprints match. Of 56 prepared files, 24 are byte-identical; every raw and semantic DuckDB file differs in bytes, plus semantic JSON for dev_005/006/012/013. Rendered profiles still match. Only `examples.jsonl` differs among the 58 frozen implementation entries.

`payload/manifest.json` records these facts and the original V45/V46 terminal records hashes. Each replay case carries the exact original record-line hash, run ID, question hash, final plan hash, saved typed-answer hash, and saved SQL hash. Question text, examples, prompts, scores, and reference answers are omitted. Payload files are SHA-pinned by the manifest. Its independently reviewed pin is:

```text
a0ca5ea285cd0e9bca9afbc581d4a5b7d6ccd6848e4634ae7ecf2eaa770ee36f
```

## Root-only live replay

Root transfers `replay-bundle.tar.gz` to the pod, checks its adjacent recorded SHA256, and extracts it into a new audit directory. It contains only `replay.py`, this README, and the compact payload. No V45 terminal archive download is required.

Run in a **fresh Python process**, using the existing V46 evaluation environment:

```sh
/marimo/zaic26-evaluation-venv/bin/python /path/to/audit/replay.py \
  --payload /path/to/audit/payload \
  --manifest-sha256 a0ca5ea285cd0e9bca9afbc581d4a5b7d6ccd6848e4634ae7ecf2eaa770ee36f \
  --source-root /marimo/zaic26-v46 \
  --prepared /marimo/zaic26-v46/local/v46-goal/public \
  --out /marimo/zaic26-v6/outputs/v46-context-parity
```

The output directory must be new and outside the prepared data and source implementation directories. The helper pins all frozen source files, all 56 prepared files, and all 97 declared source inputs before replay and verifies them again after completion. It disables Python bytecode writes and blocks socket, subprocess, and shell-system calls. It loads semantic caches only with `load_semantic`; it never calls preparation, repair, a model client, or training code. Native semantic connections are read-only.

It recreates the actual rendered profile from each live V46 context and reports capability/provenance/profile-path differences separately in `contexts.json`. It evaluates each unique baseline plan once, then reports every sample/direct case separately in `results.jsonl`. Native `Unanswerable` results and execution errors remain visible. Strict equality, numeric representation, row/list order, and uniquely resolvable source-label variants are different categories; none of the latter count as exact parity. Progress is printed every 50 unique executions.

`summary.json` is terminal only after every case is accounted for and frozen inputs are unchanged. `strict_all_equal:true`, zero replay errors, and all rendered profiles equal would establish logical output parity for **all saved answered V45 plans**, including every numeric/table sample. It does not establish equality for every possible query or every underlying source fact, nor isolate retrieval from batching/model nondeterminism.

The author did not execute the helper against the live pod. Root owns that execution. `replay.py --self-test` exercises the pure comparison/trace logic locally. `stage_payload.py` reproduces the local payload in a new `payload` directory from the saved terminal records; it intentionally refuses to overwrite the existing staged payload.
