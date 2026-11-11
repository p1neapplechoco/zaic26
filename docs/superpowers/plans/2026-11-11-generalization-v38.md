# V38 Generalization Implementation Plan

> **For agentic workers:** Use independent implementation tasks with focused tests; root owns deployment, review, scoring and reporting. Steps use checkbox syntax for tracking.

**Goal:** Measure the frozen pipeline's dependence on examples and deterministic intent checks, its sensitivity to equivalent inputs, and its readiness for planner fine-tuning.

**Architecture:** Separate research companions call the exact frozen V38 pipeline against existing read-only prepared contexts. A frozen input-only study manifest defines paired cases; all inference completes before official labels are parsed. Production modules and weights are unchanged.

**Tech Stack:** Existing Python environment, pytest, DuckDB, marimo code mode and the pinned Gemma vLLM service.

**Spec:** `docs/superpowers/specs/2026-11-11-generalization-v38-design.md`

## Global constraints

- Use V38 source freeze `e83c2f9c67ce09a1c0061efadde0c1cf4c5506dae215357437334ce1cfb157dc`.
- Use prepared receipt `c0fd6616ce6a47f0c4d49021fd6052686848c06ceb27b9a398d641dd9355001b` and existing source/config/model pins.
- No source/weight edits, new dependencies, answer-based case selection, reference-fed inference, or overwriting previous evidence.
- No claim of untouched business testing or a completely rule-free arm.

## Review focus

- Reuse after a different manifest/config/model must fail.
- Partial studies must not parse or score labels.
- Every original question stays in the denominator, including solve exceptions.
- Variants retain original sampling IDs and differ only in the documented input/config.
- Synthetic adapter failures must not be called production metadata failures.

## Tasks

### 1. Frozen paired inference harness

Files: `scripts/diagnostics/generalization_v38.py`, `tests/test_generalization_v38.py`.

- [x] Write and observe failing tests for deterministic label-free cohort selection, exact treatment configs, complete seven-condition matrix, incompatible resume and incomplete scoring.
- [x] Implement `prepare`, `run` and `score` commands with immutable study identity, case journal and complete-cohort label barrier.
- [x] Run focused tests, fake-client smoke and an actual frozen pipeline/engine/compiler smoke with fake model replies, including date-bearing SQL traces; inspect provenance handling.

### 2. Input robustness and training readiness

Files: `scripts/diagnostics/generalization_schema_probe.py`, `tests/test_generalization_schema_probe.py`; diagnostic and paraphrase artifacts under the evidence directory.

- [x] Test fictional source invariance under documented renaming, then execute the frozen native adapters and engine.
- [x] Author input-only paraphrases and independently review semantic equivalence before use.
- [x] Audit current log/trainer compatibility and count candidate DEV planner examples; exclude public/holdout from any training proposal.

### 3. Execute and verify

- [x] Deploy only reviewed companions through marimo; prepare and pin the pilot before inference.
- [x] Run the paired matrix and reviewed wording addendum, saving checkpoints locally during execution.
- [x] Recompute terminal scores locally, check paired denominator/config/input equality and hash provenance.
- [x] Report uncertainty, repeated-control variation and fine-tuning recommendation; publish notebook downloads and mark evidence state complete only after verification.
