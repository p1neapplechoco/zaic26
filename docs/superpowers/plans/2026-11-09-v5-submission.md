# V5 validated submission execution plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans or superpowers:subagent-driven-development. Steps use checkbox syntax.

**Goal:** Generate a new, validated 1,000-row submission on molab and commit/push the implementation, run protocol, aggregate results and submission file.

**Architecture:** Reuse the existing identity-scoped DEV study, aggregate HOLDOUT evaluation, and public-generation APIs. Freeze one configuration before HOLDOUT; preserve the original submission and all diagnostics. No leaderboard upload.

**Tech Stack:** Python, marimo-pair, DuckDB, pinned Gemma4-12B/vLLM, private HF checkpoints, Git.

**Spec:** The user's latest authorization extends the implementation spec at `docs/superpowers/specs/2026-11-09-v5-behavior-design.md` to new submission generation and Git push. It supersedes that spec's previous no-public-generation scope for this release only.

## Global constraints

- Execute all evaluation and generation on `/marimo/zaic26-v5`; use fresh subprocesses and marimo code mode for notebook changes.
- Keep model/tokenizer revision `43c9d014b231474fa7212dbb48a762566c2b255d`, three samples, 4,096 tokens, two repairs, temperature 0.6, lexical retrieval and legacy cutoff handling.
- Use 64 workers, one arm at a time, against the existing server's 64-sequence capacity. Keep runtime identical across comparisons.
- Use the full existing example pool, with its existing same-business exclusion, for compatibility with the production baseline. No HOLDOUT examples or public correctness labels.
- Freeze source/model/data/example identities. Never mix records from incompatible runs. Keep raw HOLDOUT records local; publish aggregate metrics only.
- Use the existing private HF repository for run checkpoints. Keep credentials, raw caches, live notebook source and model weights out of Git.
- Push to `work/v5-submission` in `p1neapplechoco/zaic26`; preserve main and the old V4 prediction file.

## Frozen selection and confirmation rule

DEV contains all 1,897 questions across the 20 canonical DEV businesses. Compare three same-code configurations: `tools` with the source/executor fixes; that control plus compact docs; and the repaired compact + deterministic intent + source facts + structural decoder combination. All other settings are equal.

Require complete eligible DEV evidence, including the control. Use the existing deterministic rank: maximum PA, then answered precision, then fewer deviations from defaults, sample count and name. Exact quality ties favor the control. Freeze that winner before HOLDOUT.

Evaluate the current-code control and frozen winner on all 1,103 HOLDOUT questions, inspecting only aggregate metrics. Each must satisfy the existing complete-evidence and 0.90 answered-precision gate. An optional winner must also have at least the control's `correct - wrong` on the fresh HOLDOUT comparison. Otherwise use only the predefined control fallback. Do not search other optional arms using HOLDOUT. Historical HOLDOUT figures are reported descriptively, because rerun variation requires a fresh control.

Generate all 1,000 public predictions only after those gates pass. No claim of a higher leaderboard score follows merely from producing the file.

## Review focus

- Identity drift or infrastructure failures must prevent silent acceptance or resume mixing.
- HOLDOUT selection must not become a second hyperparameter search.
- A partial/preview public file must never be labeled a complete submission.
- Rejected optional settings must not leak into the final control fallback.
- Generated archives and credentials must not be mistaken for the actual prediction artifact.

## Execution

- [x] Audit and push the existing three V5 commits on the new branch.
- [x] Implement/review the minimal release wrapper and synthetic gate/file-validation tests; run them on molab (14 new and 43 connected checks passed).
- [x] Record protocol/configuration hashes; verify pinned server, source equality and data counts; seed valid copied caches (80 files; server revision verified).
- [x] Run fresh complete DEV arms with periodic private checkpoints and live notebook status (control won; optional arms lost 162 and 97 net points).
- [x] Freeze selection, run fresh aggregate HOLDOUT confirmation and apply the predefined gate/fallback (959 correct / 51 wrong / 93 abstained; precision 0.949505).
- [x] Generate the full public file, verify exact ordered IDs, schema/types, uniqueness, finite values, line count, completeness, provenance and SHA-256 (1,000 rows; 96 abstentions; SHA-256 `c76b5423799dc3a9abcfc8f1826b04e2c9f35aa5c53637fea93825ff2377560e`).
- [x] Copy the verified prediction file locally and expose it for download in marimo (56 source/protocol files match; download panel has no errors).
- [x] Commit/push the runner, aggregate report, selected config and new prediction file; verify the remote branch and provide direct links (artifact commit `b26d9bc2f2425a744a6811d7075195e5c2efb102` matches the remote `work/v5-submission` branch).

Ruling: The user explicitly authorized molab generation and commit/push; no redundant plan-approval pause is required. The leaderboard upload remains the user's action.
