# Fine-tuning readiness: V38, 2026-11-11

**Defer weight training until the known mapping/quantity-proof defects and target-data readiness are resolved.** The generalization pilot is now complete and did not justify starting weight training. Prepare a validated planner-only LoRA pilot afterward. There is no evidence here that fine-tuning improves the frozen baseline, and no training run has started.

This local audit reads the verified full TRAIN production records, independent score, residual audit, current SFT code and tests. No model calls, training, installation, network access, evaluation rescoring or production edits were performed. The companion JSON records input hashes and exact inventory definitions.

## Available supervision

| Evidence | Count | Interpretation |
|---|---:|---|
| TRAIN selected predictions | 3,000: 2,827 correct / 22 wrong / 151 abstain | PA .935; saved verified result |
| DEV, 20 businesses | 1,897: 1,817 correct / 14 wrong / 66 abstain | Candidate source pool only |
| Excluded holdout, 10 businesses | 1,103: 1,010 correct / 8 wrong / 85 abstain | Never add to training or tuning |
| DEV correct questions with model samples | 1,809 | Eight other correct predictions are source-preflight unanswerability results with zero samples |
| DEV sample answers equal a verified correct selected answer | 3,618 | Exact structured-answer equality; not semantic-plan certification |
| DEV answer-correct sample bound | 3,618–3,650 | Of 3,678 answered DEV samples, 28 exactly match verified wrong selected answers; 32 remain unclassified here |
| Single-attempt, no-error subset of those matching samples | 3,512 samples / 1,781 questions | 1,960 distinct business/question/as-of/plan pairs; still need semantic validation |
| Existing oracle planner examples | 238, all DEV | Question + as-of + business + JSON plan; useful teacher seeds, not new independent evidence |
| Newly certified training pairs / ready legacy SFT examples | 0 / 0 | No exporter or semantic target certification built here |

The 1,817 correct DEV rows contain 1,716 unique exact question texts and 1,817 distinct business/question/as-of contexts. Of them, 230 overlap exact oracle contexts and 268 overlap oracle question text. Repeated seeds and near-identical question templates must not become independent train/validation evidence. Deduplicate contexts and canonical plans, group template families, and preserve business separation. No public rows enter this proposal.

## The existing SFT path does not consume these records

`src/agent/sft.py:17–29` expects the old agent record format: `gold`, sample `n_turns`, and assistant messages. Across all 3,000 current records / 6,023 samples, none has `gold`, none has `n_turns`, and there are **zero assistant messages**. There are 5,565 system/user and 458 system/user/user sample contexts. Consequently `sft_examples` skips every record; adding gold alone exposes missing `n_turns`; bypassing that still leaves no assistant targets for `tokenize_turns` (`sft.py:48–62`).

The current planner records store parsed `plans`, request/plan hashes, attempts, final prompt context, SQL and answers. They do not preserve original assistant output or reasoning. A new exporter could construct a canonical JSON-plan assistant target after validation, with attempt/hash alignment and the correct initial or repair context. That would be new supervised pair construction, not faithful trajectory recovery. An initial-only pilot is the simplest candidate. Do not append a successful last plan to arbitrary earlier messages or train on failed repair plans.

## Which residuals might benefit

The saved 22 wrong answers include 8 output-shape errors, 2 debtor-count grain errors, 3 prescription-scope errors, 2 cup-unit scope errors, 2 repair-scope losses, 1 threshold-literal error and 1 wrong-measure error. These are plausible planner supervision targets, subject to contract and source verification. A model can agree with itself and still omit the question's scope.

Two gross-profit winners have a demonstrated infrastructure defect: mapped sale quantity is missing while SQL uses `amount − qty × cost`, then coalesces all-null aggregates to zero rankings. Better planner weights cannot repair that arithmetic. The biz_124 metadata also loses existing debt/payment keys, product joins, customer groups, price history, lots, expenses and units. Source binding completeness and quantity/cost coverage need proof first. One Tet comparison remains unresolved without raw calendar/window verification.

The 77 source-absence-proof rejections and 58 cutoff-exposed residual questions overlap other errors; they are not independent recoverable gains. Some failures come from verifier contracts, including imposing the final month on every child of a requested three-month list. Keep source absence proofs intact. Training the model to call a hidden-but-recorded field unsupported would reinforce the faulty metadata. Independent scoring's zero preparation/infrastructure-failure counters do not rule out these semantic infrastructure defects.

An answer match alone can reward an accidental zero, tie, omitted filter, wrong denominator or compensating mapping error. Require original-question measure, entity, period, unit, scope, grouping, output and comparison validation before promoting a plan to a teacher target. The no-error subset above is an inventory bound, not approved labels.

## One bounded pilot after prerequisites

Use question + as-of date + source-derived profile/schema/tool DSL as input and a validated JSON plan as target. Do not train on numeric answers, data rows or unrecorded reasoning. Start from the 238 reviewed oracle pairs, with current-contract checks, then consider independently validated DEV plan pairs.

Freeze a train/validation split inside the 20 DEV businesses before target export. Exclude the 10 holdout businesses and public data from training, pair construction and hyperparameter selection. Keep validation teacher examples out of retrieval for both comparison arms. Group exact/near templates and contexts; report business-generalization and leave-template-out checks separately when joint separation is infeasible. Previously observed holdout/public results cannot be called untouched evidence.

Compare the frozen base with the same base plus one LoRA while holding native tool contracts, mappings, compiler, proofs, retrieval, prompts, decoding, seeds, sample count and budgets fixed. Report PA and C/W/A together with plan scope/output compliance, failures and token/latency cost. Make no expected-gain claim.

## Runtime readiness is unproved

`tests/test_sft.py:80–103` conditionally tests GPU train/resume/merge using tiny Qwen. It does not establish deployed Gemma 4 12B compatibility or memory. The cached Gemma tokenizer test (`:68–77`) can skip and checks thinking disabled, while saved V38 requests use thinking enabled. The trainer assumes supported Transformers/PEFT architecture and projection names, BF16, SDPA, full base weights on one GPU, gradient checkpointing and matching chat-template behavior. Actual tokenization, loss/gradients, memory, resume provenance, adapter merge and serving must be checked on an authorized runtime before training. No GPU/runtime test was run here.

## Method references

Google documents input/expected-response pairs, task variation and tests on requests outside the training set, with LoRA as a parameter-efficient option. This supports the proposed pilot method; it is not evidence of a gain here. [Gemma tuning guide](https://ai.google.dev/gemma/docs/tune)

The current logs need explicit target construction: TRL documents conversational prompt/completion data with assistant completion targets. [SFT dataset formats](https://huggingface.co/docs/trl/sft_trainer#expected-dataset-type-and-format)
