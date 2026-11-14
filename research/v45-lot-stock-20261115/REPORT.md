# V45: certified recorded-lot inventory and argument contracts

V1 completed a native paired TRAIN100 evaluation: **both arms score 96 correct,
one wrong and three abstentions, PA 0.950**. This is a historically observed,
small training cohort, not public-test performance or untouched validation.
The selected V45 release, model weights, examples and configuration remain unchanged.

The new inventory adapter executes a stock calculation that frozen V45 cannot
derive from these sources. Its accepted sample matches the pinned reference.
However, two companion samples pass `per_day` to `stock_big`, whose result is a
whole-pack/remainder list. The engine attempts list/scalar division, repairs fail,
and the final controller returns no agreement. Correct calculator coverage alone
does not establish planner or final-answer coverage.

## Source mechanism and boundaries

Frozen V45 exposes stock through explicit snapshots or movement ledgers. Some
released source bundles instead provide receipts, lot allocations and returns.
The derivative certifies that recorded-lot universe before exposing stock:
receipts minus uncancelled gross allocations plus returns, converted to base units.
Expired stock remains inventory. It verifies keys, dates, finite quantities,
nonnegative lot balances, active order-item reconciliation and catalog coverage.
Positive returns require independent base-unit evidence; historical calculations
reject undated positive returns. Explicit snapshots and ledgers retain authority.

This establishes inventory within the released recorded-lot universe. It does
not prove the absence of unrecorded opening stock or external adjustments.
Producer-declared missing sources or unrepresented movements reject certification;
there is no comprehensive free-text movement detector. No `stock_value` capability
is inferred. Fictional tests cover conversion failures, incomplete evidence and
preservation of unrelated profiles.

Fresh native preparation preserves all normalized tables: schemas, row counts and
ordered row hashes match for all 20 raw/semantic databases across ten businesses.
Only two source profiles gain the certified capability. Their 20 questions have
identical final classifications in V1: 18 correct and two abstentions in both arms.
On the other 80 questions, one wrong answer becomes correct and one correct answer
becomes wrong. Those profiles are unchanged; these differences provide no evidence
of an inventory-treatment benefit under concurrent stochastic generation.

## Frozen comparison

Both arms use the original Gemma checkpoint, R0-238 pool, two retrieved examples,
three maximum samples with early stopping, thinking, 4,096 output tokens, two
repairs and original question/sample seeds. They share one owned model service
but run in separate Python processes, with four workers per arm. Execution
batching and order are not identical. References remain local and outside native
inference; the original scorer reads them only after provenance gates pass.

Baseline is the selected 58-file V45 source, CACHE8/SEM36. V1 changes exactly
`semantic.py`, `compiler.py` and the new `lot_stock.py`, with 59 source files and
CACHE8/SEM37. Its source-freeze SHA256 is
`04f43c2f3dad467c4fc31d1fdeba0d57fbf25128e3c0a5d75a823ff61754f4b5`.
The configuration SHA256 remains
`29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8`.

V1 uses 207 model calls per arm. Baseline has one cutoff and 108,195 completion
tokens; candidate has five cutoffs and 127,641 completion tokens. The candidate
therefore adds cost without improving the final score in this run.

The first launch failed before preparation because an opaque parent derivation
metadata file was missing from the restored bundle. Its exact pinned copy was
restored, the failed attempt was preserved, and a fresh worker completed with
actual exit zero after 1,638.843 seconds. The model service was cleaned up.

## V2: reject incompatible arguments before execution

`stock_arg_contract.py` applies a separate, validated V1-to-V2 patch. `stock_big`
accepts only its `unit` argument in the shared runtime registry and both constrained
decoder surfaces. Invalid arguments are rejected without silently deleting or
rewriting the model's plan. Valid revenue/quantity `per_day` and quantity
`sold_before` behavior stays unchanged. All 238 original source-plan acceptance
vectors match V1, including the pre-existing core-surface exclusions.

V2 changes those two argument catalog entries in addition to V1's three source
changes. It retains SEM37 and the same model/configuration/examples. Its source
freeze is `50a8df66ea5931ca21f6709aed5a0c6f82461fe78495bba451a67884b16a21fe`.
Nine fictional contract tests pass. Native V2 results are pending; this patch has
not been promoted to the selected release.

`restore_public_inputs.py` separately restores the pinned PUBLIC1000 inputs and
original CACHE8/SEM36 caches for broader validation. It verifies 97 input files
and 56 cache files. The cache archive also contains one pinned preparation receipt;
its checksum, size, versions, zero model calls and business coverage are verified,
but it is not copied into inference paths. An initial exact-inventory guard caught
this extra receipt before either input root was adopted. That failed attempt is
preserved on the pod. Eighteen fictional restoration tests pass, including rejection
of unknown members, altered metadata, links and checksum failures.

## Durable evidence

The completed V1 [private checkpoint](https://huggingface.co/pineapplechoco/zaic26-molab-outputs/blob/6a4a185ae5eb9a07abc06014f1d287b84317343c/experiments/v45-lot-stock/2026-11-15/train100-v1/checkpoints/100-100-COMPLETE-1.tar.gz)
contains actual request/reply journals, source derivation, process exits, model
ownership and prepared candidate caches. Independent local readback verifies
all 151 archive members, including 40 prepared files streamed without extracting
local database copies. The archive SHA256 is
`16a55a8be1a086ffa300747088274b0c78a3664777c48a9f023ec15acbc5faf1`.

[HF_COMPLETE.json](HF_COMPLETE.json) records the pinned revision and member hashes.
[Offline analysis](analysis/ANALYSIS.json) verifies exits, all executable inputs,
source freezes, immutable split/cache manifests, model/runtime identity, actual
prompts, schemas, examples, seeds, raw replies, usage and submissions before
opening the reference file. Numeric reference values are excluded from committed
analysis. Raw journals and databases remain on private Hugging Face or the pod.

The V1 helper/capsule suite passes 85 tests; the offline analyzer passes 17 tests.
Relevant existing relation/compiler checks pass 241 tests with two skips. Full
repository collection requires missing rulebook fixtures in this isolated
worktree; that is not reported as a passing full suite.

The combined stock/cutoff/retrieval focused check passes 154 tests. The public
restoration check separately passes 18. Three trailing spaces in the original
archived V1 test input remain intentionally unchanged to preserve executable
byte pins; the other staged files pass the whitespace check.

No fine-tuning or competition submission occurs in this study. The 0.95+ public
objective remains unmet. Tool feasibility is being repaired before considering
trajectory training.
