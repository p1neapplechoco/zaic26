# Native fictional teacher certification

The final builder run produced **18 training teachers and 6 synthetic validation teachers, with zero quarantines**. `examples.synthetic.jsonl` contains 18 exact four-key retrieval rows. `examples.combined.jsonl` contains the unchanged 238-row base followed by those 18 rows, for 256 rows. This is ready for a separately controlled corpus benchmark; no model or score experiment was run.

| Native world | Training teachers | Validation teachers | Coverage |
| --- | ---: | ---: | --- |
| Phone | 7 | 2 | Order net payable, incoming trade-in money, order-share denominator, device-only brand share, unit-average grain, remaining principal, due/overdue cutoff and ordered output |
| Repair | 5 | 2 | Whole-ticket money with two jobs, named mechanic commission, distinct workdays including warranty, warranty/paying denominator, distinct/repeat plate output order |
| Dispensary | 6 | 2 | Prescription flag, complement including blank flags, whole-shop denominator, exact ingredient combination, ordered payment scopes and nonchronological months |

The source worlds use dates in 2046/2047; the focused certifier fixture uses 2048. Validation changes source identities, names, values, years and question wording. The generator and concepts are shared, so this is synthetic validation rather than a held-out-domain estimate.

Evidence in `certification.json` records 24 certified native executions, 48 distinct executable wrong plans that differ from their intended results, and 48 native source rebuilds that agree with separate raw-row references and exhibit the required changed/unchanged dependency. Money and percentage reference calculations use Decimal; identity witnesses retain selected source ticket/order/item/device/receipt identities. Results are stored as hashes, with no numeric answer fields in retrieval or rich teaching rows.

The final focused command in `README.md` passed **18 tests**. It checks quarantine behavior for wrong/matching/duplicate mutants, stale request certificates and missing capabilities; source-table reversal invariance; reversed word/plan order; and final export shape, pair/profile/file hashes, explicit business allowlists, base preservation and answer-field absence. An independent read-only reviewer also checked all 24 authored request specifications and confirmed all 48 wrong target plans fail those specifications. The review found no remaining concrete issues within the documented curated scope.

Certification does not claim general natural-language understanding. Each request has separately authored semantic slots and a reviewed-request hash. Native intent extraction is checked only where it knows a fact; unknown fields remain unknown. In particular, phrase order and source identities are additionally audited by literal authored constraints. A changed question or a broader grammar requires a new review. The repair ledger is described in its fictional README as one ticket per row; no semantic fixture status or profile flag was forced.

The corpus uses the supplied public rulebook definitions and DSL as its explicit policy. It does not copy public/holdout questions, answers or source rows, and it does not claim shared TRAIN policy coverage. Relevant pins:

- Base example file SHA256: `5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3`.
- Supplied rulebook SHA256: `959ebb63b709fad68f7e8a339cde955c96b6e9af2e48141db3ad5a2429510e10`.
- Full main-source, bundle, profile, physical CSV/README and export pins: `manifest.json`, `teachers.jsonl` and `validation.jsonl`.

No main source/example file was edited. Native builds live under `local/goal096-teaching/`; no GPU, network, model call or full test suite was used. Required capabilities were checked during certification. No runtime capability filter was added, and current retrieval eligibility must still be assessed against the receiving source profile. The unchanged combined238+18 file is for the quick corpus comparison only; the formal DEV pilot must derive its own filtered corpus arms and exclude the existing validation seed groups and legacy unanswerable/reason rows.
