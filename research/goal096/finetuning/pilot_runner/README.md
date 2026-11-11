# Bounded planner adapter runner

This research gate implements training/preflight primitives and validates them
on a tiny random CPU Gemma4Unified wrapper. **No pretrained weights were loaded
or updated, no GPU was used, and no training/PA result exists.** The CLI has no
pretrained-training mode. The parent alone owns the live Molab kernel/GPU and
decides whether to authorize any later real-weight probe or training run.

## Data status

`data_gate.py` pins the finalized DEV summary and every artifact hash, plus the
certified synthetic manifest. Its four-key retrieval view is **135 accepted DEV
training rows +18 synthetic training rows =153**. All **96 reserved DEV contexts**
(accepted or not) and six synthetic validation worlds are excluded. Prospective
validation has **34 template +54 business +6 synthetic =94** targets. Original
teacher/DEV artifacts are unchanged. No source/question/answer lookup is used to
invent new labels.

`data-readiness/readiness.json` records **zero current-source pretokenized
targets**. The old synthetic V45 export uses the 256-row pool, which contains
reserved DEV examples, and must not be mixed into this pilot. V45 certification
does not automatically certify V47's changed native request/grammar behavior.
The required next data job is:

1. Freeze the chosen V47-or-later source/config; replay the 223 accepted DEV and
   24 certified synthetic targets under their appropriate native policies and
   real source contexts. Preserve quarantine decisions; never promote numerical
   agreement alone.
2. Rebuild initial prompts using the filtered153 pool, native NameIndex/Grounder,
   lexical n=2, full current source profiles and source/intent/proof guards.
   Validation targets must be absent from every optimization input's examples.
3. Export thinking=True native JSON/EOT continuations and explicit
   `retrieved_teacher_ids`, with assistant-only masks and no truncation. Native
   source-plan bypasses are reconstruction metadata, not observed trajectories.
4. Hash the dataset manifest/splits, chosen source freeze, filtered pool, model
   revision and all four tokenizer/template files. Only then supply the dataset
   manifest expected by `runner.load_dataset`. There is no fallback to R1-256.

The filtered plan pool is implemented now. A new native context/token exporter
is still needed; adapting the old hard-pinned V45 exporter silently would be
unsafe. The 153/94 counts are prospective targets, not claimed token exports.

Portability is an explicit gate: local DuckDB is2.0.0 (storage999), while the
serving context uses1.5.4. A binary cache transfer already failed before the
parent rebuilt the fictional CSV sources natively. Transfer CSV/README/calendar
or typed portable text and rebuild caches under the receiving library version;
do not treat existing DuckDB files as interchangeable. Record DuckDB/pandas/
semantic/source versions on each rebuilt context and new export. Any profile or
execution drift needs a new derivation/review, never a silently waived hash.

## Implemented primitives

`validate_row` checks the exact initial system/user context, native thinking=True
completed-chat prefix, JSON/EOT target, contiguous assistant-only labels, all
attention positions, positive token IDs and sequence cap. It rejects answer/gold
fields and truncation. `load_dataset` checks manifest/split hashes, actual local
tokenizer bytes, source/model/retrieval controls, target IDs and demonstration
exclusions. `verify_runtime_files` streams all58 source pins and all model shards
plus config/tokenizer/index hashes without loading weights. The expected pin
manifest must come from the parent's chosen frozen artifacts.

`masked_loss` uses batch1 and target-position `logits_to_keep`; no full-vocabulary
logits for the entire prompt and no silent compatibility fallback. Each example
uses mean target-token cross entropy. Accumulation averages example losses over
the **actual group size**, including a final partial group. Seeded shuffle,
finite-loss/adapter-gradient checks, no-base-gradient checks and clipping are
explicit. Variable-length examples are not padded or truncated. Validation is
forward-only under no-grad, restores model mode, and never enters the optimizer.

The adapter policy is exact text q/v rank8, alpha16, **dropout0**:

```text
^model\.language_model\.layers\.\d+\.self_attn\.(q_proj|v_proj)$
```

For the pinned12B config this means88 modules and5,193,728 trainable parameters
over11,959,730,176 frozen base parameters (<15B total). No all-linear,
vision/audio/embedding adapter is allowed. Adapter saves contain an explicit
identity, software versions, metrics and config/weight hashes. Reload requires
that same identity. There is no existence-only skip or optimizer-resume feature;
a later real run starts fresh unless a separately reviewed resume path is built.

