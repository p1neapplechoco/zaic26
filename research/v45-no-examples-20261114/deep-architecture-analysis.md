# Frozen V45: what zero retrieved examples removes, and what still accepts wrong plans

Offline architecture/trace review, 2026-11-14. This review reads frozen source, the complete zero-arm records, the preserved local reference and a small set of concrete traces. It performs no inference, network access, production edits or source-data changes. The fresh matched two-example control was still pending when reviewed and has since completed with local PA 0.923 versus 0.794 for zero examples. See [paired verification](FINAL_VERIFICATION.json). Consequently, the mechanisms below explain observed zero-arm failures and plausible roles of examples; they do not establish that removing examples caused the historical score gap.

## Main findings, ranked by explanatory strength

1. **The independent validators leave most relevant semantic decisions to the model.** Among the 70 model-selected wrong questions, measure was unknown in the independent intent contract for 65, output for 59, and grouping, operation, unit, predicates and comparison for all 70. There were 55 wrong questions with no repair error in any sample. These are accepted interpretations, not just malformed JSON or execution failures.
2. **A documented but optional output switch causes a recurring semantic trap.** In 19 selected wrong questions the matching wrong-answer plans include a grouped numeric measure with `having` and no `pick`. V45 then returns the largest qualifying measure value, whereas `pick.output=count` returns the number of qualifying groups. Both are legal plans. A correct individual sample exists for several such questions and loses the vote.
3. **Zero examples also removes some executor-specific information, because compact documentation is incomplete.** The compact `pct_change` documentation lists `previous` but does not explain that `previous(this_month)` selects the same first N days of the preceding month. The legacy DSL and executor do explain/implement it. Offline retrieval replay for two observed failures selects two worked examples that supply exactly that mapping.
4. **Worked examples supply phrase-to-measure and composition demonstrations that generic cards do not.** A concrete best-seller trace chooses `order_count` twice, while replayed retrieval would give two `qty` ranking templates. A threshold-count trace would receive a worked `by + having + pick.count` composition. However, some replayed examples are misleading: the lexical selector is not a semantic proof.
5. **The two-answer quorum cannot certify a plan.** It compares final answer values, not question meaning, plan agreement or provenance. Correlated errors meet the quorum; an independently correct third sample can lose 2:1. In the zero run this happened for 18 selected wrong answers. Early stopping prevents a third sample when the first two already agree.
6. **The evidence supports weak planning/recovery in this context, but does not establish an inherent small-model or JSON-language ceiling.** The same model sometimes emits the correct executable plan in the same zero-example context. Some failures occur despite explicit correct prose and even repeated targeted repair feedback. No matched representation or model-size experiment is available to attribute those failures to JSON rather than model behavior, or to model size rather than context/inference policy.

## What actually changes at `n_examples=0`

The saved configuration is structured output, extended tools, compact documentation, deterministic intent checks, source-fact checks, three maximum samples with early stopping, two repairs, 4,096 output tokens and thinking enabled. Only `n_examples` changes in the proposed matched 0/2 experiment; see `runs/zero-checkpoint/zero/records.run.json` and `config-zero.json`.

The planner still receives:

- The natural-language question and as-of date.
- A business profile, source/capability summaries, enabled measures/comparisons and name candidates.
- A closed JSON grammar through `response_format=json_schema`.
- The compact tool index, selected generic tool-card objects, generic syntax objects, approved rulebook rankings and applicable fixed examples.
- Deterministically established intent evidence, including explicit `unknown` fields.

`pipeline.py:186-200` calls the pool, builds these messages and creates the decoder schema. `prompt.py:284-290` inserts the retrieved question/as-of/plan blocks. With zero retrieved examples that loop contributes no blocks; it does not remove the fixed examples in `tool_contracts.py:246-320`. The `## Examples` heading remains empty. Thus this experiment is zero **retrieved** worked examples, not a prompt with no examples at all.

The planner never reads arbitrary raw business rows or writes arbitrary SQL/Python: `prompt.py:11-12` describes its profile-only input, and `pipeline.py:314-331` sends the typed plan to the fixed executor. That constraint makes phrase-to-DSL choices especially consequential: a syntactically correct wrong choice produces a perfectly valid execution of the wrong question.

## What each protection proves, and does not prove

