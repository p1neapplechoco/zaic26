# Pure V45 courtesy-count result

Conditional TRAIN100 improves **0.930 → 0.950**: 96 correct, 1 wrong and
3 abstentions. The formerly wrong debt-customer-count case becomes correct;
the other 99 complete native records reproduce exactly. This is a CPU
saved-reply experiment on development data, with **zero new model calls**.
It is not fresh native inference or held-out generalization.

The public target remains unmet. All 1,000 PUBLIC source requests stay
identical; none contains the owned courtesy prefix. This pure fix therefore
has no public treatment exposure. Selected V45 remains at the historical full
public reference PA 0.931, without release promotion or a new submission.

## Evidence

- [Protocol](PROTOCOL.md) fixes the isolated treatment and interpretation.
  [Candidate](CANDIDATE.json) binds original V45 source58 plus only the
  approved leading “Cho hỏi” debt-count change. The other 57 source payloads,
  config29, R0-238, CACHE8/SEM36 and execution remain unchanged.
- [Focused verification](VERIFICATION.json) records 145 independent checks,
  including execution against the pure frozen candidate and review of the
  native controls. It does not claim a full-repository suite.
- [Runtime CODE](RUNTIME_CODE.json) binds all 86 executed source-stage files.
  Actual worker PID 32550 exited 0 after 326.409 seconds; all four full arms
  completed (100/100/1000/1000), with read-only mounts and zero model/network
  calls. The [private source archive](HF_SOURCE_AUDIT.json) passed complete
  independent readback of 176 members. It contains code, journals and metadata,
  with no model weights, raw workbook trees or prepared databases.
- [Strict comparison](COVERAGE_COMPARISON.json) reproduces all 1,100 archived
  baseline rows and all 1,099 unproved candidate rows. The only new proof is
  consumed by one direct count plan. The original complete source58-derived
  hint realization controls both cohorts; it is an experimental dependency,
  not a deployed question lookup.
- [Replay receipt](TRAIN100_REPLAY.json) and [private replay readback](HF_REPLAY_AUDIT.json)
  bind the complete conditional solve. Actual worker PID 38855 exited 0 in
  164.761 seconds. It reused 209 exact audited calls and explicitly left 5
  exposed-case calls unused, accounting for all 214 original calls. The exposed
  case executes anew with a zero-call client; unchanged cases must reproduce
  every request and full record under the existing audit-row policy.
- [Graded result](TRAIN100_RESULT.json) was produced only after terminal
  replay archive readback. It retains the original 100-question denominator,
  exact reference/grader hashes and paired score transitions.
- [Staging failure](REPLAY_STAGING_FAILURE.json) preserves the initial
  newline-escaping error before any replay launch. The corrected launcher
  used a fresh epoch; evaluated source and CPU CODE were unchanged.

The raw artifacts are private and hash-bound by the linked receipts. Local
copies of full predictions/reports remain ignored. The next public-score
mechanism is explicit quantity subtraction; that separate development code
is absent from this evaluated source58 and receives no credit for this result.

## Reproduce the source candidate

```bash
python -B research/v45-courtesy-count-20261115/build_candidate.py \
  --parent /path/to/selected/frozen-v45 --out /fresh/source
```

`setup.py` stages a fresh source-only epoch from the verified original matched
study and existing model environment. It derives exactly two changes to the
unchanged offline worker: the additional read-only context mount and the
explicit new-lineage CLI. `native_control.py` validates the actual new child
separately from the original baseline hint provenance. `courtesy_replay.py`
requires hash-pinned source/archive/comparison and original inference/replay
receipts; it does not construct a model transport or open answer references.
