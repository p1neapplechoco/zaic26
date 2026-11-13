V61 completed the full public run at **PA 0.930**: 947 correct, 17 wrong and 36 abstentions. An independent direct rescore with the official evaluator agrees. V45 remains selected at 0.931; the 0.96 goal is unmet.

The exact source is commit `f2f12c2914129ff405a73e59c1b349904aa7429e`, freeze `348a5666`. Native validation passed 4,177 tests with 13 original skips and one deselection. Fresh CACHE8/SEM38 preparation produced all 56 PUBLIC and 120 TRAIN artifacts. Selected Gemma weights did not change; the retained Tiny synthetic CUDA regression is separate.

The run exited 0. All 1,000 predictions and 33 terminal archive members are durable at private HF revision `89c0d7e3b24b6b23f55e067a90ed13e35d5a32e6`. References were read only after private byte closure and a separate native exit audit. The scorer, evaluator, aliases and denominator remained unchanged. The saved submission is `submissions/pipeline_v61_ccde226c/submission.jsonl`; it is unselected.

V61 TRAIN accuracy was not measured. The last selected full TRAIN result remains V45 PA 0.954. This run differs in source and serving configuration/scheduling from V45, so the -0.001 delta compares outcomes and does not isolate a cause. Next source fixes address the preregistered TRAIN failures: noisy count nouns and ordered channel operands.
