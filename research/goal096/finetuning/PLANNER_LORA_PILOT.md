# Planner-only LoRA pilot: concrete readiness and design

Status update: the synthetic-only initial-plan exporter is now implemented and
verified on V45 SEM36: **18 training / 6 validation / 0 quarantines**, with **0
newly certified DEV targets** and no weight training. See
[EXPORT_RESULTS.md](EXPORT_RESULTS.md) and `PILOT_SPEC.json` for the current gate.
The feasibility narrative below records the earlier proposal stage; its GPU,
real-weight and serving gates remain open. The separate teaching artifact and
this export now supply the synthetic pairs that were previously only proposed.

There is now local compatibility evidence for a small Gemma 4 planner adapter,
but **no semantically certified new training pairs, weight training, GPU-memory
proof, adapter-serving proof or expected accuracy gain**. Complete the current
source/metadata regression fixes and freeze the next passing candidate before
certifying any targets. V43's verified public result is 930 correct / 25 wrong /
45 abstained, PA .905; V38's .911 remains a separate measured baseline. The
current V44/V45 work has no fresh measured result in this proposal.

## What was checked locally

The installed environment has Transformers 5.22.1, PEFT 0.21.2, PyTorch 2.15.0,
Accelerate 1.15.0, safetensors 0.8.0 and tokenizers 0.23.3. TRL, bitsandbytes and
vLLM are absent locally. No installation or network call was made.

The cached `google/gemma-4-12B-it` revision is
`43c9d014b231474fa7212dbb48a762566c2b255d`. Its config/tokenizer/template are
cached; its pretrained weight shards are not. The configured architecture is
`Gemma4UnifiedForConditionalGeneration`, model type `gemma4_unified`, and the
installed Transformers supports that exact class. Its forward implementation
supports tensor `logits_to_keep`, which the existing assistant-only loss uses.

A meta-device construction of the configured architecture contains
**11,959,730,176 parameters**, below the 15B limit. It loads no weights and runs
no forward pass. The legacy projection regex matches 328 text projections, with
48 q, 48 k, 40 v, 48 o and 144 MLP projections; the eight full-attention layers
share keys/values and have no separate v projection. No vision/audio module
matches. PEFT's default target registry includes `gemma4`, not this config's
`gemma4_unified`; use an explicit audited regex rather than the default lookup.

The smaller pilot regex is:

```text
^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$
```

It matches 88 projections. Rank 8 / alpha 16 gives **5,193,728 trainable
parameters** on the meta graph, and all base parameters remain frozen. This is
a module/parameter check, not a real-weight or hardware check.

The authorized random CPU micro-probe uses the exact conditional-generation
wrapper, a two-layer text-only config with **2,099,496 random base parameters**
(cap 5M), and 128 rank-2 adapter parameters. Both thinking modes produce finite
loss and finite nonzero adapter gradients; frozen base parameters have no
gradients. Saving/reloading the random adapter on the same seeded random base
reproduces the loss. There are **zero optimizer steps**, no pretrained model
forward, no generated text and no GPU/server calls. This does not test BF16,
long-context activation memory, real-weight quality, merge or vLLM serving.

Current receipts: [local-probe-verified.json](local-probe-verified.json), whose
probe-file SHA matches [probe_gemma4.py](probe_gemma4.py). The initial receipts
`local-probe.json`, `local-probe-final.json` and `local-probe-current.json` are
retained as historical checks.
After the parent reported `/tmp` full, adapter scratch and Python/pytest temp
directories were placed under this research folder and the complete CPU probe
was rerun successfully. The bounded parameter-cap unit test also passes (one
test). No probe writes pretrained weights or modifies production code.

To repeat it, pass a pinned local Gemma model/tokenizer directory and a fresh
`--output` path to `probe_gemma4.py --meta --synthetic-backward`. Set `TMPDIR` to
an existing scratch directory under this research folder. The script forces
offline/CPU operation only when invoked, so importing its parameter-cap helper
does not change a surrounding test process's environment.

## Exact target continuation contract