## Later real preflight, not executed here

First verify the root-owned local model manifest at revision
`43c9d014b231474fa7212dbb48a762566c2b255d`, chosen source58 and the newly exported
dataset/control hashes. Only after separate parent authorization may its driver
load the exact local `Gemma4UnifiedForConditionalGeneration` in BF16/SDPA, freeze
the base, attach the explicit adapter and call `gpu_preflight(...,
authorized=True)`. The helper refuses ordinary calls and requires BF16-capable
CUDA, the exact12B module/parameter layout and training-only rows. It enables
non-reentrant gradient checkpointing/input gradients, disables cache and uses
the longest **actual native training context**. It checks finite loss/nonzero
adapter gradients/no base gradients, records peak allocated/reserved memory and
GPU identity, clears gradients, and performs **zero optimizer steps**. A cap
above that measured length is not claimed stress-tested. BF16,12B memory and
real-weight gradients are presently unproved.

No pretrained training is wired into this CLI. After the parent's model decision,
a reviewed driver can use AdamW/lr1e-4/weight-decay0, the chosen accumulation and
fixed seed, then `train_epoch`/`evaluate`/pinned adapter save. Validation cannot
select repeated runs or enter optimization. Frozen base versus adapter must use
the identical filtered pool, initial prompts, schemas, reasoning mode, decoder,
sample seeds and inference budgets; adaptive repairs are outcomes.

## Serving remains a separate gate

Local `.venv` has no vLLM. Saved remote receipts show vLLM0.33.0, Torch2.14.0 and
Transformers5.20.2; local CPU checks used Torch2.15.0/Transformers5.22.1/PEFT0.21.2.
The remote service resolved Gemma4Unified at the pinned revision with the gemma4
reasoning parser and served the base. Startup had no `--enable-lora`. The older
failed `import vllm._C` is not a conclusive ABI gate because later base serving
worked. No saved adapter request/load evidence exists.

The parent has since inspected the **actual installed vLLM0.33.0 code** without
loading an adapter: `gemma4_unified.py:225` inherits
`Gemma4ForConditionalGeneration`; `gemma4_mm.py:1040` declares `SupportsLoRA`;
unified line246 maps `model.language_model.` to `language_model.model.`; and
`gemma4.py:1423` defines packed-module mapping. This is positive declared
text-adapter support evidence, not proof of adapter loading/generation. The
receipt is `research/goal096/runs/v46/inspect-lora-support.out`.

Root may run `inspect_vllm.py` in the actual serving environment: it uses package
metadata and source-file reads only, never imports model/CUDA classes. Read the
resolved registry/wrapper/text inheritance, SupportsLoRA, effective supported
modules, HF-prefix mapper, fused-qkv mapping, tied embeddings and rank/dtype
limits. In particular there are48 q but40 v projections: eight full-attention
layers share k/v. Static hits are review receipts, not support certification.
A later authorized adapter request needs a LoRA-capable serving configuration
and a fresh no-adapter control under that **same** engine configuration. PEFT
injection success does not establish vLLM adapter compatibility.

Evidence paths: `research/goal096/runs/v46/new-pod-status-latest.out`,
`new-pod-service-status.out` and `new-pod/start_model_service.py`.

## Local verification

The focused suite checks native masks, rejected truncation/answer/prefix changes,
last-partial-group normalization, variable lengths, frozen base, validation
isolation, adapter save/reload identity, source/model tampering and rejection of
the old unfiltered dataset. Only the capped random CPU wrapper takes optimization
steps. The CLI smoke performs one such step; it proves neither12B readiness nor
any model-quality improvement.

```bash
TMPDIR=/home/pineapple/.cache/zaic26-tests/v45-tmp .venv/bin/python -m pytest -q research/goal096/finetuning/pilot_runner/test_runner.py research/goal096/finetuning/pilot_runner/test_data_gate.py --basetemp local/goal096-pilot-runner-tests/verified -o cache_dir=local/goal096-pilot-runner-tests/cache
.venv/bin/python research/goal096/finetuning/pilot_runner/runner.py
```

No package installation, network, pretrained model call, main-source edit or
old frozen-artifact edit was performed. Workspace/home caches hold test scratch.