| Layer | Concrete guarantee | Remaining semantic gap |
|---|---|---|
| Decoder grammar | Closed structural alternatives, enabled measure/argument names and typed objects (`json_schema.py:259-327`) | No arbitrary Vietnamese-to-measure, period, denominator or grain proof; some conditional relations remain runtime checks by design |
| Plan/surface validation | Recognized fields, tool-specific contracts and legal combinations (`schema.py:187-285`; `json_schema.py:70`) | A maximum qualifying revenue and a count of qualifying days can both be valid numeric grouped plans |
| Independent intent | Checks fields marked `known`; enforces independent contradictions (`intent.py:1867-1869`; `pipeline.py:272-289`) | Unknown fields are skipped; it is not a complete semantic parser |
| Entity scope | Grounded job/table filters and specific share/payment rules; controls changes during repairs (`scope.py:161-238`) | Most other initial interpretations stay with intent checking (`scope.py:164-165`); it is not universal exhaustive entity coverage |
| Source facts | Bounded requested attributes and raw-source presence/absence proof (`source_facts.py:1-6,21-38`; `pipeline.py:385-413`) | Presence of a usable source does not establish that the chosen ordinary quantitative operation answers the question |
| Rating dependency | Rejects quantitative plans that drop recognized qualitative rating requirements (`pipeline.py:298-313`) | This extra dependency check is specific to rating facts; it is not a general semantic answer verifier |
| Executor | Executes the selected formula over normalized data, checks capability/unit/data contracts | It does not independently choose the measure, output operator or comparison intended by the user |
| Answer typing | Numbers, strings, lists/tables conform to the submission shape (`agent/answers.py:76-140`) | A valid number can still be a revenue rather than a count, and a valid list can rank by the wrong measure |
| Voting | At least two mutually score-equivalent answer objects (`vote.py:4-26`) | Does not test the question, source, plan, SQL, latent model bias or whether a correct minority sample exists |

The measured intent blind spots are partly deliberate conservatism. `_question_semantics` begins unknown and exits early on some ambiguity/Unicode conditions (`intent.py:494-499`), recognizes a bounded set of measure expressions (`511-525`), and uses selected grouping/period patterns (`590-615`). Unknown is appropriate when proof is absent, but a missing independent proof must not be confused with a successful semantic verification.

## Concrete trace mechanisms

Trace locations below refer to physical JSONL lines in `runs/zero-checkpoint/zero/records.jsonl`. No question/entity/source-cell/answer literals are reproduced.

### A. Count of qualifying groups silently becomes their maximum value

`q_69cc1e2a87ca`, line 434:

- Sample 0 emits `number / revenue / by:day / having:gte / pick.output:count`. It scores **+1** against the preserved reference.
- Samples 1 and 2 emit the same measure, period, grouping and threshold but omit `pick`; both score **-1** and their equal answers win.
- Only period is known in the intent contract, so the output distinction is unconstrained.

This is a direct semantic mechanism, not a conjecture about rounding or source quality. `engine.py:259-274` returns `len(v)` only for `pick.output=count`. Otherwise a numeric grouped output defaults to `k=1` and `output=value`, after descending measure sorting. `schema.py:211-236` permits that operation because returning the largest qualifying value is itself meaningful.

The retained prompt already says that counts of qualifying groups need `by` and `pick.output=count` (`prompt.py:28`), and compact grammar also names the count output (`tool_contracts.py:215`). Thus absence of the rule is **not** the complete explanation. The failure is applying/composing a rule that is present. Retrieved worked examples can demonstrate the composition more directly: offline lexical replay for this question chooses pool row 118, whose plan uses `revenue + by:day + having + pick.output:count`.

The related abstentions `q_fe2a9de157ee` (line 992) and `q_c1a3be0d7376` (line 762) repeatedly emit the same missing-count-output form, but their intent contract establishes count output and rejects all six attempts. Those are valid guard rejections, not evidence that the guard causes incorrect abstention by rejecting a correct plan. They also show that feedback does not reliably repair the composition.

### B. A ranking chooses order presence instead of quantity

`q_01ba91ff94c6`, line 8:

- Both samples choose `order_count / by:item / list / pick.key`, agree, and score **-1**.
- All nine independent intent fields are unknown.
- The saved prompt distinguishes the rulebook's special popularity ranking, but does not explicitly map every colloquial best-seller phrase to quantity. Tool cards describe measures and generic objects rather than this question-to-measure binding.
- Offline lexical replay selects pool rows 28 and 140; both are `qty / by:item / list / pick.key` ranking plans. This is exactly the discriminating choice absent from the model's two final plans.

`q_6f1b365ba206`, line 462, gives a stronger capacity counterexample: sample 1 emits a `qty` ranking and scores **+1**; samples 0 and 2 finish with `order_count` rankings and both score **-1**, which wins. At least this question is expressible by the frozen DSL and solvable by the same model without retrieved examples.

