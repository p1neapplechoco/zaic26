# Current two-example V45: abstention audit

Offline diagnostic of the completed matched control, using the frozen scorer and owner-authorized PUBLIC reference. Reproduction confirms **941 correct, 18 wrong, 41 abstain; local PA 0.923** over all 1,000 records. This is the current measured control, separate from the selected historical 0.931. No question text, entity names, answer values, source-cell literals, new model calls, aliases or teacher labels are emitted.

## What actually prevents a quorum

All 41 null predictions are explicit terminal outcomes: **26 all_failed** records have no candidate; **15 no_agreement** records contain **nine singleton candidates and six two-candidate disagreements**. There are no three-candidate disagreement records. The unchanged voter requires two matching typed answers; after two failures the third sample cannot meet that quorum and is skipped. Calling all 15 no_agreement cases semantic disagreement would misclassify the nine singletons.

An exhaustive operational classification follows. “Cutoff dominated” means at least two samples end at length; mixed cases have a terminal cutoff but fewer than two executed candidates. Categories describe saved terminal paths, not proofs of source impossibility. IDs marked **(C)** contain an existing reference-correct minority; the marker is diagnostic only.

- **Cutoff dominated: 2.** q_5c0acaa8786b (C), q_b33016c0dd71. One is six length calls with no candidate; the other has a correct singleton while its two alternatives exhaust all repairs.

- **Mixed cutoff plus coverage/contract loss: 7.** q_052834325528, q_1adddf599009 (C), q_24a84f354ed0 (C), q_6d42e3d7b79b (C), q_a18fefbb07ad (C), q_ce8675d1ef06 (C), q_d770b2c75598 (C). Six retain a correct singleton; the seventh never produces a candidate. Other terminal paths include unsupported, missing period/source capability, unit contracts and intent rejection.

- **Executed semantic disagreement: 6.** q_014cdcc1da6e (C), q_393d0d4ee0e2, q_4c24acd737a8 (C), q_78b9ca050ca1 (C), q_95f39e8f5fd0 (C), q_ab0d1507c71c (C). Five contain a correct candidate; one contains no correct candidate. Four also have a terminal cutoff in their third sample. The candidate operation signatures expose monetary-measure alternatives and differing share/cohort scope; same root operation signatures can still differ in period/filter/unit choices. These need semantic selection or a better third candidate, not merely a JSON syntax fix.

- **Other tool/source/guard coverage: 26.** q_1bd68f25b288, q_1d7f8fb3a5df, q_203767dd52af, q_29efb04a938b, q_35b891c4eebe, q_3b20bc6d6427, q_408c2137f088, q_4162fa76a222, q_4e280a1755de, q_5160c511711f, q_56ffb6b638d7, q_5971d8343cc7, q_611bf24dd2f9, q_62010007db00, q_6e929cf36203, q_7c6452fd1c4b, q_9ee4a6de0ca1, q_a897b21c864d, q_b01bee67cde2 (C), q_b5e65648c9dc, q_c38425d8aec8, q_d27e2e7a44a6, q_e2e4e0639619, q_f963e5fc774c, q_f9c2f8a2a73e, q_fa1084dc1d3f. Sixteen records terminate both samples as model unsupported. Other endpoints include unavailable source capability, answer-type coercion, output-intent rejection, qualitative-rating dependencies and unproved source absence. Two are singleton records rather than zero-candidate records. A model unsupported response alone does not establish a source gap.

## Existing correct minorities and recovery scope

**13/41** abstentions retain a correct candidate: **8/9 singleton** records and **5/6 two-candidate** records. This is an oracle availability observation, not a safe rule for accepting one answer. Accepting every existing singleton would select eight correct and one wrong; inference has no reference for choosing between them. Guards and quorum should remain fixed in a recovery experiment.

**19/41** abstentions have any cutoff; **13** still have a terminal cutoff and **six** recover their cutoff but later fail for another reason. The full control has **50 cutoff-affected questions: 29 correct, 2 wrong and 19 abstained**. Thus changing recovery can also perturb currently correct answers. All **101** length calls use thinking with a 4,096-token request/output cap; **411,425/413,696** cutoff completion tokens are reported as reasoning. No actual cutoff_fresh call exists. Of **79** immediate retries after length, **37** cut off again.

The abstentions consume **213 calls and 501,335 completion tokens**, including **55** length calls; this is **25.5%** of the full **2,147-call / 1,967,379-token** run. Among abstention samples, **22** third calls repeat the second call's exact message hash, and **15** samples repeat the same final three errors. Repetition is observed; a fresh retry's correctness is unmeasured.

