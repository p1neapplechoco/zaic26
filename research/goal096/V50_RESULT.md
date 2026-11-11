# V50 public evaluation

V50 did not improve the selected baseline. Its fresh full public PA is **0.922**
(942 correct, 20 wrong, 38 abstentions), compared with V45's **0.931**. V45 stays
selected, and the 0.96 target remains unmet.

V50 used the original base Gemma4 12B, the unchanged R0-238 retrieval corpus and
the frozen29f configuration. It made zero optimizer updates and did not use the
rejected adapter. Its generic request checks include month-to-date comparison
windows; 4,022 source tests passed, and all 94 certified source-only reference
outputs were retained. Those checks establish tool correctness and compatibility,
not a guarantee that generated plans improve. This evaluation does not isolate
source effects from stochastic generation and runtime differences.

All 1,000 official public questions completed with one terminal journal record
each and zero infrastructure records. Acceptance required three separate checks:
fresh extraction and validation of the terminal backup; strict reconciliation
of the journal, question identities and canonical records; and the frozen
independent grader. All three bind the same nine terminal-file hashes. The
owner-checked reference and grading rules were unchanged, and reference contents
were used only after inference completed. No leaderboard upload was performed.

[V50_VERIFICATION.json](V50_VERIFICATION.json) binds source064, run4b0a71db,
the submission SHA40f2ab9a, full score provenance and all acceptance proofs.
The notebook offers both selected V45 and unselected V50 downloads.

The [private HF terminal checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/4fc88ac39316a46e047fef20995e5e880a1df768/experiments/goal096/2026-11-11/verified-v50-base-terminal-cfecb8cdd987)
contains53 essential files, 2,779,051 bytes, all freshly downloaded and SHA256
verified. One 2,164,604-byte archive retains the full terminal traces. Source and
test lineage remains pinned by the earlier source-launch checkpoint. Repeated
progress snapshots, raw workbooks, prepared databases and model weights are
excluded. These evaluation artifacts must not become training examples.

V45 full TRAIN PA remains unmeasured. All 160 raw TRAIN source files are restored
and verified, with no QA payloads opened by the raw restorer. V45/SEM36 source-only
preparation has started. The forthcoming evaluation must keep all 3,000 questions,
report DEV 1,897 and HOLDOUT 1,103 separately, and log actual selected retrieval
examples. The base model still has zero optimizer updates from this work.
