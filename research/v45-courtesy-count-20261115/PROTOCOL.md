# Pure V45 courtesy-count experiment

The target remains public PA 0.95+. Selected original V45 is still at the
previous full-public reference PA 0.931. The rolling/total request candidate
completed TRAIN100 at 0.930, identical to its matched baseline. This experiment
isolates the newly reviewed courtesy fix; it does not reuse that candidate.

## Fixed treatment and inputs

- Parent: selected source58 freeze `1313961b…9765d`, original config29
  `29f1981b…d77b8`, R0-238 `5062c5f1…a1ce3`; CACHE8/SEM36.
- Treatment: exactly the three added/one removed source lines approved in
  main commit `540ee36`. Only `src/plan/intent.py` changes. Original weights,
  examples, aliases, schemas, execution, repairs, voting and preparation stay
  unchanged. No question IDs, benchmark answers or per-question fallbacks.
- A new source58 manifest binds the child independently. Old verified
  source58/source60 receipts are immutable; they do not attest the new child.
- Use the complete source58-derived hint realization `27314942…d2d5ef3`
  for both full cohorts, with original baseline/data bindings checked by the
  unchanged hint parser. This is a conditional research control, not an
  unseen-question grounding policy. The new child's map remains explicit.
- Complete TRAIN100 and PUBLIC1000 questions and existing raw/prepared
  closures are reused. Runtime mounts contain no answers or prior predictions.
  These cohorts have already been examined during development; they are not
  untouched holdouts for this fix.

## Gates and execution

1. Build and hash the pure child from the original frozen source. Test parent
   drift, extra files, incorrect anchors, unsafe paths and source immutability.
2. Exercise new-lineage admission and original-hint dependency validation on
   fictional inputs, including wrong sources, metadata, hashes and cohorts.
3. Run all four source-only arms (100/100/1000/1000) with the original native
   solver under a private network namespace and read-only source/data mounts.
   Persist actual worker and child exits, full journals, and code/input pins.
4. Verify the terminal private archive. Compare every row: all 1,100 baseline
   rows must reproduce the archived matched baseline; every unproved child
   request must be identical, including hints, examples, contracts and kwargs.
   Retain the existing pre-label SQL audit-row equivalence and latency policy.
5. An exposed request must have an independently derived current-cutoff
   debt-customer-count proof, exact owned leading “Cho hỏi”, and an executed
   direct count plan. It must consume zero model calls. No amount-only plan,
   extra predicate, changed period or model-declared evidence is acceptable.
6. Measure exposure before spending GPU time. If PUBLIC has no exposure, this
   pure fix cannot improve public accuracy under the controlled requests; do
   not launch a redundant full-public model evaluation for it.
7. A counterfactual saved-reply replay may evaluate TRAIN100 only when every
   unchanged request exactly matches its original audited request at every
   call, with all unchanged native records reproduced. Exposed direct-source
   cases execute anew with no reply substitution. Report reused/unused/new
   calls explicitly. This is conditional CPU evaluation, not fresh inference.
8. Fresh native inference, if warranted, retains original Gemma43, one owned
   service, four workers per arm, complete cohorts, cleanup and private
   recovery. It requires the verified source gate and a separate launch
   receipt. Any label comparison follows completed execution/readback checks.

## Interpretation and retention

Report PA=(correct−wrong)/N, C/W/A counts, paired transitions, actual model
calls and exposed versus unchanged strata. A TRAIN improvement alone does
not meet the public target or promote a release. Preserve failures as well as
terminal results, log essential code/receipts privately on Hugging Face, and
commit important reproducible work to main after verification.

Implementation ownership: builder/tests, native control/tests and comparator/
tests are independent agent tasks; root owns staging, runtime observations,
archive verification and interpretation. Do not modify the previous closed
studies, their frozen code, or the selected release.
