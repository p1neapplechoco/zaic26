This 91-line script is a fictional repair-prompt/tokenizer transport smoke. It calls production `QuestionInspection.collect`, `repair_diagnostic`, `repair_context_message`, and `_bounded_source_message` directly. It does not call `pipeline.solve`, execute a plan, generate model output, read benchmark question/reference bodies, or measure quality. The fictional valid DSL is the unchanged constant from `test_plan_source_repair.py`; each of the same 44 registered contexts receives the existing capacity probe's fictional question and an origin matching that candidate's synthetic execute diagnostic.

Startup requires the pinned capacity helper, exact V67 source60/commit, actual FULL915 gate, dependency27 proof and original V66 PREPARATION receipt hashes. It verifies current source/dependency bytes before and after. It relies explicitly on the already completed capacity audit's exact old raw/prepared-map proof, without hashing the caches again or claiming fresh preparation. The original receipt/source history remains unchanged. Only a fresh output outside source/raw/cache roots is written.

The existing configured LLMClient uses only `http://127.0.0.1:8000/v1`, alias `gemma-43c9d014b231-43c9d014b231`. Proxy environment variables are removed for this process. An SDK transport request hook permits only GET `/v1/models` and POST `/tokenize` at that exact loopback endpoint, rejects all other requests, requires the two-second timeout, and counts actual HTTP request attempts. Models metadata must bind the alias to the expected Gemma root. Both `llm.generate` and `llm.chat` raise; direct SDK completion requests are also blocked by the route hook. No tokenizer or model metadata requests have been made by the author.

Production `_bounded_source_message` runs unchanged with thinking=true, output4096, context32768 and added-token limit512. The wrapper records returned token counts only; it does not recreate or override production admission. A successful receipt requires no counter failure, invalid counts, unexpected context, blocked request or generation attempt. Refused collection and production token-limit/payload-omitted outcomes remain explicit. The aggregate output contains attachment/status counts, added-token totals/maxima and known-count context fit; it emits no payloads, paths, business IDs or source text. Attached means **synthetic prompt attachment**, not an actual QA repair or quality benefit.

Root owns staging and actual execution. The author performed syntax/AST validation only, as requested; no tests, source changes, native/API/model/HF actions or actual cache reads occurred.

```sh
python -B smoke.py \
  --capacity-helper /marimo/goal096-v67-capacity-control-v1/tools/probe.py \
  --source-root /marimo/goal096-v67-native-full-gate-v1/candidate \
  --source-map /marimo/goal096-v67-native-full-gate-v1/SOURCE_FREEZE.json \
  --new-full /marimo/goal096-v67-native-full-gate-v1/out/FULL_GATE.json \
  --new-full-sha256 915b399d4ad08af423cb43ba3e3fa7ed1b560e13714924753cb56f437366f55c \
  --dependencies /marimo/goal096-v66-preparation-control-v1/proofs/PREPARATION_DEPENDENCIES.json \
  --public-preparation /marimo/goal096-v66-public14-cold-v1/PREPARATION.json \
  --train-preparation /marimo/goal096-v66-train30-cold-v1/PREPARATION.json \
  --out /marimo/goal096-v67-tokenizer-smoke-v1/RESULT.json
```

The helper path in this example is a staging destination, not a claim that it already exists. Stage the exact `probe.py` bytes pinned in PINS; do not invoke the capacity helper's main or install its network-denial audit hook.
