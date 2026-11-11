# V48 R0 combined fixes

V48 is the next unmeasured frozen candidate. It applies the four generic request/schema fixes from committed main `f3ce94815d3da5d65be6c4857e1fe0ed782186e5` to the original V45 R0 corpus (238 examples). V45 remains the best verified PA, **0.931**. V46 R1 completed at **0.921** (944 correct, 23 wrong, 33 abstain); R1 is not promoted. The frozen V47 R1 archive is preserved unchanged.

The four production changes reserve proved temporal evidence before numeric entity matching (`intent.py` and `scope.py`), accept the bounded trailing discourse spelling already covered by the request tests, reject daily scaling for endpoint states and pooled ratios (`schema.py`), and align native/core decoder permissions with that runtime contract (`json_schema.py`). The three maintained historical tests and two new regression test modules are exact current-main bytes. Every other source, test, script, dependency, and README payload stays byte-identical to V45. Production differs in exactly four files from V45 and five from V46/R1, including the restored R0 corpus.

The helpers use mechanically substituted V48 paths/identifiers and recomputed runner/readiness SHA pins. No validation or terminal scoring gate was weakened. Configuration remains `29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8`, CACHE8/SEM36/DATA8:36, pinned Gemma revision `43c9d014b231474fa7212dbb48a762566c2b255d`.

| Artifact | Pin |
| --- | --- |
| Archive | `research/v48-goal/v48-source-5f18c66a3738.tar.gz` |
| Archive SHA256 | `bc0ba93f746983d36570d420a872b8d81ec9125750d45ef810ac849c82733021` |
| Source freeze SHA256 | `5f18c66a37389e85495748a8e4248b517cdb638dc962b5c2008e6ede2a0eaa5a` |
| Full public runner SHA256 | `4ff1054c29a2b04f0c7d61d3b0359f3859348fa6f64b800ac92c1cd80907aa52` |
| Readiness helper SHA256 | `85f48a0770d41ee6e049fe6f555ad8a957dc4e63e3799946e7c1397f2c3ed172` |
| Independent scorer SHA256 | `fed0b1b53f60dbe656c6bf5968dea30f42b65000aae3e6a1dd8325f8f010d70f` |
| R0 corpus SHA256 | `5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3` |

The archive has **218 payload files plus its self-excluded manifest, 219 regular members total**. All 58 production payloads and 125 Python test sources match both committed main and the completed main-R0 receipt: **3,833 passed, 8 skipped, 1 slow test deselected, 0 failed/errors**. `MAIN_SOURCE_TEST_RECEIPT.json` binds the commit, source/test hashes, original receipt, log, and JUnit XML; `DERIVATION.json` records exact production/test/helper diffs. This is evidence from the existing main run, **not an independently rerun full archive suite**. Direct archived checks passed **99 tests with 8 expected skips**, including the unchanged MVP corpus fixture and both new regression modules; exact results are in `R0-FOCUSED.json`.

Root owns remote preparation and GPU launch. The planned handoff copies the 56 V46 native prepared files byte-for-byte into a new V48 prepared root, binds exactly 97 raw sources, and creates no fresh model-derived metadata. Query/request/schema changes leave semantic tables unchanged; the preserved generic preparation helper is not used for this warm clone. Start fresh inference for all 1,000 public IDs and all 14 businesses with a new V48 manifest/output root. Reuse no prior predictions or records, keep inference reference-blind, and apply the unchanged terminal and independent-score checks.

No raw data, models, prepared outputs, predictions, or answers are bundled. This preparation made no model, GPU, remote, or network calls and queued no inference. No V48 PA or gain is claimed. Main source/tests and all prior frozen archives were preserved.

The exact self-manifest member is `research/v48-goal/source-freeze.json` (relative to `/marimo/zaic26-v48`). The deploy template is `research/goal096/runs/v48/deploy-template.py`, SHA256 `9244113891ba8b0d689cbf3db7142027beebaa69327aa3f7ce680f85acf44377`. It embeds the exact 56 prepared-file hashes from V46's pinned preflight (`e276dd7a0f682dcc945b78084588e3079e13a2a3d0e977bf994240d7e90e1fe4`) and all 97 raw-input hashes, requires fresh V48 source/staging/run destinations, validates every source before copying, verifies copies and original inputs afterward, and copies the separate authorized scoring reference by hash only. It creates no model metadata and launches no process. AST, archive check-only, corrupted-archive rejection, and existing/symlink destination rejection checks passed locally; deployment itself was not executed.

After root transfers the pinned archive and template, the deployment invocation is:

```bash
/marimo/zaic26-evaluation-venv/bin/python -B /path/to/deploy-template.py \
  --archive /marimo/zaic26-v6/outputs/goal096-v48-transport/v48-source-5f18c66a3738.tar.gz
```

Preflight uses the exact command below. Save stdout to `/marimo/zaic26-v6/outputs/goal096-v48/public-preflight.json` and stderr to `public-preflight.stderr` with exclusive creation; require exit 0, empty stderr, `checked=true`, `n=1000`, SEM36, and exact source/prepared/raw parity before launch.

```bash
/marimo/zaic26-evaluation-venv/bin/python -B /marimo/zaic26-v48/research/v48-goal/full_public.py \
  --root /marimo/zaic26-v48 --parent /marimo/zaic26-v48 \
  --work /marimo/zaic26-v48/local/v48-goal/public \
  --out /marimo/zaic26-v6/outputs/v48-goal/full-public-v48 \
  --workers 32 --server-max-num-seqs 48 --infra-retries 2 --check-inputs
```

The full inference command is the same argv without `--check-inputs`. Root should apply the existing idle model queue and pinned model service checks, require a fresh run directory and launch receipt, then use the normal detached process/log receipt pattern. The template prints both exact argv arrays. No V46 pilot or prediction content is reused.

After all nine terminal artifacts and the preflight are retrieved locally, build and independently review `research/goal096/runs/v48/independent-pins.json` with exactly `run_id`, `source_freeze_sha256`, `preflight_sha256`, and `files` (the unchanged scorer defines the required terminal filenames). Then invoke:

```bash
.venv/bin/python -B research/v48-goal/independent_public_score.py \
  --run research/goal096/runs/v48/full-public-v48 \
  --preflight research/goal096/runs/v48/public-preflight.json \
  --pins research/goal096/runs/v48/independent-pins.json \
  --pins-sha256 <SHA256-of-the-reviewed-independent-pins.json>
```

The final pin digest is created after terminal artifacts exist; it is deliberately not guessed in advance. The frozen source bundle and helper bytes were left unchanged while adding this deployment template/report.
