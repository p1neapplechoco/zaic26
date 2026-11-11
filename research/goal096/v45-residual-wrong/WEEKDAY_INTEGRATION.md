# Generic weekday means and compact month evidence

The bounded weekday/month prototype is integrated into `src/plan/intent.py`, with
77 new controls in `tests/test_plan_weekday_mean_evidence.py`. Existing f3ce948
numeric date reservations and trailing count handling remain intact. Frozen V48,
the running pod, examples, semantic data, and other production files were untouched.
This is a query-evidence change and does not require rebuilding semantic caches.
No model/GPU/network call or new public evaluation was made.

A single monthly mean request can bind one explicitly named Vietnamese weekday,
the requested revenue or order count, and `args.per_day=true`. Numeric thứ 2–7,
their ordinary written names, and Chủ nhật/CN map to ISO weekdays 1–7. The proof
requires recorded source roles, a complete identity inventory, a supported
measure and weekday field, a valid as-of, and a unique consistent source calendar
covering every effective date of the requested month. Visit/ticket language also
requires the existing ticket-ledger source policy. The remaining request must
contain only the closed grammar; unexplained scope, source names, quotes,
negation, multiple weekdays/metrics, and week-relative occurrences stay unknown.

The proof is rederived from the original request and source context when model
evidence is validated. Exact predicates reject an altered weekday, omitted mean,
extra filters, or extra arguments before sample agreement. Direct source plans
preserve the mean argument for both revenue and order count. A model-supplied
`weekday_mean` annotation is removed unless the original-question proof establishes
it independently.

Guarded `Th4`/`T4` and equivalent ordinary numbered-month forms can establish native
month 4. They require a valid as-of and reuse the existing executor policy for the
year: a month after the as-of month belongs to the prior year. Unknown identities,
quotes, intervals, multiple months, year qualifiers, or missing source proof do not
gain this contract. Explicit month/year parsing and the existing relative-month
proof retain their earlier behavior.

## Independent review corrections

The isolated prototype was not copied unchanged. Three counterchecks established
unsafe proof admission in that prototype: a seven-day calendar with no dates in
the requested month, a compact month with no as-of, and a model identity `ThuBa`
colliding with the weekday phrase. The integrated version withholds all three.
It also preserves required mean arguments for revenue direct plans, which the
prototype's existing source-plan branch did not return. Ordinary dated requests
now fail the cheap lexical gate before traversing the calendar; a separate RED
control caught the earlier unnecessary calendar access.

The native fixture has four Tuesdays in April 2049 (6, 13, 20, 27). Two completed
Tuesday orders contribute 100 and 300; a Wednesday order and a cancelled Tuesday
order do not contribute. The real engine and pipeline return **2/4 = 0.5** orders
and **(100+300)/4 = 100** revenue. A retail source does not gain repair-visit grain.
The initial retail pipeline fixture used visit wording; that expectation was
corrected to ordinary order wording, and an explicit negative control preserves
the source-grain distinction.

## Verification

All source and test bytes are stable for the parent's subsequent full suite.
These are focused results; no completed new full-suite run or public gain is claimed.

| Run | Result |
| --- | --- |
| Final 77-case inventory against pinned f3ce948 intent module | 35 failed, 42 passed; zero errors |
| Standalone module before the calendar cost gate addition | 76 passed |
| Fifteen related modules before the pure gate reorder | 822 passed, 8 expected core-only skips |
| Unused-calendar cost control before reorder | 1 failed |
| Final source: new module plus six intent/count/date/scope modules | 423 passed; zero errors/skips |

The baseline run loaded the SHA-pinned f3ce948 module in a separate Python process;
it did not revert or rewrite main while other work was active. Exact logs, JUnit,
prototype counterchecks and pins are in `research/goal096/runs/weekday-integration/`.
`VERIFICATION.json` binds every listed artifact.

| Final artifact | SHA256 |
| --- | --- |
| `src/plan/intent.py` | `84c0841824c6a8c8e7f518df5c009dbf9822fc611d98acfb1b86e55f11eeef46` |
| `tests/test_plan_weekday_mean_evidence.py` | `a9840d173d92b2ec16da257738bef7b9835ba94ced0134dbd9d6b7d24c772d96` |

No business-specific synonym, public question identifier, expected public answer,
or answer lookup was added. Unexplained slang remains outside the closed proof;
the original diagnostic slang case is not credited as recovered. These fixes
address independently reproduced evidence/plan mechanisms. Fresh evaluation is
still needed to measure their effect on the pipeline.
