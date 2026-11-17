# V45 without retrieved examples: main failure causes

The main weakness is **semantic planning that passes structural validation**, amplified by answer voting. The model repeatedly chooses the wrong output operator, ranking measure or comparison baseline. Recovery has a separate problem: fixed thinking budgets and repeated feedback requests produce a costly tail and prevent some correct individual answers from meeting quorum.

This diagnosis covers all 1,000 zero-arm records, all 71 locally wrong outputs and all 64 abstentions. It uses the frozen V45 implementation, the preserved owner reference, historical terminal traces and existing independent source audits. All analysis is offline. The preserved scores are unchanged.

## Measured result and where the score is lost

| Run | Correct | Wrong | Abstain | Local PA |
|---|---:|---:|---:|---:|
| V45 zero retrieved examples | 865 | 71 | 64 | 0.794 |
| Historical V45 with two examples | 948 | 17 | 35 | 0.931 |

Wrong answers account for **142 of the 206 signed points lost relative to perfect answers: 68.9%**. Each wrong answer loses two points relative to correct; an abstention loses one. Prioritizing only coverage or generation speed would miss the larger score problem.

The historical comparison contains 57 correct→wrong and 32 correct→abstain transitions. Other transitions offset some losses, giving a net 137-point gap. The three leading wrong-plan mechanisms below account for **45/71 wrong answers and 44/57 historical correct→wrong transitions**.

The historical run has different serving conditions, so its 0.137 gap remains descriptive. The completed fresh matched two-example control scores 0.923 versus 0.794 for zero examples, an observed gap of 0.129. See [paired verification](FINAL_VERIFICATION.json). The mechanism comparisons below retain the historical baseline.

## 1. The model fails to compose familiar operations correctly

The following taxonomy assigns one primary category to each locally wrong answer. These categories describe observed failures; they are not estimates of gains from a proposed fix.

| Primary mechanism | Wrong outputs | What the selected plan does |
|---|---:|---|
| Count of qualifying groups becomes a group value | 19 | Uses `by + having` but omits `pick.output=count`; returns the largest qualifying value |
| Bestselling ranking uses the wrong measure | 17 | Ranks items by `order_count` when the request and source audit establish quantity |
| Wrong comparison baseline | 9 | Uses an as-of anchored month, the target period itself, a full month instead of a matching partial month, or the wrong prior period |
| Other measure or aggregation choice | 8 | Substitutes a different monetary/count measure or aggregation |
| Source-equivalent customer labels differ locally | 5 | Returns another spelling of the same source customer codes; all five are inherited historical mismatches |
| Cohort, filter or share scope | 4 | Adds an unintended predicate or chooses the wrong numerator/denominator population |
| Repair-domain identity fragmentation | 3 | Treats equivalent recorded job/model labels as separate entities; one case also has the wrong output shape |
| Unit or base-unit cohort | 2 | Confuses conversion with selecting an item cohort |
| List versus table shape | 2 | Returns a different output structure |
| Other target-period errors | 2 | Resolves the requested target interval incorrectly |
| Total | 71 | |

The grouped-count category has a direct offline counterfactual. For **all 19**, applying the original `having` predicate to the selected sample's recorded SQL group rows gives a row count equal to the reference. The maximum qualifying value equals the submitted wrong answer. No new source preparation, model call or gold-derived query is needed to establish the operator error. The questions comprise 16 day counts, two customer counts and one item count.

