# Native DEV source restore preparation

This is an offline-authored source restore worker, not a model or context runner.
`dev-raw-inputs.json` pins exactly **91 raw files from the 20 allowed DEV businesses,
plus the original training calendar and rulebook: 93 files /110,352,078 bytes**.
Its SHA256 is `35ed26451ce6b2e7cbdf3d6f8bce230a379d9201a5ecb72165094bcbd2b389fb`.
`build_manifest.py` reproduces it from the pinned certification inventories and
raw files; it reads no question/answer file or held-out source.

Only root may run the later worker on Molab. With an already downloaded official
archive, use the pinned manifest and a new dedicated destination whose parent
exists:

```sh
/marimo/zaic26-evaluation-venv/bin/python -B restore_dev_sources.py \
  --manifest dev-raw-inputs.json \
  --manifest-sha256 35ed26451ce6b2e7cbdf3d6f8bce230a379d9201a5ecb72165094bcbd2b389fb \
  --archive /marimo/downloads/official-train.zip \
  --destination /marimo/goal096-dev20-native-sources
```

Add `--download-official` only if `--archive` is a fresh path. The only download
URL is the official train.zip already recorded in `notebooks/molab_lora_eval.py`.
The worker rejects redirects and oversized/late downloads; auth is not needed.
The author made **zero network, model, GPU or real-archive restore calls**.

ZIP metadata is inspected before extraction. The worker opens only the exact
93 pinned payloads; unknown QA and held-out payloads stay unopened. A single
UTF8-as-CP437 filename interpretation is accepted only when its canonical path
and complete byte hash match the manifest. Missing, duplicate, linked, unsafe,
encrypted, oversized or changed selected files fail before publication. Files
are staged and independently hashed. The destination is claimed exclusively,
and `RESTORE_RECEIPT.json` appears last after the complete data tree moves into
`destination/data/train`. Existing paths are preserved, including empty roots
created concurrently. An interrupted publication without its terminal receipt
is incomplete and must be preserved separately.

Focused offline tests: **7 failures before implementation →7 passes**, plus a
real empty-destination race reproduction (**1 fail /7 pass →8 pass**). The final
suite includes CRC-corrupted excluded QA/HOLDOUT members that would fail if
opened, source hash/path/size/link/duplicate rejection, new-root preservation and
canonical filename recovery. The project full suite was not rerun for this
isolated research helper. These tests do not prove official download behavior,
native1.5.4 semantic preparation, prompt parity or any finetuning gain.
