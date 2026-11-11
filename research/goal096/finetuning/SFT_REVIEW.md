# Independent planner finetuning review

What this change does: it reconstructs source-certified initial planner contexts,
then learns only their JSON plan continuations with a small q/v LoRA adapter.
The dataset, source, model and tokenizer are pinned; validation examples stay out
of both training targets and demonstrations.

No must-fix correctness issue was found in the reviewed export/training path.
The code is ready as research tooling. Real pretrained training and serving are
not yet proved by these CPU checks.

## Completed dataset audit

The completed V48 dataset manifest is
`0fd11fec657692d21953a60236f61b65ad7560f0c9c6ddb8b59457235992958c`.
I independently reran `current-export/verify.py` and checked all 246 target plans
against their recorded decoder JSON schemas. The audit confirmed:

| Partition | Exported | Source | Context plus target tokens | Target tokens |
| --- | ---: | --- | --- | ---: |
| Training | 153 | 135 DEV +18 fictional | 7,431–14,449 | 6,134 |
| Token-loss validation | 93 | 88 DEV +5 fictional | 7,381–11,876 | 3,645 |

The 153-row retrieval pool hash is
`cc4e271727e78cfb529a7e13a6914aaf5f1cbf15804923d78bdbcdbb3a988a7a`.
Every retrieved teacher ID belongs to that training set. All 102 reserved DEV or
fictional validation contexts remain excluded; target IDs are unique and
partitioned correctly. Target JSON matches the original certified plans, source
replays match certified typed results, and source/model/tokenizer/config controls
are bound. No public question/answer or held-out-business source is used to form
supervised targets. Source results and certificates are checks, not optimization
inputs; the exported rows contain plan targets rather than numeric answers.

One prospective validation case, `synth_dispensary_validation:pharmacy_nonrx`,
remains quarantined because frozen V48's source preflight incorrectly treats its
derived cohort as a missing stored group. The later main cohort fix is outside
this freeze. Keeping it out of teacher-forced token loss is correct. A later
end-to-end accuracy comparison must still expose all **94** prospective validation
questions and this quarantine; silently changing that accuracy denominator to93
would hide a known pipeline failure.

The dataset is CPU-replayed, using DuckDB2.0.0, pandas3.1.0,
Transformers5.22.1 and tokenizers0.23.3. It is **not** certified as the exact Molab
1.5.4 reconstruction. Fresh receiving preparation must compare native profiles,
typed results, name candidates, initial messages, schemas and token sequences;
matching profiles/results alone can miss prompt changes from row ordering.

## Objective and channel checks

Seven independent CPU controls passed in19.40s. They use a capped random
Gemma4Unified model, never pretrained weights or a GPU.

- `runner.masked_loss` matches ordinary full-logit causal cross entropy, including
  adapter gradients. Selecting logits at `loss_positions -1` is correct: each
  predicts the next JSON/EOT token. No prompt token receives loss.
- A final partial accumulation group of three examples with accumulation8 gives
  the same parameter update as the manual mean of three ordinary losses. The
  objective is an equal-example mean, as documented. Validation remains no-grad
  and cannot enter the optimizer.
- The pinned thinking=True chat prefix ends in `<|turn>model\n`; it does not force
  an open thought channel. Direct JSON plus `<turn|>` is an exact completed-chat
  prefix. Thinking=False uses a different prefix and cannot reuse these tokens.
- The captured installed vLLM0.33 Gemma4 engine starts in CONTENT. Unchanged pure
  methods extracted from that source leave direct JSON in CONTENT and switch to
  REASONING only for an actual open `<|channel>` tail. The captured offline parser
  also accepts clean JSON/EOT as final content. These are source/method checks,
  not an end-to-end adapter request or structured-decoder runtime certificate.

All reviewed native parser files are SHA-bound by
`review/native-vllm033-parser/CAPTURE.json`. The local runner freezes the base,
restricts adapters to text q/v rank8/alpha16/dropout0, checks finite nonzero adapter
gradients, normalizes actual accumulation groups, and saves/reloads pinned adapter
identity. The existing tiny CPU reload proof does not prove the real12B layout,
BF16 peak memory, remote PEFT compatibility, or vLLM loading/generation.

## Controls required for a useful pilot

Use the **same filtered153 pool**, validation questions, reconstructed source,
messages, response schemas, thinking mode, model/tokenizer revision, seeds,
sampling budgets, repair policy and serving engine for the no-adapter and adapter
arms. A comparison against V48's R0-238 public run changes retrieval too and
cannot isolate the adapter. Report template, held-business and fictional strata;
zero exact native-mask collisions do not prove semantic paraphrase independence.

The existing remote service was started without LoRA support. Once the current
full benchmark finishes, root can perform the longest actual14,449-token
training-context BF16 forward/backward preflight, then actual adapter load and
constrained-generation probes. Keep a no-adapter control under that same newly
configured engine. No pretrained training or adapter serving is claimed here.

## Native source restore preparation

`review/native-replay-prep/` contains an offline-authored worker and exact raw
manifest for the later receiving rebuild:91DEV files plus calendar/rulebook,
**93 files /110,352,078 bytes**, manifest SHA
`35ed26451ce6b2e7cbdf3d6f8bce230a379d9201a5ecb72165094bcbd2b389fb`.
It streams/hashes only those payloads, preserves existing destinations and
publishes a terminal receipt after the verified data tree. QA and held-out
payloads remain unopened; eight real offline ZIP controls pass, including
CRC-corrupted excluded payloads and a concurrent empty-destination race.
No official archive, remote, network, model or GPU execution was performed.

**Verdict: Ship the research tooling.** Runtime and model-quality promotion still
require the existing native reconstruction, real-weight preflight and paired
serving checks. No extra user approval is required by this review.

Not checked: actual native1.5.4 prompt/token parity, real12B GPU memory/gradients,
pretrained optimizer steps, actual adapter serving, or new end-to-end PA. The
project full suite was not rerun for these isolated research files; root owns the
production suite separately. Evidence is in `review/dataset-verification.json`,
`review/decoder-schema-verification.json`, the seven-control JUnit/log, and the
native-restore verification receipt.
