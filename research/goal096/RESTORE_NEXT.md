# Current pod and next evaluation

The current Molab pod is connected at https://sb-3bdc9fccc50c3538.sb.molab.run/. The reviewed25 experiment completed one epoch with exactly four optimizer updates; its actual worker19866 exited0. CPU compatibility and the zero-update GPU preflight passed. Both fresh394-context arms completed with zero infrastructure errors, private terminal backups and independent download closure. The official paired score and independent rescore agree: **base373C/2W/19A (PA0.941624), adapter370C/3W/21A (PA0.931472), a loss of4 signed points and no new correct cases. The adapter is rejected; no public run is planned. V45 remains selected at public PA0.931; last full V45 TRAIN PA0.954. The0.96 goal remains unmet.** See [the result and evidence pins](TRAIN25_PAIRED394_RESULT.md).

[TRAIN25_NATIVE_RESULT.md](TRAIN25_NATIVE_RESULT.md) and its JSON contain the actual receipt hashes. CPU PID17764 identifies the recorded wrapper, not a separately recorded CPU worker. The data retain5 independent raw-evidence cases and20 TRAIN-reference-dependent cases; overall selection used TRAIN grades. Per-group loss values use different examples and do not measure a before/after improvement.

All four adapter/optimizer/RNG checkpoints are saved in the [private native checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/140b53d8ec7ab7c87d54ade9de6b8f4215de9da8/experiments/goal096/2026-11-12/reviewed25-four-update-training-f1bf5454ce82). All5 files were independently downloaded again and hash-verified locally:27 checkpoint members and47 proof members. The exact receipt is [HF_TRAIN25_NATIVE_CHECKPOINT_UPLOAD_RECEIPT.json](HF_TRAIN25_NATIVE_CHECKPOINT_UPLOAD_RECEIPT.json). **Do not rerun this pilot or add optimizer steps as a continuation.** Use its completed group4 adapter for evaluation.

Current native paths:

- Run receipts: `/marimo/goal096-resumed-20261112-v1`.
- Pinned base: `/marimo/goal096-models/gemma-43c9d014b231`.
- Final adapter: `/marimo/goal096-resumed-20261112-v1/train-v1/training/group-0004/adapter`.
- Original source20d: `/marimo/zaic26-v56-grounding`.
- Two evaluation arms: `/marimo/goal096-clean-dev-val394-pair-v1/{base,adapter}`.
- Separate backup controls: `/marimo/goal096-clean-dev-val394-pair-{base,adapter}-backups-v1`.

The completed pair kept source20d/config9ee/view115, all394 contexts including22 protected IDs, samples3/temperature0.6/4096-token thinking/repairs2/SDK retries2 and16 workers unchanged in both arms. Both archives were independently closed before selected validation labels opened. Historical BASE394371C/3W/20A is context, not this fresh base. The [paired handoff](runs/clean-dev-val394-paired-tools/HANDOFF.md), [backup handoff](runs/clean-dev-val394-paired-tools/BACKUP_HANDOFF.md), and [offline scorer](runs/clean-dev-val394-paired-score-tools/README.md) preserve the reviewed procedures. Do not launch another comparison or continue training merely to restore these completed artifacts.

The private terminal snapshots are [base9c562f61](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/9c562f61801247f9b269003a61b9950b5cc95719/experiments/goal096/2026-11-12/reviewed25-paired394/base/launch-24043-264786/checkpoint-394-3a3296fa92) and [adapter5733eb1d](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/5733eb1d0aa2f6d9fdb6443b667436721c73d33e/experiments/goal096/2026-11-12/reviewed25-paired394/adapter/launch-30989-418026/checkpoint-394-a6cb88ac12): three uploaded files and24 regular archive members each. Restore their exact historical run identities and native member paths. Post-pair metadata confirms unchanged base/adapter files and the same serving process. The scored code/metadata addendum is **pending root's private-HF upload**; no new publication revision is invented here.

If this pod ends, restore the completed evidence without relabeling its historical run, PID or runtime fields. Any future authorized evaluation needs a fresh runtime/service identity and separate output roots. Never reuse a partial inference journal as a fresh completed run. The rejected adapter needs no further optimizer steps or public evaluation.

The earlier immutable inputs remain available:

- [Reviewed25 data and proofs](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/e9a0d8d1f59e248322b15a9afa97ed5ef8e94ce5/experiments/goal096/2026-11-12/reviewed-raw-teacher25-0b0222b44d3a):145 regular members, full captured prompt/continuation tokens, no truncation or retokenization. These arrays stay outside Git.
- [Historical BASE394](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/49f2730038be83dd1df311e64676e7717e654028/experiments/goal096/2026-11-12/clean-val394-base/launch-55174-4203091/checkpoint-394-00eec38ffe):25 members. The original force-download proof is distinct from the thin top-level receipt; the reviewed training gate preserves that distinction.
- [Tools and proof addendum](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/tree/29996aa087a7abf67242f3d8ca0b66b13aecb5ed/experiments/goal096/2026-11-12/base394-reviewed25-pilot-tools-e2bfae921826):held training tools and original baseline proof. [RESTORE_EXPECTATIONS.json](runs/clean-train25-gpu-tools/RESTORE_EXPECTATIONS.json) pins all seven official model files; restore base weights separately.
- Source/cache restoration receipts and27 preparation dependencies remain linked from [CLEAN_TEACHER_INPUTS.md](CLEAN_TEACHER_INPUTS.md). Preserve exact source20d, SEM36/CACHE8 and nativeDuckDB1.5.4; do not adopt a cache under an unverified identity.

Two restoration attempts on this pod are preserved: the first model launcher stopped on a JSON/Python literal typo before downloading, and the first validation restore refused a31-file incomplete template tree. The corrected model launcher passed all7 hashes. The incomplete raw tree was preserved, a fresh stage was used, and the unchanged restore procedure then verified all161 raw files and all9 installed SDK files. No source/cache, inference or grading guard was weakened.

V58 remains a separate unpromoted source branch. Its local full CPU suite passed4,046 tests; native activation and model quality remain unmeasured. Keep it out of only one evaluation arm. The [saved-trace diagnostic](VAL394_FAILURE_DIAGNOSTIC.md) and [MTD guard lineage](TRAIN_MTD_GUARD_REUSE.md) remain historical analysis, not new training targets or established gains.

The negative paired394 result and missing restore artifacts are backed up at private HF revision `673baeba43687f3407fd221df0ad5c4ed9c8201c` (27 files; root forced-download verification complete). V58 source-only TRAIN128 coverage activated once and rejected one saved plan; it is not an accuracy result. V59/V60 source experiments remain unpromoted pending source review, native full CPU checks and fresh inference.
