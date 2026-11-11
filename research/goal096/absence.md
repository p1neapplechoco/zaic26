# Source absence coverage audit

The saved V38 public run has 16 abstentions whose independent reference type is
unanswerable. This change produces independently verified absence certificates
for four of those requests against fresh source-only inventories. One further
request is no longer incorrectly masked as an entity, but remains unknown.
These are source-certificate coverage results, **not a new planner accuracy or
PA measurement**. No model calls or end-to-end evaluation were run here.

## Evidence and scope

- Saved journal: `research/v38-goal/evaluations/20261111T0355/full-public-v38/records.jsonl`.
- Independent selection: the adjacent `independent-score.json` (16 UA-reference abstentions).
- Original inputs: `data/public_test/questions.jsonl` and each business's original files and README.
- Fresh raw databases: `research/goal096/source-cache/public`. Existing export caches were rejected because their README fingerprints did not satisfy the current source contract.
- Before/after certificates: [absence-source-replay.json](absence-source-replay.json).
- Creator rerun: [absence-creator-replay.json](absence-creator-replay.json).
- Provenance and explicit measurement boundary: [absence-replay-provenance.json](absence-replay-provenance.json).

The comparison loads HEAD's `source_facts.py` and the edited implementation over
the same fresh raw inventory. It supplies an empty semantic profile so omitted
semantic fields cannot become absence evidence. Every accepted certificate
still requires all declared sources, matching README fingerprints, complete row
counts, original-question spans, and a closed classification of all raw fields.
The final creator certificate was rerun after its additional contract change;
the stricter finite-money validation was checked over the entire 147-value note
domain again.

## Generic changes

1. A README-declared order-debt note column can close only when **every whole
   value** consists of debt/payment clauses. Amounts also pass the existing
   finite-number validator. Extra prose, negation, malformed money, ratings,
   addresses, missing contracts, and empty trailing clauses keep it unknown.
   This is a full raw-value contract, not the semantic debt parser's permissive
   search for an amount somewhere in a note.
2. Reversed customer cohort questions use the existing rating properties and
   retain the existing original-span, residual, quotation, period, and literal
   entity safeguards. No new rating vocabulary was added.
3. Source-identity masking no longer equates two explicitly accented tokens
   whose NFC/casefold spellings differ. For example, source `trà` cannot mask
   question verb `trả`. Exact names/codes and accentless input remain
   conservative; only the proof-local identity mask changes.
4. The recognized `creator` account role uses the existing strict identifier
   contract. Mixed text in creator cells remains opaque.

There are no business IDs, question IDs, benchmark answer values, or new
public-only synonym lists in production code.

## Saved-case coverage

| Saved request | Fact | Final source-only result | Evidence or remaining limit |
|---|---|---|---|
| `q_15711c61bb0d` | staff rating | **absent; new** | All 147 debt-note values classified; import notes contain only the opening-inventory annotation |
| `q_1bd68f25b288` | order clock | unknown | Raw normalized date cells could contain a clock |
| `q_1d7f8fb3a5df` | customer location | no bounded request | Locative comparison lacks the current explicit street/address marker |
| `q_29efb04a938b` | customer gender | unknown | Unclassified native POS fields keep the inventory open |
| `q_35b891c4eebe` | staff rating | unknown | Repair notes and mixed job text are open content |
| `q_408c2137f088` | profit cost | no bounded fact | Cost is outside the current 16-fact certificate set |
| `q_611bf24dd2f9` | supplier rating | unknown | Unclassified native POS fields keep the inventory open |
| `q_6e929cf36203` | customer rating | unknown | Undocumented/mixed source fields remain open |
| `q_76bdadbeb802` | customer rating | **absent; new** | All 260 creator values satisfy the strict identifier contract |
| `q_7c6452fd1c4b` | customer address | unknown | Supplementary debt/warranty records remain open |
| `q_95aa9007198f` | customer rating | **absent; new** | Reversed cohort binding plus complete debt-note classification |
| `q_a897b21c864d` | return reason | unknown; binding repaired | `trà` no longer masks `trả`; other open columns still prevent absence |
| `q_b5e65648c9dc` | cancellation reason | unknown | Undocumented/mixed source fields remain open |
| `q_baa735ba5e5f` | return reason | **absent; new** | Complete debt-note classification |
| `q_e2e4e0639619` | item rating | unknown | Undocumented auxiliary lookup cells contain spreadsheet-error text; original error-cell provenance is unavailable in the proof interface |
| `q_fa1084dc1d3f` | medical suitability | unknown | Unclassified native POS fields keep the inventory open |

Four is the candidate recovery count from these saved abstentions. It is not a
lower bound on end-to-end improvements, and the remaining twelve cases are not
claimed solved. The existing journal's metrics remain unchanged.

## Verification

The new fictional raw-inventory tests were observed failing before each change.
They include stationery, customer/service ratings, medical fields, source-name
collisions, ASCII wording, mixed multiword accents, valid creator accounts,
malformed/overflow monetary values, and present-field overrides despite a
semantic profile omission.

Final focused command (no model/network calls):

```sh
.venv/bin/python -m pytest -q \
  tests/test_plan_goal096_absence.py \
  tests/test_plan_source_facts.py \
  tests/test_plan_source_fact_requirements.py \
  tests/test_plan_source_fact_bindings.py \
  tests/test_plan_source_request_closure.py \
  tests/test_plan_rating_scope.py \
  tests/test_plan_item_rating_identity.py \
  tests/test_plan_member_registration_proof.py \
  tests/test_plan_fact_preflight.py --tb=short
```

Result: **359 passed in 63.71s**, including 47 new synthetic cases.
`git diff --check -- src/plan/source_facts.py` also passed.

The full repository suite and production planner evaluation are delegated to the
parent task. No commit was created.
