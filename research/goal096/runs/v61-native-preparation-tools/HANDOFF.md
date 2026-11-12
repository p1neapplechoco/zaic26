# Inactive V61 cold preparation

This is an unbound, source-only derivation of the executed V56 worker. It has not run on Molab. The template rejects `BINDING=None` before source imports, raw reads or work creation. V61 must first pass its own native full CPU gate after the current V60 benchmark terminates. No successful preparation receipt is supplied here.

Source commit is `f2f12c2914129ff405a73e59c1b349904aa7429e`. All59 source hashes match `proofs/SOURCE_EXPECTED59.json`; all27 preparation dependencies match `proofs/PREPARATION_DEPENDENCIES.json`. Exactly two preparation dependencies differ from executed V56: `delivery_quantity.py` and `semantic.py`. CACHE8 remains; SEM38 requires fresh semantic builds. TRAIN64b/PUBLIC92b caches and receipts are historical and must not be adopted or relabeled.

Proposed fresh locations are `/marimo/goal096-v61-preparation-control-v1`, `/marimo/goal096-v61-train30-cold-v1`, and `/marimo/goal096-v61-public14-cold-v1`. The actual source root is bound only after the full gate. Raw splits retain the executed paths `/marimo/goal096-v53-recovery/train30-raw/data/train` and `/marimo/zaic26-v6/data/public_test`; restore exact bytes there first. TRAIN requires30 businesses/161 files including its opaque question file; PUBLIC requires14/97. This packet contains only original raw manifest metadata, not raw files or question bodies.

After root verifies the actual native full gate, create a fresh `BINDING.json` from the pending schema. Its status must be `ACTUAL_V61_COLD_BINDING_AFTER_NATIVE_FULL_GATE`; populate actual source/archive/full/config paths and byte hashes. The worker checks the exact59 source inventory, reviewed27 dependencies, full status/rc0/native DuckDB1.5.4/source closure, config29f and original raw manifests. The full gate is consumed as root's verified attestation; this worker does not independently rerun pytest or reconstruct its underlying process/JUnit proof.

Regenerate the bound worker locally with the exact binding-file SHA; do not edit generation or preparation logic:

```python
import importlib.util, hashlib
from pathlib import Path
here = Path("research/goal096/runs/v61-native-preparation-tools")
spec = importlib.util.spec_from_file_location("cold_derive", here / "derive.py")
derive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(derive)
pin = hashlib.sha256((here / "BINDING.json").read_bytes()).hexdigest()
bound = derive.worker(here.parent / "v56-native-preparation-tools/worker.py", pin)
# Save to a NEW staging directory; retain this inactive worker and PINS.
```

Stage exactly the new bound `worker.py`, `controller.py`, `readiness.py`, `BINDING.json` and four `proofs/*.json` under the fresh control root. `proof_adapter.py` is already inlined in the generated worker. Source, config, archive and full proof paths in the binding must exist independently. The controller's interpreter is `/marimo/zaic26-evaluation-venv/bin/python`; verify it is intact and DuckDB is exactly1.5.4. Preserve the final bound code pins separately. Root then runs that interpreter with `-B controller.py` from the control root and records its real supervisor/process observations. The controller records actual PID/birth/rc/stdout/stderr for both children; failures remain failures and existing WORK is refused.

Preparation stays `prepare(..., llm=None)` with no metadata cards, model construction or external network. Question/answer/demo bodies are denied; SHA-only question hashing is allowed. Existing normalizer, semantic builder and read-only readiness are reused, with readiness changing only SEM36→38. Expected inventories are120 TRAIN and56 PUBLIC prepared files. Actual new `PREPARATION.json` includes source/full/config/raw/dependency/worker hashes and before/after guards, CACHE8/SEM38/native1.5.4, zero model calls/cards/adoption. `SOURCE_REPORT.json` adds only table/row/role/check/error counts and capability statuses/counts; it excludes source labels, entity values, aliases, query bodies and answers.

The local fictional gate is24 passed,0 failures/errors/skips. Red evidence for dead-pod manifest paths and missing controller derivation is retained; corrected code and all controls are pinned by `PINS.json` and `VERIFICATION.json`. No native readiness, capability activation or quality gain is claimed.
