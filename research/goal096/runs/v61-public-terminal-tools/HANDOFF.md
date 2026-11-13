# V61 terminal closure and local scoring (inactive)

Worker `terminal.py` SHA `a70c1fb2161bb0d5a81b2cb7d914509ee9d264766c92d5a019cad002c7b1fb43` uses reviewed V61 checkpoint core `5e46b25e260f53e7d603a3842fb5e8d21267157cbbcaca6cc27439a6e15f16c2`, source348a, run `ccde226cde769cab0cc0e178da335c0167c48e02401f4cfd2bb5b8325b3b753e`, native `/marimo/goal096-v61-public-v1/run-v1` and supervisor `d488a13fe306cb05447ea6d9bf7adb05fa2922af1621c67be7e5cf5250bc1f5e`. The fresh SEM38 preparation/service identities come from the exact archived executed binding. No old V60 compatibility receipt is substituted.

The17 inherited control assertions and one new V61 identity control pass. C independent source review is `C_SOURCE_REVIEW.json`27ac0b60. Exact derivation/replay is in DERIVATION.json. Only identity constants and two identity predicates differ from terminal6819; archive33/full1000/strict prefix/no exclusion/native integer exit/complete stream/reference/scoring gates remain unchanged. The inherited complete fictional archive uses a fixture-only V60 experiment override; the new control exercises the production V61 core/default identities and rejects old bindings. No actual terminal/prediction/reference body or actual scoring has been opened by this implementation task.

## 1. Bind the actual terminal upload

Wait for all1000 cases and the actual process to end. Use the final five-file private uploader receipt,not the38/100/partial checkpoint. Preserve its exact private revision,prefix and file hashes. Create a NEW actual binding JSON from BINDING.pending.json with status `BOUND_V61_PUBLIC_TERMINAL`, the fixed run_id above, actual terminal revision/prefix and exact identity.json SHA. Keep excluded_ids empty and partial_tail_bytes0. The pending template stays unbound; no revision,identity or native success is invented.

Set these shell variables to actual local absolute paths and independently computed SHA256 values:

```sh
TOOL=/absolute/repository/research/goal096/runs/v61-public-terminal-tools
RECEIPT=/absolute/actual/HF_UPLOAD_RECEIPT.json
RECEIPT_SHA=actual_64hex_sha256
BINDING=/absolute/actual/BOUND_V61_PUBLIC_TERMINAL.json
BINDING_SHA=actual_64hex_sha256
```

Run the private exact-revision force-download and33-member closure:

```sh
python -B "$TOOL/terminal.py" close \
  --receipt "$RECEIPT" --receipt-sha256 "$RECEIPT_SHA" \
  --binding "$BINDING" --binding-sha256 "$BINDING_SHA" \
  --output "$TOOL/outputs/terminal-v1"
```

This uses the existing local HF token without printing it,verifies private ownership and all five upload pins,reopens all33 safe regular members and invokes the exact V61 strict archive validator. It keeps original native JSON/paths unchanged and maps only explicit archived reads. Partial/nonterminal prefixes fail. The fresh output contains the downloaded five files,actual member bytes and ROOT_DOWNLOAD_VERIFICATION.json. References remain unopened and scoring remains unauthorized.

## 2. Preserve and audit actual native exit evidence

Root must independently collect these SIX complete original files locally: `inference-process.json`, `inference-result.json`, `inference.stdout`, `inference.stderr`, `supervise.py`, `DEPLOY_COMMANDS.json`. Preserve exact bytes; a missing process is not an integer exit status. Build a NEW root exit-clearance JSON:

```json
{
  "status": "PASS_ROOT_NATIVE_PUBLIC_EXIT_AUDIT",
  "run_id": "ccde226cde769cab0cc0e178da335c0167c48e02401f4cfd2bb5b8325b3b753e",
  "identity_sha256": "actual_identity_sha256_from_closure",
  "closure_sha256": "actual_ROOT_DOWNLOAD_VERIFICATION_sha256",
  "files": {
    "inference-process.json": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"},
    "inference-result.json": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"},
    "inference.stdout": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"},
    "inference.stderr": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"},
    "supervise.py": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"},
    "DEPLOY_COMMANDS.json": {"path": "/actual/local/path", "bytes": 0, "sha256": "actual_sha256"}
  }
}
```

The path/byte/hash values above are schema placeholders,not observed values. Populate every value from actual files. The result must contain type-int returncode0,statuspassed,modeinference and the same complete process observation as archived launch,including PID/PGID/birth/argv/time/commands/supervisor hashes. Both complete stdout/stderr hashes must join the result receipt. No root flag can replace these checks.

There is no new exit subcommand. Root can check the existing metadata-only exit function before scoring (the score command repeats it):

```sh
CLOSURE_DIR="$TOOL/outputs/terminal-v1"
EXIT_PROOF=/absolute/actual/ROOT_NATIVE_EXIT_CLEARANCE.json
python -B - "$TOOL/terminal.py" "$CLOSURE_DIR/ROOT_DOWNLOAD_VERIFICATION.json" "$EXIT_PROOF" <<'PY'
from pathlib import Path
import hashlib,json,sys,types
p=Path(sys.argv[1]);raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='a70c1fb2161bb0d5a81b2cb7d914509ee9d264766c92d5a019cad002c7b1fb43'
t=types.ModuleType('held_v61_terminal');t.__file__=str(p)
exec(compile(raw,str(p),'exec'),t.__dict__)
closure,proof=Path(sys.argv[2]),Path(sys.argv[3])
r=t.verify_exit(t.read(proof),t.read(closure),t.sha(closure))
print(json.dumps({'status':'PASS_EXIT_METADATA_CHECK','returncode':r['returncode']}))
PY
```

## 3. Root-authorized local scoring only after closure and exit0

Compute CLOSURE_SHA and EXIT_SHA from the exact two sealed JSON files. Set OWNER_REFERENCE to the existing owner-checked local reference; it must hash to the unchanged reference pin. Then root alone may execute:

```sh
python -B "$TOOL/terminal.py" score \
  --directory "$CLOSURE_DIR" --closure-sha256 "$CLOSURE_SHA" \
  --exit-clearance "$EXIT_PROOF" --exit-sha256 "$EXIT_SHA" \
  --reference "$OWNER_REFERENCE" \
  --output "$TOOL/outputs/score-v1.json" \
  --authorized-after-root-clearance
```

The worker rechecks complete1000/no exclusions/no tail,actual exit and all durable bytes before reading the owner reference. It compiles unchanged official scorerdd1baae6 and evaluator957c99 from pinned source; it adds no aliases,question rules,repair,voting or grade changes. The output is aggregate/body-free metadata. No upload,native process or model call is made by scoring. No completed V61 submission or quality result is claimed until those actual steps pass.
