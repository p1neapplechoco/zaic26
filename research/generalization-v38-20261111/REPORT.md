The 748-case V38 generalization pilot is complete and independently verified. Keep the current baseline for now. The pilot does not justify removing examples or deterministic intent checks, and the current logs are not ready for weight training.

| Original wording, same 100 questions | Correct | Wrong | Abstain | PA | Completion tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen V38 baseline | 92 | 1 | 7 | 0.91 | 127,524 |
| Fresh baseline repeat | 90 | 3 | 7 | 0.87 | 133,094 |
| No stored examples | 91 | 2 | 7 | 0.89 | 180,885 |
| No deterministic intent checks | 90 | 3 | 7 | 0.87 | 160,349 |
| Both disabled | 89 | 3 | 8 | 0.86 | 208,810 |

PA is `(correct - wrong) / questions`. These 100 questions were selected by salted input-only hashes, ten per historical holdout business. They are a pilot cohort, not the full 3,000-question TRAIN run. All arms were run freshly with the same original question IDs for sampling seeds, fixed source/model/prepared contexts, 24 workers, and the same sample/repair/token settings. Conditions were interleaved in a deterministic shuffled order.

**The repeated control moved by four PA points.** That variation is comparable to the two-to-five-point differences between component arms and the first baseline. The paired 95% business-cluster percentile intervals all include zero: no examples −0.02 [−0.06, 0.00], no intent checks −0.04 [−0.09, 0.00], both disabled −0.05 [−0.10, 0.00], repeated control −0.04 [−0.12, 0.00]. With 100 questions and ten clusters, these intervals are descriptive and unstable. The point estimates do not establish a reliable component effect or ranking.

The baseline had the lowest observed completion-token count in the original-wording arms. Removing examples used 41.8% more completion tokens; removing both components used 63.7% more. These are recorded token totals for this cohort, not controlled latency or billing claims. Reasoning tokens are included in completion tokens and must not be added again.

The wording results give a more nuanced picture than a blanket claim that handwritten logic prevents generalization:

| Equivalent wording test | Original on the same IDs | Changed wording | Paired delta PA |
| --- | ---: | ---: | ---: |
| Baseline, 24 reviewed paraphrases | 23 C / 0 W / 1 A; 0.9583 | 23 C / 0 W / 1 A; 0.9583 | 0.0000 |
| Both disabled, same 24 paraphrases | 22 C / 0 W / 2 A; 0.9167 | 22 C / 1 W / 1 A; 0.8750 | −0.0417 |
| Baseline, 100 polite wrappers | 92 C / 1 W / 7 A; 0.91 | 90 C / 2 W / 8 A; 0.88 | −0.03 |
| Both disabled, 100 polite wrappers | 89 C / 3 W / 8 A; 0.86 | 88 C / 4 W / 8 A; 0.84 | −0.02 |

All 24 baseline paraphrases preserved their individual score outcomes: 23 correct stayed correct and one abstention stayed an abstention. The wrapper changes are within the scale of the repeated-control variation. Neither wording test proves broad unseen generalization. The paraphrases were authored and reviewed from question inputs only; dates, quantities, entities, units, comparisons and output requests were preserved. The cluster intervals and difference-in-sensitivity contrasts are in the [independent analysis](analysis/report.md).

The separate [synthetic schema probe](SCHEMA_REPORT.md) passed four native preparation variants and all 24 literal execution checks. It tested documented arbitrary CSV file/column names and numeric VND versus “k” shorthand. Canonical README role descriptions and hand-authored plans were retained. This is limited positive evidence for native adapters; it does not test arbitrary README wording, new spreadsheet formats, model planning or automatic metadata fallback.

The SQL engine, source fact proofs, scope checks, aliases, grounding, structured schema and rulebook gates stayed enabled in every model arm. “No intent checks” means exactly `intent_checks=False`; none of these arms is a rule-free pipeline. All available businesses have already been examined, so this is a historical-holdout and perturbation study. It cannot establish performance on untouched businesses or all new domains.

Weight fine-tuning should wait for two prerequisites:

1. Repair and verify the demonstrated source-binding and quantity/cost coverage defects. A planner weight update cannot supply a missing database join or make null quantity arithmetic valid.
2. Build validated question/profile/tool-DSL → JSON-plan pairs. There are 1,809 answer-correct DEV questions with model samples, but answer equality does not certify plan semantics. Current records lack assistant reply messages and the legacy SFT exporter expects a different format. No newly certified training pairs were produced here.

After those prerequisites, a bounded planner-only LoRA trial is a reasonable experiment, compared with the frozen base using the same tools, decoding and budgets. Keep public and historical holdout data outside training and hyperparameter selection; reserve DEV businesses and template families for validation. This is a recommendation, not evidence of a fine-tuning gain. Google's [Gemma tuning guide](https://ai.google.dev/gemma/docs/tune) likewise describes task input/expected-response pairs, variation in training inputs and testing requests outside training. See the detailed [fine-tuning readiness audit](FINETUNING_READINESS.md).

The successful study logged 1,685 model calls, 1,278,182 completion tokens and 42 token-limit finishes. All 748 cases remain in the denominator. There were zero solve exceptions, zero model-call errors and no missing call-telemetry fields. [Full counts, per-business results and uncertainty](analysis/result.json) · [Per-case diagnostic review](PILOT_DIAGNOSTIC.md)

The first, excluded launch saved no terminal records because the new companion logger did not handle native SQL date objects. It was stopped, regression-tested through the actual frozen planner/compiler, fixed and restarted in a fresh study directory. Its work is not included in the successful study's token totals or performance comparisons. [Execution notes](EXECUTION_NOTES.md)

Study: `edc42e236c5d2b665e59928f3c2ed446d17ddc1e3bd858e3c97cec519bde8a04`. Source freeze: `e83c2f9c67ce09a1c0061efadde0c1cf4c5506dae215357437334ce1cfb157dc`. Successful runner: `7fadc02cf758470e27da8ea136e77d0e392ad239bd781a8ba5d15e3144454756`. Full model weights and six metadata files were rehashed; source/prepared artifacts, server identity, runtime and 24-worker setting stayed fixed. Native canonical predictions equal the ordered journal, and independent local scoring equals every remote condition total. [Verification](VERIFICATION.json) · [Terminal publication proof](TERMINAL_PUBLICATION_PROOF.json)

No production source or model weights were changed. No model training or competition upload occurred.
