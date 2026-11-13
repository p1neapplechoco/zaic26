# Global absence: dependency proof, not a fully specified plan

A globally missing required fact can make grouping and period values irrelevant to an unanswerability certificate. **Known measure plus a missing profile capability is insufficient.** The safe condition is stronger: the original request must necessarily consume the missing fact under every remaining admissible interpretation, and a complete, fact-relative source proof must exclude every usable representation or sound derivation of that fact. This is a design condition, not a proposed V65 change.

## Existing behavior and evidence

The authorized historical V45 DEV audit reports 47 typed-UA references among 63 abstentions: 39 rejected engine-UA results (13 coverage, 26 missing capability), seven bounded attributes and one cutoff-only case. These counts come only from the existing `REPORT.md`/`COUNTS.json`; they are not a fresh raw-source proof or a measured opportunity on V64/V65. No case, question, trace or reference body was reopened here.

The current source already separates required facts from plan completeness. `source_facts.py:222` binds attributes directly from the original question. `verify_source_fact:578` independently checks the request, complete declared inventory, raw table/column/value coverage, source identities, README fingerprint, literal entity collisions and opaque content. It never asks for an intent grouping, reducer or output format. A raw recorded field overrides profile omission. Existing closed-schema and all-blank certificates are global; legacy standalone attributes retain their explicit README-negative requirement.

Rating/reason binders (`source_facts.py:227,336`) additionally require a closed active request frame. They remove a period span only when the existing independent recognizer proves it. Unexplained residue leaves the requirement unbound. That is a request-ownership boundary, not a demand to recover a complete numerical plan. It must not be replaced with a rule that ignores arbitrary unknown words.

The pipeline admits an executor-UA result only after `_source_preflight` returns an original-question `absent` certificate (`pipeline.py:319–330`), and can directly return the same certified absence before planning (`pipeline.py:453–457`). Exception text, a planner's unsupported proposal, `profile.fields`/`capabilities` omissions and zero source errors are not such a certificate. Temporal engine min/max rejection is separate (`engine.py:57–77`).

All 131 existing fictional tests in `test_plan_source_facts.py`, `test_plan_source_fact_requirements.py` and `test_plan_source_fact_bindings.py` pass unchanged. They cover required predicates, all-blank fields, raw presence despite profile omission, mixed/opaque notes, missing sources, literal identities, negated/incidental mentions and semantic metadata that must not hide a fact. This audit adds no production or test code.

## Typed universal condition

Let `I(q,C)` be the remaining interpretations consistent with an original-question proof `C`. A prospective global certificate may leave period, grouping and output values unknown only if all four obligations hold:

1. **Mandatory consumption.** A positive, source-owned active request requires fact `f` for every interpretation in `I(q,C)`. A name, quotation, reporter, ignored clause, optional alternative or invented planner metric does not establish this. Any unresolved span must already have a harmless typed role; unknown text is not permission to erase it.
2. **Global fact absence.** The complete relevant raw inventory, including every declared source and all physical tables/sheets/columns, descriptions, cells and joins, has no usable representation of `f`. Every residual populated field has a validated contract excluding `f`. Unreadable, unmatched, stale, unclassified or mixed content makes this UNKNOWN. Source content/provenance must be bound to the proof.
3. **No alternate derivation.** Every semantically admissible recipe for the requested fact is blocked. If a recipe needs several primitives, one globally missing primitive can block that recipe; all alternative recipes must be blocked. Tool unavailability alone does not show source impossibility. Available evidence that could support another recipe prevents the certificate.
4. **No answer bypass.** The intended answer cannot avoid `f` through another reading, a request about data availability itself, an independently settled empty cohort or another degenerate answer. The certificate must state the applicable source-missing policy rather than silently equating unknown values with zero or false. This is an obligation for any broader universal claim, not a change to existing attribute certificates.

Under these obligations, changing an unresolved partition or time-window value cannot restore the globally missing dependency. The certificate proves an invariant across those values; it does not guess them. If the proof is local to a period, population, relation or comparison operand, that scope must be independently bound. The 13 historical coverage cases therefore remain outside this global condition: raw coverage, requested operand and comparative windows cannot be replaced by semantic min/max.

## Why a blanket missing-capability rule fails

The FACT16 taxonomy has no stock, import availability, customer-identity, debt-primitives or lots/expiry family. Engine `Unanswerable` paths for those are implementation availability checks, not raw impossibility proofs. `compiler.py:149–208` distinguishes unreadable imports/stock, missing measure availability and several debt inputs. `compiler_relations.py:39–56` admits more than one source for some measures, including active days and warranty rates. Absence of one relation or one role cannot eliminate the other paths.

Closure must also be **relative to the requested fact**. Existing `_closed_note_domain:549` can classify debt/payment-only notes or an opening-inventory annotation as irrelevant to a different attribute. Those notes cannot simply be discarded when proving missing debt or inventory primitives. Likewise a valid numeric/date column contract excludes some qualitative attributes but can carry a quantitative dependency. Extending `FACTS` while reusing every existing closure as a universal negative would be unsound.

For an attribute already in FACT16, original dependency binding plus the existing complete global proof already avoids irrelevant grouping/period requirements in many cases. For unexplained rating/reason residue, a future proof could distinguish an independently typed but unresolved modifier value from an unclassified requirement. That requires its own ownership proof and review; it cannot inherit a guess from a model plan or a new synonym list.

## Recommendation and limits

Reject the weaker proposal “known measure/attribute + absent profile capability ⇒ UA.” Preserve the current conservative policy and existing certificates. The conditional universal proof above is a viable design target; no new capability family or relaxed question binder is yet established by this audit. Before implementation, select one existing dependency, enumerate all source representations/derivations from frozen source contracts, and preregister positive, alternate-source, quoted/name/negation/multiask, partial-scope, unreadable/opaque and bypass controls. Keep temporal coverage separate.

No source, prompt, schema, source-plan route, framework, example, corpus or reference changed. The only executions were 131 unchanged fictional local tests. There were no actual TRAIN/PUBLIC/HOLDOUT question/reference reads, native/model/HF/network calls, dataset grades or quality-gain claims.
