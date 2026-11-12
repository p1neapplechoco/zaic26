The backup rebind is source-only and inactive. Parent checkpointf55 and paired deriverb722 are unchanged. Seven fictional controls pass: pending pins/prefix separation, byte-preserving complete newline prefix/partial-tail exclusion, opposite-arm rejection, source/RUN/model/launch identity gates, generic paired terminal marker, and unchanged inherited lifecycle logic. No native or uploader call occurred.

After each arm's actual preflight and inference launch, fill only that arm's fields in `BACKUP_BINDING.pending.json`: exact new PINS SHA, actual preflight RESULT SHA, actual inference RUN file SHA/run_id, actual control/inference/launch.json SHA, declared requested model alias and a fresh private prefix containing `/base/` or `/adapter/`. Set the status to ACTUAL_PAIRED_BACKUP_BINDING and supply the actual standard uploader845 path. The other arm's not-yet-created RUN/launch values may remain null; bind it independently when it starts. These are observation placeholders, not reused historical receipts.

Run locally/native only after root review, with exact binding file SHA:

```sh
python -B derive_backups.py --binding ACTUAL_BACKUP_BINDING.json --binding-sha256 ACTUAL_SHA --arm base --output HERE/bound-backups/base-v1
```

The helper derives `checkpoint.py` plus BINDING_PROOF.json without launching it. Preserve the source layout: parent `clean-dev-val394-tools/checkpoint.py` must be the exact f55bd894… source. If using a standalone tools folder, stage this parent as a sibling (the four VAL inference source files alone are insufficient). Fresh derived copies target `/marimo/goal096-clean-dev-val394-pair-v1/{base,adapter}` and separate backup roots `/marimo/goal096-clean-dev-val394-pair-base-backups-v1` and `/marimo/goal096-clean-dev-val394-pair-adapter-backups-v1`. Those roots must not exist before backup start. Stage the helper itself outside both inference BASE roots and outside its fresh CONTROL root.

Root checks the derived SHA/diff, then launches that arm's helper using its explicitly bound `--prefix`. Uploader bytes must hash to845caa15… and root provides credentials through the existing environment; no credentials go into bindings or snapshots. Source20d/config9ee/view115/manifestade3/capture14b/394-question identity stays fixed. Actual RUN SHA/model alias/arm and child launch are checked before backup activity. A selected wrong arm, source, model, RUN or prefix is refused.

The inherited snapshot loop starts at20 complete records, then each50 additional records and final process termination. It captures only complete binary newline records; pending tail bytes are excluded. Each archive is reopened and all regular member pins checked. The standard uploader requires private forced-redownload verification. Upload failure stops backup without retry or inference signals. Base and adapter run independently, so a later adapter launch does not block base durability.

Final checkpoint metadata declares the arm/model alias and expects TERMINAL_VAL394_PAIRED_ARM_INFERENCE. It retains actual child/controller receipts, source/PINS/preflight/RUN and journal bytes. A backup is preservation evidence, not a correctness or quality result. Root must force-download and independently close each terminal archive before labels/scoring. Existing controller timeout3600 and SDK retries2 are untouched.
