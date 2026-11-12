# V45 → V54 public paired source audit

V54 remains rejected: **944 correct, 18 wrong, 38 abstentions; PA 0.926**, versus V45's **948/17/35; PA 0.931**. This read-only audit pairs the actual selected V45 run `e370cafc…` with V54 `9e205154…`. Both canonical files and journals contain all 1,000 questions. Every canonical row occurs exactly once in its journal, and all question identities match.

| Observed initial-input stratum | Questions | V45 C/W/A | V54 C/W/A | Paired score-unit change |
|---|---:|---:|---:|---:|
| Numeric entity contract changed | 27 | 24/2/1 | 25/1/1 | +2 |
| Reason source certificate changed | 4 | 2/0/2 | 1/0/3 | −1 |
| Grounding candidates changed | 23 | 19/0/4 | 19/0/4 | 0 |
| None of these initial changes | 946 | 903/15/28 | 899/17/30 | −6 |
| Total | 1,000 | 948/17/35 | 944/18/38 | −5 |

These strata are disjoint observed trace groups, **not causal effects**. There was no matched fresh V45 run on the new service.

The numeric-span fix visibly activates. Twenty-seven contracts remove 29 numeric table bindings. The saved literal evidence provides 31 text spans; the exact frozen V54 helper rejects every span without consulting calendar arithmetic, raw databases or reference answers. The paired initial prompts differ only in established intent evidence for 55 sample slots. One affected question changes wrong→correct; the other 26 scores stay unchanged. Neither run records a table-scope rejection, so the observed intervention is contract/prompt binding rather than a demonstrated same-candidate table-guard repair.

The reason-dependency fix changes four saved certificates. Two retain their previous absent/unknown decision while gaining explicit request ownership. One changes unknown→unbound, and another changes absent→unbound. The latter loses a source-verified shortcut, falls through to model attempts and changes correct→abstain. One new `missing_reason_dependency` finding rejects a quantitative count proxy; that question remains abstain→abstain. The four pre-existing rating-dependency questions remain abstentions in both runs, with ten versus nine recorded guard events. Rating protection was already present in V45 and must not be credited as a new V54 intervention.

The debt alias has **no observed additional public activation**. The same seven questions carry the closed debt-cutoff proof in both runs, with no marker change. All 46 direct source-plan routes are the same questions; every saved plan and answer matches. Seven full source-plan traces differ, which does not establish changed results or new alias coverage.

Grounding changes are separate from these source fixes. Twenty-three questions have changed candidate lists: ten preserve candidate membership and recorded scores while changing order; thirteen change membership. All 23 preserve the recorded fuzzy-score sequence and common-candidate scores. All retain the exact final prediction and score. Unchanged grounding code reads distinct values without ordering and lacks a total name tie-breaker; this supports a tie-handling explanation, including possible truncation effects, without proving every candidate-pool boundary. These changes affect only the Name candidates section in 46 paired initial prompts. They are not new QA, alias or routing interventions.

Across **1,886 paired initial sample slots**, schema, seed, thinking, temperature, requested token limit, output mode, selected RAG rows and RAG audit metadata all match. Initial request hashes match in 1,785 slots; the other 101 are precisely the 55 intent-section and 46 candidate-section changes. The first two saved messages reproduce every initial request hash: 1,910/1,910 old and 1,911/1,911 new. Later repair turns explain why hashing the entire saved message list would be misleading.

Even under identical initial request hashes, 203 of 1,725 paired slots with parsed initial plans produce different plans. Fourteen score changes have no detected initial contract, certificate or candidate change. The traces support generation/runtime variation as a plausible explanation, but do not isolate its cause. No same-slot/same-attempt validated candidate with the same preceding validated plan shows a new scope or requirement rejection in the paired comparison. Repair calls increase from 230 to 245; initial sample calls increase from 1,910 to 1,911. Failure-stage labels are not saved in these traces, so this audit uses actual findings and plan hashes rather than inventing stage diagnoses.

Saved execution comparisons are consistent. There are 1,618 aligned answered sample pairs with identical final saved plan hashes and identical answer hashes. Ignoring sample index yields 919 unique same-question/plan matches across 891 model-routed questions, all with matching saved answer sets. The 46 direct routes also agree. These are saved-trace comparisons, not fresh native execution or raw-source arithmetic, and agreement does not prove correct question interpretation.

Recorded configuration, R0, question order, business set, base-model identity/revisions and 32-worker/48-capacity declarations match. All 96 normalized raw-source hashes and all fourteen raw/semantic context fingerprint pairs match. All fourteen raw metadata JSON hashes and thirteen of fourteen semantic metadata JSON hashes match. All 28 database binary hashes differ. **Binary database inequality does not prove logical data inequality**; conversely, matching fingerprints and observed results do not prove every database row is equivalent. The differing semantic JSON was not restored and decoded for a deeper content comparison.

V45 lacks V54's detailed service/package/process runtime observation. Endpoint, pod/service, scheduler, batching, cache state and potentially backend/package details are not controlled by shared seeds or worker counts. The report therefore credits only the recorded source interventions, preserves the negative primary metric and makes no global causal quality-gain claim. No model, native, reference, scorer or evaluator call ran; no question/answer bodies or per-question IDs are emitted here. No production, QA, synonym, routing or grader changes were made.
