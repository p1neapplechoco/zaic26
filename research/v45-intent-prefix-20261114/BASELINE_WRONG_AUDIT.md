# Actual two-example baseline wrong-answer audit

Read-only evaluation diagnostic. No model calls, training targets, public alias changes, grader changes, or source edits. No raw answer literals are reproduced here.

The actual matched control independently rescores to **941 correct, 18 wrong, 41 abstain; PA 0.923**. This is not the selected historical 0.931 run and not the zero-example arm. Its 18 wrong answers separate into **5 source-equivalent scoring aliases, 10 planning/intent failures, and 3 source identity/normalization gaps**. The five alias-case predictions are identical as JSON objects to the previous source-audited V45 predictions.

## Current failure inventory

Record links identify the exact current JSONL line; older receipts are supporting source/capability evidence only.

| ID / current record | Class | Observed failure | Generic mechanism |
|---|---|---|---|
| [q_08f075b54698](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:39) | Plan | Order count substituted with revenue; both samples wrong. | Bounded count/discourse interpretation; existing order_count operator. |
| [q_0a9819711554](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:44) | Plan | First debt movement replaced by revenue; correct sample 0 loses to samples 1/2. | Clause-level measure and movement-direction constraints. |
| [q_29e1057e3fbd](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:151) | Plan | Prior-month comparison replaced by prior-year comparison; correct sample 0 loses. | Bind comparison period separately from current period. |
| [q_32733a8ce625](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:178) | Source identity | Both plans correctly rank revenue by model; source model-family fragmentation changes winner. | Independent model-equivalence policy/source witnesses; prompt repair alone is insufficient. |
| [q_393267cfdee1](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:209) | Plan | Requested scalar becomes a two-result list; correct scalar sample 1 loses. | Requested output cardinality before voting. |
| [q_4d20e306e0bc](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:301) | Plan | After cutoffs/unsupported modifier, two candidates count sold items instead of zero-stock items; sample 1 is correct. | Preserve stock measure and zero-stock predicate through repair; budget support separately. |
| [q_4f77d67fdf9c](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:313) | Plan | Two candidates reverse the threshold; the other omits group-count output. | Bind count output and comparator together; either constraint alone is insufficient. |
| [q_575157e63e1c](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:348) | Alias scoring | Source-equivalent customer spelling; prediction identical to previously audited V45 output. | No justified planner fix or public-derived alias change. |
| [q_67412073e116](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:424) | Alias scoring | Same identities, ranks and amounts; display variants; prediction matches prior audit. | No justified planner fix or public-derived alias change. |
| [q_693e2a329c10](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:430) | Alias scoring | Same customer ranking with display variants; prediction matches prior audit. | No justified planner fix or public-derived alias change. |
| [q_7de8d58e315c](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:516) | Source identity | Requested job maps to only one fragmented source job cohort. | Independently justified job-action normalization, preserving warranty/action exclusions. |
| [q_b0bffe2031c5](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:685) | Alias scoring | Same winning customer identity with display variant; prediction matches prior audit. | No justified planner fix or public-derived alias change. |
| [q_b362a46fa102](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:697) | Plan | Size filter survives but requested product category disappears. | Independently grounded category plus attribute scope. |
| [q_b38db1ef2bcc](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:699) | Alias scoring | Deterministic source plan selects correct identity; display variant matches prior audit. | No remaining ranking-measure fix to claim. |
| [q_b4171cc74531](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:705) | Plan | Imports-minus-sales request reduced to sales alone. | Cross-measure subtraction with explicit direction and common units. |
| [q_b6d750b9ba50](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:715) | Source identity | Requested vehicle family narrowed to a shorter source label; family variants remain fragmented. | Exact entity preservation plus independently justified family equivalence; no benchmark alias table. |
| [q_d3ed369d528c](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:827) | Plan | One sample entirely truncated; two emit debt amount rather than debtor cardinality; one also drops cutoff. | Group cardinality plus cutoff preservation; budget support separately. |
| [q_f3a93a869037](/home/pineapple/Desktop/projects/zaic26/research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl:947) | Plan | Ticket revenue replaced with mechanic commission in both samples. | Bind money source independently from staff entity/compensation. |

## Five priorities

These are ranked by reusable mechanism and current trace evidence, not predicted accuracy gains. Each individual wrong-to-correct transition has the same +2 signed-point ceiling.

1. **q_4f77d67fdf9c**: count qualifying groups and preserve comparator jointly. Current samples fail in two different ways. Existing frozen executor supports the intended operation; prior source-backed capability evidence is in `research/goal096/v45-residual-abstain/REPORT.md:28` and its `handwritten-plan-replay.json` entry.
2. **q_d3ed369d528c**: preserve debtor cardinality and historical cutoff. This shares the group-count mechanism with priority 1, but requires distinguishing the grouping measure from the requested output. Current record line 827 contains the cutoff and both wrong amount plans.
3. **q_29e1057e3fbd**: preserve the comparison period. Current record line 151 already has a correct prior-month candidate, outvoted by two prior-year candidates; no new engine capability is required.
4. **q_4d20e306e0bc**: prevent repair from changing inventory status into sales activity. Current record line 301 already has a correct zero-stock candidate. Other candidates change measure after cutoffs/modifier errors. A shorter reasoning budget is a separate hypothesis, not a semantic fix.
5. **q_393267cfdee1**: preserve scalar output cardinality. Current record line 209 already has a correct scalar candidate, outvoted by two invented two-result outputs. Native operator capability is documented in `research/goal096/v45-residual-wrong/operator-capability-sem36.json:137`.