Across wrong selected outputs, 18 questions have a matching-answer plan with the `order_count + by:item + pick.key` signature. That signature count is not an assertion that all 18 should use quantity: one asks for a different explicit metric. It shows recurrence of a shared ranking default, requiring question-specific adjudication.

### C. Compact comparison documentation omits an important executor convention

`q_07b7be37628b`, line 33, and `q_837cd5892764`, line 534:

- The model's majority compares the current partial month with `vs:{kind:this_month}`, producing a same-window comparison rather than the requested prior-month baseline.
- `engine.py:283-289` resolves an explicit `vs` period directly. It does not reinterpret that object as the previous month.
- The independent contracts do not establish the comparison or its periods, so the erroneous baseline passes.

The compact definition is only `pct_change: {vs: previous|same_period_last_year|period}: (cur-base)/base*100` (`tool_contracts.py:217`). Its generic syntax example uses two explicit full months (`259-261`). The saved system messages do **not** contain the executor's partial-month `previous` convention. By contrast, the legacy DSL documents that convention (`dsl.md:128-130`, also `prompt.py:157-159`), and `periods.py:108-116` implements previous first-of-month through the same day number, clamped at month end.

Offline replay of the unchanged lexical selector chooses rows 161 and 107 for the first question, and 75 and 107 for the second. Every selected plan uses `this_month + pct_change + previous`. This is concrete information/examples removed from those zero prompts. It makes an information-loss explanation plausible for these cases. Checking their outcomes in the completed matched control requires a per-question comparison.

### D. Some correct distinctions are already documented and still lose

`q_e0ac213834f6`, line 875:

- Sample 0 chooses `avg_customer_pays` and scores **+1**; samples 1 and 2 choose `avg_order_value` and score **-1**.
- The retained compact cards explicitly describe net payable after discounts/trade-ins (`tool_contracts.py:94-97`). The distinction is available without retrieved examples.
- Offline lexical replay would select rows 215 and 229, both `avg_order_value`. Examples therefore cannot be assumed to repair every error, and may reinforce an incorrect interpretation.

`q_d3390eedd851`, line 825, repeatedly maps a month-marked shorthand to a day. All six calls receive a valid deterministic period contradiction and repeat the mistake. `prompt.py:29` explicitly states that month/year must not become day/month. This supports a planning/recovery weakness in the observed execution, not missing syntax or an unexpressible temporal query.

`q_203767dd52af`, line 124, repeatedly emits a string output for an integer hour key. `_labels(hour)` returns integers (`engine.py:248-249`), while string coercion rejects a numeric value (`agent/answers.py:95-100`). The prompt already says time keys may need date/number (`prompt.py:28`). One sample eventually emits `type:number` and answers; the other two fail. This is another documented mapping/recovery failure, not proof that the DSL cannot return an hour.

### E. Source-backed names can still be misapplied to question tokens

`q_3cd196c4dc4d`, line 225, adds a table predicate from a number occurring in a month expression. Both wrong plans retain the correct month and then unnecessarily restrict to the table. The independent contract itself records that token as a table entity. `scope._matches` recognizes source labels by bounded text match (`scope.py:19-46`); `check_scope` consequently considers a recognized table identity grounded (`196-209`). A source identity can be real while its use as a question predicate is wrong.

This is not sufficient evidence that examples caused or would fix the error. It shows an additional limit: source-backed entity matching is weaker than syntactic attachment and correct interpretation of dates.

## Why agreement accepts two matching wrong answers

`vote._agree` invokes the ordinary answer scorer symmetrically with empty aliases, then `decide` groups answers and chooses the largest group of at least two (`vote.py:4-26`). It never compares plan meaning or checks the question. `pipeline.py:463-469` stops after two matching answers, and also stops when neither of the first two has an answer, because the remaining one cannot reach quorum.

For a repeated mistaken composition, such as omitting count output, all samples execute the same wrong operator over the same data and naturally agree. Requiring independent random seeds does not make their interpretations epistemically independent: every sample has the same model, prompt, contracts, source profile and decoding surface. Traces A, B and D explicitly show a correct individual sample losing to two equal wrong samples. The complete diagnostic reports 70 model-selected wrong answers with at least two individually wrong samples and 18 with an individually correct sample.

There is also no repair trigger when a wrong plan passes the contracts. Of 164 answered samples belonging to the 70 model-wrong questions, 146 have no recorded repair errors. That count includes correct minority samples as well as wrong samples; it is evidence of how little execution validity alone says about selection correctness.

