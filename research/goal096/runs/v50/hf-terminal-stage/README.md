# Offline V50 terminal staging

Wait for root's actual three-gate PASS and final
`research/goal096/V50_VERIFICATION.json`. This task has not built an actual V50
stage, opened an actual score/reference result or uploaded anything.

```bash
.venv/bin/python -B research/goal096/runs/v50/hf-terminal-stage/build_stage.py \
  --root "$PWD" \
  --checkpoint "$PWD/research/goal096/runs/v50/checkpoints-v2/checkpoints/TERMINAL_UUID" \
  --strict-proof "$PWD/research/goal096/runs/v50/STRICT_TERMINAL_VERIFICATION.json" \
  --stage "$PWD/research/goal096/staging/hf-v50-terminal-TERMINAL_UUID" \
  --controls "$PWD/research/goal096/runs/v50/hf-terminal-stage/upload-TERMINAL_UUID"
```

All paths must name root's real verified terminal files. `--root` is required;
stage and controls must be fresh disjoint directories. The helper checks the
fresh archive receipt/verification, root fresh-backup proof, exact watcher and
checker code identities, strict journal proof, frozen grader PASS and common
nine terminal pins before staging. Actual score contents are first read after
the fresh terminal and strict proofs pass. Counts must total1000 and PA must
equal signed points/1000. Only scores above0.931 select V50; a tie keeps V45.
Goal eligibility requires at least0.96, independently of selection.

It copies the one compressed terminal archive, compact access outputs and all
three acceptance proofs. The compact independent score retains its complete
verification/aggregate/business/type metadata, pins the untouched original's
SHA, and declares `omitted_fields:['details']` and its compact scope. Direct
journal/canonical copies, raw data, original reference files, model/optimizer
weights and notebook execution captures are excluded. Source064/config29f and
the prior immutable HF source-launch receipt provide source lineage; source/
grader copies are for audit, and executable replay requires restoring the full
source package identified by that prior receipt.

Latest V2 observer and external-checker code/tests/receipts are selected. The
TRAIN-prep directory contributes only direct PY/JSON/MD metadata/helpers and
the four explicitly allowed nested source-restore artifacts: raw30 manifest,
restore helper, EXPOSURE and HELPER_PINS. No193MB raw tree is traversed or copied;
source restoration does not imply TRAIN PA or started training/GPU work.

Selected inputs/archive members and all generated payload/manifest bytes are
scanned against available known HF/GH/MARIMO environment token values. Values
are never printed. An actual MARIMO token need not be present to use the helper;
the explicit capture exclusions still apply. A failed build emits no upload
config; preserve the evidence and choose a new stage/control path before retry.

The result prints the immutable manifest SHA and config path. Inspect them, then
root may separately run the existing uploader:

```bash
.venv/bin/python research/goal096/hf_upload_essentials.py UPLOAD_CONFIG_PATH
```

The uploader has no dry-run and performs network operations immediately. It
checks account/private repo/fresh prefix, exact inventory and a CAS commit, then
force-redownloads every file for SHA verification. Config, upload status and
receipt stay outside the immutable payload. This builder never imports or runs
the uploader. Prefix dates use the manifest's UTC capture date.

Sixteen fictional CPU controls pass, including incomplete gates, grader failure,
stale code/archive pins, immutable destinations, signed selection thresholds,
credentials in ordinary files/archive members/generated score metadata and exact
manifest inventory. Independent review reproduced and then verified the fixed
generated-metadata scan gap and reran all16. No live result was used in these tests.
