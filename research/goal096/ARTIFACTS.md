# Essential experiment artifacts

Current checkpoint (2026-11-12): **V45 remains selected**, with public PA
**0.931** and full TRAIN PA **0.954** (DEV1,897:0.954138;
HOLDOUT1,103:0.953762). The latest completed candidate, V56, scored
**0.926** on all1,000 public questions:943 correct,17 wrong,40 abstentions.
It is rejected; the0.96 goal remains unmet. See
[V56_PUBLIC_RESULT.json](V56_PUBLIC_RESULT.json),
[V56_PUBLIC_VERIFICATION.json](V56_PUBLIC_VERIFICATION.json) and
[STATE.json](STATE.json) for the current measured state.

The full V56 terminal trace is preserved in private HF revision
`33efbd9dc74df531993b36fbeedf0ab29ce671b6`; scored essentials are in
`c37051183c037c3b8fbba9fc97832b4418c3cf98`. Exact paths, sizes and
fresh-download SHA256 checks are recorded in
[HF_V56_PUBLIC_TERMINAL_UPLOAD_RECEIPT.json](HF_V56_PUBLIC_TERMINAL_UPLOAD_RECEIPT.json)
and [HF_V56_PUBLIC_SCORED_UPLOAD_RECEIPT.json](HF_V56_PUBLIC_SCORED_UPLOAD_RECEIPT.json).
The native source/cache recovery bundle has its own
[receipt](HF_V56_NATIVE_CACHE_UPLOAD_RECEIPT.json). No public evaluation
answers enter retrieval or training. The entries below retain earlier checkpoint
history; running/unmeasured statements there describe those earlier times.

The selected measured baseline remains V45, public PA **0.931**. V46 is independently
verified at **0.921** and is not selected. V48 is independently verified at **0.925** and is not selected. See `STATE.json` and the versioned verification files.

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

V45, V46 and V48 full train performance are unmeasured. Historical V38 train PA
0.935 belongs to that baseline. A real Gemma4 12B LoRA pilot has now completed
20 optimizer updates on 153 certified DEV/fictional examples. The final adapter
and optimizer/RNG checkpoint are independently verified on local disk. Teacher
validation loss (93 cases) changed from 1.2621 to 0.06618; pipeline PA on all94
reserved cases remains unmeasured until the paired base/adapter evaluation.
This loss is neither full TRAIN PA nor public PA. Frozen V48 SEM36 supplies
the experiment source; pending SEM37 development changes are outside it.

The later private checkpoint `HF_V48_TERMINAL_NATIVE_UPLOAD_RECEIPT.json`
(revision `f028d983eb2c1091dc91fd8732902d996fb681d2`) contains the full V48
terminal evidence and native training export. Native prompt parity was232/247
exact with15 candidate-order/membership changes; the actual pilot trains on the
explicit native re-export. Earlier checkpoint statements describe their capture
time and do not establish the later training or evaluation status.

The final trained adapter and optimizer/RNG checkpoint are saved in the private
Hugging Face revision `63c42a572b6f1cf5a8d2b180fc771e565dbca339`, prefix
`experiments/goal096/2026-11-12/trained-planner-final20-4fa3b0757ff9`.
`HF_TRAINED_FINAL20_UPLOAD_RECEIPT.json` verifies all49 files (57,730,274 bytes)
by fresh download and SHA256. Structured JSON/thinking smoke requests passed
for both shared-service aliases; the 94+94 paired pipeline evaluation subsequently completed and was rejected.
No adapter public or full TRAIN PA is measured at this checkpoint.

`PAIRED94_VERIFICATION.json` records the completed controlled comparison:
base83 correct/9 wrong/2 abstain, PA0.7872; adapter79 correct/15 wrong/0 abstain,
PA0.6809. All182 shared initial requests matched. There were no gains, four
correct-to-wrong changes and two abstain-to-wrong changes. All regressions were
in the34 template-validation questions; business54 and fictional6 were unchanged.
The failed adapter is unselected and has no public or full-TRAIN run.

The generic SEM37 request/cohort changes are separate from that frozen SEM36
experiment. Commit `d0fc6ea` passed3974 tests, with8 skips and1 deselected;
`V49_SOURCE_VERIFICATION.json` independently pins all58 source and127 test files.
No SEM37 public gain is claimed.

