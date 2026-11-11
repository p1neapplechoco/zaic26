# Final source and commit review

No source/test drift or new production blocker was found in this read-only review.
All **58 source files and 127 test files** match
`runs/v49/FULL_TEST_LAUNCH_WITHHOLDING.json`, SHA256
`c4ec2385ab0d62aeaacd9f1c423a694b6b62647c6db9b7fef2bad94d7b5549a2`.
The root-owned full suite, PID 1931245, remains in progress; this is not a claim
that it passed. No source, test, model, dataset or runtime was changed here, and
no test suite was rerun. `git diff --check` passes.

## Production scope

The four-file diff adds 158 lines and removes 14 relative to `72633c5`:

- `source_facts.py` checks derived customer/item cohorts at each occurrence. A
  relative clause cannot erase a separate literal group requirement; passive
  `được` uses the same general grammar. No catalog classification is invented.
- `intent.py` recognizes one guarded weekday mean and compact numbered month,
  rederives imported evidence, and rejects wrong weekday, averaging argument,
  month, measure or added scope. Source labels and model aliases can veto a
  lexical interpretation. Unsupported/ambiguous requests remain unknown.
- The early `source_plan` guard blocks every new weekday-mean and known integer
  month contract before payment, ranking, quantity and other automatic branches.
  Existing explicit year/month direct plans remain available. Source meaning
  is not being promoted to complete-data answer proof.
- SEM37 adds one typed counted-order date aggregate and invalidates SEM36 caches;
  it does not change normalized business values. The prompt projection removes
  that internal field from both model surfaces.

The added production constants are language/calendar syntax and metadata keys,
not business IDs, public question IDs, target answers or new domain aliases.
The two new test modules use fictional sources and native execution, replacing
only the external planner. The scope is coherent; no further refactor is needed
for this patch. The focused evidence is 118 passing weekday/compact/crash cases
and 703 passing related cases; see `GENERIC_PROOFS_REVIEW.md` for exact boundaries.

## Limits that remain

Canonical counted dates do not certify complete raw money or row projection.
Blank/nonfinite money, a dropped leading blank order ID, conflicting dates
coalesced under one ID, and partial-period denominator behavior remain generic
engine/adapter limitations. A model-selected plan can still expose them.
Withholding the new bypass does not prove general abstention or answer
completeness. Conservative grammar may miss valid unfamiliar phrasing. No SEM37
benchmark gain, adapter pipeline gain or new best baseline is established by
these correctness tests or teacher-token loss.

## Minimal commit inventory

At inventory time, the 105 nonignored untracked files totaled **563,394 bytes**;
the largest was the 33,991-byte evaluator. There was no model-weight payload in
that candidate set. Keep the four source files, two tests, small integration and
review reports, V48 comparison/verification, state and Hugging Face receipts.
Keep reusable exporter, native replay/restoration, training worker, checkpoint
backup and paired-evaluation code with their tests, READMEs and compact
manifests/verification receipts. Preserve the evaluator's actual pinned config
guard and question-only freeze; model results remain separate artifacts.

The 28 untracked `.txt`/`.xml`/`.stderr` transcripts total 42,353 bytes and are
dispensable duplicates when their compact verification receipts and archived
evidence are retained. The ignored 16 GB `runs/`, 38 MB `staging/`, frozen clone,
107 MB native-parity payloads and 283 MB CPU export should stay out of Git;
checkpoints, weights, raw corpora, caches and portable archives belong with the
existing local/Hugging Face artifact receipts.

One concrete packaging dependency was found: `test_sft_review.py` validates all
four `CAPTURE.json` files and imports captured `reasoning/gemma4_utils.py`, but
the new ignore rule excludes the reasoning directory. Root has explicitly
chosen to stage all four small exact captured fixture files with `git add -f`,
retaining copyright headers, while omitting verbose logs/XML. Keep those files
together; committing only the parser half would break the research test on a
fresh clone. This dependency does not affect the running production suite.

This report is a review and inventory, not an instruction to stage unreviewed
payloads or a completed commit. Root owns final verification, selection and push.