The **12** abstentions whose reference type is unanswerable include **10** with an unknown source preflight and **2** with no preflight certificates; **0** have a certified absent fact. They cannot safely be recovered by relabeling unknown as absent. Source/tool work needs independent source evidence and fictional controls for each capability.

## Smallest next controlled experiment

Keep the original **two retrieved R0-238 examples, three sample seeds, two repairs, model, caches, guards and quorum**. Change only cutoff_recovery from legacy to the already implemented short branch: after the first length failure within a sample, use one fresh base prompt, thinking disabled and a 1,024-token allowance, consuming the existing repair slot. The frozen pipeline already implements this generic operation. Compare matched original-two-example arms on a fixed TRAIN cohort first, recording every changed prediction, correct-to-wrong transition, abstention and complete token usage. Do not select questions or construct prompts from this PUBLIC diagnosis.

The larger branch is separately implemented: one fresh 8,192-token thinking retry only when the reported context has exact room. It adds budget and context-fit dependence; it is a distinct follow-up, not an interchangeable short-recovery arm. Neither branch has been measured in this saved control. An older **isolated fresh short-recovery screen was measured and negative**: on 66 failure-enriched DEV cases, fresh control had **29 correct / 10 wrong / 27 abstain**, versus **27 / 12 / 27** for short recovery (**−4 signed points**), while cutoffs fell from **48 to 43**. Both used **two examples**, but **intent_checks=false and structured_output=false** on an older 50-file source inventory (pipeline SHA cdd1a57c43654d81d72d6136f795db50b58de380f87a83c84a94680a8ec29375). The cohort was 46 historical failures plus 20 correct sentinels, with shared-service/cache confounding. Historical comparison looked better only because the fresh control itself improved; it is not evidence that recovery helped. See the pinned comparison.json and review.md. This result argues against promotion and makes the proposed modern structured/guarded V45 rerun a new hypothesis test, not a confirmed improvement.

## V69 evidence is different

V69 adds optional thinking_token_budget support to a different 60-file/SEM38 source lineage. Its prepared Qwen candidate still uses **n_examples=2**, legacy cutoff recovery, 4,096 output tokens and a proposed 2,048 reasoning cap; it also has repair_context=true, unlike this V45 control. Source commit 4d3065b0baa075bb918c85ebcad03f44f7c7697e / source60 hash 8d416fc18403be6c6d089053fb6178f894e24f7f7f7a6e12bd97b3625d61b7b0 is locally tested, but PREPARED.json leaves native_FULL_sha256 null and benchmark_generation_calls zero. It establishes no measured Gemma/V45 accuracy gain.

The actual preceding Qwen BI0 fictional diagnostic completed four calls per condition: unrestricted reasoning had one schema-valid stop and three cutoffs; a 2,048 reasoning cap had four schema-valid stops and no cutoffs at max_tokens=4096. RESULT.json explicitly says quality_measured=false and no benchmark/reference reads. This is limited model/serving compatibility evidence. The Qwen revision is c202236235762e1c871ad0ccb60c8ee5ba337b9a, BI0/flashinfer-sampler0; it is not this control's Gemma revision 43c9d014b231474fa7212dbb48a762566c2b255d.

## Runtime and reproducibility

The audited control run ID is 51420ad64b7ef5dee846c72bc3400459250f0ed7ebeb1543f8745509745f4be9. records.run.json binds Gemma revision/tokenizer identity, the original example pool and the exact config; fresh frozen CACHE8/SEM36 preparation was shared across the zero/control experiment. Control used 32 workers; declared server max_num_seqs=48 is a launch declaration. The archived final verification records runner exit zero, namespace exit zero, unchanged frozen artifacts and no infrastructure records. The control archive is privately checkpointed at HF revision a2c733f6bf999b8ae83f40d588a27df9ea8307a0; FINAL_VERIFICATION.json also records independently downloaded runtime receipts. This audit rechecks saved evidence and hashes, not a live service.

All 58 frozen source files match source-freeze.json. SHA256 pins below were checked unchanged before/after the diagnostic; schema/intent errors are interpreted through that source. Candidate correctness uses the frozen evaluator directly, and full scoring matches the preserved evaluation. Official alias sets are unavailable; public reference use is diagnostic only.

