The held worker prepares one public, pinned Qwen3.5-9B checkpoint. Root owns staging and execution; this package has not downloaded any model assets or loaded, served or called a model.

Run the staged `worker.py` with the existing evaluation Python that provides `huggingface_hub`. Keep `ASSETS.json` beside it. The script has no arguments and fixes `/marimo/goal096-models/qwen35-c20223623576`. Root should record its owned Popen PID, birth tick, stdout/stderr and actual integer exit separately; an in-worker success receipt does not prove process exit.

The [official revision](https://huggingface.co/Qwen/Qwen3.5-9B/commit/c202236235762e1c871ad0ccb60c8ee5ba337b9a) is dated 2026-03-02, before 2026-10-01. The public Hugging Face API was queried with `token=False` for revision/file metadata only. ASSETS freezes all 13 runtime files: configs, tokenizer/template, index and all four safetensors shards. It excludes README, LICENSE and .gitattributes; no Python, pickle or remote model code is fetched.

| Quantity | Exact count |
|---|---:|
| Full checkpoint parameters, including vision and MTP | 9,653,104,368 |
| BF16 elements | 9,653,100,528 |
| F32 elements | 3,840 |
| Tensor data bytes from index | 19,306,216,416 |
| Four shard files, including headers | 19,306,310,880 |
| All 13 runtime asset bytes | 19,329,302,904 |

Every transfer explicitly uses `token=False` and the fixed revision. Before transfer the API revision, release timestamp, full parameter metadata and exact file inventory/digests must match ASSETS. Each LFS file is checked against its complete SHA256 and size; each ordinary Git file against its blob SHA1 and size, with SHA256 also recorded. The index must retain all four shards and vision/MTP entries. No eligibility pruning occurs.

Only an empty root or an identical owned prefix can be used. OWNER and MODEL_MANIFEST are immutable, writes use atomic replacement under an exclusive lock, and attempts have fresh result paths. Completed models are fully reverified and cannot silently redownload corrupted assets. Interrupted incomplete downloads can resume in the same owned prefix; their cache/partials remain there. The script does not remove any model or cache. It makes no free-space promise: an OSError fails closed; a receipt publication failure may itself prevent a final result file, so root's process/log evidence is mandatory.

Seven fictional tests pass. Initial missing-worker RED5 and focused atime/atomic-publication RED2 are preserved. The tests fake the public SDK and asset bytes; they do not establish actual network, Xet, disk capacity, download throughput or model compatibility. No production source, dataset, reference or selected model was changed.

Later serving requires a new family-specific service identity. Proposed alias `qwen35-9b-c2022362` is metadata only. The [vLLM 0.33 CLI source](https://github.com/vllm-project/vllm/blob/v0.33.0/vllm/engine/arg_utils.py#L1437) registers `--language-model-only`, and the [pinned official card](https://huggingface.co/Qwen/Qwen3.5-9B/blob/c202236235762e1c871ad0ccb60c8ee5ba337b9a/README.md#L762) pairs it with `--reasoning-parser qwen3`. This avoids vision execution while retaining the full-checkpoint eligibility count. No MTP/speculative model should be activated for the first planner compatibility canary. Actual vLLM 0.33/TP2/RTX5090/kernel/batch-invariant compatibility, memory and throughput remain untested.

Current LLMClient already sends `enable_thinking`, reads `reasoning` or `reasoning_content`, and sends TopK64/TopP0.95 when temperature is positive. Qwen's card suggests TopK20; retaining64 permits a declared model-only comparison, while changing20 is a separate decoder change. Later fictional canaries must check the exact request, reasoning/JSON/truncation handling, 2-RPC tokenizer budget and service bindings before any dataset inference. Selected Gemma remains unchanged.
