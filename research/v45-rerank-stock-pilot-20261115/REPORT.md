# Stock planning now reaches a correct quorum

The completed TRAIN20 comparison scores **19 correct, zero wrong and one
abstention in both arms**, PA **0.950**, with 19 C→C and one A→A transition.
Adding the four fictional demonstrations produces **no accuracy gain** over the
original corpus when both arms already use the model selector and V2 source.
This is a small, historically exposed training diagnostic, not public accuracy.

The earlier failed stock question now executes the supported stock_big operation
with the requested physical unit. Both arms produce two independently sampled
correct `[4, 15]` answers and retain the original two-answer quorum. Both source
certificates report the lot fallback available. Thus this run exercises actual
tool use and final consensus, beyond a handwritten plan or retrieval-only check.
The previous lexical V1/V2 runs on the same source stratum scored 18C/0W/2A;
those historical runs are not a concurrent selector-effect control.

The augmented arm actually retrieves a new vector-output demonstration for this
question, both during full native preselection and in its two planning samples.
No new teacher is selected for the other 19 questions. The original-corpus arm
also solves it. Neither arm has a correct sample lost to an abstaining final
vote in this run. The four teachers therefore remain unnecessary for the
observed answer-quality result.

Native preselection makes 20 real auxiliary calls, blocks all 20 planner calls,
and records zero fallbacks. It is a separate diagnostic cost: 239,189 prompt and
260 completion tokens. Fresh caches are used for each full arm. Each arm makes
20 selector generations and records 20 cache hits, with no selector cutoff or
fallback. Planner usage is 45 logical calls, 473,932 prompt tokens and 38,116
completion tokens for the original corpus; 44 calls, 463,170 prompt and 30,150
completion tokens for the augmented corpus. Planner cutoffs are one versus
zero. These are observed costs in one paired run; no stable efficiency gain is
established.

The actual worker exits zero after **675.611 seconds**, following both successful
arm exits and owned model-service cleanup. All 17 uploaded code/protocol pins,
source59/configuration, raw16/prepared8 parent bindings, native fictional-source
certification and raw selector/planner traces pass the post-exit analyzer.
The original 100-row reference is decoded locally only after these checks, then
filtered to the 20 cohort IDs. The first analyzer invocation used a missing main
checkout reference path and stopped before reading references; rerunning with
the existing isolated-worktree file passes its unchanged SHA256 check. No code
or model was changed after inference.

[HF_COMPLETE.json](HF_COMPLETE.json) verifies every one of **164** members of the
[private terminal archive](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/08e27690bf12beb1da688560d79dcb7a1a7c4bc4/experiments/v45-rerank-stock-pilot/2026-11-15/train20-v1/checkpoints/020-020-COMPLETE-1.tar.gz),
SHA256 `6e381a96407fafb90afa719c13fbca8467be97074d74bc2b9c3363a6af64b399`.
[SUMMARY.json](SUMMARY.json) retains results and cost; the detailed analysis and
manifest retain sample-level evidence. Full recovery traces stay private.

Next is the preregistered full PUBLIC1000 lexical-versus-selector comparison,
using original source58, SEM36 and the original corpus in both arms. It tests
the selector independently of these stock-source changes. The selected V45
release, Docker payload and competition submission remain unchanged; this
TRAIN20 0.950 does not fulfill the public 0.95+ objective.
