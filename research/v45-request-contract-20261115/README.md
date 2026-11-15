# Unselected V45 request-contract candidate

Work stopped at the owner's request after the Molab endpoint returned HTTP 410.
The candidate passed **344 focused tests**, but the native source-coverage audit
was interrupted. There is **no completed coverage comparison, GPU evaluation,
new submission or measured accuracy gain**. Selected V45 remains at public
reference PA **0.931**; the 0.95+ research goal is paused.

The candidate adds independently proved inclusive rolling-day windows and
explicit period-total requirements. A proved rolling count cannot authorize a
same-number table filter; a proved total rejects unsolicited `per_day=true`.
Unsupported, mixed or ambiguous wording adds no new statistic field. Explicit
daily-average requests retain the original behavior. The bounded total grammar
does not claim to fix unmarked debt-flow requests.

`build_candidate.py` verifies original source58, R0-238 and config29, then creates
source60 by modifying only `intent.py` and `scope.py` and adding two helpers.
The engine, schema, source adapters, model weights, examples, repairs and voting
remain original. Generated source, caches and run outputs are ignored.

## Evidence and status

- [Candidate hashes](CANDIDATE.json) bind all 60 source payloads. The generated
  freeze SHA256 is `c4079899d1007386fd444b3db775cda85722b6df01888261a0d712f4a734bffe`.
- [Verification](VERIFICATION.json) records the tested files and limits.
- [Interruption receipt](INTERRUPTED_AUDIT.json) records observed progress,
  including the initial file-mount preflight failure. Row counts are progress
  observations, not final completion or grading evidence.
- [PROTOCOL.md](PROTOCOL.md) is the unchanged pre-launch plan. Its unchecked
  items are historical planning state; they do not claim completed evaluation.
- [NATIVE_COVERAGE_CODE.json](NATIVE_COVERAGE_CODE.json) retains executed CPU
  runtime pins. `coverage_arm_v1.py` is that captured arm version;
  `coverage_worker.py` is the directory-mount coordinator. The earlier failed
  file-mount coordinator is retained as `coverage_worker_v1.py`.
- `native_arm.py` includes subsequent reviewed harness fixes: reject executable
  source bytecode caches, and report unmeasured inference HTTP totals as null
  while counting logical chat calls explicitly. This version has fictional
  test evidence; it was not run against the real cohort.
- `compare_coverage.py` requires actual successful worker/arm exits and complete
  paired journals. It cannot certify the interrupted run. No references are
  opened by coverage or its comparator.

The last observed coverage row counts were TRAIN100 baseline/candidate 100/100
and PUBLIC1000 baseline/candidate 514/476. Final exits and partial journals were
not recovered before the pod disappeared. The two source versions had identical
native inputs and read-only mounts during that observed run; no whole-cohort
prompt-preservation or source-activation conclusion is claimed.

## Reproduction

Build from the selected frozen source, using a fresh output directory:

```bash
python -B research/v45-request-contract-20261115/build_candidate.py \
  --parent /path/to/frozen-v45 \
  --out research/v45-request-contract-20261115/source
```

Run integration tests in a fresh process with `REQUEST_SOURCE` pointing to that
generated directory. Helper tests and native/comparator controls are also in
this folder. The 344-test verification additionally ran original frozen V45
intent, repair-scope, ordered-clause and calendar tests. Their fixture root was
mapped to the existing main repository, with the public rulebook hash verified;
the working directory supplied the existing TRAIN calendar. No frozen source
or fixture was edited. Bare full-repository collection still encounters the
known missing rulebooks in the isolated worktree.

Existing private input restoration receipts and scripts remain under
`research/v45-lot-stock-20261115`. The original source/model/input archives are
unchanged. No notebook reconnection, new experiment or release promotion is
part of this commit.
