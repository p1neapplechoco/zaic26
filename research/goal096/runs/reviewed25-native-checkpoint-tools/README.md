This helper stages the actual terminal reviewed25 training artifact. It makes no network/model/GPU calls and never loads state.pt, pretrained weights, prompts, QA or target arrays. Root executes it only after the actual child has exited0.

Transfer stage.py, archive_support.py and STAGING_INPUTS.json to a source-only directory outside `/marimo/goal096-resumed-20261112-v1/training-backup-v1`, such as a `checkpoint-tools-v1/` sibling. Root supplies the unchanged uploader845c separately.

```sh
python -B stage.py --config STAGING_INPUTS.json \
  --config-sha256 65f843d24a197bc8056a38dc3ed1ae9ca3925d22eeaf7fb3faa9214b81727660 \
  --uploader /actual/path/hf_upload_essentials.py
```

The helper checks actual training-worker launch/terminal identity and rc0, explicit --train/output argv, COMPLETE status/frozen-input flag, all25 approved IDs, four updates/history8/8/8/1, same identity/runtime/CPU/GPU/control/model restoration, and honest5 independent-raw +20 TRAIN-reference evidence tiers. It rehashes all four checkpoint.json inventories, nested adapter receipts and latest->group4 commitment. The state.pt optimizer/RNG files remain opaque: their provenance is the pinned producer, their integrity the exact committed hashes. This is not a fresh semantic teacher judgment or quality/serving certification.

Only adapter/optimizer/RNG payload files are allowed inside checkpoint groups. No baseweights, raw QA, target arrays or cache archives are staged. All26 held training-tool files and the existing archive/uploader source are included, together with actual CPU/GPU/controls/model/env/job receipts and first successful restoration metadata. The second input-restore attempt is intentionally omitted pending its actual completion. Existing backup output is refused; no differing byte is overwritten.

Fresh output is `/marimo/goal096-resumed-20261112-v1/training-backup-v1`. upload-stage contains checkpoint archive, its full reopened member receipt, runtime/restoration/source proof archive, concise summary and ARTIFACT_MANIFEST. Inputs are rehashed before an upload config can appear. The private prefix derives from the actual COMPLETE receipt SHA. A partial failure leaves evidence and no final config; preserve it rather than uploading it.

Root separately executes the held hf_upload_essentials.py with the resulting hf-upload-config.json. That uploader checks exact owner/private repository, fresh prefix, CAS parent commit, staging manifest, credential scanning and force-download hashes for every uploaded file. Supply HF_TOKEN in its existing environment. Its optional GH credential scan uses ZAIC26_SCAN_GH_TOKEN; root can supply the existing GH_TOKEN value under that environment name without printing it.

A successful upload must still be independently downloaded/rehashed by root. Four optimizer updates establish no quality gain; fresh matched paired394 and serving identity remain pending. One focused fictional control verifies complete four-group publication plus corruption rejection; no actual training artifact was opened by the author.