The latest essential checkpoint is revision `7fc5f0bd31a3db493005113e01baf1ff6fde943f`, prefix
`experiments/goal096/2026-11-12/rejected-pair-greenfixes-5c1812eb7e16`.
`HF_REJECTED_PAIR_GREENFIXES_UPLOAD_RECEIPT.json` verifies all67 files
(1,973,398 bytes) by fresh download and SHA256, including the complete188-case
trace archive, negative result, coverage diagnosis and3974-pass test proof.
The trained weights remain in revision `63c42a572b6f1cf5a8d2b180fc771e565dbca339`;
they are preserved for audit and are not selected for deployment or public scoring.

V50 is running the full1,000-question public evaluation with the base model,
R0-238 demonstrations and unchanged configuration29f198. Frozen source
`064edd8f2f7d76ad92713e89a6c6d1bfe8d78da902f13223286dc566696567b0`
contains the4022-pass source and test proof. Native preparation covers14 public
businesses; source-only replay preserves all94 certified outputs. No V50 PA
is measured yet. Source fix commit `e814e8d` is pushed.

`HF_V50_SOURCE_LAUNCH_UPLOAD_RECEIPT.json` pins55 files (2,017,812 bytes),
all independently downloaded and SHA256-verified at revision
`0cef713b22b8a3e425a0e309184005933bb5f815`. It preserves the release, launch,
native/test evidence and isolated projection audit. The reused journal loader
is permissive about replacement rows, so accepting V50 additionally requires
the external strict terminal checker, strict verified backup and independent
grader to pass against the same terminal pins. ObserverV2 corrects a legacy
receipt-field check and mirrors progress every90seconds; inference was not
restarted. V45 remains selected at0.931 until a complete verified result wins.


V50 completed all1,000 public questions and passed fresh terminal-backup,
strict journal/canonical reconciliation and frozen independent grading. Public
PA is **0.922** (942 correct,20 wrong,38 abstentions), so V45 remains selected
at0.931 and the0.96 target remains unmet. V50 used the base model with zero
optimizer steps; the rejected adapter was excluded. All1,000 questions have one
terminal journal record, with zero infrastructure records. Full source tests:
4,022 passed,8 skipped. This comparison does not isolate source effects from
stochastic generation or runtime differences.

`V50_VERIFICATION.json` binds the final submission, all nine terminal files and
all three acceptance proofs. `HF_V50_TERMINAL_UPLOAD_RECEIPT.json` records
private HF revision `4fc88ac39316a46e047fef20995e5e880a1df768`, prefix
`experiments/goal096/2026-11-11/verified-v50-base-terminal-cfecb8cdd987`:
53 files,2,779,051 bytes, all freshly downloaded and SHA256 verified. The
2,164,604-byte terminal archive retains complete inference traces; repeated
progress snapshots and raw source/model payloads are excluded. Evaluation
artifacts must not become training examples.

Selected V45 fullTRAIN accuracy is still unmeasured. All160 rawTRAIN source
files (193,542,163 bytes,30 businesses) are restored and pinned, with no QA
payloads opened during raw restoration. Source-only V45/SEM36 semantic
preparation has started; no TRAIN inference or parameter updates have started.
The TRAIN plan reports the existing R0 bank's DEV exposure and requires actual
chosen-demo audits plus separate DEV1,897/HOLDOUT1,103 results after the full
3,000-question inference is terminal.


Selected V45 fullTRAIN inference is now running: run5575ab8e, started
2026-11-11T20:11:12Z. Source1313/CACHE8/SEM36 and R0-238 are unchanged;
30 native contexts/120 prepared artifacts and all3,000-question preflight passed.
TRAIN PA remains unmeasured and official references remain closed until the full
terminal gate. Combined guard verification:80 tests passed. Periodic90-second
backups are verified; all archives/proofs remain, newest2 uncompressed extracts
are retained. See V45_TRAIN_EVALUATION.md and V45_TRAIN_LAUNCH_VERIFICATION.json.

HF_V45_TRAIN_LIVE_UPLOAD_RECEIPT.json pins private revision
5e1b44c0996c5d1df83aac60a9c794028de1fe32, prefix
experiments/goal096/2026-11-11/v45-train-live-84c976fa3cde:
25 files,1,103,736 bytes, all freshly downloaded and SHA256 verified.
HF_TRAIN_READY_DIAGNOSTICS_UPLOAD_RECEIPT.json pins prior revision25183358…:
44 files,627,341 bytes. The latter preserves V50's exhaustive58-miss audit and
sealed fictional40-case money/lineage prototype. The live bundle includes the
unpromoted23-test name-advice probe; no automatic fuzzy identity binding or PA
improvement is claimed. Public evaluation artifacts do not enter retrieval or
training. V45 public0.931 remains best; target0.96 remains unmet.
