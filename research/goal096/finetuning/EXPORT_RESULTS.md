# Pinned synthetic initial-plan export

The V45 research exporter produced **18 training and 6 validation sequences,
zero quarantines**. DEV newly certified targets remain **zero**. No weight
training, GPU/pretrained-model inference, network or production edit was made.

Inputs are the finalized teaching manifest `8b68b85a…`, all 58 pinned main-source
files, V45 source freeze `1313961b…`, the unchanged 238+18 R1 corpus `a55ffa31…`,
the V45 serving config and cached Gemma revision `43c9d014…` tokenizer/template.
The exporter verifies physical source files and authored world digests including
calendar boundaries, then rebuilds six real native contexts in proper split
layouts. Rebuilt profile projections match the teaching certificates; current
requirements, DSL surface, intent/scope and execution-hash checks pass.

Initial prompts use real profiles, NameIndex/Grounder, native lexical retrieval
with `n_examples=2`, compact `build_messages`, deterministic evidence and the
native decoder schema. The schema is a pinned protocol sidechannel, not inserted
into prompt text. No capability filter or retrieval-policy change was added.
Native same-business exclusion prevents self-target retrieval; all six validation
teachers remain absent from R1. The 238 existing DEV examples may appear as
**loss-masked serving-context demonstrations**; no DEV row is a supervised target.

Each target is ordered canonical plan JSON followed by native `<turn|>`, with
thinking=True. Every constructed sequence is a token-exact prefix of its native
completed chat; labels before the target are -100 and all target/EOT positions
are supervised. No truncation is used. Maximum sequence lengths are **14,589
training / 12,380 validation**, below the 16,384 cap; prompt ranges are
9,890–14,497 and 9,932–12,343 respectively.

These are explicitly **reconstructed initial contexts**, not saved model replies
or reasoning trajectories. Native preflight/direct-source replay returns a result
for **5 training and 1 validation** questions; a real full pipeline could bypass
the planner for them. That assessment is recorded separately and its numerical
result is discarded. Retrieval/response-format/teacher/profile/source hashes are
provenance only. Curated request/reference certificates and numerical executions
are not model inputs or targets.

Eight focused tests pass in 11.40s. They reject changed teacher pairs, answer
fields, stale profiles and modified physical sources; verify exact native initial
messages/response format using an in-process capture stub without inference;
check validation and self-target exclusions; and verify assistant-only masks,
native EOT and overlength rejection. All tests and rebuilds used workspace/home
cache scratch paths, not `/tmp`.

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests/v45-tmp .venv/bin/python -m pytest -q research/goal096/finetuning/test_export_initial_plans.py --basetemp local/goal096-sft-tests/final -o cache_dir=local/goal096-sft-tests/cache
TMPDIR=/home/pineapple/.cache/zaic26-tests/v45-tmp .venv/bin/python research/goal096/finetuning/export_initial_plans.py --work-root local/goal096-sft-export-v45 --output-dir research/goal096/finetuning/export-v45 --max-length 16384
```

Minimal upload whitelist for this gate:

- `export_initial_plans.py`, `test_export_initial_plans.py`, `EXPORT_RESULTS.md`.
- `PILOT_SPEC.json`, `VERIFICATION.json`.
- `export-v45/manifest.json`, `export-v45/train.jsonl`,
  `export-v45/validation.jsonl`, `export-v45/quarantine.json`.

Also retain the already approved `research/goal096/teaching` manifest, sidecars,
certificate, R1 file and pinned authoring modules, plus the V45 source/config
snapshot and tokenizer pins. The native rebuild directory
`local/goal096-sft-export-v45` is reproducible scratch and need not be uploaded.
This gate establishes export readiness, not an adapter quality or PA result.
