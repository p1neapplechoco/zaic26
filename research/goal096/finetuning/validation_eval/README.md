# Paired 94-case pipeline validation

This evaluator uses the frozen V48 source58/CACHE8/SEM36, the completed native
source contexts, the same filtered153 demonstration pool and the original
`29f198…` PlanConfig: three samples, two repairs, two lexical demonstrations,
temperature0.6,4096 tokens, thinking=True and native JSON grammar. All 94
reserved questions are included:88 DEV and six fictional cases, including the
known `pharmacy_nonrx` teacher-loss quarantine. The93-row loss set never becomes
the pipeline metric denominator. No public/HOLDOUT question or answer is used.

The recommended `paired` mode requires a completed adapter and a single running
vLLM engine serving both verified base and adapter aliases. It runs base94 and
adapter94 sequentially in one process, preserving the same PlanPipeline,
NameIndex, Grounder and semantic objects and changing only their LLM client.
Neither arm opens reference-plan/output contents until both arms finish.
The production solver receives `gold=None`; native journals preserve plans,
repairs, rejection reasons, seeds, API budgets and token accounting.

Actual first-request `message_hash`, `schema_hash`, seed, thinking mode,
temperature, token budget and output mode must match for each shared
question/sample. Both mandatory samples must exist when a model is used.
Adaptive third samples may differ in count; their overlapping initial requests
still must match. Deterministic bypass outcomes must also match. Any drift
rejects gain attribution, even when files/configuration hashes match. Separate
`arm` runs are supported, but `compare` applies the same strict request checks.

The base is verified against all seven exact unquantized12B artifact hashes and
served-root metadata. An adapter must bind the same base model card, exact
adapter files/identity, completed20-group training receipt, frozen V48 source
and native dataset. Process PID/start ticks/argv are pinned and checked through
both arms; restarting the service requires a new controlled pair. Source,
native cache, tokenizer/model, question and dataset files are hashed before and
after. No source preparation or metadata LLM runs during validation.

Preparation and both inference entrypoints also pin the actual source-freeze
manifest, require its configuration entry to be `29f198…`, and hash the actual
configuration bytes before any model or adapter access. A self-declared hash
header and a snapshot of changed settings cannot redefine the frozen experiment.

Reference plans are first opened after inference. Every unchanged target is
re-executed on the native sources, checked against its independently certified
typed-output hash and the saved native reference. Independent paired analysis
revalidates both terminal journals/manifests and recomputes all94 source
references again. PA is `(correct-wrong)/94`; a wrong unanswerable response
counts as wrong. This validation result cannot replace full TRAIN or final
1,000-question public metrics.

## Root-owned execution

The package contains a frozen question-only JSONL and metadata, no answer key.
After native replay/re-export has completed, bind its immutable inputs:

```bash
python -B prepare.py \
  --source-root /marimo/zaic26-v48 \
  --native-bundle /marimo/goal096-native-parity-v48/bundle \
  --native-work /marimo/goal096-native-parity-v48/work-v1 \
  --native-dataset /marimo/goal096-native-parity-v48/dataset-native-v1 \
  --dev-split /marimo/goal096-dev20-native-sources/data/train \
  --native-receipt /marimo/goal096-native-parity-v48/replay-v1/summary.json \
  --native-receipt-sha256 <completed-receipt-sha> \
  --model-root <pinned-local-model-snapshot> --output evaluation-inputs.json
```

Use the evaluation venv. Start the shared-base LoRA service with the pinned
model/tokenizer revisions, `--enable-lora`, max-model-len32768,
max-num-seqs48 and the `gemma4` reasoning parser. Bind the actual service and
completed adapter without model calls:

```bash
python -B serving_controls.py --inputs evaluation-inputs.json \
  --inputs-sha256 <inputs-sha> --service-receipt <actual-server-launch-receipt> \
  --base-alias gemma-43c9d014b231-43c9d014b231 \
  --adapter-root <completed-checkpoint>/adapter \
  --training-complete <training-output>/TRAINING_COMPLETE.json \
  --output serving-controls.json

python -B evaluate.py paired --inputs evaluation-inputs.json \
  --inputs-sha256 <inputs-sha> --serving-controls serving-controls.json \
  --serving-controls-sha256 <serving-controls-sha> \
  --model-alias gemma-43c9d014b231-43c9d014b231 --adapter-alias <served-adapter-alias> \
  --workers 32 --server-max-num-seqs 48 --output paired-validation
```

An interrupted journal resumes only under the identical run identity; completed
questions are never retried. Reconstructed caches after a process restart may
change unordered candidate enumeration: actual request-hash comparison then
rejects attribution rather than claiming equivalence. Prefer a fresh94+94 pair
with shared live caches. Existing completed outputs are preserved.

The CPU tests use a ScriptedLLM and a real tiny V48 source pipeline. They verify
reference blindness, all94 cases, resume/foreign-record rejection, base/adapter
identity, actual request drift and deterministic bypass guards. Their toy score
is not model performance. No actual model, network, GPU or parameter updates
were used in authoring. Real base/adapter evaluation remains root-owned.
The 20 focused controls also cover configuration/source-freeze tampering across
preparation, separate-arm and paired entrypoints, plus the original valid settings
and the manifest-to-configuration binding.