The executor behavior is explicit in [engine.py](../goal096/frozen-v45/src/plan/engine.py#L259): count is returned only when requested by `pick.output=count`; numeric grouped plans otherwise default to the top group's value. Both plans are structurally legal. All 19 affected questions have unknown independent grouping and output intent, so the distinction is left to the model.

The 17 quantity-ranking errors similarly produce valid lists or strings. A ranking can have the right entity, period, cardinality and answer type while answering a different question. This explains much of the weak list performance: **43 correct, 18 wrong and three abstentions across 64 list questions**. Same-length list disagreement is often a measure error rather than failed entity lookup.

The nine comparison errors require checking both intervals and the comparison operation. Validating a target month does not independently establish the denominator period. Some zero traces even contain a correct minority sample that loses to two identical self-comparisons or wrong-baseline comparisons.

## 2. Structural validity is much stronger than semantic verification

Among the **70 model-selected wrong questions**:

- The independent intent contract has unknown measure for **65** and unknown output for **59**.
- Grouping, operation, unit, predicates and comparison are unknown for **all 70**.
- **55** have no repair attempt in any sample: the wrong interpretation simply passes the available checks.

Across all 935 model-attempted questions, grouping is known in only four, operation in one, and predicates/comparison in none. This is the coverage of the saved intent contracts, not a claim that no other execution or scope checks exist. Unknown fields are deliberately skipped by the independent checker.

Constrained JSON decoding protects structure and the enabled tool surface. The executor calculates the selected operation. Neither independently proves that the selected operation expresses the Vietnamese request. Conservative source checks also cannot infer an intended ranking or comparison from the existence of usable source data.

Retrieved examples supply complete question→plan compositions that the tool catalog does not. Removing them removes explicit question→plan demonstrations for colloquial rankings, threshold counts and comparison conventions. There is also one concrete documentation omission: compact `pct_change` cards do not explain that `previous(this_month)` means the same initial number of days of the previous month, although the legacy DSL and [periods.py](../goal096/frozen-v45/src/plan/periods.py#L108) do. Replayed retrieval for two actual comparison failures supplies precisely that composition.

Other instructions are already present and still fail: the prompt explicitly documents `pick.output=count`, month shorthand and numeric hour keys. Therefore the diagnosis includes both missing executor-specific information and failure to apply information already available. Lexical examples can also be misleading; they are not semantic certificates.

## 3. Agreement amplifies correlated semantic mistakes

Every one of the 70 model-selected wrong outputs passes the two-answer quorum. **45** are accepted after only two samples. **18** have an individually correct sample that loses to the matching wrong pair.

[vote.py](../goal096/frozen-v45/src/plan/vote.py#L9) groups final answer objects and requires two matches. It does not independently inspect question meaning or plan correctness. Different sample seeds still share the same model, prompt and executor defaults, so repeated omissions or measure substitutions naturally agree. Successful execution produces no repair trigger for these accepted interpretations.

The reverse problem also occurs: **17 of the 64 abstentions contain exactly one individually correct candidate**. This is an availability observation, not a safe gain from accepting singleton answers. Two of nine singleton records contain wrong answers; the reference is unavailable during inference.

## 4. Recovery repeatedly exhausts the same budget or reissues the same feedback

The 64 abstentions partition completely as follows:

| Terminal mechanism | Questions |
|---|---:|
| No candidates: both model samples explicitly unsupported | 19 |
| No candidates: both samples end at token limit | 7 |
| No candidates: both samples end at intent conflict | 3 |
| No candidates: mixed other failures | 12 |
| One candidate, no second matching answer | 9 |
| Two disagreeing candidates, third unsuccessful | 5 |
| Three disagreeing candidates | 9 |
| Total | 64 |

There are **144 cutoffs**. All request and emit 4,096 tokens with thinking enabled. The configured legacy recovery retains this same budget and thinking mode. Of 104 immediate retries after a cutoff, **60 cut off again**. Four abstentions retain a correct candidate while the other two samples each fail through three cutoff calls, directly explaining quorum loss.

There are also **45 three-attempt samples whose two repair calls have identical message hashes**, with the same seed and generation settings; 36 still finish without an answer. With `repair_context=false` and intent checks enabled, feedback consists of the original prompt plus the latest error, without the preceding candidate plan or cumulative diagnostics. Repeated errors can therefore produce identical retry requests. Some identical requests do recover, so their entire cost cannot be called waste or treated as a measured deletion opportunity.

The expensive tail is substantial: **146 questions needing repair consume 59.1% of output tokens**. The 61 questions with any cutoff consume 39.0%. Those cohorts overlap. These associations do not prove that repairs cause failures, because hard questions select into repair.

Token limits are not the explanation for most wrong answers: **66 of 71 wrong outputs have no cutoff**. Similarly, 37 of 64 abstentions have none. Some failures involve unsupported grouped `per_day`, unproved unit conversions, source absence boundaries or tool combinations; model `unsupported` alone does not establish that a question is intrinsically impossible.

## 5. Visible prompt differences and inherited labels are limited explanations

Fresh frozen-source loading, all zero-run identity and audit checks, and independent rescoring pass. There are no saved infrastructure failures. All 1,965 model samples have empty retrieved-example audits and sections; generic fixed documentation examples remain.

The prompt comparison with the complete historical terminal checkpoint is unusually informative:

- All 935 model questions have byte-identical system prompts.
- For 920, the initial user prompt is identical after removing only the retrieved-example section.
- The remaining 15 differ only in name-candidate choices; 14 remain correct in both runs and one abstains in both.
- All 65 source-only outputs are identical across the runs.

Thus every historical score change occurs on a question whose visible prompt content matches apart from retrieved examples. Visible prompt parity does not establish identical underlying prepared rows or SQL values. Preparation, serving hardware/software, batching and stochastic generation remain historical confounds, so this strengthens the semantic diagnosis without converting the historical run into a matched causal control.

Five locally wrong outputs use different labels for the same source customer codes. Both predicted and reference spellings were checked against source data; all five already score wrong historically. Keep the measured local score intact, while distinguishing these from new semantic regressions. Official accepted alias sets are unavailable.

## What the evidence supports doing next

The first experiments should target semantic mapping and selection: grouped count output, ranking measure, and comparison intervals. Those are existing DSL operations and explain most new wrong answers. Complete the missing compact comparison semantics, test broader independently grounded intent coverage, and evaluate semantic candidate checks before accepting agreement as confidence.

Recovery should be tested separately: informative candidate-aware feedback and a fresh cutoff policy, with matched budgets and recorded accuracy/cost. Simply increasing thinking tokens does not address the 66 wrong answers that never cut off. Simply reducing quorum can admit wrong singleton answers.

This evidence does not establish an inherent JSON representation ceiling, a model-size ceiling, or a measured benefit from switching to arbitrary code generation. Several failures already have a correct executable plan in the same zero-example trace. A certified question→plan training experiment is relevant, but no training benefit is established by this diagnostic.

## Evidence and verification

Trace and source-audit paths in these reports identify the original artifact layout. Large local run artifacts were removed during cleanup. The [experiment report](REPORT.md) links pinned private Hugging Face checkpoints for the zero and control runs, and the recorded hashes identify the audited inputs.

- [Independent metrics and provenance](DEEP_METRICS.json): frozen loader/run checks, both full scores, historical transitions, intent coverage, prompt parity, grouped-count replay.
- [All 71 wrong outputs](deep-wrong-classification.json) and [source receipts](deep-wrong-source-receipts.json): disjoint classification, confidence, selected plan shapes, exact trace and source-audit references.
- [Wrong-answer analysis](deep-wrong-analysis.md): detailed semantic adjudication.
- [Abstention and runtime analysis](deep-abstention-analysis.md) and [all 64 mechanisms](deep-abstention-analysis.json).
- [Architecture and retrieval analysis](deep-architecture-analysis.md): exact frozen code references, retained/removed information, offline retrieval replays and limitations.

Zero records SHA256: `13f7d8756c43d67b8069c76d3d92e3da2ac960d2899e9304c1e5d773ee13faa2`. Submission SHA256: `ebe1cacb754374e484ccdefbad82bf7f14643f949b69c42dbd04bf6b69695883`. Historical terminal records SHA256: `68157301fd4aeec9eeb808a3830040339fbfd0396dc79acdfbef647d8b7db912`. Reference SHA256: `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`.

Scope: one stochastic run; local owner reference without official alias sets; no new inference, production fix, training, leaderboard submission or estimate of intervention gains.
