# Unselected V45 request-contract candidate

The owner resumed work on a replacement Molab pod. Selected V45 remains at
public reference PA **0.931**. This candidate has no measured accuracy gain,
new submission or release promotion. The original **344-test** candidate
verification and interrupted-run receipts remain unchanged.

The resumed native source-only audit completed all 2,200 rows and its private
archive passed independent readback. Strict comparison rejected unrelated
hint-order/membership drift. A shared, source58-derived hint realization now
controls that nuisance for both complete cohorts. The first matched audit
also closed and passed archive readback, but comparison stopped at a missing
`INPUTS.json` CODE pin. The fresh 26-file repeat closed all 2,200 rows,
passed independent archive readback, and passed strict comparison: all
1,100 baseline requests reproduced exactly. The new proofs were consumed
on one TRAIN and 19 PUBLIC questions. Paired native TRAIN100 inference then
completed: both arms scored **95 correct, 2 wrong, 3 abstentions (PA 0.930)**,
and all 100 predictions were identical. The single exposed TRAIN question was
already correct. No answer references or model calls entered the source-only
audits. PUBLIC candidate answer quality remains unmeasured.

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
  while counting logical chat calls explicitly. The resumed real-cohort
  runs use this version, SHA256 `be75f5ee…724d9c`.
- `compare_coverage.py` requires actual successful worker/arm exits and complete
  paired journals. It cannot certify the interrupted run. No references are
  opened by coverage or its comparator.

The original interrupted run's last observed counts were TRAIN100 baseline/candidate 100/100
and PUBLIC1000 baseline/candidate 514/476. Final exits and partial journals were
not recovered before the pod disappeared. The two source versions had identical
native inputs and read-only mounts during that observed run; no whole-cohort
prompt-preservation or source-activation conclusion is claimed for that run.

## Resumed audits

- [Resumption protocol](RESUME_PROTOCOL.md), [runtime pins](RESUME_CODE.json)
  and [verified source archive](HF_RESUME_SOURCE_AUDIT.json) bind the completed
  fresh native audit, including all member hashes and actual process exits.
- [Ordering diagnosis](HINT_DRIFT_DIAGNOSTIC.json) keeps compact local evidence
  and a private immutable pointer to the full diagnosis. Two TRAIN and 26
  PUBLIC questions changed hints; 13 PUBLIC cases changed hint membership.
  Six direct-source traces differed only in complete unordered SQL row order.
- [Matched-input protocol](MATCHED_PROTOCOL.md) states the limited comparison
  claim. `matched_hints.py` freezes all 1,100 questions without answers;
  `matched_arm.py` validates the exact metadata/input binding with no fallback.
  This is an experimental input control, not a production question lookup.
- [First matched archive](HF_MATCHED_SOURCE_AUDIT.json) and its
  [25-file receipt](MATCHED_CODE.json) remain evidence of source execution,
  not a passing comparison. The 26-file receipt retry preserves all source,
  hints, questions, prepared data and comparison predicates.
- [Verified receipt retry](HF_MATCHED_RETRY_SOURCE_AUDIT.json), its
  [26-file receipt](MATCHED_RETRY_CODE.json), and the
  [passing comparison](MATCHED_COVERAGE_COMPARISON.json) bind the completed
  source gate. [Fresh verification](RESUME_VERIFICATION.json) records 381
  passing focused tests for recovery, matched controls and native dependencies.
- The additive comparison retains exact prompt, schema, contract and example
  checks, plus full archived-baseline reproduction. Only conservative complete
  unordered direct-source SQL trace row permutations ignore order.
- Paired TRAIN inference, private partial recovery and exact saved-reply
  replay tools are included. Model execution remains gated on a verified
  terminal source archive and a passing, exercised coverage comparison.

## Completed TRAIN100 comparison

[Graded result](TRAIN100_RESULT.json) records the complete original cohort,
reference/scorer hashes, score transitions and exposure strata. Native model
execution made 214 baseline and 209 candidate logical chat calls. The owner
exited successfully and cleaned up its model service. The
[terminal inference archive](HF_MATCHED_TRAIN_AUDIT.json) passed private
readback before grading.

Offline replay reproduced all 200 records and consumed every saved call with
zero model/network calls. The [initial replay failures](TRAIN100_REPLAY_V1_FAILURES.json)
and [row-order diagnosis](TRAIN100_REPLAY_DIAGNOSIS.json) are preserved. The
[narrow audit-row policy](REPLAY_ROW_ORDER_PROTOCOL.md) and its passing
[V2 receipts](TRAIN100_REPLAY_V2.json) were committed in `0883044` before
references were opened. Only complete, conservatively recognized unordered
SQL audit rows may permute; predictions, plans, requests and every other
record field remain exact.

The result demonstrates no gain from this candidate on TRAIN100. Shared hints
are a research control over complete cohorts, not a deployable question lookup.
The [five residual cases](TRAIN100_DIAGNOSIS.md) are now development evidence;
future fixes cannot treat this diagnosed cohort as untouched evaluation.
No new submission or selected-release change follows from this experiment.

Detailed residual receipts, full grading reports, selected TRAIN references,
the readback verifier and raw replay differences are retained in a
[verified private analysis backup](HF_TRAIN100_ESSENTIALS.json). This archive
belongs outside all runtime/inference mounts. It duplicates no model weights,
raw workbook trees or prepared databases.

Separately, current development `src/plan/intent.py` now recognizes exact
leading “Cho hỏi” on the existing closed debt-customer-count frame. It keeps
the original question offsets and all source-name, negation, quotation,
cutoff and provenance vetoes. The [fix verification](COURTESY_FIX_VERIFICATION.json)
uses fictional dates/businesses and an executable two-customer example; it
introduces no benchmark answers or IDs. This main-code fix is absent from
both evaluated freezes and has no fresh native score claim.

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
unchanged. Notebook changes use the live code-mode API. No selected release
or model weight changes are part of this work.