For the cached template, the synthetic **thinking=True** generation prompt is
a token-exact prefix of the completed assistant-JSON chat. Its 30 prompt tokens
plus the separately encoded 16-token JSON/end-of-turn target are also a
token-exact prefix of that completed chat. The target is the canonical plan and
`<turn|>` only: no thought-channel text, numerical execution answer or invented
reasoning. Direct plan supervision is therefore a legitimate continuation for
this pinned native template.

**thinking=False** is different: its 32-token generation prompt inserts an empty
thought block that a completed historical chat omits. A blanket completed-chat
prefix mask would be wrong. The existing `tokenize_turns` construction instead
uses the exact inference-prefix IDs followed by separately encoded JSON/EOT.
That constructed sequence round-trips token-exactly in the local probe. Keep this
as a separate diagnostic, not the primary pilot condition.

The primary pilot keeps **thinking=True in both base and adapter arms**, matching
the deployed setting. Each exporter row must repeat the native-prefix and
continuation assertions under the frozen template; fail closed if they stop
holding. Never recover hidden reasoning from saved plan records or synthesize it.

## Available teacher evidence and its limits

All **238 existing DEV oracle examples pass the current broad DSL syntax check**.
That is weaker than per-business semantic certification. Their measure counts
are 131 revenue, 35 quantity, 31 order count, 14 average ticket value, 13
cancellation rate, six list-of-plans and four status count. The remaining four
rows are legacy `unanswerable`/reason objects. They lack current independently
proved fact targets and are quarantined, leaving **234 initial candidates for
semantic certification**, not 238 eligible targets. Broad `schema.validate`
acceptance alone does not catch that distinction. All belong to the 20 DEV
businesses; no public or ten-holdout context was used here.

The earlier verified inventory still has 1,809 DEV selected-correct questions
with model samples, but answer agreement alone does not promote any target.
`sft_examples` expects `gold`, sample `n_turns` and assistant messages; current
records have none of these. `scripts/build_plan_examples.py` provides useful
oracle/context joining and DEV filtering, but only MVP syntax validation.
`scripts/plan_oracle.py` opens TRAIN answers and does not enforce the complete
current intent/scope/proof path. Neither script is the needed exporter.

The 3,512 legacy no-error/single-attempt matching DEV samples have prompt-token
min/median/p95/max **7,394 / 8,766 / 10,882 / 11,809**; 2,559 exceed 8,192 and
none exceed 16,384. These are historical feasibility counts, not current
reconstructed prompt lengths or certified pairs. An 8K pilot would discard or
truncate most of that candidate pool. Recount the rebuilt current contexts and
use no silent truncation.

All six TRAIN pharmacy businesses are in the excluded ten-business holdout.
The TRAIN industry inventory also has no repair-shop, phone-shop or mother/baby
domain. These 238 seeds do not provide real DEV supervision for those public
domains or prescription-scope failures. Fictional source-grounded examples
would require a separate reviewed construction policy; no public/holdout
residual may be converted into a training label here.

## One minimal exporter/certifier

Implement this as a research-only script after the source candidate passes:

1. For `origin_kind: dev_oracle`, read the fixed 238 oracle examples, their
   original TRAIN question contexts and `splits.json`. Quarantine the four
   legacy unanswerable/reason rows. Reject businesses outside DEV, public IDs/contexts, any of
   the ten holdout businesses, duplicate contexts with conflicting plans, and
   unsupported/unknown targets. Do not open `answers.jsonl` or saved numeric
   predictions. Preserve date/count/threshold literals required by the question
   inside the DSL; those are plan arguments, not numerical answer targets.
2. Use already prepared, pinned current semantic contexts without any LLM
   fallback. Record source/raw/semantic/rulebook/calendar/code hashes. Require
   usable source bindings, typed fields and operation capabilities for each
   selected plan. A missing profile field is not proof of source absence.
3. Run the same current gates as `PlanPipeline.run_sample`: rulebook/surface
   measures and fields, `schema.validate`, `validate_surface`, deterministic
   original-question evidence (including approved ranking and shift policies),
   `check_intent`, `check_scope`, qualitative/source dependency checks and real
   executor guards. Require successful execution with the requested type; keep
   numerical results out of exported data. Retain only proof/status/type and
   trace hashes outside the model input/target.
