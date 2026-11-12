Root executes this packet; the author made no remote, notebook, credential, model or training calls. It restores six immutable private artifacts from `pineapplechoco/zaic26-molab-outputs`. Full revision, HF filename, archive SHA/size and every member SHA are explicit in `MANIFEST.json`.

Transfer `restore.py` and `MANIFEST.json` into a separate tool directory, such as `/marimo/goal096-newpod-restore-tools-v1`. Do not transfer them into `/marimo/goal096-restore-v1`: that is the required fresh download/report stage. Use an existing Python with `huggingface_hub` installed and `HF_TOKEN` in its environment. The helper asserts actual private repository/revision identity without printing the token.

```sh
python -B /marimo/goal096-newpod-restore-tools-v1/restore.py \
  --manifest /marimo/goal096-newpod-restore-tools-v1/MANIFEST.json \
  --manifest-sha256 fcf65029d031be59bc353477433ac42f0e9b07ce92cb4825c7961809dd370595
```

Mappings are fixed:

- Source archive233 -> `/marimo/zaic26-v56-grounding`, no prefix. Primary source freeze20d; all232 payloads plus the freeze itself are member-pinned.
- Historical BASE394 archive25 -> `/marimo/goal096-val394-historical-v1`, no prefix. Original acquisition/process/service identities remain historical.
- Reviewed25 bundle145 and proof/code addendum66 -> `/marimo/goal096-restored-repo`, preserving `research/goal096/runs/...` paths. Their18 shared members are identical; no differing file is overwritten.
- Training tools26 -> `/marimo/goal096-reviewed25-tools-v2`. Root may pre-restore exactly those26 identical files; no extra files or changed bytes are accepted. Keep actual CPU outputs outside this directory.
- Native cache archive178 -> map `train30/` contents to `/marimo/goal096-v56-train30-cold-v1`, and `public14/` contents to `/marimo/goal096-v56-public14-cold-v1`. These are120+56 artifacts plus their two exact original PREPARATION receipts. No QA/raw inputs/weights are in this archive.

The report is `/marimo/goal096-restore-v1/RESTORE.json`: actual download paths/hashes, all member/destination hashes and final closure. A failed attempt leaves partial evidence and cannot be resumed into differing files. Preserve it; choose a separately reviewed fresh plan for a retry.

The bound historical gate is `/marimo/goal096-restore-v1/BASELINE_GATE.json`. It binds actual restored RUN/result/controller/archive bytes and original force-download proofd639 from the addendum, without relabelling that proof as an uploader receipt. `worker_v2.check_baseline` will still check it before use.

Use this restored dataset directory with the existing GPU v2 tool:

`/marimo/goal096-restored-repo/research/goal096/runs/clean-train128-reviewed-export/targets-v1`

Its raw-ID loader requires manifest/train/quarantine exact hashes. It compares the manifest's registry hash to8f8111; it does not reopen registry/proof inputs. The original `gates-v1/{REGISTRY.json,EXPECTED.json,PREPARATION.json,SAMPLES.json,proofs/*}` and `INPUTS.json` are also preserved in the reviewed25 bundle. INPUTS records historical relative locations; do not regenerate targets or rewrite those historical claims merely to change directories.

Root has separately verified all seven model files at `/marimo/goal096-models/gemma-43c9d014b231`. Actual dedicated CPU compatibility -> build_controls_v2 using this BASE gate -> zero-step GPU preflight -> explicitly authorized four-step pilot remain separate. This restore does not install an evaluation environment, restore raw TRAIN/PUBLIC sheets, the frozen394 question/context inputs, or create a fresh service identity. Those are later paired-validation prerequisites. The optional separate source-cache proof pack is pinned in HF_V56_NATIVE_CACHE_UPLOAD_RECEIPT.json; it contains full92d2/27-dependency2ad2/worker/controller/process receipts and is not one of this bounded six-archive restoration.