**Close alternative:** q_0a9819711554 also has a correct current minority (record line 44); clause-level debt movement semantics are directly supported by the frozen operator receipt at `operator-capability-sem36.json:76`. It is as valuable mathematically as any listed case.

Generic evidence-conditioned checks before agreement and repairs that preserve those checks could improve these failures. Simply retaining a same-model declaration is not independent evidence. More teachers alone did not demonstrate a gain in the completed TRAIN100 R0/R2 comparison. Mechanism development should use independently authored sources and adversarial controls, not these public strings or answers as training targets.

## Existing unpromoted work

- **V63 / qualifying group count:** `outputs/worktrees/v63-qualifying-count/src/plan/intent.py:502`, commit `235797b1ae2353f86b43ba9d6d2c64ff6bd72f0c`. The incremental patch broadens day-count spelling/operator forms on its later parent; it does not by itself enforce the direction of every qualifying comparator. Its exact grammar still requires a count adjacent to the group noun, a supported qualifier, and clean residual text (`:504`, `:513`, `:517`, `:568`). Consequently the current typo/discourse forms and stock wording must not be called already fixed. `research/goal096/STATE.json:2794` records 733 focused and 42 independent checks, but zero model calls, no standalone native full test, no accuracy measurement, and no selection. Its parent uses SEM38, so this is not an evaluated one-file V45/SEM36 drop-in.
- **V69 / thinking-token budget:** `outputs/worktrees/v69-thinking-budget/src/agent/llm.py` and `src/plan/pipeline.py`, commit `4d3065b0baa075bb918c85ebcad03f44f7c7697e`. Relevant to the observed cutoffs in priorities 2/4, but not sufficient to enforce count or measure semantics. `research/goal096/V69_PROGRESS.md:5` reports local suite success; `:7` reports only four-prompt fictional Qwen compatibility evidence. No measured Gemma/current-baseline accuracy gain or promoted native candidate is established there.
- The older bounded order-count/discourse prototype applies to the mechanism behind q_08f075b54698: `research/goal096/v45-residual-wrong/prototypes/prototype.patch`; `report.md:47` reports 112 passing local checks after patching, not fresh inference recovery.

## Source evidence and limits

Five alias-only cases: `research/goal096/v45-residual-wrong/report.md:23`, `:25`, `:26`, `:29`, `:31`, supported by `source-receipts.json` and `trace-evidence.json`. Their current predictions exactly match the audited predictions. No alias-grader changes are justified.

The three normalization gaps are not mere output spellings. `v45-residual-abstain/REPORT.md:21` plus `sem36-replay.json` shows that a plain model-revenue ranking still disagrees after fresh SEM36 preparation. `v45-residual-wrong/report.md:27` and `:33` documents fragmented job/model cohorts. Repairing these needs independent equivalence policy or source identity proof, including ambiguity controls.

Ten planning fixes have a joint mathematical ceiling of +20 signed points (0.943 from this run); all thirteen substantive wrong recoveries would reach only 0.949. Exceeding 0.950 would still require at least two abstention recoveries, assuming no regressions. These are ceilings, not forecasts. The current alias mismatches remain counted as wrong in the unchanged measured score.

The previous selected-run wrong cases q_014cdcc1da6e, q_59b28582f30e, q_8ce765944937 and q_ce16270f4c20 are not wrong in this current run; their historical mechanisms must not be counted as current wrong-answer recovery mass.

## Input hashes

All listed input hashes were captured and rechecked unchanged after the audit. No answer literals are included.

- `research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl`: `3bcba340fa6759e576e5b21d63000efb37e8035a4dfe13538336f6c0e7cffc83`
- `research/v45-no-examples-20261114/runs/control-checkpoint/control/submission.jsonl`: `bb27c1210c934b5bc542694ea7774000ca8d528fe850e36794efd9e093aa282c`
- `research/v45-no-examples-20261114/runs/control-checkpoint/control/evaluation.json`: `60580da72ccfb8f545e2f7892d358078615dcbe030c6bd6734a99265d38476cb`
- `submissions/public_test_answers_double_checked/submission.jsonl`: `39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3`
- `data/public_test/questions.jsonl`: `b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832`
- `research/goal096/frozen-v45/research/v45-goal/source-freeze.json`: `1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d`
- `research/goal096/frozen-v45/src/evaluator.py`: `957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77`
- `research/goal096/v45-residual-wrong/trace-evidence.json`: `693f12ae50fe49abefab35cc5020fdddab369cb6b68a3561f60a36026aab14b0`
- `research/goal096/v45-residual-wrong/source-receipts.json`: `33264d91d0bad239fde83ab4a2713c99d111f474f42a82e3af78ea11d82d49ab`
- `research/goal096/v45-residual-wrong/operator-capability-sem36.json`: `fd6948f84a2c96c0a8e0dffaa1e8a1c0c7672ae2dd4310c8ed8fab719da83309`
- `research/goal096/v45-residual-abstain/sem36-replay.json`: `d86f55caf9bde9e6426357085e648414939f01ce29a0f636fa8143880f43a803`