4. Zero contradictions is insufficient when required dimensions are unknown.
   Each teacher needs an independent dimension checklist for measure, entity
   roles, predicates, unit role, period/comparison, grouping/count grain and
   output. Mark each as proved or explicitly inapplicable with original-question
   and source/rule witnesses. Quarantine unresolved dimensions for review;
   never certify them because the executed answer happens to match.
5. Rebuild the **initial** prompt with current `build_messages`, exact source
   profile/DSL, candidates and the filtered retrieval pool. Do not append a final
   repaired plan to old messages. Later legacy-record expansion would require
   initial-only attempt-0 `message_hash` and `plan_hash` alignment, plus all the
   same independent semantic checks; it is not part of this first pilot.
6. Export JSON-plan text in the existing `decoder_ordered_plan` key order for
   structured mode, plus provenance: context/plan/prompt hashes,
   teacher origin, split/family IDs, certification digest, template kwargs and
   tokenizer hash. At tokenization time, label only the validated JSON/EOT
   continuation. Reject overlength examples and report them; do not truncate.

The exporter can be implemented now without weight training. Actual accepted
counts remain **zero** until the current source contexts and semantic reviews
pass. The corrected biz_124 mapping is excluded holdout source work, not a source
of pilot training pairs.

## Lower-cost first experiment: a shared certified curriculum

Before weight training, test the new teacher corpus through retrieval alone.
Keep the same frozen source stack, base model, two-example retrieval algorithm,
prompt/decoding/sample/repair budgets and validation contexts. Compare its
existing certified pool R0 with an expanded certified pool R1. This measures the
corpus/retrieval intervention. Then compare base+R1 against LoRA+R1; training and
serving use the same certified R1 material. Report these as separate experiments.
Changing corpus and weights at once would not isolate the adapter effect.

The minimal shared corpus builder should emit one answer-free record containing
question, as-of date, fictional source-bundle hash, canonical plan, declared
rule/tool contract, dimension certificate, counterfactual witnesses, family/split
IDs and review provenance. Its retrieval view contains question/as-of/business/
plan; its SFT view adds the independently rebuilt current prompt and validated
JSON/EOT continuation. Both views share the same teacher-pair hash. Keep full
source/execution receipts outside model data.

Use distinct `origin_kind` values and separate explicit allowlists. `dev_oracle`
must satisfy the DEV-only gate above. `synthetic` must come from a pinned newly
created fictional source manifest with reserved fictional business IDs, not a
real TRAIN/public directory or a public/holdout question transformation. Both
origins then pass the same source/semantic/counterfactual certifier. Do not relax
the DEV gate globally to make fictional teachers fit.

A bounded starting expansion is **12–24 proposed teachers across three fictional
domains**, subject to certification. The separate teaching task has an approved
18-teacher implementation scope; none was created or certified in this
fine-tuning research slice. Suitable family choices come from the
existing rulebook and typed tool definitions, excluding their literal example
questions and all public/holdout traces:

- Pharmacy: prescription revenue share; native-unit cohort versus conversion;
  lot expiry scope; counted groups versus monetary outputs.
- Repair: repeat paid vehicles versus all visits; ticket count versus ticket
  money; commission versus revenue; working-day attendance versus workload.
- Phones: customer-payable money versus revenue/trade-in; instalments outstanding
  versus due/strictly overdue; sold-device population versus accessories;
  per-device revenue versus per-order value.

Use fresh fictional names, jobs, dates and source quantities. Declare source
columns and README conventions, build through the real data/semantic layer
without LLM metadata fallback, and retain all source/quantity/finite-arithmetic
guards. Do not add aliases derived from public questions or set capability flags
by hand merely to make a teacher executable. Missing or ambiguous source evidence
quarantines the pair.

Counterfactuals must expose likely wrong plans, not just repeat target execution.
For example, add only non-prescription revenue to test a prescription-share
numerator; increase trade-in money without changing goods revenue to distinguish
customer payable; add a warranty-only repair visit to distinguish paid repeat
traffic. Deliberately drop the critical filter/unit/output/measure in a mutant
plan and require the independently derived source behavior or semantic checker
to distinguish it. Numerical fixture answers remain in software proof receipts,
never retrieval or SFT targets.

