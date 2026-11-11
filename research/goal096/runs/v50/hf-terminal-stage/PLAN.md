# Compact V50 terminal HF staging plan

Do not build against progress snapshots. Root first supplies the completed,
freshly revalidated terminal checkpoint and all three PASS artifacts:

1. `runs/v50/ROOT_TERMINAL_BACKUP_VERIFICATION.json` from the pinned V2 watcher
   re-extraction; archive SHA/bytes, snapshot, run and terminal flags must match.
2. `runs/v50/STRICT_TERMINAL_VERIFICATION.json`, binding the same nine terminal
   pins and the exact external checker code hash.
3. `runs/v50/full-public-v50/independent-score.json`, from the frozen grader,
   binding the same run, manifest, preflight, source and terminal-file pins.

The builder will read score contents only after the first two proofs establish
terminal1000 and strict journal acceptance. It then requires the grader PASS,
reconciles all three bindings and derives C/W/A/PA from the verified result.
Root final `research/goal096/V50_VERIFICATION.json` is also required as provenance.

The immutable payload contains one terminal archive plus original receipt and
watcher verification, fresh backup proof, strict proof, terminal pins, submission,
runtime metrics/evaluation, and a compact independent score with `details` omitted
and its original full-report SHA retained. It includes source064/config29f,
source/test and service/control receipts, exact launch/preflight/run provenance,
latest V2 observer code/tests/receipts/pinned generator+identity, the external
checker code/tests/receipts, and the prior source-launch HF receipt as lineage.
No extracted journal/canonical duplicate, other progress checkpoint, workbook,
database, model/optimizer payload, raw owner-reference file or notebook exec
capture is selected. The terminal archive remains evaluation-only evidence.

Before copying, scan selected bytes and regular archive members against known
HF/GH/MARIMO environment tokens without printing values. Validate every copied
size/hash. Write `ARTIFACT_MANIFEST.json` last; refuse any existing stage or
upload-control directory. Keep upload config/status/receipt outside the payload.
No network/API client or uploader import belongs in the builder.

Only after actual PASS set `candidate_fresh_accuracy_measured:true`. Selection
uses signed points: V50 selected only above931/1000; ties retain V45. Goal is met
only at960/1000 or above. The builder records those facts but never updates the
goal or launches another experiment.

Root can inspect the fresh stage/config, then separately invoke the existing
`research/goal096/hf_upload_essentials.py CONFIG`. That script has no dry-run:
it authenticates, checks private repo/fresh prefix, validates the exact manifest,
creates one CAS commit and force-redownloads every file for SHA verification.
No staging/upload is executed by this planning task before terminal PASS.