## What the example pool supplies, with retrieval limits

The frozen pool contains 238 stored DEV question/as-of/plan rows. It masks numbers and source candidate entities, then scores token-set Jaccard similarity. Under the saved `retrieval:lexical` policy there is no intent-tag bonus (`examples.py:13-17,39-46,53-88`). It excludes the target business and incompatible/unanswerable/unsupported plans, but it does not prove that a selected example has the same metric or comparison meaning (`62-74`).

Its material contribution is a complete, source-compatible **natural-language question → executable composition**. Cards instead give general formulas, argument limits and usually one simple generic plan (`tool_contracts.py:61-71,183-184`). The pool can supply colloquial phrase bindings, correct nesting/key order, count-versus-value choices, operand and period conventions, and target compositions. Examples are serialized in the serving decoder's key order (`prompt.py:287-289`; `json_schema.py:330-344`).

An offline replay here means re-running `ExamplePool.pick` with the question, saved candidates, saved visible profile fields/measures/comparisons and frozen pool, at `k=2`; it makes **no model call**. Those hypothetical picks are not reported as actual retrieved zero-arm inputs or fresh control outcomes.

Two cautionary replays matter:

- A same-month-last-year question, `q_2ac539902fe6` (line 154), would select rows 3 and 142 with `vs:previous`; those examples concern a different baseline. Its zero samples include one correct explicit prior-year period and two wrong prior-month periods.
- The average-payable question above would retrieve generic `avg_order_value`, despite a better enabled operation and correct tool-card description.

Thus “examples add useful information” and “this lexical pair is semantically correct” are separate claims. Retrieval can provide a strong local prior without providing a certificate.

## Information loss, model planning, and representation: supported distinctions

| Hypothesis | Evidence available here | What remains unproved |
|---|---|---|
| Some task information is lost | Retrieved question-plan bindings disappear; compact docs omit the partial-month `previous` convention; replayed partial-month examples contain it | That the omitted examples caused particular final outcomes, or explain the whole historical gap |
| Model struggles to apply available instructions | Missing count-output plans despite explicit prose; wrong average metric despite correct cards; repeated month/day and hour-type mistakes despite feedback | Whether larger models or training resolve these at the same budget |
| The JSON language cannot express the questions | DSL has limits, including restricted cross-measure subtraction (`schema.py:273-280`) and no arbitrary expression/program surface | Not demonstrated by the examined failures; several have a correct executable sample in the same zero trace |
| Model size creates an inherent reasoning ceiling | No model-size intervention exists here | Cannot distinguish size from domain familiarity, prompt salience, decoding, repair policy or training |
| Generating code would solve the failures | No code-generation arm exists | Code still requires correct measure, cohort, denominator and output interpretation; syntax freedom alone supplies no independent semantic proof |

The defensible diagnosis is a **weakly independently constrained semantic planner**, with both incomplete compact semantics and failures to follow semantics already present. The traces do not justify “all failures are missing knowledge,” “the model has reached its size ceiling,” or “JSON tool calling must be replaced by code.”

## Reproducibility and limits

Counts were recomputed with the frozen `src.evaluator.score_single_prediction` against `submissions/public_test_answers_double_checked/submission.jsonl`, after joining question IDs. Wrong-plan signatures use the final successful plan of each sample whose answer matches the selected prediction; they are descriptive signature counts, not a fully adjudicated error taxonomy. The report's trace scores use the same local owner reference, without official accepted aliases. The source-only candidate alias mismatch is excluded from the 70 model-wrong questions.

Inputs: frozen source `research/goal096/frozen-v45`; zero records SHA256 `13f7d8756c43d67b8069c76d3d92e3da2ac960d2899e9304c1e5d773ee13faa2`; preserved reference SHA256 `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`; pool SHA256 `5062c5f1745d1b57d05566bdb948e1f9d134b2098b1e1c631e598c6dda1a1ce3`. Bare plan-module filenames above refer to `research/goal096/frozen-v45/src/plan/`; `agent/answers.py` refers to `research/goal096/frozen-v45/src/agent/answers.py`.

This review does not independently re-execute every quantitative answer from raw rows. A correct local score is used as a counterexample to representational impossibility, not as universal certification that its plan is semantically ideal. The completed fresh matched two-example run measures an observed local PA gap of 0.129. Repeated seeds and targeted semantic adjudication remain necessary to assess repeatability and individual failure mechanisms.