Freeze independent fictional source bundles and question frames for curriculum
validation before adding teachers to R1. Reusing the teacher's exact source and
wording as its validation case proves only recall. Keep the existing business
and template DEV views as separate regression checks. These fictional tests
establish native-tool behavior, not real-business or public accuracy. No public
or excluded-holdout question copying, paraphrase mining or answer-derived label
construction enters this builder.

## Fixed split and controls

[proposal-inventory.json](proposal-inventory.json) gives a reproducible,
outcome-independent proposed split. Hash-rank business IDs with seed 20261111
inside fixed industry quotas. The five business-validation shops are
`biz_107`, `biz_108`, `biz_112`, `biz_118`, `biz_126`; the other 15 DEV businesses
are the training-business pool. Single-business industries stay in that pool.

Inside that pool, hash-rank structural plan families and hold out 10 of 50
families for a separate template validation. This gives provisional oracle
counts **139 training / 36 template-validation / 59 business-validation** after
quarantining the four legacy abstention objects.
Question masks and near-template families still need review and conservative
merging before this split is frozen for export. These are two separate
validation claims: the 36 template cases share businesses with training, while
the 59 business cases may share templates. Report any jointly disjoint subset
separately; do not imply that all 95 satisfy both exclusions.

Remove both validation sets from retrieval for **both arms and every training
context**. Build a filtered copy of the teacher pool; restricting business IDs
alone would leave template-validation targets available as examples. Freeze
its hash. No public or ten-holdout row enters target construction, tuning,
retrieval or this DEV validation. Those cohorts have already been examined and
cannot be described as untouched final evidence.

Use one fixed adapter: q/v rank 8, alpha 16, dropout .05, AdamW learning rate
1e-4, one epoch, seed 20261111, microbatch 1, accumulation 1, BF16 if the actual
GPU supports it, non-reentrant gradient checkpointing and cache disabled.
Start with a 16,384-token cap only if all certified rebuilt contexts fit; reject
the pilot setup rather than silently trimming. No sweep or checkpoint selection
on validation. Accumulation 1 also avoids the legacy trainer's final-partial
batch/scheduler floor mismatch. Do not reuse an existing adapter/checkpoint
unless model/data/code/template identities match; the legacy existence-only
resume/skip behavior does not provide that guarantee.

Freeze a fresh passing source/mapping/proof stack. Compare that frozen base
against **the same base plus the adapter** on the same 95 accepted validation
contexts, with the same filtered retrieval pool, prompts, tokenizer, schema,
thinking=True, temperature, per-question/sample seeds, 3-sample early-stop
policy, max 2 repairs and 4,096 completion-token allowance. Match the current
pipeline configuration byte-for-byte apart from adapter identity. Initial prompt
bytes must match within this R1 base/adapter comparison; adaptive repair messages
may differ as an outcome, under the identical repair policy and budget. R0→R1
keeps the builder, retrieval algorithm/k and caps fixed while intentionally
changing example content; log those prompt hashes and token-count differences.
The reduced
retrieval pool and newer source stack mean V43 .905 is not this control arm.

Record C/W/A and PA, independent plan-dimension compliance, parse/repair/cutoff
rates, model-used versus deterministic-source answers, input/output/reasoning
tokens, calls and latency. Show paired transitions, business-cluster intervals
for the five-business view, and the template view separately. A single small
pilot cannot establish broad generalization or forecast a public improvement.

## Remaining authorized-runtime gates

Local evidence supports config/tokenizer/module wiring and tiny CPU
autograd/serialization only. The parent-owned GPU must separately verify local
real weight hashes and revision, BF16/SDPA, q/v matching and frozen base,
non-reentrant checkpointing, finite loss/gradients and peak memory on short then
actual-length certified contexts. Test save/reload on actual weights and verify
adapter or merged serving with the same chat template, reasoning parser and
JSON decoder. Check loaded parameter count stays below 15B. Any backend failure
blocks the pilot; do not silently quantize, change model or shorten prompts.

The supplied CPU probe never loads pretrained weights or takes an optimizer
step. Its scratch files now stay beside `--output`. No GPU probe, optimization,
pretrained/served-model inference, package installation or production edit was performed in this
research slice.