```text
research/v45-no-examples-20261114/runs/control-checkpoint/control/records.jsonl  3bcba340fa6759e576e5b21d63000efb37e8035a4dfe13538336f6c0e7cffc83
research/v45-no-examples-20261114/runs/control-checkpoint/control/submission.jsonl  bb27c1210c934b5bc542694ea7774000ca8d528fe850e36794efd9e093aa282c
research/v45-no-examples-20261114/runs/control-checkpoint/control/records.run.json  389cefb4f89500d97460f2009c47ed93304d4cf36d33bae662a395e9333be9ff
research/v45-no-examples-20261114/runs/control-checkpoint/control/metrics.json  2e6ffc740f8d3aab8209eef3d9ef4e5c0d1ccc162a6820d5d446631b95188876
research/v45-no-examples-20261114/runs/control-checkpoint/control/evaluation.json  60580da72ccfb8f545e2f7892d358078615dcbe030c6bd6734a99265d38476cb
research/v45-no-examples-20261114/config-two.json  29f1981b89cc12951db7bac3162ad2fd85ccf15ed638016ec0a0aece639d77b8
research/v45-no-examples-20261114/CONTROL_CHECKPOINT.json  2c43b9e6d0c108625f4897213930a8ba08cee0a52ef4a60b6a8bb82e1a9b8599
research/v45-no-examples-20261114/FINAL_VERIFICATION.json  8eb51f2110775c86546b5d64df5b3317cff19fc73cb2b001104790fb6357ceee
submissions/public_test_answers_double_checked/submission.jsonl  39928db3bf8961406e01b7cd24f6ffccad582bcf8a4376ebf2366ce86ce5a1c3
data/public_test/questions.jsonl  b33ae585ed5d4acdacbd6a2873d442e3a5673a8238b6e932827f40c48c158832
research/goal096/frozen-v45/research/v45-goal/source-freeze.json  1313961b8c1245310d8ee921f22d16662c157f4d33536094ceb83940c3e9765d
research/goal096/frozen-v45/scripts/score_public.py  dd1baae6dc1bb9d49bb48fc4507c12185bcb8886cb61254a517285a7e68674d3
research/goal096/frozen-v45/src/evaluator.py  957c99dff04088d87a51a94ccdb38b86275f9f09500ad80330bccc2e399e7a77
research/goal096/frozen-v45/src/plan/pipeline.py  f7f9c3191be598d9920094b21f201422dabb56140926886eba550abbe2e436af
research/goal096/frozen-v45/src/plan/engine.py  fbd8bc1b26a9b1f66a7320e2aebedb5e4f41ffb32a1b54748005c4d8979f3ee3
research/goal096/frozen-v45/src/plan/vote.py  f8afce27edc6dffab3548abe01aa5e2b63e5ea84e6cae62745e44c4eec30ddb4
research/goal096/V69_PROGRESS.md  b634af999cc0afa6b2359bb7f7fe93c0bbcc1fe5655a0af356c11d7a29f7b53a
research/goal096/runs/v69-qwen-candidate-v1/config.json  e651b52e9513a964db87c602cf896ab9707f83ff45f734eeab778632505329b9
research/goal096/runs/v69-qwen-candidate-v1/PREPARED.json  d7a34834345f60f3455b63b6824fb4df0a80689c28c6782d739160ae140ce1e1
research/goal096/runs/model-family-dev160-v1/qwen-diagnostics-actual-v1/qwen-thinking-budget-diagnostic-v3/RESULT.json  be9c89c1d804dd3cebe6a63224f576b29c8f4cadc0f9c7f42d65d17a8392184f
research/goal096/runs/model-family-dev160-v1/qwen-diagnostics-actual-v1/qwen-compatibility-diagnostic-v2/RESULT.json  612a10dbe9a090d4d0f853d3a70275c21384ea8b57ae493ec9eaff02a8526b09
outputs/v6-recovery/hub/diagnostics/2026-11-09-latest-v4/experiments/comparison.json  736a5284eb17702a08e7f0148f5c17e7ec353344ea67c85dc1bd102cec6b2e79
outputs/v6-recovery/hub/diagnostics/2026-11-09-latest-v4/review.md  d68bee3b3095c2303531cb6c52b70bc9da9608e0d0537f5e6639920423fa571c
outputs/v6-recovery/hub/diagnostics/2026-11-09-latest-v4/experiments/control/dev.run.json  d72e6c3979d973aa44a71a200c74dbc84746ae528b01d0b354eed7eedb2e1f80
outputs/v6-recovery/hub/diagnostics/2026-11-09-latest-v4/experiments/short_recovery/dev.run.json  3c6521eae5dfab51a4a7257887a8300d2b8db04d85b7195c486507d7b9215998
research/goal096/runs/model-family-dev160-v1/qwen-diagnostics-actual-v1/service/SERVICE_READY.json  f4a79ee9502772e365e8f579ce24920057a1d60a4dbd41a6c0e03fa4ff9c0075
```
