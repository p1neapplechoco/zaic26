# Month-to-date request contract implementation plan

**Goal:** Reject model-selected calendar-month denominators when a single explicit
request asks for the equivalent prefix of the previous month. This is request
validation and creates no automatic answer.

**Architecture:** Keep production commit `d0fc6ea` unchanged. The tests copy its
`intent.py` into an external temporary directory and apply `intent.patch`; native
adapters, calendar resolution and execution remain real. Evidence derives from
the generic TRAIN rulebook §2 and fictional sources, not validation labels.

**Files:** This plan, `test_contract.py`, the small `intent.patch`, and a final
verification/report. A working source copy and verbose logs stay in ignored
`research/goal096/runs/mtd-request-contract/`.

**Interfaces:** Preserve `question_evidence`, `validate_evidence`, `check_intent`
and `source_plan`. Add a closed explicit-MTD proof in the copied intent module.
Use the existing `_period_matches` executor-bound comparison for primary and
comparison ranges; comparison kind and whole-population scope remain explicit.

- [x] Write native baseline and counterexample tests; run with `MTD_BASELINE=1`.
- [x] Implement only the isolated intent-module delta and save its patch.
- [x] Run the same tests against the patch, including actual bounded ranges,
  leap/short months, year boundaries, invalid as-of values, source collisions,
  negation, extra scope, forged evidence and explicit full-month controls.
- [x] Show a scripted native pipeline rejecting the wrong plan and repairing to
  a correct one while `source_plan` stays `None`.
- [x] Run neighboring tests against the isolated module where feasible, review
  proof limits and report hashes.
- [x] Root promoted the exact delta and production test after main RED/GREEN.
- [ ] Root owns the fresh pinned full-suite verification (PID2441390).

No production, frozen evaluation or teacher-dataset edit; no optimizer/model,
network/GPU call, public-label use, full-suite rerun or commit. Root owns review
and promotion. Telex normalization is a separate investigation, not a typo alias
in this patch. The checkout has TRAIN businesses101–130; biz135 is absent.
