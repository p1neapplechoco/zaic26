# Essential experiment artifacts

The selected measured baseline remains V45, public PA **0.931**. V46 is independently
verified at **0.921** and is not selected. V48 is a fresh full run in progress;
its result is not yet measured. See `STATE.json` and the versioned verification files.

The private Hugging Face checkpoint is pinned by
`HF_V46_TERMINAL_V48_UPLOAD_RECEIPT.json`, revision
`b1072ab87109ce80756a52d117cd4d1d10d10a6e`, prefix
`experiments/goal096/2026-11-11/verified-v46-and-v48-3aad632495e5`.
All 199 files were downloaded again and SHA256-verified. The receipt lists every
remote path, size and hash. It includes:

- `v46-terminal/checkpoint.tar.xz`: complete terminal predictions, plans, repairs,
  model/config manifest and input freezes; adjacent independent score and pins.
- `research/v47-goal/` and `research/v48-goal/`: immutable source archives and
  derivation/configuration receipts. V47's R1 variant was not launched.
- `tests/`: the completed 3,833-pass source-suite log, JUnit output and launch pins.
- `synthetic-pilot/native-v2.tar.xz`: both six-question fictional corpus arms.
- `research/goal096/dev-certification/`: source/request reviews, partitioned targets,
  replay traces, accepted training/validation examples and quarantine decisions.
- Reviewed research prototypes and their rejected controls. These are not measured
  production improvements.

Git retains code, concise reports, source/config pins, accepted supervision and
test receipts. Verbose per-question traces, archives, caches and copied prototype
source trees stay outside Git. To reproduce an audit that needs an omitted JSON
trace or payload, download its exact file or archive from the receipt and verify
its recorded hash before extracting regular files into a new directory.

The completed live context-parity replay is recorded in
`v46-context-parity/pod-summary.json`: all 1,877 saved V45 answered-plan cases
(1,060 unique executions) match exactly, with no errors and all 14 rendered
profiles equal. This proves parity for those saved plans, not every possible query.
The later retrieval audit and replay outputs are separate from the earlier
199-file checkpoint and require their own checkpoint receipt.

V45 and V46 full train performance are unmeasured. Historical V38 train PA 0.935
belongs to that baseline. The LoRA runner's optimizer smoke used a tiny random CPU
model; no pretrained model has been finetuned. Current-source token export and
native GPU/adapter-serving checks remain separate gates.
