# Native V48 source and token replay

This portable CPU worker requires the exact frozen V48 source58/self-manifest,
CACHE8/SEM36, DuckDB1.5.4, the 93 restored DEV source files, the pinned Gemma
tokenizer/template files, and the completed CPU token dataset. It makes no
network, model, GPU or optimizer calls. It never imports the changing main
checkout. The 44-member bundle contains only regular text files: the worker,
two pinned reconstruction/validation helpers, source/target controls, a
diagnostic context for the CPU quarantine, and six fictional CSV/README worlds
with calendars/policy and all 24 original case-source hash bindings.

All 247 original targets are replayed unchanged against freshly built native
contexts. Typed engine results are checked against the source-certified hashes,
even for the known `pharmacy_nonrx` false-absence quarantine. Current grammar,
intent, scope, rating/source absence and deterministic source-plan decisions
are evaluated independently of model calls. The full pipeline validation
denominator remains 94; 93 is only the accepted teacher-loss count.

Every initial profile, candidate list, demonstration block, established intent,
complete message pair, response schema, native chat prefix, input IDs, labels,
attention mask and JSON target is compared to CPU. Candidate permutation is
reported separately from candidate membership changes. Any difference keeps
`CPU_exact_context_and_token_parity=false`; it is never called exact parity.

`--reexport NEW_DIRECTORY` explicitly creates new native tokens using the same
fixed 153-row training-only pool and original target IDs/plans/splits. It never
overwrites the CPU dataset or promotes its quarantined target. Newly failing
targets are listed and block the strict training-ready status. A successful
re-export is reopened through the original bounded runner's dataset and
assistant-only mask checks. It gets its own manifest/hash and parent CPU hash.
No re-export occurs without that flag. A comparison-only receipt cannot
authorize a GPU run. `RECEIPT_CONTRACT.json` defines the strict completion gate.

After extracting the separately pinned archives into `bundle` and `cpu-dataset`:

```bash
/marimo/zaic26-evaluation-venv/bin/python -B \
  /marimo/goal096-native-parity-v48/bundle/worker.py \
  --bundle /marimo/goal096-native-parity-v48/bundle \
  --bundle-manifest-sha256 466f18d4bda006891a21b8662c58e5b3f510b6a8aeada68214c77292bac1c9ca \
  --source-root /marimo/zaic26-v48 \
  --dev-split /marimo/goal096-dev20-native-sources/data/train \
  --cpu-dataset /marimo/goal096-native-parity-v48/cpu-dataset \
  --tokenizer-root /home/marimo/.cache/huggingface/hub/models--google--gemma-4-12B-it/snapshots/43c9d014b231474fa7212dbb48a762566c2b255d \
  --work /marimo/goal096-native-parity-v48/work-v1 \
  --output /marimo/goal096-native-parity-v48/replay-v1 \
  --reexport /marimo/goal096-native-parity-v48/dataset-native-v1 --workers 2
```

Add `--check-inputs` for a hash/inventory-only preflight. Work/output/re-export
destinations must be fresh siblings outside the immutable inputs. All inputs
are rechecked after replay. `validation-reference.jsonl` is an evaluation-only
source recalculation for all 94 cases; it is never an optimization input.

The worker was authored and locally input-checked with all seven focused
drift/no-overwrite/denominator tests. The local environment has DuckDB2.0, so
actual native1.5.4 source replay is the root-owned Molab job. This preparation
does not prove native parity, BF16 memory/gradients, adapter serving or quality.
