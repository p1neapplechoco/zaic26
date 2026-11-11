# V45 full public evaluation

V45 is the current measured public best: **PA 0.931**, with 948 correct, 17 wrong and 35 abstentions over all 1,000 questions. The 0.96 goal remains unmet.

Independent rescoring matched the terminal evaluator. All 216 frozen source payloads, exact model/tokenizer revision, configuration, question identities, canonical predictions, reference pins and before/after input hashes passed. No infrastructure failures remain. Full local verification passed 3,735 tests, with one slow test deselected.

V38 scored 0.911 (934 correct, 23 wrong, 43 abstentions); V43 scored 0.905 (930/25/45). V45 gains 20 signed points against V38 and 26 against V43. These are complete paired runs with the same evaluation metric; the aggregate difference does not isolate individual code effects or model sampling variation.

The candidate repairs source role binding, missing quantity/profit operands, request periods and ranking criteria, and ordered monthly outputs. Its semantic cache version is 36. No question-answer lookup or grader change is used.

V45 has not yet received a fresh full TRAIN evaluation. The separately measured V38 TRAIN PA is 0.935; it must not be attributed to V45.

The 18 synthetic teachers and six disjoint synthetic validation cases passed source-grounded certification and 18 focused tests. They remain research artifacts: V45 used the original 238 examples. The per-day argument prototype is also unpromoted. Neither experiment has a measured model gain. No pretrained model finetuning has run.

See V45_VERIFICATION.json, V45_COMPARISON.json and V45_FULL_TEST_VERIFICATION.json for exact pins. Full traces and source archives are retained in the private Hugging Face checkpoint.
